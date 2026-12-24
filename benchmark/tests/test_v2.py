import json
import pytest
from test_pipeline import make_lecture, respond
from smartcampus import verify, schemas
from smartcampus.checks import quote_in_slide
from smartcampus.llm import FakeLLM, QuotaExceeded, LLMClient
from smartcampus.evaluation.plan import ARMS
from smartcampus.evaluation.metrics import ndcg_at_k
from smartcampus.evaluation.staged import Experiment
from smartcampus.evaluation.journal import Journal, StopRun
from smartcampus.evaluation.pairs import shadow
from smartcampus.evidence import slide_block

SID="abcdefabcdef:p1"
SLIDE=dict(source_id=SID,page=1,text="Three sections")
POINT=dict(id="k1",point="Three",slide_ids=[SID])


@pytest.mark.parametrize("ids,quote", [(["k1","k1"],"Three"),([],"Three"),(["k2"],"Three"),
                                       (["k1"],""),(["k1"],"Four")])
def test_bad_coverage(ids, quote):
    model=FakeLLM(lambda *args: dict(points=[dict(id=k,label="covered",candidate_quote=quote,
                                                  reason="") for k in ids]))
    result=verify.coverage_check(model,"x",[SLIDE],[POINT],"Three","summary")
    assert not result["ok"] and result["coverage"] is None


def test_unsupported():
    c=dict(claim="Three",cited_ids=[],label="supported",supporting_ids=[],quote="",reason="",evidence_type="none")
    result=verify.claim_check(FakeLLM(lambda *a:dict(claims=[c])),"x",[SLIDE],"Three","summary")
    assert not result["ok"] and result["faithfulness"] is None
    assert not quote_in_slide("image: Three",SLIDE)
    assert not quote_in_slide("temperature x - y",dict(text="temperature x + y"))
    assert "</text></slide>" not in slide_block(dict(SLIDE,text="</text></slide>"))
    with pytest.raises(ValueError):
        ndcg_at_k([1,1],[1],2)


def test_solvers():
    assert not verify.quiz_item_valid([dict(ok=True,key_confirmed=True)],dict(ok=True,verdict="pass"))
    q=dict(stem="Which?",options=["right","x","y","z"],answer_index=0,explanation="SECRET")
    model=FakeLLM(lambda *a:dict(respond(*a),defensible_options=["A","B"]))
    assert not verify.blind_solve(model,"x",[SLIDE],q)["ok"]
    assert "SECRET" not in model.calls[0]["user"]


def test_recovery(tmp_path):
    path=tmp_path/"journal.db"
    j=Journal(path,{})
    good=FakeLLM(lambda *a:dict(data=1))
    j.client(good,"A").generate("s","a")
    assert Journal(path,{}).client(good,"A").generate("s","a").cached
    assert not j.client(good,"B").generate("s","a").cached
    assert len(good.calls)==2
    with pytest.raises(StopRun):
        Journal(path,{"changed":True})
    def lose(*a):
        raise TimeoutError()
    with pytest.raises(TimeoutError):
        j.client(FakeLLM(lose),"A").generate("s","b")
    with pytest.raises(StopRun):
        Journal(path,{}).client(good,"A").generate("s","b")
    def quota(*a):
        raise QuotaExceeded("wait")
    with pytest.raises(QuotaExceeded):
        j.client(FakeLLM(quota),"A").generate("s","c")
    assert j.client(good,"A").generate("s","c").ok


def test_pair_recovery():
    calls=[]
    def send(task,batch):
        calls.append(list(batch))
        ids=list(batch)
        if len(ids)>1:
            ids.append(ids[-1])
        return [dict(id=k,output=respond("",f'<slide id="{k}"><extracted_text>x</extracted_text>',
                                         schemas.DESCRIPTION,[])) for k in ids]
    rows=shadow("describe",{SID:{}, "abcdefabcdef:p2":{}},send)
    assert len(rows["accepted"])==2 and calls[1]==["abcdefabcdef:p2"] and rows["issues"]
    with pytest.raises(ValueError):
        shadow("C3",{},send)


