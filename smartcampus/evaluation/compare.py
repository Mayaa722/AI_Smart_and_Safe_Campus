"""Version 2: the same evaluation for several writer models (Claude, GPT-6 Luna, Gemini). Run it with tools/run_v2.py.

Only the writer changes. Slides, descriptions, prompts, test questions, judge and second solver are shared, and so is
the evidence: query rewriting and search were run once ("freeze") and saved in data/compare_v2/evidence.json, so every
writer receives exactly the same slides, on any PC, without loading the search models.

Stages (each can be stopped and started again; finished work is never paid for twice):
  write   the writer answers everything: answers, teaching modes, off-topic questions, summaries, quizzes
  solve   the second blind solver (Qwen) answers the quiz questions; slow, limited per day
  judge   the judge scores the saved outputs; it never calls the writer
  report  one table for all writers that have results

Everything goes to RUNS_DIR (runs_v2/<writer>/); the version 1 results in runs/ are only read by "freeze".
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..config import CONFIG_DIR, DATA_DIR, ROOT, RUNS_DIR, load_models, load_settings
from ..features import quiz as quiz_feature
from ..features.explain import ExplanationSession, answer
from ..features.summary import summarize
from ..ingest import load_document
from ..lecture import Lecture
from ..llm import LLMClient, LLMResponse, NotCached, QuotaExceeded
from ..verify import blind_solve
from .run_features import run
from .testset import load_testset

TESTSETS = DATA_DIR / "testsets"
EVIDENCE = DATA_DIR / "compare_v2" / "evidence.json"
PROCESSED = ROOT / "runs" / "lectures"  # shared processed lectures (in git), read only
VERSIONS = ("A", "B")
OWN_FAILURE = ("Incomplete output", "Invalid JSON", "Refused", "Input too large")  # the model's result, not an outage
ERROR_FIELDS = ("judge_error", "coverage_error", "mode_error", "failed_checks")


def load_config() -> dict:
    return json.loads((CONFIG_DIR / "compare_v2.json").read_text(encoding="utf-8"))


class SetupError(SystemExit):
    """Stops the run with a message. Not an ordinary Exception: prepare_queries() falls back silently on those, and
    a silent fallback would give one writer different evidence."""


# ---------- shared evidence ----------
def _key(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]


class FrozenQuery:
    """The "query" model: returns the saved rewrite. With `source` (freeze only) it asks that model and saves."""
    vision, name = False, "frozen-query"

    def __init__(self, store: dict, source=None):
        self.store, self.source, self.spec = store, source, {"model": "frozen-query"}

    def generate(self, system, user, schema=None, **kwargs) -> LLMResponse:
        key = _key(system, user)
        if key not in self.store:
            if self.source is None:
                raise SetupError("A query rewrite is missing from data/compare_v2/evidence.json: run freeze again.")
            try:
                response = self.source.generate(system, user, schema=schema, **kwargs)
            except NotCached as exc:
                raise SetupError(f"Version 1 rewrite not found: {exc}")
            if not response.ok:
                raise SetupError(f"Query rewrite failed: {response.error}")
            self.store[key] = response.parsed
        return LLMResponse(model="frozen-query", provider="saved", parsed=json.loads(json.dumps(self.store[key])))


class FrozenRetriever:
    """Search results by lecture and query. With `source` (freeze only) it searches and saves."""

    def __init__(self, doc_id: str, store: dict, source=None):
        self.doc_id, self.store, self.source = doc_id, store, source

    def search_many(self, queries: list[str]) -> dict:
        key = _key(self.doc_id, queries)
        if key not in self.store:
            if self.source is None:
                raise SetupError("A search result is missing from data/compare_v2/evidence.json: run freeze again.")
            self.store[key] = self.source().search_many(queries)
        return json.loads(json.dumps(self.store[key]))


# ---------- models ----------
class OnceOnly:
    """A model whose own failures (cut-off, invalid or refused output) are results: they are saved and never asked
    again after `attempts` tries, so no writer gets extra chances on a rerun. Outages are not saved and are retried.
    replay=True never calls the model."""

    def __init__(self, llm: LLMClient, folder: Path, attempts: int = 1, replay: bool = False):
        self.llm, self.folder, self.attempts = llm, folder, attempts
        llm.cache_only = replay
        self.outages = 0  # failed calls that a rerun must repeat
        self._in_a_row = 0

    def __getattr__(self, name):
        return getattr(self.llm, name)

    def generate(self, system, user, schema=None, images=None, **kwargs) -> LLMResponse:
        path = self.folder / (_key(self.llm.spec["model"], system, user, schema,
                                   [[sid, Path(p).name] for sid, p in images or []],
                                   kwargs.get("max_output_tokens")) + ".json")
        saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"tries": 0}
        while saved["tries"] < self.attempts:
            response = self.llm.generate(system, user, schema=schema, images=images, **kwargs)
            if response.ok:
                self._in_a_row = 0
                return response
            if not str(response.error).startswith(OWN_FAILURE):
                self.outages += 1
                self._in_a_row += 1
                if self._in_a_row >= 3:
                    raise QuotaExceeded(f"{self.llm.name}: 3 calls in a row failed: {response.error}")
                return response
            saved = {"tries": saved["tries"] + 1, "response": {**response.to_dict(), "parsed": None}}
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        return LLMResponse(**saved["response"])


class Comparison:
    def __init__(self, writer: str, runs_dir: Path = RUNS_DIR, evidence: dict | None = None, log=print):
        self.config, self.models = load_config(), load_models()
        if writer not in self.config["writers"]:
            raise SetupError(f"Unknown writer {writer}; use one of {list(self.config['writers'])}.")
        self.writer, self.runs_dir = writer, Path(runs_dir)
        self.arm = self.config["writers"][writer]["model"]
        self.results = self.runs_dir / "results"
        self.settings = load_settings({"verify": {"enabled": False}})  # no in-app checker: the raw writer is measured
        self._evidence, self._log, self._print_lock = evidence, log, threading.Lock()

    def log(self, message) -> None:
        with self._print_lock:
            self._log(str(message))

    @property
    def evidence(self) -> dict:
        if self._evidence is None:
            if not EVIDENCE.exists():
                raise SetupError("data/compare_v2/evidence.json is missing.")
            self._evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        return self._evidence

    # ----- clients -----
    def client(self, name: str, **changes) -> LLMClient:
        return LLMClient(name, spec={**self.models[name], **changes}, runs_dir=self.runs_dir)

    def writer_client(self, replay: bool = False) -> OnceOnly:
        return OnceOnly(self.client(self.arm), self.runs_dir / "failures", replay=replay)

    def solver_client(self, replay: bool = False) -> OnceOnly:
        return OnceOnly(self.client(self.config["solver"], rpd=self.config["solver_rpd"]),
                        self.runs_dir / "failures", attempts=3, replay=replay)

    def judge_client(self) -> LLMClient:
        return self.client(self.config["judge"], key_env=self.config["writers"][self.writer]["judge_key_env"])

    def lecture(self, name: str, **llms) -> Lecture:
        doc_id = self.config["lectures"][name]
        lecture = Lecture(load_document(doc_id, PROCESSED / doc_id), self.settings,
                          {"query": FrozenQuery(self.evidence["rewrites"]), **llms})
        lecture._retriever = FrozenRetriever(doc_id, self.evidence["searches"])
        return lecture

    # ----- stages -----
    def each_lecture(self, names: list[str], work, workers: int) -> bool:
        """Run work(name) for several lectures at once. Returns False if any lecture is unfinished."""
        stop = threading.Event()

        def one(name):
            if stop.is_set():
                return False
            try:
                return work(name)
            except QuotaExceeded as exc:
                stop.set()
                self.log(f"{name}: STOPPED: {exc}\n  Run the same command again later; finished work is kept.")
            except NotCached as exc:
                self.log(f"{name}: not ready, an earlier stage is unfinished: {exc}")
            return False

        with ThreadPoolExecutor(max_workers=workers) as pool:
            return all(list(pool.map(one, names)))

    def write(self, names: list[str], workers: int = 3) -> bool:
        self.save("meta", {"writer": self.writer, "model": self.models[self.arm]["model"], "commit": git_commit(),
                           "judge": self.models[self.config["judge"]]["model"],
                           "evidence": hashlib.sha256(json.dumps(self.evidence, sort_keys=True).encode()).hexdigest()[:12]})
        return self.each_lecture(names, self._write, workers)

    def _write(self, name: str) -> bool:
        generator = self.writer_client()
        lecture = self.lecture(name, generator=generator)
        note = lambda label, error: self.log(f"{name} {label}: " + (f"WRITER ERROR {str(error)[:160]}" if error else "ok"))
        for subset in ("m2_10", "modes_3"):
            for q in load_testset(TESTSETS / subset / f"{name}.json")["questions"]:
                for version in VERSIONS:
                    turn = answer(lecture, session_for(q), q["question"], mode=q.get("mode", "direct"), version=version,
                                  verify=False)
                    note(f"{subset} {q['id']} {version}", turn.get("error"))
        offtopic = []
        for q in off_topic(name):
            for version in VERSIONS:
                turn = answer(lecture, ExplanationSession(), q["question"], version=version, verify=False)
                note(f"off-topic {q['id']} {version}", turn.get("error"))
                offtopic.append({"id": q["id"], "version": version, "question": q["question"], "status": turn["status"],
                                 "refused": turn["status"] in ("not_covered", "not_covered_gate"),
                                 "answer": (turn.get("output") or {}).get("answer"), "error": turn.get("error")})
        for version in VERSIONS:
            note(f"summary {version}", summarize(lecture, version, verify=False)["generation"]["error"])
            quiz = quiz_feature.generate(lecture, None, version, verify=False)
            for i, part in enumerate(quiz["parts"], 1):
                note(f"quiz {version} part {i}", part["generation"]["error"])
        if generator.outages:
            self.log(f"{name}: {generator.outages} calls failed because of provider errors; run write again.")
            return False
        self.save(f"{name}_offtopic", offtopic)
        self.log(f"{name}: writing finished")
        return True

    def solve(self, names: list[str], workers: int = 1) -> bool:
        def work(name):
            solver = self.solver_client()
            lecture = self.lecture(name, generator=self.writer_client(replay=True))
            for version in VERSIONS:
                quiz = quiz_feature.generate(lecture, None, version, verify=False)
                for i, q in enumerate(quiz["questions"], 1):  # same call as run_features._quiz
                    result = blind_solve(solver, lecture.name, lecture.pages(q["citations"]), q, seed=12)
                    self.log(f"{name} quiz {version} item {i}: " + ("solved" if result.get("ok") else f"ERROR {result.get('error')}"))
            return not solver.outages
        return self.each_lecture(names, work, 1)  # 1 request per minute: more workers would not help

    def judge(self, names: list[str], workers: int = 3) -> bool:
        jobs = [("m2_10", "explain"), ("modes_3", "explain"), ("main", "summary"), ("main", "quiz")]
        return all([self.each_lecture(names, lambda name, s=subset, f=feature: self._judge(name, s, f), workers)
                    for subset, feature in jobs])

    def _judge(self, name: str, subset: str, feature: str) -> bool:
        label = f"{name}_{subset if feature == 'explain' else feature}"
        previous = self.load(label)
        if previous and not previous["gaps"]:
            return True
        testset = TESTSETS / f"{name}.json" if subset == "main" else TESTSETS / subset / f"{name}.json"
        for attempt in range(3):  # only calls that failed are made again; the others replay from the cache
            lecture = self.lecture(name, judge=self.judge_client(), eval_solver_2=self.solver_client(replay=True))
            report = run(str(testset), [self.arm], VERSIONS, (feature,), 1, app_verify=False, progress=lambda m: None,
                         lecture=lecture, generators={self.arm: self.writer_client(replay=True)})
            stopped = [r["error"] for r in report["runs"] if r["feature"] == "stopped"]
            if stopped:
                raise QuotaExceeded(stopped[0])
            gaps = [f"{r['version']} {row.get('id', feature)}: {row[field]}" for r in report["runs"] for row in r["rows"]
                    for field in ERROR_FIELDS if row.get(field)]
            if not gaps:
                break
        self.save(label, {"runs": report["runs"], "gaps": gaps})
        self.log(f"{label}: " + (f"{len(gaps)} checks still failing; run judge again: {gaps[0][:200]}" if gaps else "scored"))
        return not gaps

    # ----- files -----
    def save(self, name: str, data) -> None:
        self.results.mkdir(parents=True, exist_ok=True)
        (self.results / f"{name}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")

    def load(self, name: str):
        path = self.results / f"{name}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    # ----- checks before spending anything -----
    def problems(self) -> list[str]:
        found = []
        for key in (self.models[self.arm]["key_env"], self.config["writers"][self.writer]["judge_key_env"],
                    self.models[self.config["solver"]]["key_env"]):
            if not os.environ.get(key):
                found.append(f"{key} is not set in .env")
        if not EVIDENCE.exists():
            found.append("data/compare_v2/evidence.json is missing")
        for name, doc_id in self.config["lectures"].items():
            if not (PROCESSED / doc_id / "document.json").exists():
                found.append(f"runs/lectures/{doc_id} ({name}) is missing: pull the branch")
                continue
            pages = load_document(doc_id, PROCESSED / doc_id)["pages"]
            missing = sum(1 for p in pages if p.get("image") and not Path(p["image"]).exists())
            if missing:
                found.append(f"{name}: {missing} slide images are missing")
        if self.models[self.arm]["provider"] == "anthropic":
            try:
                import anthropic  # noqa: F401
            except ImportError:
                found.append("package missing: pip install -r requirements.txt")
        return found

    def live_check(self) -> bool:
        """One small real request per model (under one cent): key, model name, JSON output and image input."""
        lecture = self.lecture("data_analysis")
        image = next((p["source_id"], p["image"]) for p in lecture.document["pages"] if p.get("image"))
        schema = {"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"],
                  "additionalProperties": False}
        good = True
        for role, llm in (("writer", self.client(self.arm)), ("judge", self.judge_client()),
                          ("second solver", self.client(self.config["solver"], rpd=self.config["solver_rpd"]))):
            llm.cache = False
            response = llm.generate("Answer in JSON.", "Return one word that appears on the slide, or the word ready.",
                                    schema=schema, images=[image])
            host = f", host {response.usage['host']}" if response.usage.get("host") else ""
            self.log(f"{role} {llm.spec['model']}: "
                     + (f"OK in {response.seconds:.0f} s{host}" if response.ok else f"FAILED: {response.error}"))
            good = good and response.ok
        return good


# ---------- freeze ----------
def freeze(log=print) -> Path:
    """Run query rewriting and search once for every question. Rewrites come from the version 1 cache only
    (no API call), so version 2 uses the evidence version 1 used."""
    evidence = {"rewrites": {}, "searches": {}}
    cmp = Comparison("gemini", evidence=evidence)
    saved = LLMClient(cmp.settings["models"]["query"], runs_dir=ROOT / "runs", cache_only=True)
    for name, doc_id in cmp.config["lectures"].items():
        real = Lecture(load_document(doc_id, PROCESSED / doc_id), cmp.settings)
        lecture = Lecture(real.document, cmp.settings, {"query": FrozenQuery(evidence["rewrites"], saved),
                                                        "generator": _NoWriter(cmp.models[cmp.arm])})
        lecture._retriever = FrozenRetriever(doc_id, evidence["searches"], source=lambda real=real: real.retriever)
        for q in all_questions(name):
            answer(lecture, session_for(q), q["question"], mode=q.get("mode", "direct"), version="A", verify=False)
        log(f"{name}: {len(evidence['rewrites'])} rewrites, {len(evidence['searches'])} searches so far")
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(evidence, ensure_ascii=False, indent=1), encoding="utf-8")
    return EVIDENCE


class _NoWriter:
    """Stands in for the writer while freezing: the turn ends right after the search."""
    name = "none"

    def __init__(self, spec):
        self.spec, self.vision = spec, bool(spec.get("vision"))

    def generate(self, *args, **kwargs) -> LLMResponse:
        return LLMResponse(model="none", provider="none", error="not called")


def session_for(q: dict) -> ExplanationSession:
    return ExplanationSession(history=[{"role": t["role"], "content": t["content"]} for t in q.get("history", [])])


def off_topic(name: str) -> list[dict]:
    """The out-of-scope questions, asked without history or mode, as in the version 1 off-topic test."""
    return [{"id": q["id"], "question": q["question"]} for q in load_testset(TESTSETS / f"{name}.json")["questions"]
            if q.get("type") == "out_of_scope"]


def all_questions(name: str) -> list[dict]:
    return [q for subset in ("m2_10", "modes_3")
            for q in load_testset(TESTSETS / subset / f"{name}.json")["questions"]] + off_topic(name)


def git_commit() -> str:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=20)
        changed = subprocess.run(["git", "status", "--porcelain", "--", "smartcampus", "prompts", "config", "data"],
                                 cwd=ROOT, capture_output=True, text=True, timeout=20)
        return commit.stdout.strip() + (" + local changes" if changed.stdout.strip() else "")
    except (OSError, subprocess.SubprocessError):
        return "unknown"


# ---------- report ----------
def spent(runs_dir: Path, models: dict) -> dict:
    """Estimated cost per model from the token counts of the saved replies (failed calls are not included)."""
    prices = {m["model"]: m["usd_per_million"] for m in models.values() if m.get("usd_per_million")}
    total: dict[str, dict] = {}
    for path in (Path(runs_dir) / "cache" / "llm").glob("*.json"):
        reply = json.loads(path.read_text(encoding="utf-8"))
        u, row = reply.get("usage") or {}, total.setdefault(reply["model"], {"requests": 0, "usd": 0.0, "hosts": []})
        tokens_in = u.get("input_tokens") or u.get("prompt_tokens") or u.get("promptTokenCount") or 0
        tokens_out = (u.get("output_tokens") or u.get("completion_tokens")
                      or (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0))
        price = prices.get(reply["model"], (0, 0))
        row["requests"] += 1
        row["usd"] += (tokens_in * price[0] + tokens_out * price[1]) / 1e6
        if u.get("host") and u["host"] not in row["hosts"]:
            row["hosts"].append(u["host"])
    return total


def score(cmp: Comparison, version: str) -> dict:
    """The version 1 metrics for one writer and prompt, over the lectures scored so far."""
    def rows(suffix):
        found = []
        for name in cmp.config["lectures"]:
            data = cmp.load(f"{name}_{suffix}")
            found += [row for r in (data or {}).get("runs", []) if r["version"] == version for row in r["rows"]]
        return found

    def mean(items, field):
        values = [r[field] for r in items if r.get(field) is not None]
        return (sum(values) / len(values), len(values)) if values else (None, 0)

    def count(done, total):
        return f"{done} / {total}" if total else "–"

    answers, modes, summaries, quizzes = rows("m2_10"), rows("modes_3"), rows("summary"), rows("quiz")
    offtopic = [r for name in cmp.config["lectures"] for r in cmp.load(f"{name}_offtopic") or [] if r["version"] == version]
    return {
        "Answer faithfulness": mean(answers, "faithfulness"),
        "Answer citation accuracy": mean(answers, "citation_accuracy"),
        "Answer key-point coverage": mean(answers, "coverage"),
        "Answer contradiction rate": mean(answers, "contradiction_rate"),
        "Teaching-mode compliance": mean(modes, "mode_compliance"),
        "Off-topic questions refused": count(sum(r["refused"] for r in offtopic), len(offtopic)),
        "Summary faithfulness": mean(summaries, "faithfulness"),
        "Summary lecture coverage": mean(summaries, "coverage"),
        "Summaries produced": count(sum(r["status"] != "error" for r in summaries), len(summaries)),
        "Valid quiz questions": count(sum(r["valid"] for r in quizzes), sum(r["requested"] for r in quizzes)),
        "Answers not produced": count(sum(r["status"] == "error" for r in answers + modes), len(answers + modes)),
    }


def report(root: Path) -> str:
    """Markdown comparison of every writer that has results under root (runs_v2/)."""
    columns, notes, commits, evidence = {}, [], set(), set()
    for writer in load_config()["writers"]:
        cmp = Comparison(writer, Path(root) / writer, evidence={})
        meta = cmp.load("meta")
        if not meta:
            continue
        commits.add(meta["commit"])
        evidence.add(meta["evidence"])
        for version in VERSIONS:
            columns[f"{writer} {version}"] = score(cmp, version)
        labels = [f"{n}_{s}" for n in cmp.config["lectures"] for s in ("m2_10", "modes_3", "summary", "quiz")]
        scored = [label for label in labels if cmp.load(label)]
        gaps = [label for label in scored if cmp.load(label)["gaps"]]
        notes.append(f"- {writer} ({meta['model']}, code {meta['commit']}): {len(scored)}/{len(labels)} parts scored"
                     + (f"; parts with failed checks: {', '.join(gaps)}" if gaps else ""))
        for model, row in sorted(spent(cmp.runs_dir, cmp.models).items()):
            notes.append(f"  - {model}: {row['requests']} requests, about ${row['usd']:.2f}"
                         + (f", host {', '.join(row['hosts'])}" if row["hosts"] else ""))
    if not columns:
        return "No results yet."
    if len(commits) > 1 or len(evidence) > 1:
        notes.insert(0, "- WARNING: the writers were run with different code or evidence; check this before comparing them.")

    def cell(value):
        return value if isinstance(value, str) else "–" if value[0] is None else f"{value[0]:.3f} (n={value[1]})"

    lines = ["# Version 2 comparison", "", "| Metric | " + " | ".join(columns) + " |", "|---|" + "---|" * len(columns)]
    for metric in next(iter(columns.values())):
        lines.append(f"| {metric} | " + " | ".join(cell(c[metric]) for c in columns.values()) + " |")
    return "\n".join(lines + ["", "## Runs", ""] + notes) + "\n"
