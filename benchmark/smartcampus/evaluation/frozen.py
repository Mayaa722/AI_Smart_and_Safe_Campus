"""Portable, fail-closed replay of the seven-lecture writer inputs."""
import hashlib
import json
import re
from pathlib import Path
from ..config import CONFIG_DIR, DATA_DIR
from ..llm import LLMResponse
from .journal import StopRun
from .plan import digest

FOLDER = DATA_DIR / "frozen"
LOCK = CONFIG_DIR / "frozen_inputs.json"


def identity(plan):
    return digest([plan["documents"], plan["prompts"], plan["config_hash"]])


def read_lock(plan):
    lock = json.loads(LOCK.read_text(encoding="utf8"))
    if lock["inputs"] != identity(plan) or set(lock["files"]) != {r["lecture"] for r in plan["documents"]}:
        raise StopRun("Benchmark settings, prompts or test cases differ from the frozen release")
    return lock


class Replay:
    strict = True

    def __init__(self, data):
        self.data = data
        self.queries = set()
        self.lookups = set()

    def generate(self, system, user, schema, task):
        key = digest([system, user, schema, task])
        if task != "query" or key not in self.data["rewrites"]:
            raise StopRun("No matching frozen rewrite")
        self.queries.add(key)
        return LLMResponse("frozen", "offline", parsed=self.data["rewrites"][key], cached=True)

    def search_many(self, queries):
        key = digest(queries)
        if key not in self.data["searches"]:
            raise StopRun("No matching frozen search")
        self.lookups.add(key)
        return self.data["searches"][key]


class Capture:
    """Hash exactly the application inputs, independent of machine-specific file paths."""
    def __init__(self, client):
        self.spec, self.vision = client.spec, client.vision
        self.calls = []
        self.case = None

    def generate(self, system, user, schema=None, images=None, **kwargs):
        hashes = [(sid, hashlib.sha256(Path(p).read_bytes()).hexdigest()) for sid,p in images or []]
        evidence, separator, _ = user.partition("</lecture_evidence>")
        if not separator:
            raise StopRun("Missing lecture evidence")
        self.calls.append(dict(case=self.case, task=kwargs["task"], slides=re.findall(r'<slide id="([^"]+)"', evidence),
                               images=[sid for sid,_ in hashes], evidence=digest([evidence, hashes]),
                               request=digest([system, user, schema, hashes, kwargs])))
        return LLMResponse(self.spec["model"], "offline", error="Input verification only")


class DryJournal:
    def once(self, key, compute):
        return compute()

    def client(self, writer, key, rates):
        writer.case = key.split("/", 3)[-1]
        return writer


def inspect_inputs(base, questions, points, data, clients):
    from .staged import Experiment
    from .plan import WRITERS
    from ..lecture import Lecture
    from unittest.mock import patch
    replay = Replay(data)
    experiment = Experiment(DryJournal(), base, questions, points, frozen=True, replay=replay)
    inputs = {}
    allowed = {p["source_id"] for p in base.document["pages"]}
    # Use the actual staged path, but no save_output, journal writes or network.
    with patch.object(Lecture, "save_output", return_value="offline"):
        for version in "AB":
            for name in WRITERS:
                probe = Capture(clients[name])
                experiment.generate(probe, version, replay)
                if version in inputs and inputs[version] != probe.calls:
                    raise StopRun("Writer inputs differ within a prompt")
                inputs[version] = probe.calls
    def shared(calls):
        return [{k:v for k,v in c.items() if k != "request"} for c in calls]
    if shared(inputs["A"]) != shared(inputs["B"]):
        raise StopRun("A/B evidence differs")
    if replay.queries != set(data["rewrites"]) or replay.lookups != set(data["searches"]):
        raise StopRun("Unexpected entries in frozen inputs")
    for call in inputs["A"]:
        if not set(call["images"]) <= set(call["slides"]) <= allowed:
            raise StopRun("Wrong lecture or attachment")
    return dict(evidence=shared(inputs["A"]), requests={v:digest(c) for v,c in inputs.items()})


def verify(row, lock, material, clients):
    name = row["lecture"]
    data = json.loads((FOLDER / (name + ".json")).read_text(encoding="utf8"))
    if digest(data) != lock["files"][name]:
        raise StopRun("Frozen file changed: " + name)
    if inspect_inputs(*material, data, clients) != data["verified"]:
        raise StopRun("Writer payload changed: " + name)
    return data
