import json,sys,urllib.request
from pathlib import Path
payload=json.load(sys.stdin)
values={}
for line in Path('/home/ultra/.env').read_text().splitlines():
 line=line.strip().removeprefix('export ')
 if '=' in line and not line.startswith('#'):
  k,v=line.split('=',1);values[k.strip()]=v.strip().strip('\"\'')
def call(method,path,data=None):
 req=urllib.request.Request('http://127.0.0.1:8123'+path,data=None if data is None else json.dumps(data).encode(),headers={'Authorization':'Bearer '+values['HA_TOKEN'],'Content-Type':'application/json'},method=method)
 with urllib.request.urlopen(req,timeout=30) as response:return json.load(response)
entries=call('GET','/api/config/config_entries/entry')
existing=[x for x in entries if x.get('domain')=='immich']
if existing:
 print(json.dumps({'existing':[{'entry_id':x['entry_id'],'title':x['title'],'state':x.get('state')} for x in existing]}));sys.exit()
flow=call('POST','/api/config/config_entries/flow',{'handler':'immich','show_advanced_options':False})
if flow.get('type')!='form':raise RuntimeError('Unexpected config flow type '+str(flow.get('type')))
result=call('POST','/api/config/config_entries/flow/'+flow['flow_id'],{'url':payload['url'],'api_key':payload['api_key'],'verify_ssl':True})
print(json.dumps({'type':result.get('type'),'title':result.get('title'),'errors':result.get('errors'),'reason':result.get('reason'),'entry_id':result.get('result',{}).get('entry_id')},ensure_ascii=False))