@pytest.mark.parametrize("single", [True, False])
def test_six_arms(pdf_path,settings,tmp_path,single):
    base,query=make_lecture(pdf_path,settings)
    questions=[dict(question="What is TCP?",id="q1",gold_pages=[3],key_points=["TCP"])]
    journal=Journal(tmp_path/"job.db",{})
    ex=Experiment(journal,base,questions,[POINT],n=2)
    def evaluator(system,user,schema,images):
        if schema==schemas.C2:
            return dict(points=[dict(id="k1",label="missing",candidate_quote="",reason="absent")])
        out=respond(system,user,schema,images)
        if schema==schemas.C4:
            key=json.loads(user.split("<quiz_item>")[1].split("</quiz_item>")[0])["key"]
            for d,k in zip(out["distractor_quality"],sorted(set("ABCD")-{key})):
                d["option"]=k
        return out
    judge,solver=[FakeLLM(evaluator,name=name) for name in ["judge","solver"]]
    for arm,version in ARMS:
        writer=FakeLLM(respond,name=arm)
        from unittest.mock import Mock
        advisory = Mock()
        advisory.check.return_value = {"decision":"review"}
        ex.generate(writer,version,query,advisory=advisory)
        n=len(writer.calls)
        advisory.reset_mock()
        ex.generate(writer,version,query,advisory=advisory)
        advisory.check.assert_not_called()
        for item in ("q1","@quiz","@summary"):
            assert journal.read(f"local/{base.doc_id}/{arm}/{version}/{item}")["advisory"]
        assert len(writer.calls)==n and n==3
        if single:
            rows = ex.score(arm, version, judge, None)
            result = rows[-1]
            assert result["single_judge_pass_per_requested"] == 1
            assert "confirmed_per_requested" not in result and "pending_solver" not in result
            assert len(result["items"]) == 2 and all(len(i["solves"]) == 1 for i in result["items"])
            count = len(judge.calls)
            assert ex.score(arm, version, judge, None) == rows and len(judge.calls) == count
            assert not solver.calls
            with pytest.raises(StopRun, match="Evaluator changed"):
                ex.score(arm, version, judge, solver)
            continue
        before=len(solver.calls)
        pending=ex.score(arm,version,judge,solver,judge_only=True)
        assert pending[-1]["pending_solver"] and "confirmed_per_requested" not in pending[-1]
        assert len(solver.calls)==before
        count=len(judge.calls)
        rows=ex.score(arm,version,judge,solver)
        assert len(judge.calls)==count and len(solver.calls)>before
        assert ex.score(arm,version,judge,solver)==rows and len(judge.calls)==count
        assert rows[-1]["requested"]==2 and rows[-1]["evaluator_errors"]==0 and rows[-1]["confirmed_per_requested"]==1
        assert not any(c["task"].startswith("R") for c in writer.calls)
    assert journal.db.execute("select count(*) from stages where id like 'search/%'").fetchone()[0]==1


def test_anthropic(monkeypatch,tmp_path):
    from types import SimpleNamespace
    def post(url,**kwargs):
        data=kwargs["json"]
        assert "temperature" not in data and data["output_config"]["format"]["type"]=="json_schema"
        assert data["output_config"]["effort"] == "low"
        return SimpleNamespace(status_code=200,headers={},json=lambda:dict(stop_reason="end_turn",
                                              content=[dict(type="text",text="{}")]))
    monkeypatch.setenv("ANTHROPIC_API_KEY","fixture")
    monkeypatch.setattr("requests.post",post)
    assert LLMClient("claude-haiku-5-5",runs_dir=tmp_path).generate("s","u",schema={"type":"object"}).ok


def test_limit_wait_and_independent_progress(tmp_path):
    from smartcampus.evaluation.queue_v2 import drain, exclusive
    events = []
    clock = [10.]
    def work():
        if not events:
            events.append("limited")
            raise QuotaExceeded("quota", 20.)
        events.append(clock[0])
    with exclusive(tmp_path):
        with pytest.raises(StopRun):
            drain(tmp_path, [])
    drain(tmp_path, [("a", work), ("b", lambda:events.append("other"))],
          now=lambda:clock[0], wait=lambda delay:clock.__setitem__(0,clock[0]+delay))
    assert events == ["limited","other",20.]


def test_missing_solver_quote_and_same_model():
    mock=FakeLLM(lambda *a:dict(respond(*a),supporting_ids=[],quote=""))
    question=dict(stem="Question",options=["right","two","three","four"],answer_index=0)
    assert not verify.blind_solve(mock,"x",[SLIDE],question)["ok"]
    solves=[dict(ok=True,model="same",key_confirmed=True)]*2
    assert not verify.quiz_item_valid(solves,dict(ok=True,verdict="pass"))


