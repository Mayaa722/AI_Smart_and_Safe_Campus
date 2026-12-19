"""Connects the backend to the lecture AI (smartcampus/) and to the search service.

Everything that needs an AI provider or the search service goes through this file, so the tests replace
make_llms() and search_request() and need no keys and no internet.
"""
import logging
import os
import re
import sys
from pathlib import Path

import httpx2

from app.config import ROOT, settings

# Must be set before smartcampus is imported.
os.environ["SMARTCAMPUS_RUNS"] = str(Path(settings.education_dir) / "runs")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartcampus import calls  # noqa: E402
from smartcampus.checks import CITATION, SLIDE_ID, inline_citations  # noqa: E402
from smartcampus.config import load_settings  # noqa: E402
from smartcampus.ingest import ingest, load_document  # noqa: E402
from smartcampus.lecture import Lecture as AILecture  # noqa: E402
from smartcampus.managed import ManagedClient, profile, DispatchBlocked
from smartcampus.llm import QuotaExceeded  # noqa: E402

logger = logging.getLogger(__name__)
calls.set_limit(settings.ai_daily_call_limit)


class AIError(Exception):
    """Something the user can be told: limit reached, service not running, answer not usable."""


LIMIT_REACHED = "The daily AI limit is reached. Try again after the quota resets."


def friendly(error: str | None) -> str:
    """Turns a provider error into a message for the user. The details only go to the server log."""
    error = error or "no answer"
    logger.warning("AI request failed or validation rejected the output")
    if re.search(r"daily|quota|limit of \d+", error, re.I):
        return LIMIT_REACHED
    if "Missing API key" in error:
        return "The AI is not set up: an API key is missing in .env."
    return "The AI could not give a usable answer. Please try again."


# ---------- search service ----------

def search_request(method: str, path: str, body: dict) -> httpx2.Response:
    return httpx2.request(method, settings.search_service_url.rstrip("/") + path, json=body,
                          headers={"X-Service-Key": settings.search_service_key}, timeout=600)


class RemoteRetriever:
    """Same methods as smartcampus.retrieve.Retriever, answered by the search service."""

    def __init__(self, document: dict):
        self.document = document
        self.path = f"/lectures/{document['doc_id']}"

    def _send(self, method: str, path: str, body: dict) -> httpx2.Response:
        try:
            return search_request(method, path, body)
        except httpx2.HTTPError as error:
            logger.warning("Search service: %s", type(error).__name__)
            raise AIError("The search service is not available. Try again in a moment.") from None

    def index(self) -> None:
        # slide images stay here: the service only needs the text
        pages = [{k: v for k, v in page.items() if k != "image"} for page in self.document["pages"]]
        self._check(self._send("PUT", self.path, {"name": self.document["name"], "pages": pages}))

    def _ask(self, queries: list[str], top_k: int | None = None) -> dict:
        body = {"queries": queries, "top_k": top_k}
        response = self._send("POST", self.path + "/search", body)
        if response.status_code == 404:  # the service lost its data or moved: send the lecture again
            self.index()
            response = self._send("POST", self.path + "/search", body)
        return self._check(response).json()

    @staticmethod
    def _check(response: httpx2.Response) -> httpx2.Response:
        if response.status_code != 200:
            logger.warning("Search service answered %s", response.status_code)
            raise AIError("The search service could not handle this request.")
        return response

    def search(self, query: str, top_k: int | None = None) -> dict:
        return self._ask([query], top_k)

    def search_many(self, queries: list[str]) -> dict:
        return self._ask(queries)


# ---------- lectures ----------

class CampusLecture(AILecture):
    def llm(self, role):
        if role in self._llms:
            return self._llms[role]
        if not settings.education_ai_enabled:
            raise DispatchBlocked("External Education AI is disabled. Configure the server first.")
        path = settings.education_ai_config
        roles, catalog = profile(ROOT / path if path else None)
        feature = getattr(self, "feature", "")
        selected = {**self.settings["models"],
                    **self.settings.get("feature_models", {}).get(feature, {}), **roles}
        name = selected[role]
        if role in ("checker", "solver_2"):
            names = [selected[k] for k in ("generator", "checker")]
            if role == "solver_2":
                names.append(name)
            if len({catalog[n]["model"] for n in names}) != len(names):
                raise DispatchBlocked("Select distinct writing and verification models.")
        scope_id = [self.doc_id, feature, str(getattr(self, "session_scope", ""))]
        self._llms[role] = ManagedClient(name, catalog[name], role, scope_id)
        return self._llms[role]

    def save_output(self, kind: str, record: dict) -> Path:
        """Results live in the database only: no copies of answer keys or private answers on disk."""
        return Path("not-saved")


def make_llms() -> dict | None:
    """None = the real models of smartcampus/settings. The tests return fake ones."""
    return None


def _open(document: dict, name: str) -> CampusLecture:
    document["name"] = name  # two uploads of the same file share one processed copy
    return CampusLecture(document, load_settings(), make_llms(), RemoteRetriever(document))


def read_file(path: Path, name: str) -> CampusLecture:
    """Reads a PDF, PPTX or DOCX into slides."""
    try:
        return _open(ingest(path, load_settings(), name), name)
    except ValueError as error:  # written for the user: password, no pages, too many pages
        logger.warning("Lecture file refused: %s", type(error).__name__)
        raise AIError(str(error)[:300]) from None
    except Exception as error:
        logger.warning("Lecture file could not be read: %s", type(error).__name__)
        raise AIError("This file could not be read. It may be damaged.") from None


def open_lecture(doc_id: str, name: str) -> CampusLecture:
    try:
        return _open(load_document(doc_id), name)
    except FileNotFoundError:
        raise AIError("The processed slides are missing. The professor must process the file again.") from None


# ---------- slide ids ----------

def slides_of(citations: list[str]) -> list[int]:
    """Slide ids -> slide numbers, in order."""
    return sorted({int(c.split(":p")[1]) for c in citations if SLIDE_ID.fullmatch(c)})


def readable(text: str | None) -> str:
    """"[0123456789ab:p4]" -> "[slide 4]"."""
    def show(match: re.Match) -> str:
        numbers = slides_of(SLIDE_ID.findall(match.group(0)))
        return f"[slide{'s' if len(numbers) > 1 else ''} {', '.join(map(str, numbers))}]"
    return CITATION.sub(show, text or "")


def cited(text: str, listed: list[str]) -> list[str]:
    return list(dict.fromkeys([*inline_citations(text), *listed]))
