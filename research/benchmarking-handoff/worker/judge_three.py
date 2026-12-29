"""Local Luna evaluation driver. No provider traffic unless launched with --live."""
from worker import bench as b, HERE, EXPECTED, PROJECT, retry_time, exclusive, QuotaExceeded
import sqlite3, copy, os, sys, time, json, threading, math
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from collections import deque
from contextlib import closing
from datetime import datetime,timezone
from smartcampus.evaluation.journal import StopRun
from smartcampus.llm import LLMResponse
from repair_checks import missing, repair, commit

W='gpt-6-luna'
DB=b.ROOT/'benchmark.sqlite'
WIDTH=3
CAP=min(3.,b.LIMITS[b.J][1],b.CFG['openrouter_shared_usd'])
PAUSE=HERE/'pause-judge.flag'
def check(ok,why):
    if not ok: raise StopRun(why)

def report(state,**details):
    row=dict(writer=W,stage='judge',state=state,pid=os.getpid(),total=14,concurrency=WIDTH,
             budget_usd=CAP,updated_utc=datetime.now(timezone.utc).isoformat(),**details)
    tmp=HERE/'judge3.tmp'
    tmp.write_text(json.dumps(row,indent=2),encoding='utf8')
    for _ in range(20):
        try: tmp.replace(HERE/'status.json');return
        except PermissionError: time.sleep(.1)
    raise StopRun('Status file locked')

class Control:
    """Guard is called inside Recorded.generate's BEGIN IMMEDIATE transaction.
    Only this run can own pending requests. No schema or request changes."""
    def __init__(self,cap=None):
        self.halted=threading.Event()
        self.cooldown=0
        self.cap=CAP if cap is None else cap
        self.lock=threading.Lock()
    def guard(self,db,spec,output,rates):
        check(db.in_transaction and spec['model']==b.J and rates==b.RATES[b.J],'Unexpected provider')
        check(not self.halted.is_set() and not PAUSE.exists(),'Checkpoint pause')
        if self.cooldown>time.time(): raise QuotaExceeded('Scheduled retry',self.cooldown)
        count=db.execute("""SELECT count(*) FROM events e JOIN requests r ON e.id=r.id
                       WHERE e.event='dispatch' AND json_extract(r.spec,'$.model')=?""",(b.J,)).fetchone()[0]
        check(count<b.LIMITS[b.J][0],'Request cap')
        used,missing,bad,active=db.execute("""SELECT coalesce(sum(cost),0),
           sum(state!='dispatch' AND cost IS NULL),
           sum(state NOT IN ('done','invalid','dispatch') OR
              (state!='dispatch' AND lower(coalesce(json_extract(response,'$.usage.served_by'),''))!='darkbloom')),
           sum(state='dispatch') FROM requests WHERE state!='quota'
           AND json_extract(spec,'$.model') IN (?,?)""",(b.J,b.S)).fetchone()
        check(not missing and not bad,'Uncertain receipt')
        active=active or 0
        check(active<WIDTH,'Too many pending')
        # Reserve the maximum for each pending call, even if it usually costs less.
        reserve=(spec['max_input_tokens']*rates[0]+spec['max_output_tokens_limit']*rates[1])/1e6
        lost=db.execute("select count(*) from events where event='reviewed_loss'").fetchone()[0]
        check(math.isfinite(used) and used>=0 and used+(lost+active+1)*reserve<=self.cap,'Cost reserve')
        if not active: b.guard(db,spec,output,rates)
    def defer(self,err,failures):
        with self.lock:
            due=retry_time(b.J,err,time.time(),failures)
            self.cooldown=max(self.cooldown,due)

def quiz_item_digest(user):
    """Identify the blinded quiz item independently of retry instructions."""
    _, marker, data = user.partition('\n\n<quiz_item>\n')
    if not marker:
        return None
    try:
        item, end = json.JSONDecoder().raw_decode(data)
    except ValueError:
        return None
    if not data[end:].startswith('\n</quiz_item>') or not isinstance(item, dict):
        return None
    return b.digest(item)


class SettledCheck(Exception):
    """An unfinished record already has a paid reply for this check."""


class ReceiptAwareJournal(b.Journal):
    def client(self, client, tags, rates=None):
        recorded = super().client(client, tags, rates)
        prefix = "receipt_only/" + tags + "/"
        held = {}
        for stage, raw in self.db.execute("SELECT id,value FROM stages WHERE id LIKE ?", (prefix + "%",)):
            task = stage.removeprefix(prefix).split("/", 1)[0]
            held.setdefault(task, set()).add(json.loads(raw).get("quiz_item_digest"))
        settled = getattr(self, 'settled_tasks', ())
        if not held and not settled:
            return recorded
        dispatch = recorded.generate
        guard = recorded.guard

        def generate(system, user, *args, **kwargs):
            task = kwargs.get("task")
            scopes = held.get(task, ())
            if scopes and (None in scopes or quiz_item_digest(user) in scopes):
                # A confirmed paid generation has no retrievable answer. Do not repeat its check.
                return LLMResponse(client.spec["model"], client.spec["provider"],
                                   error="Provider receipt reconciled. Response unavailable.")
            if task not in settled:
                return dispatch(system, user, *args, **kwargs)

            def refuse_dispatch(*_):
                # The journal returns exact cached replies before calling its guard.
                raise SettledCheck()

            recorded.guard = refuse_dispatch
            try:
                return dispatch(system, user, *args, **kwargs)
            except SettledCheck:
                return LLMResponse(client.spec["model"], client.spec["provider"],
                                   error="Earlier paid check preserved. No new request sent.")
            finally:
                recorded.guard = guard

        recorded.generate = generate
        return recorded


