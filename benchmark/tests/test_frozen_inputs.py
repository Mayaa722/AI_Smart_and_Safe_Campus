"""Use the actual archives with no model downloads or provider credentials."""
import json
import zipfile
import pytest

from smartcampus.config import DATA_DIR, benchmark_settings
from smartcampus.evaluation import benchmark as b, frozen
from smartcampus.evaluation.journal import StopRun
from smartcampus.lecture import Lecture
from smartcampus.llm import LLMClient
from smartcampus.retrieve import Retriever


def test_closed_replay():
    replay = frozen.Replay({"rewrites": {}, "searches": {}})
    with pytest.raises(StopRun, match="rewrite"):
        replay.generate("s", "u", {}, "query")
    with pytest.raises(StopRun, match="search"):
        replay.search_many(["unseen"])


def test_frozen_inputs_portable(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Offline replay tried to invoke retrieval or a provider")
    monkeypatch.setattr(LLMClient, "generate", forbidden)
    monkeypatch.setattr(Retriever, "search_many", forbidden)
    monkeypatch.setattr(Retriever, "search", forbidden)
    plan = b.inventory()
    lock = frozen.read_lock(plan)
    with pytest.raises(StopRun):
        frozen.read_lock(dict(plan, prompts="changed"))
    models = b.clients()
    count = 0
    for row in plan["documents"]:
        key = row["sha256"][:12]
        with zipfile.ZipFile(DATA_DIR / "evidence" / (key + ".zip")) as z:
            doc = json.loads(z.read("document.json"))
            for page in doc["pages"]:
                name = f"p{page['page']:04}.png"
                dest = tmp_path / (key + name)
                dest.write_bytes(z.read(name))
                page["image"] = str(dest)
        base = Lecture(doc, benchmark_settings())
        name = row["lecture"] + ".json"
        root = DATA_DIR / "testsets"
        qs = b.load_testset(root / "m2_10" / name)["questions"] + b.load_testset(root / "modes_3" / name)["questions"]
        qs += [q for q in b.load_testset(root / name)["questions"] if q["type"] == "out_of_scope"]
        args = (base, qs, b.load_lecture_keypoints(root / name))
        data = frozen.verify(row, lock, args, models)
        calls = data["verified"]["evidence"]
        assert sum(c["task"] == "summary" for c in calls) == 1
        assert sum(c["task"] == "quiz" for c in calls) == 4
        assert all(c["slides"] for c in calls)
        count += len(qs)
    assert count == 103
    monkeypatch.setattr(frozen, "FOLDER", tmp_path)
    (tmp_path / name).write_text("{}", encoding="utf8")
    with pytest.raises(StopRun, match="file changed"):
        frozen.verify(row, lock, args, models)
