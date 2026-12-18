from types import SimpleNamespace
import pytest
from smartcampus.config import load_settings
from smartcampus.index import index_key
from smartcampus.lecture import Lecture
from smartcampus.retrieve import Retriever
from smartcampus.verify import claims_unscored, claims_flagged, _unquoted

def test_cache_scopes_hits_and_protects_nested_results(monkeypatch):
    cfg = load_settings()
    cfg['retrieval']['result_cache_size'] = 1
    r = Retriever({'pages': []}, cfg, SimpleNamespace(key='a'))
    calls = []
    def search(q, k):
        calls.append(q)
        return dict(query=q, selected=[{'page': 2}], seconds=5)
    monkeypatch.setattr(r, '_search', search)
    r.search('test')['selected'].clear()
    assert r.search('test')['selected'] and len(calls) == 1
    assert 'test' not in str(r._hits)
    r.search('test', 2)
    r.search('test')
    cfg['retrieval']['gate_min_dense_score'] = .7
    r.search('test')
    r.index.key = 'b'
    r.search('test')
    assert len(calls) == 5 and len(r._hits) == 1

@pytest.mark.parametrize('field', ['source_id', 'title', 'page', 'slide_type', 'description', 'tables'])
def test_index_scope(field):
    cfg = load_settings()
    d = {'pages': [{}]}
    assert index_key(d,cfg) != index_key({'pages': [{field: 'new'}]},cfg)
    assert index_key(d,cfg) != index_key(dict(d,name='new'),cfg)
    assert index_key(d,cfg) != index_key(d,dict(cfg,embedding_revision='next'))

def test_private_clients_are_not_shared():
    a,b = (Lecture({'name':'test','pages':[]}) for _ in range(2))
    a.private_request = b.private_request = True
    assert not a.llm('generator').cache and a.llm('generator') is not b.llm('generator')

def test_partial_quote_failure_is_not_verified():
    assert claims_unscored(dict(ok=True,faithfulness=1,unverified_quotes=1))
    assert not claims_unscored(dict(ok=True,faithfulness=1,unverified_quotes=0))

def test_exact_quote_does_not_establish_entailment():
    # Recreate the failure mode with a deliberately wrong checker label.
    slide = {'text': 'An AI reviewer checks the answer.', 'visual':'','description':''}
    claim = dict(claim='There is a human review.',quote=slide['text'],supporting_ids=['s'])
    assert not _unquoted([claim],{'s':slide})
    assert not claims_flagged(dict(ok=True,counts={'contradicted':0},faithfulness=1),.9)

def test_mrr_label_may_reject_a_supported_fact():
    text = 'MRR is zero when no gold page is found.'
    assert not _unquoted([dict(quote=text,supporting_ids=['s'])],{'s':dict(text=text,visual='',description='')})
    assert claims_flagged(dict(ok=True,counts={'contradicted':0},faithfulness=0),.9)



def test_usage_no_secrets_or_unpriced_zeros():
    from smartcampus.calls import usage_row
    spec = dict(provider="gemini", model="demo", usd_per_million=[.3,2.5])
    row = usage_row(spec,dict(promptTokenCount=1000,candidatesTokenCount=180,thoughtsTokenCount=20,token="secret"),"summary")
    assert row["usd_estimate"] == .0008 and "secret" not in str(row)
    assert usage_row(spec, {}, "summary")["usd_estimate"] is None
    del spec["usd_per_million"]
    assert usage_row(spec,dict(prompt_tokens=2,completion_tokens=3),"quiz")["usd_estimate"] is None


def test_model_overrides_are_feature_local():
    cfg = load_settings()
    cfg["feature_models"]["tutor"]["generator"] = cfg["models"]["checker"]
    lecture = Lecture({"name":"demo","pages":[]},cfg)
    lecture.feature = "tutor"
    assert lecture.llm("generator").name == cfg["models"]["checker"]
    lecture.feature = "summary"
    assert lecture.llm("generator").name == cfg["models"]["generator"]


def test_pdf_annotations_do_not_change_render(tmp_path, monkeypatch):
    import pymupdf
    from smartcampus import ingest
    monkeypatch.setattr(ingest, "RUNS_DIR", tmp_path / "runs")
    renders = []
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "Public test slide")
        for n in range(2):
            if n:
                page.add_text_annot((120, 180), "Private note")
            path = tmp_path / f"{n}.pdf"
            pdf.save(path)
            doc = ingest.ingest(path, load_settings())
            assert "Private note" not in doc["pages"][0]["text"]
            from pathlib import Path
            renders.append(Path(doc["pages"][0]["image"]).read_bytes())
    assert renders[0] == renders[1]
