"""Search service: finds the slides that match a question.

bge-m3 embeddings (ChromaDB) + keyword search (BM25) -> reranker -> slides. The models need about 5 GB of
memory, so this runs apart from the backend and can be hosted on another computer. It only receives slide
text from the backend and never sees users, the database or the AI provider keys.

Run (from the search_service folder):  uvicorn main:app --host 127.0.0.1 --port 8200
"""
from collections import OrderedDict
import json
import logging
import os
import re
import secrets
import sys
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Path, status
from pydantic import BaseModel, Field

from config import ROOT, settings

# These must be set before the search code is imported.
os.environ["SMARTCAMPUS_RUNS"] = str(settings.search_data_dir)
os.environ["HF_HOME"] = str(settings.search_models_dir)
os.environ["SMARTCAMPUS_LOW_MEMORY"] = "1" if settings.search_low_memory else "0"
os.environ["SMARTCAMPUS_EMBED"] = settings.search_embed
os.environ["SMARTCAMPUS_RANK"] = settings.search_rank
sys.path.insert(0, str(ROOT))

from smartcampus.config import load_settings  # noqa: E402
from smartcampus.ingest import lecture_dir, load_document  # noqa: E402
from smartcampus.retrieve import Retriever  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("search_service")
DOC_ID = r"^[0-9a-f]{12}$"


class Engine:
    """Keeps opened lectures in memory. One request at a time: the models are not safe to share."""

    def __init__(self, search_settings: dict | None = None):
        self.settings = search_settings or load_settings()
        if search_settings is None:
            if settings.search_assets_dir:
                for role in ("embedding", "reranker"):
                    folder = (settings.search_assets_dir / role).resolve(strict=True)
                    self.settings[role + "_model"] = str(folder)
                    revision = folder / "revision.txt"
                    if revision.exists():
                        self.settings[role + "_revision"] = revision.read_text().strip()
            self.settings["retrieval"].update(
                candidates=settings.search_depth,
                result_cache_size=settings.search_result_cache_size,
                rerank_batch_size=settings.search_rerank_batch)
            if settings.search_threads:
                import torch
                torch.set_num_threads(settings.search_threads)
        self.retrievers: OrderedDict[str, Retriever] = OrderedDict()
        self.lock = threading.Lock()

    def _keep(self, key: str, item: Retriever):
        previous = self.retrievers.pop(key, None)
        if previous is not None:
            previous.index.close()
        self.retrievers[key] = item
        while len(self.retrievers) > settings.search_documents:
            self.retrievers.popitem(last=False)[1].index.close()

    def warm_up(self) -> None:
        """Loads both models at startup, so a missing model is noticed at once and not by a student."""
        from smartcampus.index import embedder, reranker
        embedder(self.settings["embedding_model"]).encode(["warm up"])
        if self.settings["retrieval"]["use_reranker"]:
            reranker(self.settings["reranker_model"]).predict([("warm", "up")])

    def index(self, document: dict) -> int:
        with self.lock:
            folder = lecture_dir(document["doc_id"])
            folder.mkdir(parents=True, exist_ok=True)
            retriever = Retriever(document, self.settings)
            manifest = folder / "document.json"
            pending = folder / "document.json.tmp"
            try:
                retriever.index.collection
                pending.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
                pending.replace(manifest)
            except Exception:
                retriever.index.close()
                pending.unlink(missing_ok=True)
                raise
            self._keep(document["doc_id"], retriever)
            return len(retriever.index.chunks)

    def search(self, doc_id: str, queries: list[str], top_k: int | None) -> dict:
        with self.lock:
            if doc_id not in self.retrievers:
                try:
                    self._keep(doc_id, Retriever(load_document(doc_id), self.settings))
                except FileNotFoundError:
                    raise LookupError("This lecture is not indexed") from None
            self.retrievers.move_to_end(doc_id)
            retriever = self.retrievers[doc_id]
            return retriever.search(queries[0], top_k) if len(queries) == 1 else retriever.search_many(queries)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings.search_service_key:
        raise SystemExit("SEARCH_SERVICE_KEY is not set in .env")
    if getattr(app.state, "engine", None) is None:  # tests give their own engine
        app.state.engine = Engine()
        logger.info("Loading the search models from %s", settings.search_models_dir)
        app.state.engine.warm_up()
    try:
        yield
    finally:
        engine = app.state.engine
        with engine.lock:
            while engine.retrievers:
                engine.retrievers.popitem()[1].index.close()


app = FastAPI(title="Campus search service", version="0.1.0", lifespan=lifespan)


def service_key(x_service_key: str = Header(default="")) -> None:
    if not settings.search_service_key or not secrets.compare_digest(x_service_key, settings.search_service_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid service key")


class LectureIn(BaseModel):
    name: str
    pages: list[dict] = Field(min_length=1, max_length=200)


class SearchIn(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=4)
    top_k: int | None = Field(default=None, ge=1, le=30)


@app.put("/lectures/{doc_id}", dependencies=[Depends(service_key)])
def index_lecture(body: LectureIn, doc_id: str = Path(pattern=DOC_ID)):
    """Saves and indexes a lecture. Sending the same lecture again costs nothing."""
    expected = [f"{doc_id}:p{n}" for n in range(1, len(body.pages) + 1)]
    if [p.get("source_id") for p in body.pages] != expected:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Pages must be complete, in order and of this lecture")
    document = {"render_policy": 3, "doc_id": doc_id, "name": body.name, "page_count": len(body.pages), "pages": body.pages}
    return {"chunks": app.state.engine.index(document)}


@app.post("/lectures/{doc_id}/search", dependencies=[Depends(service_key)])
def search(body: SearchIn, doc_id: str = Path(pattern=DOC_ID)):
    if not all(re.search(r"\w", q) for q in body.queries):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Empty query")
    try:
        return app.state.engine.search(doc_id, body.queries, body.top_k)
    except LookupError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error))


@app.get("/health")
def health():
    s = app.state.engine.settings
    return {"status": "ok", "documents": len(app.state.engine.retrievers), "embedding_model": s["embedding_model"],
            "reranker": s["reranker_model"] if s["retrieval"]["use_reranker"] else None}
