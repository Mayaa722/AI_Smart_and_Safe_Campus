"""Gemini only. Preserve failed dispatches and use the journal's existing retry queue."""
import json, time
from prepare import engine, MODELS
from smartcampus.evaluation.journal import Recorded
from smartcampus.llm import _Retryable
from requests.exceptions import ConnectionError, Timeout, ChunkedEncodingError, SSLError

MODEL=MODELS['Gemini']
original=Recorded.generate

def queue(db,tag,reason):
    with db:
        db.execute('begin immediate')
        rows=db.execute("select id,tags,spec,response,cost from requests where state='unknown'").fetchall()
        engine.check(len(rows)==1,'Review missing receipts')
        key,tags,spec,response,cost=rows[0]
        engine.check(json.loads(tags)==tag and json.loads(spec)['model']==MODEL and
                     response is None and cost is None,'Unexpected request')
        engine.check(not db.execute('select 1 from stages where id=?',('writer/'+tag,)).fetchone(),'Already saved')
        n=db.execute("select count(*) from events where id=? and event='reviewed_loss'",(key,)).fetchone()[0]
        engine.check(n<3,'Transient retry limit')
        db.execute('insert into events values(?,?,?,?)',(key,time.time(),'reviewed_loss',reason))
        db.execute("update requests set state='quota' where id=? and state='unknown'",(key,))
        return (60,180,600)[n]

def resilient(self,*args,**kw):
    try:
        return original(self,*args,**kw)
    except RuntimeError as err:
        cause=err.__context__
        if self.spec.get('model')!=MODEL or type(err)!=RuntimeError:raise
        if isinstance(cause,_Retryable) and cause.status in (408,500,502,503,504):
            reason='HTTP '+str(cause.status)
        elif isinstance(cause,(ConnectionError,Timeout,ChunkedEncodingError)) and not isinstance(cause,SSLError):
            reason=type(cause).__name__
        else:raise
        delay=queue(self.db,self.tags,reason+'; no response saved. Prior attempt retained.')
        raise engine.QuotaExceeded('Gemini transient retry',time.time()+max(delay,getattr(cause,'retry_after',0) or 0)) from None
