#!/usr/bin/env python3
import importlib.util, json, os
from pathlib import Path
spec = importlib.util.spec_from_file_location('family_configure', '/mnt/models/family-photos-config-20261207/machines/family-photos/configure.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
RUNTIME = Path('/mnt/models/family-photos-companions')
STATE = helper.PRIVATE / 'companions.json'
SELECTION = json.loads((helper.PRIVATE / 'companions-selection.json').read_text())
SOURCE = SELECTION['source']
ALBUM_NAME = SELECTION['album_name']
PRESENTATION = 'dc32efec-2cef-4924-af8e-aa49978e94e6'
PERMISSIONS = {
 'kiosk': ['asset.read', 'asset.view', 'asset.download'],
 'memories': ['user.read', 'asset.read', 'asset.statistics', 'asset.view', 'asset.download', 'face.read', 'person.read', 'person.statistics', 'album.read', 'map.search'],
}
def login(account):
 return helper.api('POST', '/auth/login', {k: account[k] for k in ('email', 'password')})['accessToken']
def private_text(path, text):
 if path.exists(): path.chmod(0o600)
 fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
 with os.fdopen(fd, 'w') as stream: stream.write(text)
 path.chmod(0o444 if path.name == 'kiosk-api-key' else 0o600)
def main():
 accounts = json.loads(helper.ACCOUNTS.read_text())
 state = json.loads(STATE.read_text()) if STATE.exists() else {'keys': {}}
 display_token, lena_token = login(accounts['display']), login(accounts['lena'])
 albums = helper.api('GET', '/albums', token=display_token)
 presentation = next((a for a in albums if a['id'] == PRESENTATION), None)
 if presentation is None: raise RuntimeError('Display cannot see presentation album')
 result = helper.api('POST', '/search/metadata', {'originalPath': SOURCE, 'type': 'IMAGE', 'size': 25, 'withExif': True}, lena_token)
 assets = [a for a in result['assets']['items'] if a.get('type') == 'IMAGE' and a.get('originalPath', '').startswith(SOURCE + '/')]
 if len(assets) != 8: raise RuntimeError(f'Expected exactly eight authorized stills; found {len(assets)}')
 ids = sorted(a['id'] for a in assets)
 if 'test_album_id' not in state:
  owned = helper.api('GET', '/albums', token=lena_token)
  existing = next((a for a in owned if a.get('albumName') == ALBUM_NAME), None)
  if existing:
   details = helper.api('POST', '/search/metadata', {'albumIds': [existing['id']], 'size': 25}, lena_token)['assets']
   if sorted(a['id'] for a in details['items']) != ids: raise RuntimeError('Existing test album has different contents')
   album = existing
  else:
   album = helper.api('POST', '/albums', {'albumName': ALBUM_NAME, 'description': 'Private local-film test; eight existing photos; originals unchanged.', 'assetIds': ids, 'albumUsers': [{'userId': accounts['display']['id'], 'role': 'viewer'}]}, lena_token)
  state.update(test_album_id=album['id'], test_asset_ids=ids)
  helper.save_private(STATE, state)
 album = helper.api('POST', '/search/metadata', {'albumIds': [state['test_album_id']], 'size': 25}, display_token)['assets']
 if sorted(a['id'] for a in album['items']) != ids: raise RuntimeError('Display cannot read exact test album')
 for label, permissions in PERMISSIONS.items():
  if label not in state['keys']:
   key = helper.api('POST', '/api-keys', {'name': 'family-photos-' + label + '-20261207', 'permissions': permissions}, display_token)
   state['keys'][label] = {k: key[k] for k in ('id', 'secret', 'permissions')}
   helper.save_private(STATE, state)
 private_text(RUNTIME / 'secrets/kiosk-api-key', state['keys']['kiosk']['secret'] + '\n')
 private_text(RUNTIME / 'secrets/memories.env', 'IMMICH_API_KEY=' + state['keys']['memories']['secret'] + '\n')
 print(json.dumps({'presentation_assets': presentation.get('assetCount'), 'test_album_id': state['test_album_id'], 'test_assets': len(ids), 'key_permissions': {k: v['permissions'] for k,v in state['keys'].items()}}, ensure_ascii=False))
if __name__ == '__main__': main()