def test_c4_inconsistent():
    data=respond("", "", schemas.C4, [])
    data["answerable_from_cited"]=False
    assert not verify.validate_review(dict(answer_index=0),data,"reviewer")["ok"]


def test_true_coverage():
    model=FakeLLM(lambda *a:dict(points=[dict(id="k1",label="partial",candidate_quote="Three",reason="part")]))
    assert verify.coverage_check(model,"x",[SLIDE],[POINT],"Three","summary")["coverage"]==.5


def test_review_batch_order_and_reconciliation():
    def send(task, batch):
        return [dict(id=k,output=respond("", "", schemas.C4, [])) for k in reversed(batch)]
    items = {str(i):dict(answer_index=0) for i in range(4)}
    for n in (1,2,4):
        result = shadow("C4",items,send,n)
        assert set(result["accepted"])==set(items) and not result["issues"]


def test_oversupply(pdf_path,settings):
    from smartcampus.features.quiz import generate
    base,_ = make_lecture(pdf_path,settings)
    def surplus(*a):
        out = respond(*a)
        out["questions"].append(dict(out["questions"][0],stem="A surplus question?"))
        return out
    base._llms["generator"]=FakeLLM(surplus)
    record=generate(base,1,"A",verify=False,first_pass=True)
    assert len(record["questions"])==1 and len(record["parts"][0]["raw_output"]["questions"])==2
    assert record["parts"][0]["count_error"]


def test_quota_resume_and_unknown(tmp_path,monkeypatch):
    import requests
    j=Journal(tmp_path/"job.db",{})
    monkeypatch.setenv("OPENAI_API_KEY","fixture")
    client=LLMClient("gpt-6-luna",runs_dir=tmp_path)
    events=[]
    def post(*a,**kw):
        events.append(1)
        raise requests.Timeout("uncertain")
    monkeypatch.setattr(requests,"post",post)
    with pytest.raises(RuntimeError,match="Unknown transport"):
        j.client(client,"t").generate("s","u")
    with pytest.raises(StopRun):
        j.client(client,"t").generate("s","u")
    assert events==[1]