class One(ReceiptAwareJournal):
    """Keep the original scoring routine intact. Only evaluate this assigned record."""
    def once(self,key,compute):
        if key.startswith('score/') and key!=self.target: return {}
        return super().once(key,compute)

def assess(db,ex,v,q,judge,guard,settled_tasks=()):
    single=copy.copy(ex)
    single.questions=[entry for entry in ex.questions if entry['id']==q]
    j=One.__new__(One)
    j.db=db
    j.guard=guard
    j.settled_tasks=settled_tasks
    j.target=f'score/{ex.base.doc_id}/{W}/{v}/{q}'
    single.journal=j
    single.score(W,v,judge,None,b.RATES)
    result=j.read(j.target)
    check(result is not None,'Missing score')
    return result

def inspect_inputs(j,models):
    plan=b.inventory()
    lock=b.read_lock(plan)
    check(b.digest(lock)==EXPECTED and not b.SECOND,'Release mismatch')
    manifest=dict(plan=plan,models={k:c.spec for k,c in models.items()},rates=b.RATES,frozen_inputs=b.digest(lock))
    check(b.digest(j.read('manifest'))==b.digest(manifest),'Changed manifest')
    judge=models[b.J]
    check(judge.spec['extra_body']['reasoning']=={'effort':'low'} and
          judge.spec['extra_body']['provider']['only']==['darkbloom'],'Routing changed')
    check(j.read('evaluators')==b.digest([judge.spec]),'Evaluator mismatch')
    groups=[]
    for row in plan['documents']:
        bundle=b.material(row)
        data=b.verify(row,lock,bundle,models)
        ex=b.Experiment(j,*bundle,frozen=True,replay=b.Replay(data))
        ids=[x['id'] for x in ex.questions]+['@summary','@quiz']
        for v in 'AB':
            prefix=f'{ex.base.doc_id}/{W}/{v}/'
            for q in ids: check(j.read('writer/'+prefix+q) is not None,'Missing Luna output')
            groups.append((row['lecture'],ex,v,ids,prefix))
    check(len(groups)==14 and sum(len(g[3]) for g in groups)==234,'Wrong run')
    return groups

def journal(conn):
    j=ReceiptAwareJournal.__new__(ReceiptAwareJournal)
    j.db=conn
    return j

def needs_work(j,key):
    row=j.read(key)
    return row is None or (missing(row) and j.read('prior_repair/'+key) is None)

def finish_record(db,ex,v,q,judge,guard,settled_tasks=()):
    tag=f'{ex.base.doc_id}/{W}/{v}/{q}'
    key='score/'+tag
    row=assess(db,ex,v,q,judge,guard,settled_tasks)
    j=journal(db)
    if missing(row) and needs_work(j,key):
        j.guard=guard
        j.settled_tasks=settled_tasks
        client=j.client(judge,tag,b.RATES[b.J])
        revised=repair(ex,q,j.read('writer/'+tag),row,client)
        commit(db,key,row,revised)
        return revised
    return row

def execute(control,ex,v,q,failures,settled_tasks=()):
    try:
        with closing(sqlite3.connect(DB.as_uri()+'?mode=rw',uri=True,timeout=120)) as db:
            return finish_record(db,ex,v,q,b.clients()[b.J],control.guard,settled_tasks)
    except QuotaExceeded as error:
        control.defer(error,failures)
        raise
    except BaseException as error:
        control.halted.set()
        cause=error.__context__
        with control.lock:
            with (HERE/'transport.jsonl').open('a',encoding='utf8') as stream:
                stream.write(json.dumps(dict(time=time.time(),error=type(error).__name__,
                    cause=type(cause).__name__,http=getattr(cause,'status',None)))+'\n')
        raise

def settled_unscored_tasks(db):
    by_record = {}
    for tag, task in db.execute("""
        SELECT json_extract(tags,'$'),task FROM requests
        WHERE json_extract(spec,'$.model')=? AND state IN ('done','invalid')
          AND json_extract(tags,'$') LIKE ?
          AND NOT EXISTS (SELECT 1 FROM stages WHERE id='score/'||json_extract(tags,'$'))
        """, (b.J, f'%/{W}/%')):
        by_record.setdefault(tag, set()).add(task)
    return by_record


