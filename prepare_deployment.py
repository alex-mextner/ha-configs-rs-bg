"""Prepare one scoped, preimage-checked gallery release; never install it."""
import argparse
import base64
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

WORK = Path('/run/media/ultra/backups/home-ultra/work/projector-gallery-20261207/.worktrees/gallery-current')
ROOT = WORK.parent.parent
LIVE = Path('/home/ultra/homeassistant')
BIN = Path('/home/ultra/.local/bin')
STATE = Path('/home/ultra/.local/state/projector-gallery-20261207/deploy')
MODULES = [
    'ha-host-actions.py', 'ha_host_photo_gallery.py', 'ha_host_native_video.py',
    'ha_host_media_intent.py', 'ha_host_airplay_intent.py', 'ha_host_fireplace.py',
    'ha_kodi_fireplace.py', 'ha_youtube_cast_bridge.py', 'ha_youtube_cast_power.py',
]
PACKAGES = [
    'packages/host_actions.yaml', 'packages/projector_photo_gallery.yaml',
    'packages/transmission.yaml', 'packages/universal_remote.yaml',
]

def run(argv, *, data=None, cwd=None, env=None):
    return subprocess.run(argv, input=data, cwd=cwd, env=env, check=True, capture_output=True).stdout

def git(*args):
    return run(['git', *args], cwd=WORK)

def remote(code, payload):
    return run(['ssh', 'root@odroidn2', 'python3 -c ' + shlex.quote(code)], data=json.dumps(payload).encode())

def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None

def guinea_block(data):
    found = re.search(rb'(?ms)^morskie_svinki_na_proektore:\n.*?(?=^[A-Za-z0-9_]+:\n|\Z)', data)
    if found is None:
        raise RuntimeError('Guinea script block is absent or ambiguous')
    return found.group()

parser = argparse.ArgumentParser()
parser.add_argument('--base', required=True)
args = parser.parse_args()
assert not git('status', '--porcelain').strip(), 'Freeze the reviewed candidate before preparation'
head = git('rev-parse', 'HEAD').decode().strip()
base = git('rev-parse', args.base).decode().strip()
attempt = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
release = STATE / (head[:12] + '-' + attempt + '-final')
local = ROOT / ('deployment-' + head[:12] + '-' + attempt)
local.mkdir(mode=0o700, exist_ok=False)
targets = [(str(LIVE / p), p) for p in PACKAGES + ['scripts.yaml']]
for name in MODULES:
    source = 'scripts/host/' + name
    targets += [(str(LIVE / source), source), (str(BIN / name), source)]
read_code = '''
import base64, json, os, stat, sys
from pathlib import Path
result = {}
for name in json.load(sys.stdin):
    p = Path(name)
    assert not p.is_symlink(), 'Preserve existing symlink: ' + name
    if not p.exists():
        result[name] = None
        continue
    info = p.stat()
    assert stat.S_ISREG(info.st_mode), 'Not a regular file'
    result[name] = {'data': base64.b64encode(p.read_bytes()).decode(), 'mode': stat.S_IMODE(info.st_mode), 'uid': info.st_uid, 'gid': info.st_gid}
print(json.dumps(result))
'''
snapshot = json.loads(remote(read_code, [target for target, _ in targets]))
(local / 'before.json').write_text(json.dumps(snapshot))
(local / 'before.json').chmod(0o600)
entries = []
files = {}
for index, (target, source) in enumerate(targets):
    observed = snapshot[target]
    before = base64.b64decode(observed['data']) if observed is not None else None
    after_source = git('show', head + ':' + source)
    baseline = subprocess.run(['git', 'show', base + ':' + source], cwd=WORK, capture_output=True)
    if baseline.returncode:
        assert before is None, 'A new target already exists: ' + target
        after = after_source
    elif target in {str(BIN / 'ha_kodi_fireplace.py'), str(BIN / 'ha_host_fireplace.py')} and before != baseline.stdout:
        preserved = ROOT / ('fireplace-installed-merge-dcc1082' if source.endswith('/ha_kodi_fireplace.py') else 'http-fireplace-installed-merge-boundaries-20261208')
        proof = json.loads((preserved / 'hashes.json').read_text())
        assert digest(before) == proof['live'], 'Installed fireplace changed since merge review'
        assert digest(after_source) == proof['source'], 'Reviewed fireplace source changed'
        after = (preserved / 'candidate.py').read_bytes()
        assert digest(after) == proof['candidate'], 'Merged fireplace candidate changed'
    elif source == 'scripts.yaml':
        original_block = guinea_block(baseline.stdout)
        assert guinea_block(before) == original_block, 'Live guinea script changed'
        assert before.count(original_block) == 1
        after = before.replace(original_block, guinea_block(after_source), 1)
    else:
        assert before is not None, 'Existing target absent: ' + target
        delta = git('diff', '--binary', base, head, '--', source)
        assert delta, 'Unexpected unchanged target: ' + source
        with tempfile.TemporaryDirectory(prefix='apply-', dir=local) as folder:
            root = Path(folder)
            copied = root / source
            copied.parent.mkdir(parents=True)
            copied.write_bytes(before)
            patch_env = {**os.environ, 'GIT_CEILING_DIRECTORIES': str(local)}
            run(['git', 'apply', '--no-index', '--check', '-'], data=delta, cwd=root, env=patch_env)
            run(['git', 'apply', '--no-index', '-'], data=delta, cwd=root, env=patch_env)
            after = copied.read_bytes()
        if before == baseline.stdout:
            assert after == after_source, 'Applied patch mismatch: ' + source
    mode = observed['mode'] if observed else (0o755 if source.endswith('/ha-host-actions.py') else 0o644)
    if target.startswith(str(BIN) + '/'):
        assert not mode & 0o022, 'Installed module is group/world writable'
    filename = f'candidate-{index:02d}'
    files[filename] = base64.b64encode(after).decode()
    entries.append({'path': target, 'source': source, 'candidate': str(release / filename), 'before': digest(before), 'after': digest(after), 'source_after': digest(after_source), 'mode': mode})
manifest = {'head': head, 'base': base, 'installed': False, 'entries': entries}
(local / 'deployment.json').write_text(json.dumps(manifest, indent=2))
files['deployment.json'] = base64.b64encode(json.dumps(manifest, indent=2).encode()).decode()
files['install.py'] = base64.b64encode(Path('/tmp/projector-gallery-install-20261208.py').read_bytes()).decode()
write_code = '''
import base64, json, os, pwd, sys
from pathlib import Path
payload = json.load(sys.stdin)
p = Path(payload['release'])
assert p.parent == Path('/home/ultra/.local/state/projector-gallery-20261207/deploy')
u = pwd.getpwnam('ultra')
p.mkdir(mode=0o700, exist_ok=False)
os.chown(p, u.pw_uid, u.pw_gid)
for name, encoded in payload['files'].items():
    assert '/' not in name
    fd = os.open(p / name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        os.fchown(stream.fileno(), u.pw_uid, u.pw_gid)
        stream.write(base64.b64decode(encoded))
print(json.dumps({'release': str(p), 'files': len(payload['files']), 'live_files_unchanged': True}))
'''
print(remote(write_code, {'release': str(release), 'files': files}).decode().strip())
print(json.dumps({'head': head, 'base': base, 'targets': len(entries), 'local_proposal': str(local), 'installed': False}))
