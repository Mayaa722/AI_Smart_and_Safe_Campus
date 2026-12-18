"""The search service with a fake embedder and a fake reranker: no model files, no internet."""
import asyncio
import os
import tempfile

os.environ["SEARCH_DATA_DIR"] = tempfile.mkdtemp(prefix="campus-test-search-")
os.environ["SEARCH_SERVICE_KEY"] = "test-key"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from smartcampus import retrieve  # noqa: E402
from smartcampus.config import load_settings  # noqa: E402
from smartcampus.text import tokens  # noqa: E402

KEY = {"X-Service-Key": "test-key"}
DOC = "0123456789ab"
TEXTS = ["Networks lecture three", "TCP guarantees ordered delivery of every segment to the receiver application",
         "UDP is connectionless and gives no delivery guarantee to the application at all",
         "Multipath propagation causes interference when a signal arrives over several paths"]


def pages(doc_id=DOC, texts=TEXTS):
    return [{"page": n, "source_id": f"{doc_id}:p{n}", "title": f"Slide {n}", "text": t, "tables": [],
             "has_images": False, "n_drawings": 0, "slide_type": "content", "section": f"S{n}"}
            for n, t in enumerate(texts, 1)]


class FakeReranker:
    """Scores by shared words and remembers that it was used."""
    calls = 0

    def predict(self, pairs):
        FakeReranker.calls += 1
        return [len(set(tokens(q)) & set(tokens(t))) / max(1, len(set(tokens(q)))) for q, t in pairs]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(retrieve, "reranker", lambda name: FakeReranker())
    main.app.state.engine = main.Engine(load_settings({"embedding_model": "hash"}))
    with TestClient(main.app) as c:
        yield c


def index(client, doc_id=DOC, **body):
    return client.put(f"/lectures/{doc_id}", headers=KEY, json={"name": "net.pdf", "pages": pages(doc_id), **body})


def find(client, *queries, doc_id=DOC, **body):
    return client.post(f"/lectures/{doc_id}/search", headers=KEY, json={"queries": list(queries), **body})


def test_finds_the_right_slide_and_uses_the_reranker(client):
    assert index(client).json()["chunks"] == 4
    before = FakeReranker.calls
    result = find(client, "multipath propagation interference").json()
    assert result["selected"][0]["source_id"] == f"{DOC}:p4" and not result["abstain"]
    assert FakeReranker.calls == before + 1 and result["top_rerank"] > 0.9


def test_the_reranker_is_on_in_the_real_settings():
    real = load_settings()
    assert real["retrieval"]["use_reranker"] is True
    assert (real["embedding_model"], real["reranker_model"]) == ("BAAI/bge-m3", "BAAI/bge-reranker-v2-m3")


def test_an_unrelated_question_is_refused_by_the_gate(client):
    index(client)
    assert find(client, "volcano eruption history").json()["abstain"] is True


def test_several_questions_keep_slides_for_each(client):
    index(client)
    result = find(client, "TCP ordered delivery", "multipath propagation").json()
    assert {f"{DOC}:p2", f"{DOC}:p4"} <= {s["source_id"] for s in result["selected"]}


def test_the_index_survives_a_restart(client):
    index(client)
    client.app.state.engine = main.Engine(client.app.state.engine.settings)  # nothing in memory
    assert find(client, "UDP connectionless").json()["selected"][0]["source_id"] == f"{DOC}:p3"


def test_a_changed_lecture_is_indexed_again(client):
    index(client)
    index(client, pages=pages(texts=[*TEXTS[:3], "Photosynthesis happens in the chloroplast of a plant cell"]))
    assert find(client, "photosynthesis chloroplast").json()["selected"][0]["source_id"] == f"{DOC}:p4"


def test_lectures_are_never_mixed(client):
    index(client)
    other = "ba9876543210"
    index(client, other, pages=pages(other, ["Photosynthesis happens in the chloroplast of a plant cell"]))
    assert all(s["source_id"].startswith(other) for s in find(client, "TCP delivery", doc_id=other).json()["selected"])


def test_unknown_lecture_wrong_key_and_bad_input(client):
    assert find(client, "x", doc_id="f" * 12).status_code == 404
    assert client.post(f"/lectures/{DOC}/search", json={"queries": ["x"]}).status_code == 401
    assert client.put(f"/lectures/{DOC}", headers={"X-Service-Key": "bad"}, json={"name": "a", "pages": pages()}).status_code == 401
    assert find(client, "x", doc_id="..%2Fevil").status_code in (404, 422)
    assert find(client, "  ").status_code == 422
    assert index(client, pages=pages("f" * 12)).status_code == 422  # pages of another lecture


def test_does_not_start_without_a_key(monkeypatch):
    monkeypatch.setattr(main.settings, "search_service_key", "")
    with pytest.raises(SystemExit, match="SEARCH_SERVICE_KEY"):
        asyncio.run(main.lifespan(main.app).__aenter__())

def test_bounded_retention_and_restore(client,monkeypatch):
    monkeypatch.setattr(main.settings, "search_documents", 2)
    engine = client.app.state.engine
    names = [f"{n:012x}" for n in range(7)]
    for n, name in enumerate(names):
        assert index(client, name).status_code == 200
        if not n:
            original = engine.retrievers[name]
        assert len(engine.retrievers) == min(n+1, 2)
        assert find(client, "UDP connectionless", doc_id=name).json()["selected"][0]["source_id"] == name + ":p3"
    assert original.index._client is None and original.index._collection is None
    assert find(client, "TCP guarantees", doc_id=names[0]).json()["selected"][0]["source_id"] == names[0] + ":p2"
    assert list(engine.retrievers) == [names[-1],names[0]]




def test_failed_reindex_keeps_readable_manifest(client, monkeypatch):
    index(client)
    folder = main.lecture_dir(DOC)
    target = folder / "document.json"
    original = target.read_bytes()
    old = client.app.state.engine.retrievers[DOC]
    def broken(*args, **kwargs):
        raise OSError("test")
    monkeypatch.setattr(type(target), "replace", broken)
    with pytest.raises(OSError):
        index(client)
    assert target.read_bytes() == original
    assert client.app.state.engine.retrievers[DOC] is old
    assert not (folder / "document.json.tmp").exists()
    assert find(client, "TCP guarantees").json()["selected"][0]["source_id"] == DOC + ":p2"