def run(*, unscored_only=False):
    check(DB.is_file() and DB.resolve().is_relative_to(PROJECT.resolve()),'Wrong DB')
    with exclusive(b.ROOT),closing(sqlite3.connect(DB.as_uri()+'?mode=rw',uri=True,timeout=30)) as db:
        check(db.execute('pragma quick_check').fetchone()==('ok',),'Journal health')
        check(not db.execute("select 1 from requests where state in ('dispatch','blocked','unknown')").fetchone(),'Unresolved request')
        check(not db.execute("select 1 from sqlite_master where type='trigger'").fetchone(),'Unexpected journal trigger')
        j=journal(db)
        models=b.clients()
        check(os.getenv(models[b.J].spec['key_env']),'Missing judge key')
        groups=inspect_inputs(j,models)
        settled = settled_unscored_tasks(db) if unscored_only else {}
        dest=HERE/'before-three.sqlite'
        if not dest.exists():
            with closing(sqlite3.connect(dest)) as snap:
                db.backup(snap)
                check(snap.execute('pragma quick_check').fetchone()==('ok',),'Backup failure')
        pending=deque()
        remaining=deque()
        written=set()
        def export(i):
            slug,ex,v,ids,prefix=groups[i]
            if i in written:return
            rows=[]
            for q in ids:
                row=j.read('score/'+prefix+q)
                if row is None or (not unscored_only and needs_work(j,'score/'+prefix+q)):return
                rows.append(dict(id=q,**row))
            out=b.ROOT/slug/W/(v+'-judge.json')
            out.parent.mkdir(parents=True,exist_ok=True)
            if out.exists():
                previous=json.loads(out.read_text(encoding='utf8'))
                originals=[dict(id=q,**(j.read('prior_repair/score/'+prefix+q) or j.read('score/'+prefix+q))) for q in ids]
                # An earlier export may predate some, but not all, recorded repairs.
                known_rows=(unscored_only and len(previous)==len(rows) and
                            all(old in (current,original) for old,current,original in zip(previous,rows,originals)))
                check(previous==rows or previous==originals or known_rows,'Output conflict')
                if previous!=rows:
                    dest=HERE/'restart-20261225-1148'/(slug+'-'+v+'-judge.json')
                    if not dest.exists():dest.write_bytes(out.read_bytes())
                    check(dest.read_bytes()==out.read_bytes(),'Export backup mismatch')
            if not out.exists() or previous!=rows:
                tmp=out.with_suffix('.pending')
                tmp.write_text(json.dumps(rows,indent=2,allow_nan=False),encoding='utf8')
                tmp.replace(out)
            written.add(i)
        for i,(_,ex,v,ids,prefix) in enumerate(groups):
            for q in ids:
                key='score/'+prefix+q
                if j.read(key) is None:remaining.append((i,q))
                elif not unscored_only and needs_work(j,key):pending.append((i,q))
            export(i)
        ctrl=Control()
        with closing(sqlite3.connect(b.ROOT/'cooldowns.db')) as cd,ThreadPoolExecutor(max_workers=WIDTH) as pool:
            ctrl.cooldown=dict(cd.execute('select provider,until from cooldowns')).get(b.J,0)
            active={}
            failures={}
            while pending or active or remaining:
                if not pending and not active:
                    pending,remaining=remaining,deque()
                check(not PAUSE.exists() and not ctrl.halted.is_set(),'Pause requested')
                if ctrl.cooldown>time.time():
                    with cd:cd.execute('insert or replace into cooldowns values(?,?)',(b.J,ctrl.cooldown))
                    report('waiting for quota',retry_utc=datetime.fromtimestamp(ctrl.cooldown,timezone.utc).isoformat())
                    if not active:
                        time.sleep(min(10,max(0,ctrl.cooldown-time.time())))
                        continue
                else:
                    while pending and len(active)<WIDTH:
                        i,q=pending.popleft()
                        _,ex,v,_,prefix=groups[i]
                        tasks=settled.get(prefix+q, ())
                        active[pool.submit(execute,ctrl,ex,v,q,failures.get((i,q),0)+1,tasks)]=(i,q)
                    report('running',item=min(i for i,q in active.values())+1,queued=len(pending))
                finished,_=wait(active,return_when=FIRST_COMPLETED)
                for f in finished:
                    i,q=active.pop(f)
                    try:f.result()
                    except QuotaExceeded:
                        failures[i,q]=failures.get((i,q),0)+1
                        pending.appendleft((i,q))
                    else:export(i)
        check(len(written)==14,'Incomplete export')
        check(db.execute('pragma quick_check').fetchone()==('ok',),'Final verification failed')

if __name__=='__main__':
    os.chdir(PROJECT)
    if sys.argv[1:]!=['--live']: raise SystemExit('Use --live only for authorized Luna judging')
    with exclusive(HERE):
        report('checking inputs')
        try:run()
        except BaseException as err:
            import traceback
            report('stopped for review',category=type(err).__name__,
                   lines=[t.lineno for t in traceback.extract_tb(err.__traceback__) if t.filename==__file__])
            raise SystemExit(1) from None
        report('stage finished - check results')
