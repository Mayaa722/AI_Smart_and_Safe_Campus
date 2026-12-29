"""Bounded missing-only judge repairs. Never alter a successfully validated check."""
import json,copy
from smartcampus import verify as v
from smartcampus.evaluation import staged
from smartcampus.evaluation.journal import StopRun
from smartcampus.llm import LLMResponse

def require(ok):
    if not ok: raise StopRun("Repair invariant failed")

def missing(row):
    if not row:return False
    return bool(row.get('judge_errors') or row.get('evaluator_errors'))

class Retry:
    def __init__(self,client,task,attempt):
        self.client,self.spec,self.task,self.attempt=client,client.spec,task,attempt
    def generate(self,system,user,**kw):
        require(kw['task']==self.task)
        hint={
           'C1':'Quote a short exact uninterrupted span from one supplied slide. Never join lines with invented punctuation. Keep each reason short.',
           'C2':'Copy each non-missing quote literally from the candidate. Include each requested ID once.',
           'C3':'Use only supplied IDs and a short verbatim contiguous quote. Check that the option judgments, verdict and best option agree.',
           'C4':'Check every distractor exactly once. Keep reasons short. Check the verdict against all fields.',
           'C5':'Return every check with a concise reason.'
        }[self.task]
        note='\nValidation retry. '+hint+(' Return concise, complete JSON.' if self.attempt else '')
        kw['max_output_tokens']=self.spec['max_output_tokens_limit']
        return self.client.generate(system,user+note,**kw)

class Replay:
    def __init__(self,task,data,model):
        self.task,self.data,self.model=task,data,model
    def generate(self,*args,**kw):
        require(kw['task']==self.task)
        return LLMResponse(self.model,'validated-replay',parsed=self.data)

def claims(j,name,slides,text,kind,prior):
    old=prior.get('claims')
    if not old:return v.claim_check(j,name,slides,text,kind)
    by={s['source_id']:s for s in slides}
    bad=[i for i,c in enumerate(old) if v._invalid_claim(c,by,display=True)]
    if not bad:return prior
    targets=[old[i]['claim'] for i in bad]
    instruction=v.prompts.get('C1')+'\nRecheck only these claims. Copy claim strings exactly in order. cited_ids must occur in the candidate. Use only supplied slide IDs.\n'+json.dumps(targets,ensure_ascii=False)
    block=f'<candidate type="{kind}">{v.content(text)}</candidate>'
    out=j.generate(v._system(),v._user(name,slides,[block],instruction),schema=v.schemas.C1,task='C1')
    if not out.ok:return prior
    new=out.parsed['claims']
    if [c['claim'] for c in new]!=targets:return prior
    combined=list(old)
    for i,c in zip(bad,new):
        if not v._invalid_claim(c,by,display=True) and set(c['cited_ids'])<=set(v.inline_citations(text)):
            combined[i]=c
    if any(v._invalid_claim(c,by,display=True) for c in combined):
        return {**prior,'claims':combined,'unverified_quotes':sum(v._invalid_claim(c,by,display=True) for c in combined)}
    result=v.claim_check(Replay('C1',{'claims':combined},out.model),name,slides,text,kind)
    require(result['ok'] and result['claims']==combined)
    result['retried']=True
    return result

def coverage(j,name,slides,refs,text,kind,prior):
    old=prior.get('points',[])
    expected=[p['id'] for p in refs]
    if sorted(p['id'] for p in old)!=sorted(expected):
        return v.coverage_check(j,name,slides,refs,text,kind,_retry=True)
    # Use the existing validator to isolate only invalid quotes.
    keep={p['id']:p for p in old if v.coverage_check(Replay('C2',{'points':[p]},j.spec['model']),name,slides,
        [next(k for k in refs if k['id']==p['id'])],text,kind,_retry=True)['ok']}
    todo=[p for p in refs if p['id'] not in keep]
    if todo:
        result=v.coverage_check(j,name,slides,todo,text,kind,_retry=True)
        if not result['ok']:return prior
        keep.update({p['id']:p for p in result['points']})
    return v.coverage_check(Replay('C2',{'points':[keep[k] for k in expected]},j.spec['model']),name,slides,refs,text,kind,_retry=True)

def repair(ex,q,record,old,client):
    row=copy.deepcopy(old)
    base=ex.base
    def attempt(task,prior,fn):
        if prior['ok']:return prior
        current=prior
        for i in range(2):
            result=fn(Retry(client,task,i),current)
            if result['ok']:return result
            if result.get('claims') or result.get('points'):current=result
        return current
    if q=='@quiz':
        require(len(row['items'])==len(record['questions']))
        for item,question in zip(row['items'],record['questions']):
            if not item['evaluator_error']:continue
            slides=base.pages(question['citations'])
            a=item['solves'][0]=attempt('C3',item['solves'][0],lambda j,_:v.blind_solve(j,base.name,slides,question,seed=11))
            r=item['review']=attempt('C4',item['review'],lambda j,_:v.review_item(j,base.name,slides,question))
            item['evaluator_error']=not (a['ok'] and r['ok'])
            item['valid']=None if item['evaluator_error'] else a['key_confirmed'] and r['verdict']=='pass'
        row['evaluator_errors']=sum(x['evaluator_error'] for x in row['items'])
        row['single_judge_pass_per_requested']=None if row['evaluator_errors'] else sum(x['valid'] for x in row['items'])/row['requested']
    else:
        slides=base.pages(record['evidence_slides'])
        summary=q=='@summary'
        output=record['output']
        if summary:slides,_=staged.fit_slides(base.name,slides,base.settings['summary']['max_evidence_chars'])
        question={} if summary else next(x for x in ex.questions if x['id']==q)
        kind,text=('summary',output['body']) if summary else ('explanation',output['answer'])
        refs=ex.points if summary else [dict(id=f'k{i}',point=t,slide_ids=record['evidence_slides']) for i,t in enumerate(question.get('key_points',[]),1)]
        handlers={
          'C1':lambda j,c:claims(j,base.name,slides,text,kind,c),
          'C2':lambda j,c:coverage(j,base.name,slides,refs,text,kind,c),
          'C5':lambda j,c:v.mode_check(j,base.name,slides,staged.format_history(question.get('history',[])),
             dict(mode=question.get('mode','direct'),message=question['question'],answer=text,covered_by_lecture=output['covered_by_lecture']))}
        for t in old['judge_errors']:
            row['checks'][t]=attempt(t,row['checks'][t],handlers[t])
        row['judge_errors']=[t for t,c in row['checks'].items() if not c['ok']]
    return row

def commit(db,key,old,row):
    with db:
        db.execute('begin immediate')
        before=db.execute('select value from stages where id=?',(key,)).fetchone()[0]
        require(json.loads(before)==old)
        db.execute('insert into stages values(?,?)',('prior_repair/'+key,before))
        db.execute('insert or replace into stages values(?,?)',(key,json.dumps(row,allow_nan=False)))
