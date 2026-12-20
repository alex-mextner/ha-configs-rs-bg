"""Apply reviewed gallery controls through the supported Home Assistant APIs."""
import argparse,hashlib,json,os,subprocess,urllib.request
from datetime import datetime,timezone
from pathlib import Path
ENTRY='01M3H03DB7JD5E2BFM5VDMQQ66'
ENTITIES={
 'script.family_photos_projector':'Фотографии на проекторе',
 'script.projector_gallery_next':'Следующая фотография',
 'script.projector_gallery_previous':'Предыдущая фотография',
 'script.projector_gallery_stop':'Остановить фотографии на проекторе',
}
WS_CODE='''import asyncio,json,sys,aiohttp
async def main():
 payload=json.load(sys.stdin)
 async with asyncio.timeout(20):
  async with aiohttp.ClientSession() as session:
   async with session.ws_connect("http://127.0.0.1:8123/api/websocket") as socket:
    assert (await socket.receive_json())["type"]=="auth_required"
    await socket.send_json({"type":"auth","access_token":payload["token"]})
    assert (await socket.receive_json())["type"]=="auth_ok","HA auth failed"
    await socket.send_json({"id":1,**payload["command"]})
    for _ in range(16):
     response=await socket.receive_json()
     if response.get("id")==1:
      assert response.get("success") is True,"HA websocket command failed"
      print(json.dumps(response.get("result")));return
    raise RuntimeError("HA websocket response absent")
asyncio.run(main())'''
def digest(value):
 return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def private_json(path,value):
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'w') as stream:json.dump(value,stream,ensure_ascii=False,indent=2)
def request(path,payload=None):
 data=None if payload is None else json.dumps(payload).encode()
 req=urllib.request.Request('http://127.0.0.1:8123'+path,data=data,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=25) as response:
  assert response.status==200
  return json.load(response)
def websocket(command):
 result=subprocess.run(['docker','exec','-i','homeassistant-homeassistant-1','python3','-c',WS_CODE],input=json.dumps({'token':token,'command':command}).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 if result.returncode:raise RuntimeError('Supported HA websocket operation failed')
 return json.loads(result.stdout)
def diagnostics():
 return request('/api/diagnostics/config_entry/'+ENTRY)['data']
def dashboard():
 return websocket({'type':'lovelace/config','url_path':'living-room'})
def expect_form(response,step):
 assert response.get('type')=='form' and response.get('step_id')==step
 assert not response.get('errors')
parser=argparse.ArgumentParser();parser.add_argument('proposal');parser.add_argument('--apply',action='store_true');args=parser.parse_args()
proposal=Path(args.proposal)
raw=next(line.split('=',1)[1].strip() for line in Path('/home/ultra/.env').read_text().splitlines() if line.startswith('HA_TOKEN='));token=raw.strip('"\'')
before_ui=json.loads((proposal/'lovelace.before.json').read_text());after_ui=json.loads((proposal/'lovelace.after.json').read_text())
before_options=json.loads((proposal/'yandex.before.options.json').read_text());after_options=json.loads((proposal/'yandex.after.options.json').read_text())
assert set(before_options['filter'])=={'include_entities'}
assert {**before_options,'filter':after_options['filter']}==after_options
assert set(after_options['filter']['include_entities'])-set(before_options['filter']['include_entities'])==set(ENTITIES)
current_ui=dashboard();current=diagnostics()
assert current_ui in [before_ui,after_ui],'Dashboard changed; preserve and rebase proposal'
assert current['entry']['options'] in [before_options,after_options],'Yandex options changed; preserve and rebase proposal'
if not args.apply:
 print(json.dumps({'preimages_match':True,'ui_already_applied':current_ui==after_ui,'yandex_already_applied':current['entry']['options']==after_options,'writes':False}));raise SystemExit(0)
for entity in ENTITIES:
 assert request('/api/states/'+entity)['state'] not in ['unknown','unavailable'],'Gallery script unavailable'
if current['entry']['options']!=after_options:
 flow=request('/api/config/config_entries/options/flow',{'handler':ENTRY,'show_advanced_options':True})
 assert flow['type']=='menu' and 'expose_settings' in flow['menu_options']
 flow_path='/api/config/config_entries/options/flow/'+flow['flow_id']
 form=request(flow_path,{'next_step_id':'expose_settings'});expect_form(form,'expose_settings')
 form=request(flow_path,{key:before_options[key] for key in ['filter_source','entry_aliases']});expect_form(form,'include_entities')
 assert diagnostics()['entry']['options']==before_options,'Yandex options changed during flow'
 result=request(flow_path,{'entities':after_options['filter']['include_entities']})
 assert result['type']=='create_entry','Yandex options flow did not commit'
current=diagnostics();assert current['entry']['options']==after_options
if current_ui!=after_ui:
 assert dashboard()==before_ui,'Dashboard changed before save'
 websocket({'type':'lovelace/config/save','url_path':'living-room','config':after_ui})
actual_ui=dashboard();assert actual_ui==after_ui
actual=diagnostics();assert actual['entry']['options']==after_options
exposed={}
for entity,name in ENTITIES.items():
 description=actual['devices'][entity]['description']
 assert description['id']==entity and description['name']==name
 assert any(row['type']=='devices.capabilities.on_off' for row in description['capabilities'])
 exposed[entity]={'name':name,'on_off':True}
turn_off=actual['yaml_config']['entity_config']['script.family_photos_projector']['turn_off']
assert turn_off.get('action',turn_off.get('service'))=='script.projector_gallery_stop'
receipt={'dashboard_path':'/living-room/projector','dashboard_hash':digest(actual_ui),'options_hash':digest(actual['entry']['options']),'included_before':len(before_options['filter']['include_entities']),'included_after':len(after_options['filter']['include_entities']),'exposed':exposed,'turn_off':'script.projector_gallery_stop','physical_actions':0,'visual_acceptance':False}
now=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')
ui_readback=proposal/('lovelace.actual-'+now+'.json')
yandex_readback=proposal/('yandex.actual-'+now+'.diagnostics.json')
private_json(ui_readback,actual_ui)
private_json(yandex_readback,actual)
receipt.update({'ui_readback':str(ui_readback),'yandex_readback':str(yandex_readback)})
private_json(proposal/('applied-'+now+'.json'),receipt)
print(json.dumps(receipt,ensure_ascii=False))
