"""Maintainer only. Capture retrieval independently of writers and scoring."""
import argparse
import json
from ..config import RUNS_DIR
from ..features.explain import answer, ExplanationSession
from ..lecture import Lecture
from ..llm import LLMClient, LLMResponse
from ..index import reranker
from .plan import inventory, digest

CACHE = RUNS_DIR / "freeze-prep"


class Pending(Exception):
    pass


class NoWriter:
    vision = True
    spec = {"model": "offline"}

    def generate(self, *args, **kwargs):
        return LLMResponse("offline", "offline", error="capture only")


class Recorder:
    strict = True

    def __init__(self, base, model, live):
        self.base, self.model, self.live = base, model, live
        self.rewrites, self.searches = {}, {}
        self.devices = set()

    def generate(self, system, user, schema, task):
        if task != "query" or self.model.name != "gemini-3.5-flash-lite":
            raise ValueError("Only Gemini search preparation is permitted")
        key = digest([system, user, schema, task])
        path = CACHE / (key + ".json")
        if not path.exists():
            if not self.live:
                raise Pending()
            result = self.model.generate(system, user, schema=schema, task=task)
            if not result.ok:
                print("Query preparation unavailable. Retry missing queries later.", flush=True)
                raise Pending()
            path.write_text(json.dumps(result.parsed), encoding="utf8")
        data = json.loads(path.read_text(encoding="utf8"))
        self.rewrites[key] = data
        return LLMResponse(self.model.name, "gemini", parsed=data)

    def search_many(self, queries):
        key = digest(queries)
        path = CACHE / (self.base.doc_id + "-" + key + ".json")
        if not path.exists():
            result = self.base.retriever.search_many(queries)
            device = reranker(self.base.settings["reranker_model"]).device
            path.write_text(json.dumps([device, result]), encoding="utf8")
        device, result = json.loads(path.read_text(encoding="utf8"))
        self.devices.add(device)
        self.searches[key] = result
        return result


def collect(live, export=False):
    from .benchmark import material, G, clients
    from .frozen import FOLDER, LOCK, identity, inspect_inputs
    CACHE.mkdir(parents=True, exist_ok=True)
    plan = inventory()
    state = digest([plan["documents"], plan["config_hash"], plan["prompts"]])
    marker = CACHE / "settings"
    if marker.exists() and marker.read_text() != state:
        raise ValueError("Use a fresh preparation directory")
    marker.write_text(state)
    model = LLMClient(G, cache=False, max_retries=1, timeout=60)
    count, snapshots = 0, {}
    for row in plan["documents"]:
        base, questions, points = material(row)
        rec = Recorder(base, model, live)
        lec = Lecture(base.document, base.settings, {"generator": NoWriter(), "query": rec})
        lec._retriever = rec
        for q in questions:
            try:
                turn = answer(lec, ExplanationSession(history=list(q.get("history", []))),
                              q["question"], q.get("mode", "direct"), "A", False, first_pass=True)
                if turn["query_prep"].get("error") or turn.get("gate_retry", {}).get("rewrite", {}).get("error"):
                    raise ValueError("Invalid query for " + q["id"])
            except Pending:
                count += 1
                print("pending", row["lecture"], q["id"], flush=True)
        data = dict(rewrites=rec.rewrites, searches=rec.searches, devices=sorted(rec.devices))
        (CACHE / (base.doc_id + ".json")).write_text(json.dumps(data), encoding="utf8")
        if export and not count:
            data["verified"] = inspect_inputs(base, questions, points, data, clients())
            snapshots[row["lecture"]] = data
        print(row["lecture"], len(rec.searches), "searches", len(rec.rewrites), "rewrites", rec.devices, flush=True)
    if count:
        raise SystemExit(f"{count} cases still need Gemini query preparation")
    if export:
        FOLDER.mkdir(parents=True, exist_ok=True)
        lock = dict(inputs=identity(plan), files={k:digest(v) for k,v in snapshots.items()})
        for name, data in snapshots.items():
            (FOLDER / (name + ".json")).write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        LOCK.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf8")
        print("Frozen input ID:", digest(lock))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gemini-queries", action="store_true")
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    collect(args.gemini_queries, args.export)
