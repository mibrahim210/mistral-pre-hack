"""Private local configuration and API helpers; never render credentials/errors bodies."""
import json,pathlib,urllib.request,urllib.error,os,re
ROOT=pathlib.Path(__file__).resolve().parents[1]
OUT=ROOT/'m8_out/m8s';OUT.mkdir(parents=True,exist_ok=True)
def config():
 result={}
 for line in (ROOT/'.env').read_text(encoding='utf-8-sig').splitlines():
  key,sep,value=line.partition('=')
  if sep and not key.strip().startswith('#'):result[key.strip()]=value.strip().strip('\"\'')
 return result
def request(path,data=None,bridge=False,timeout=10):
 cfg=config();headers={'Content-Type':'application/json'}
 if bridge:headers['X-Bridge-Token']=cfg.get('BRIDGE_TOKEN','')
 else:headers.update({'X-Operator-Token':cfg.get('OPERATOR_TOKEN',''),'X-Operator-Name':'m8s-verifier'})
 req=urllib.request.Request(('http://127.0.0.1:8700' if bridge else 'http://localhost:8000')+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
 try:
  with urllib.request.urlopen(req,timeout=timeout) as response:
   if 'image/' in response.headers.get('Content-Type',''):return {'bytes':len(response.read())}
   return json.load(response)
 except urllib.error.HTTPError as error:raise RuntimeError('HTTP '+str(error.code)+' '+path) from None
 except Exception as error:raise RuntimeError(type(error).__name__+' '+path) from None
def update(values):
 p=ROOT/'.env';text=p.read_text(encoding='utf-8-sig')
 for key,value in values.items():
  if re.search(r'(?m)^'+key+'=',text):text=re.sub(r'(?m)^'+key+r'=.*$',key+'='+str(value),text)
  else:text+='\n'+key+'='+str(value)+'\n'
 p.write_text(text,encoding='utf-8')
if __name__=='__main__':
 import sys
 op=sys.argv[1]
 if op in ['prepare','reset','state']:
  value=request('/'+op, None if op=='state' else {},True,90)
  if op=='state':value={k:value.get(k) for k in ['sitl_ok','armed','mode','relative_alt_m','telemetry_age_s','glitch_m','disturbance_active','pending_restore','stability_flags']}
  print(json.dumps(value))
 elif op=='modes':update({'DRONE_MODE':sys.argv[2],'AGENT_MODE':sys.argv[3]});print('Runtime mode configuration updated')
