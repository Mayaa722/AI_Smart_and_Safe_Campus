"""Offline by default. Explicitly select a stage and --live to transmit data."""
import argparse
import json
import os
from contextlib import closing
from .assets import PIN, fingerprint
from .journal import Journal, StopRun
from .plan import inventory, digest, load_testset, load_lecture_keypoints, WRITERS
from .queue_v2 import drain
from .staged import Experiment
from .frozen import Replay, read_lock, verify
from ..config import DATA_DIR, RUNS_DIR, benchmark_settings, profile
from ..lecture import Lecture
from ..llm import LLMClient

CFG = profile('benchmark')
G = CFG['query']
J = CFG['judge']['model']
S = CFG['second_solver']['model']
RATES = CFG['usd_per_million_input_output']
LIMITS = CFG['request_and_usd_caps']
SECOND = CFG['second_solver_enabled'] is True
if not SECOND:
    RATES = {k:v for k,v in RATES.items() if k != S}
    LIMITS = {k:v for k,v in LIMITS.items() if k != S}
ROOT = RUNS_DIR/'v3'/'controlled'

def guard(db, spec, output, rates):
    model = spec['model']
    count, dollars = LIMITS[model]
    calls = db.execute("""SELECT count(*) FROM events e JOIN requests r ON e.id=r.id
        WHERE e.event='dispatch' AND json_extract(r.spec,'$.model')=?""",(model,)).fetchone()[0]
    if calls >= count:
        raise StopRun('Request limit reached for '+model)
    if dollars:
        # Both OpenRouter roles draw from one balance in this experiment.
        shared = model in (J, S)
        pool = (J, S) if shared else (model, model)
        if shared:
            dollars = min(dollars, CFG["openrouter_shared_usd"])
        used, missing = db.execute("""SELECT coalesce(sum(cost),0), count(*)-count(cost)
            FROM requests WHERE state!='quota' AND json_extract(spec,'$.model') IN (?,?)""",pool).fetchone()
        reserve = (spec['max_input_tokens']*rates[0]+(output or spec['max_output_tokens'])*rates[1])/1e6
        if shared:
            hosts = db.execute("""SELECT DISTINCT json_extract(response,'$.usage.served_by')
                FROM requests WHERE json_extract(spec,'$.model')=? AND response IS NOT NULL""",(model,)).fetchall()
            if len(hosts)>1:
                raise StopRun('Inconsistent provider receipts')
        if missing or used+reserve > dollars:
            raise StopRun('Check usage receipt or spending limit for '+model)

def clients():
    models=profile("benchmark")
    result={k:LLMClient(k) for k in WRITERS}
    j=models['judge']
    host=os.getenv('JUDGE_HOST',models['judge_host']).strip()
    if not host:
        raise StopRun('Missing judge host')
    j['extra_body']['provider']=dict(only=[host],allow_fallbacks=False,
        max_price=dict(prompt=RATES[J][0],completion=RATES[J][1]))
    result[J]=LLMClient('paid-judge',spec=j)
    if SECOND:
        solver = models["second_solver"]
        solver["extra_body"]["provider"] = dict(
            only=[models["solver_host"]], allow_fallbacks=False, require_parameters=True,
            max_price=dict(prompt=RATES[S][0], completion=RATES[S][1]))
        result[S] = LLMClient("paid-quiz-solver", spec=solver)
    return result

def material(row):
    key=row['sha256'][:12]
    lecture=Lecture.load(key,benchmark_settings())
    pin=json.loads(PIN.read_text())[key]
    if fingerprint(lecture.document)!=pin['evidence'] or digest(lecture.retriever.index.chunks)!=pin['chunks']:
        raise StopRun('Evidence changed for '+key)
    root=DATA_DIR/'testsets'
    name=row['lecture']+'.json'
    questions=load_testset(root/'m2_10'/name)['questions']+load_testset(root/'modes_3'/name)['questions']
    questions += [q for q in load_testset(root/name)['questions'] if q['type']=='out_of_scope']
    return lecture, questions, load_lecture_keypoints(root/name)

def run(args):
    if args.stage == 'solve' and not SECOND:
        raise StopRun('Secondary quiz solver disabled. Judge is the final stage.')
    plan=inventory()
    models=clients()
    rows=[r for r in plan['documents'] if args.lecture in ('all',r['lecture'])]
    if not rows:
        raise StopRun('Unknown lecture')
    selected=WRITERS if args.writer=='all' else [args.writer]
    lock = read_lock(plan)
    frozen = {}
    for row in rows:
        bundle = material(row)
        frozen[row["lecture"]] = verify(row, lock, bundle, models)
        print(row["lecture"], len(bundle[1]), "tutor cases, frozen writer inputs verified for all three writers and A/B")
    print("Frozen input ID:", digest(lock))
    if not args.live:
        print('Writers:', ', '.join(selected), '| Prompts: A and B | Judge:', J)
        needed = {models[name].spec['key_env'] for name in [*selected,J]}
        print('Missing credentials:',sorted(k for k in needed if not os.getenv(k)))
        print('Offline check only. No provider requests.')
        return
    if args.stage=='check':
        raise StopRun('Choose write or judge')
    from ..advisory import local_model
    advisory = local_model() if args.stage == "write" else None
    required=set(selected) if args.stage=='write' else {J} if args.stage=='judge' else {S}
    for model in required:
        key=models[model].spec['key_env']
        if not os.getenv(key):
            raise StopRun('Missing '+key)
    manifest=dict(plan=plan,models={k:c.spec for k,c in models.items()},rates=RATES,frozen_inputs=digest(lock))
    journal=Journal(ROOT/'benchmark.sqlite',manifest)
    journal.guard=guard
    def job(row,writer,version):
        def execute():
            base,questions,points=material(row)
            ex=Experiment(journal,base,questions,points,frozen=True,replay=Replay(frozen[row["lecture"]]))
            print(args.stage,row['lecture'],writer,version,flush=True)
            if args.stage=='write':
                ex.generate(models[writer],version,models[G],RATES.get(writer),advisory=advisory)
                return
            prefix=f'{base.doc_id}/{writer}/{version}/'
            if args.stage=='solve' and journal.read('pending_solver/'+prefix+'@quiz') is None:
                raise StopRun('Complete judge stage first')
            scored=ex.score(writer,version,models[J],models.get(S),RATES,judge_only=SECOND and args.stage=='judge')
            folder=ROOT/row['lecture']/writer
            folder.mkdir(parents=True,exist_ok=True)
            (folder/f'{version}-{args.stage}.json').write_text(json.dumps(scored,indent=2),encoding='utf8')
        return execute
    tasks=[(writer if args.stage=='write' else J if args.stage=='judge' else S,job(row,writer,v))
           for row in rows for writer in selected for v in 'AB']
    with closing(journal.db):
        drain(ROOT,tasks)
        print('Recorded requests and estimated USD by model')
        for row in journal.db.execute("SELECT json_extract(spec,'$.model'),count(*),sum(cost) FROM requests GROUP BY 1"):
            print(*row)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage',choices=['check','write','judge'] + (['solve'] if SECOND else []),default='check')
    parser.add_argument('--writer',choices=['all',*WRITERS],default='all')
    parser.add_argument('--lecture',default='data_analysis')
    parser.add_argument('--live',action='store_true')
    run(parser.parse_args())