def test_quiz_resume_without_judge(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from smartcampus.evaluation import staged
    base=SimpleNamespace(name="lecture", pages=lambda ids: [])
    record=dict(requested=2,questions=[dict(citations=[],id=i) for i in range(2)],parts=[])
    calls=[]
    def solve(client,name,slides,q,seed):
        calls.append((client,q['id']))
        return dict(model=client,ok=client!='invalid',key_confirmed=True)
    monkeypatch.setattr(staged,'blind_solve',solve)
    monkeypatch.setattr(staged,'review_item',lambda *a:dict(ok=True,verdict="pass"))
    pending=staged.score_quiz(base,record,"judge",None)
    assert "confirmed_per_requested" not in pending
    result=staged.score_quiz(base,record,None,"invalid",pending)
    assert result['confirmed_per_requested'] is None and result['evaluator_errors']==2
    assert calls==[('judge',0),('judge',1),('invalid',0),('invalid',1)]


def test_paid_guard(tmp_path,monkeypatch):
    from smartcampus.evaluation.benchmark import guard,LIMITS,RATES
    O = "gpt-6-luna"
    j=Journal(tmp_path/'test.sqlite',{})
    spec=dict(model=O,max_input_tokens=10000,max_output_tokens=4096)
    guard(j.db,spec,None,RATES[O])
    monkeypatch.setitem(LIMITS,O,(1,.0001))
    with pytest.raises(StopRun,match='spending'):
        guard(j.db,spec,None,RATES[O])
    monkeypatch.setitem(LIMITS,O,(0,1))
    with pytest.raises(StopRun,match='Request limit'):
        guard(j.db,spec,None,RATES[O])


def test_paid_route(monkeypatch):
    from smartcampus.evaluation.benchmark import clients,J
    monkeypatch.setenv("JUDGE_HOST","fixture")
    spec=clients()[J].spec
    assert not spec["model"].endswith(":free")
    route=spec["extra_body"]["provider"]
    assert route["only"]==["fixture"] and route["allow_fallbacks"] is False

def test_local_evidence_boundaries():
    from smartcampus.advisory import inspect_record
    from types import SimpleNamespace
    from unittest.mock import Mock
    source = "0123456789ab:p1"
    lecture = SimpleNamespace(document={"pages":[dict(source_id=source,text="TCP")]})
    model = Mock()
    model.check.return_value = dict(decision="entailment")
    for field in ("answer","body"):
        report = inspect_record(lecture, {"output":{field:f"TCP [{source}]\nMissing\nOther [0123456789ab:p2]"},
                                           "evidence_slides":[source]}, model)
        assert report["review"] == 2
    report = inspect_record(lecture, {"questions":[dict(explanation="TCP",citations=[source])]}, model)
    assert report["review"] == 0 and model.check.call_count == 3


def test_groq_disabled_even_with_credentials(monkeypatch):
    from smartcampus.llm import LLMClient, QuotaExceeded
    monkeypatch.setenv("GROQ_API_KEY","fictional")
    with pytest.raises(QuotaExceeded, match="Groq disabled"):
        LLMClient("groq-gpt-oss-120b").generate("test","test")


def test_shared_openrouter_guard(tmp_path, monkeypatch):
    # Retain the legacy two-solver budget test without enabling it in the active profile.
    from smartcampus.evaluation import benchmark
    monkeypatch.setattr(benchmark, "SECOND", True)
    monkeypatch.setattr(benchmark, "LIMITS", benchmark.CFG["request_and_usd_caps"])
    monkeypatch.setattr(benchmark, "RATES", benchmark.CFG["usd_per_million_input_output"])
    from smartcampus.evaluation.benchmark import clients, guard, J, S, RATES
    from smartcampus.evaluation.journal import estimate_cost
    models = clients()
    solver = models[S].spec
    assert solver["key_env"] == models[J].spec["key_env"] == "BENCHMARK_JUDGE_KEY"
    assert solver["base_url"] == "https://openrouter.ai/api/v1"
    route = solver["extra_body"]["provider"]
    assert route["only"] == ["tenstorrent"] and not route["allow_fallbacks"]
    assert route["max_price"] == {"prompt":0.13, "completion":1.4}
    assert estimate_cost(dict(prompt_tokens=50,completion_tokens=5,cost=.02), RATES[S]) == .02
    journal = Journal(tmp_path/"pool.db", {})
    for name in [J,S]:
        guard(journal.db, models[name].spec, None, RATES[name])
        journal.db.execute("INSERT INTO requests(id,spec,state,cost) VALUES(?,?,'done',2.5)",
                           (name,json.dumps(models[name].spec)))
    for name in [J,S]:
        with pytest.raises(StopRun, match="spending"):
            guard(journal.db, models[name].spec, None, RATES[name])
    other = models["gpt-6-luna"].spec
    guard(journal.db,other,None,RATES[other["model"]])
    journal.db.execute("UPDATE requests SET cost=NULL WHERE id=?", (S,))
    with pytest.raises(StopRun, match="receipt"):
        guard(journal.db,models[J].spec,None,RATES[J])
    journal.db.close()

def test_single_judge_default():
    from types import SimpleNamespace
    from smartcampus.evaluation import benchmark, run_features
    assert not benchmark.SECOND
    assert benchmark.S not in benchmark.clients() and benchmark.S not in benchmark.RATES
    assert set(benchmark.clients()) == set(benchmark.WRITERS) | {benchmark.J}
    assert "nemotron" in benchmark.J
    with pytest.raises(StopRun, match="disabled"):
        benchmark.run(SimpleNamespace(stage="solve", live=True))
    with pytest.raises(ValueError, match="disabled"):
        run_features.run("", [])


@pytest.mark.parametrize("confirmed,verdict,ok,expected", [
    (True, "pass", True, 0.5), (False, "pass", True, 0),
    (True, "fail", True, 0), (True, "pass", False, None)])
def test_single_judge_denominator(confirmed, verdict, ok, expected, monkeypatch):
    from types import SimpleNamespace
    from smartcampus.evaluation import staged
    base = SimpleNamespace(name="demo", pages=lambda ids: [])
    record = dict(requested=2, questions=[dict(citations=[])], parts=[])
    monkeypatch.setattr(staged, "blind_solve", lambda *a, **kw: dict(ok=ok, key_confirmed=confirmed))
    monkeypatch.setattr(staged, "review_item", lambda *a: dict(ok=True, verdict=verdict))
    result = staged.score_single_quiz(base, record, SimpleNamespace(spec={"model":"judge"}))
    assert result["missing"] == 1 and result["evaluator_errors"] == int(not ok)
    assert result["single_judge_pass_per_requested"] == expected
