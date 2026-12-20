"""Verify the installed gallery through its running service without playback."""
from datetime import datetime, timezone
from pathlib import Path
import argparse,hashlib,json,os,pwd,stat,subprocess,time,urllib.request
parser=argparse.ArgumentParser();parser.add_argument('release');args=parser.parse_args()
release=Path(args.release)
manifest=json.loads((release/'deployment.json').read_text())
assert manifest['installed'] is True
user=pwd.getpwnam('ultra')
for item in manifest['entries']:
    path=Path(item['path']);assert not path.is_symlink()
    assert hashlib.sha256(path.read_bytes()).hexdigest()==item['after'],'Runtime file changed: '+str(path)
    assert path.stat().st_uid==user.pw_uid
config=Path('/home/ultra/.config/ha-host-actions')
private=config/'photo-gallery.json'
assert private.stat().st_uid==user.pw_uid and stat.S_IMODE(private.stat().st_mode)==0o600
assert config.stat().st_uid==user.pw_uid and stat.S_IMODE(config.stat().st_mode)==0o700
credential=config/'ha-token'
assert credential.stat().st_uid==user.pw_uid and stat.S_IMODE(credential.stat().st_mode)==0o600
host_token=(config/'token').read_text().strip()
raw=next(x.split('=',1)[1].strip() for x in Path('/home/ultra/.env').read_text().splitlines() if x.startswith('HA_TOKEN='))
ha_token=raw.strip('"\'')
def api(origin,path,headers,payload=None,timeout=15):
    data=None if payload is None else json.dumps(payload).encode()
    request=urllib.request.Request(origin+path,data=data,headers={**headers,'Content-Type':'application/json'})
    with urllib.request.urlopen(request,timeout=timeout) as response:
        assert response.status==200
        return json.load(response)
def host(path,payload=None,timeout=15):
    return api('http://172.20.0.1:8787',path,{'X-HA-Host-Token':host_token},payload,timeout)
def ha_state():
    value=api('http://127.0.0.1:8123','/api/states/media_player.projector',{'Authorization':'Bearer '+ha_token})
    return {'state':value['state'],'power_revision':value['attributes'].get('power_intent_revision')}
before=ha_state();assert before['state']=='off'
kodi=host('/kodi/status');assert kodi['state']=='off' and kodi['process_present'] is False
capabilities=host('/kodi/cast/capabilities')
assert capabilities['ready'] is True
assert capabilities['delivery']['pending']==0 and capabilities['delivery']['blocked'] is False
pid=int(subprocess.check_output(['systemctl','show','ha-host-actions.service','--property=MainPID','--value']))
assert pid>0
assert subprocess.check_output(['systemctl','show','ha-host-actions.service','--property=User','--value']).decode().strip()=='ultra'
request_id='verify-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')
started=time.monotonic()
def ha(path,payload=None):
    return api('http://127.0.0.1:8123',path,{'Authorization':'Bearer '+ha_token},payload)
helper='input_text.projector_gallery_request'
for entity in ['script.family_photos_projector','script.projector_gallery_launch','script.projector_gallery_picture_command']:
    assert ha('/api/states/'+entity)['state']=='off','Another gallery action is active'
prior_helper=ha('/api/states/'+helper)['state']
assert prior_helper not in ['unknown','unavailable']
ha('/api/services/input_text/set_value',{'entity_id':helper,'value':request_id})
assert ha('/api/states/'+helper)['state']==request_id
helper_restored=False
try:
    accepted=host('/kodi/photo-gallery',{'action':'begin','request_id':request_id})
    assert accepted.get('ok') is True and accepted.get('request_id')==request_id
    prepared=host('/kodi/photo-gallery',{'action':'prepare','request_id':request_id},timeout=85)
finally:
    if ha('/api/states/'+helper)['state']==request_id:
        ha('/api/services/input_text/set_value',{'entity_id':helper,'value':prior_helper})
        helper_restored=ha('/api/states/'+helper)['state']==prior_helper
assert helper_restored,'A newer request replaced the verification helper; preserved it'
assert prepared.get('ok') is True,'Gallery preparation failed: '+str(prepared.get('error','unknown'))
assert prepared['request_id']==request_id and 0<prepared['count']<=60
folder=Path(prepared['directory']);assert folder==config/'projector-gallery'/request_id and not folder.is_symlink()
selection=json.loads((folder/'manifest.json').read_text())
assert selection['request_id']==request_id and len(selection['photos'])==prepared['count']
cutoff=datetime(2025,10,14,22,tzinfo=timezone.utc)
dates=[datetime.fromisoformat(item['captured_at']) for item in selection['photos']]
assert all(cutoff<=value<=datetime.now(timezone.utc) for value in dates)
assert folder.stat().st_uid==user.pw_uid and stat.S_IMODE(folder.stat().st_mode)==0o700
size=0
for photo in selection['photos']:
    name=photo['name'];assert Path(name).name==name
    path=folder/name;assert not path.is_symlink()
    info=path.stat()
    assert info.st_uid==user.pw_uid and info.st_gid==user.pw_gid and stat.S_IMODE(info.st_mode)==0o600
    with path.open('rb') as stream:assert stream.read(2)==b'\xff\xd8'
    size+=info.st_size
receipt_info=(folder/'manifest.json').stat()
assert receipt_info.st_uid==user.pw_uid and stat.S_IMODE(receipt_info.st_mode)==0o600
after=ha_state();assert before==after
kodi_after=host('/kodi/status');assert kodi_after['state']=='off' and kodi_after['process_present'] is False
proof={'head':manifest['head'],'service_pid':pid,'service_user':'ultra','http_route_verified':True,'helper_restored':helper_restored,'runtime_ready':capabilities['ready'],'prepared_count':prepared['count'],'capture_min':min(dates).isoformat(),'capture_max':max(dates).isoformat(),'cutoff_utc':cutoff.isoformat(),'jpeg_bytes':size,'private_uid':user.pw_uid,'private_gid':user.pw_gid,'private_modes_verified':True,'elapsed_seconds':round(time.monotonic()-started,3),'projector_state':after['state'],'projector_revision_unchanged':True,'kodi_state':kodi_after['state'],'kodi_process_present':False,'prior_pending_deliveries':capabilities['delivery']['pending'],'open_commands_sent':0,'request_id':request_id}
path=release/('runtime-verification-'+request_id+'.json')
fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
with os.fdopen(fd,'w') as stream:
    os.fchown(stream.fileno(),user.pw_uid,user.pw_gid)
    json.dump(proof,stream,indent=2)
print(json.dumps({**proof,'receipt':str(path)}))
