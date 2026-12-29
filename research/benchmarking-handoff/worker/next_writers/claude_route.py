"""Process-local gateway for the frozen Claude writer. No direct Anthropic credential."""
import os
from contextlib import contextmanager
from unittest.mock import patch
import requests
from prepare import engine, MODELS
from smartcampus import llm

KEY='OPENROUTER_CLAUDE_API_KEY'
MODEL='anthropic/claude-haiku-5.5'
URL='https://openrouter.ai/api/v1/'
HOST='anthropic'
ROUTING={'only':[HOST],'allow_fallbacks':False,'require_parameters':True,
         'max_price':{'prompt':0.10,'completion':0.50}}
check=engine.check

def verify_key(key):
    check(bool(key) and key!=os.getenv('BENCHMARK_JUDGE_KEY'),'Missing or shared Claude credential')
    r=requests.get(URL+'key',headers={'Authorization':'Bearer '+key},timeout=15,allow_redirects=False)
    check(r.status_code==200,'Claude key verification failed')
    data=r.json()['data']
    check(data['limit_reset'] is None and data['limit']==1 and data['limit_remaining']>=0.011,'Check Claude key budget')

class Gateway:
    RequestException=requests.RequestException
    def __init__(self,key):
        self.key=key

    def post(self,url,*,headers,json,timeout):
        check(url=='https://api.anthropic.com/v1/messages' and
              json.get('model')==MODELS['Claude'] and
              json.get('output_config',{}).get('effort')=='low' and
              0<json['max_tokens']<=4096,'Unexpected writer request')
        body={**json,'model':MODEL,'provider':ROUTING}
        reply=requests.post(URL+'messages',headers={'Authorization':'Bearer '+self.key,
            'anthropic-version':headers['anthropic-version'],'X-OpenRouter-Metadata':'true'},
            json=body,timeout=timeout,allow_redirects=False)
        if reply.status_code!=200:
            # Only send sanitized errors into the original status handler.
            try: llm._raise_for_status(reply,self.key)
            except (llm._Fatal,llm._FormatError):
                raise llm._Fatal('OpenRouter HTTP '+str(reply.status_code)) from None
            raise RuntimeError('Unexpected redirect or error')
        data=reply.json()
        usage=data.get('usage') or {}
        meta=data.get('openrouter_metadata') or {}
        host=data.get('provider') or meta.get('provider') or meta.get('provider_slug')
        if isinstance(host,dict):host=host.get('slug') or host.get('name')
        if host:check(host.lower()==HOST,'Unexpected Claude provider')
        check(data.get('model') in (MODEL,MODELS['Claude']) and
              all(isinstance(usage.get(k),int) and usage[k]>=0 for k in ('input_tokens','output_tokens')),
              'Missing Claude model or token receipt')
        usage.update(gateway='openrouter',route_model=MODEL,requested_provider=HOST,
                     served_by=host,route_id=data.get('id'),route_policy=ROUTING)
        # Keep the native client's JSON parser, validation and quota ledger intact.
        return NativeReply(data)

class NativeReply:
    status_code=200
    headers={'content-type':'application/json'}
    def __init__(self,data):self.data=data
    def json(self):return self.data

@contextmanager
def route(live):
    key=os.getenv(KEY)
    if live:verify_key(key)
    # The native client checks this variable before calling its transport. A
    # placeholder keeps the actual OpenRouter credential out of that interface.
    with patch.object(llm,'requests',Gateway(key)),patch.dict(os.environ,{'ANTHROPIC_API_KEY':'gateway-only' if key else ''}):
        yield
