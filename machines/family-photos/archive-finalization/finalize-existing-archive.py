#!/usr/bin/env python3
"""Finalize the existing archive only after its guarded copy has succeeded."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import urllib.error
import urllib.request

DEST = Path('/mnt/models/family-photos-original-backup-20261207')
RUNTIME = Path('/mnt/models/family-photos')
STATE = RUNTIME / 'ops/archive-finalization'
STORAGE_GUARD = '/home/ultra/.local/libexec/family-photos-storage-guard.py'
COPY_UNIT = 'family-photo-archive-copy-20261207.service'
REMOTE = '/usr/local/libexec/family-photos-archive-inspect'
FOLDERS = ('snaps', 'photographs')
QUEUES = ('library', 'metadataExtraction', 'thumbnailGeneration')
PRIVATE_KEY = Path('/home/ultra/.config/family-photos/archive-finalizer-api-key.json')
SESSION = Path('/home/ultra/.config/family-photos/admin-session.json')

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def save(name, value):
    path = STATE / name
    temp = path.with_suffix('.tmp')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as out:
        json.dump(value, out, indent=2, ensure_ascii=True)
        out.flush()
        os.fsync(out.fileno())
    os.replace(temp, path)
    directory = os.open(STATE, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)

def local_guard():
    result = subprocess.run(['/usr/bin/python3', STORAGE_GUARD, str(DEST), str(RUNTIME), str(RUNTIME / 'ops')],
                            capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError('SSD UUID/mount guard failed: exit ' + str(result.returncode))

def remote(action, body=None):
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
                             'root@odroidn2', '/usr/bin/python3', REMOTE, action],
                            input=json.dumps(body) if body is not None else None,
                            capture_output=True, text=True, timeout=300)
    if result.returncode:
        # These helpers never receive credentials; keep private path details out of journal.
        save('remote-error.json', {'at': now(), 'action': action, 'return_code': result.returncode,
                                   'stderr': result.stderr[-8192:]})
        raise RuntimeError('Odroid guarded action failed: ' + action)
    return json.loads(result.stdout)

def readiness():
    result = subprocess.run(['systemctl', '--user', 'show', COPY_UNIT, '-p', 'LoadState',
                             '-p', 'ActiveState', '-p', 'MainPID', '-p', 'Result', '-p', 'ExecMainStatus'],
                            capture_output=True, text=True, timeout=15)
    unit = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    if not unit.get('LoadState'):
        raise RuntimeError('cannot determine copy service state')
    if unit.get('ActiveState') in ('active', 'activating', 'deactivating', 'reloading') or int(unit.get('MainPID') or 0):
        return {'ready': False, 'reason': 'copy-active', 'copy_unit': unit}
    if unit.get('ActiveState') == 'failed' or unit.get('Result', 'success') not in ('', 'success') or int(unit.get('ExecMainStatus') or 0):
        raise RuntimeError('copy service has a failed result')
    # Also reject an orphaned copy or rsync process if a transient unit disappeared.
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            args = (proc / 'cmdline').read_bytes().decode(errors='replace').split('\0')
        except (OSError, PermissionError):
            continue
        if any(arg.endswith('/copy_existing_archive.py') for arg in args) or (
            args and Path(args[0]).name == 'rsync' and any(str(DEST) in arg for arg in args)
        ):
            return {'ready': False, 'reason': 'copy-process-active', 'copy_unit': unit}
    status_path = DEST / 'status.json'
    if not status_path.exists():
        return {'ready': False, 'reason': 'copy-status-missing', 'copy_unit': unit}
    raw = status_path.read_bytes()
    status = json.loads(raw)
    if not isinstance(status, list) or any(not isinstance(item, dict) for item in status):
        raise RuntimeError('invalid copy status structure')
    if any(item.get('exit_code') != 0 for item in status):
        raise RuntimeError('a folder copy has a nonzero or missing exit code')
    names = [item.get('folder') for item in status]
    if len(names) != len(set(names)) or any(name not in FOLDERS for name in names):
        raise RuntimeError('unexpected or duplicate folder status')
    if set(names) != set(FOLDERS):
        return {'ready': False, 'reason': 'copy-status-incomplete', 'copy_unit': unit}
    return {'ready': True, 'copy_unit': unit, 'copy_results': status,
            'copy_status_sha256': hashlib.sha256(raw).hexdigest()}

def manifest(root):
    if root.is_symlink() or not root.is_dir():
        raise RuntimeError('destination folder is absent or a symbolic link')
    expected_device = DEST.stat().st_dev
    if root.stat().st_dev != expected_device:
        raise RuntimeError('destination folder is mounted on an unexpected device')
    found = {}
    def walk(folder):
        for item in os.scandir(folder):
            info = item.stat(follow_symlinks=False)
            if info.st_dev != expected_device or stat.S_ISLNK(info.st_mode):
                raise RuntimeError('unexpected destination mount or symbolic link')
            if stat.S_ISDIR(info.st_mode):
                walk(Path(item.path))
            elif stat.S_ISREG(info.st_mode):
                found[str(Path(item.path).relative_to(root))] = info.st_size
            else:
                raise RuntimeError('unexpected destination special file')
    walk(root)
    return found

def hash_sample(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as handle:
        before = os.fstat(handle.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= 16 * 1024**2 or before.st_dev != DEST.stat().st_dev:
            raise RuntimeError('destination sample violates bounds')
        digest = hashlib.sha256()
        while chunk := handle.read(1024**2):
            digest.update(chunk)
        after = os.fstat(handle.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise RuntimeError('destination sample changed during verification')
    return {'size': before.st_size, 'sha256': digest.hexdigest()}

def api(method, path, body=None):
    credentials_path = PRIVATE_KEY if PRIVATE_KEY.exists() else SESSION
    info = credentials_path.stat()
    if credentials_path.is_symlink() or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise RuntimeError('private API credential file permissions are unsafe')
    credentials = json.loads(credentials_path.read_text())
    headers = {'Content-Type': 'application/json'}
    if credentials_path == PRIVATE_KEY:
        if set(credentials.get('permissions', [])) != {'queue.read', 'queue.update'}:
            raise RuntimeError('finalizer API key permissions do not match the two allowed scopes')
        headers['x-api-key'] = credentials['secret']
    else:
        headers['Authorization'] = 'Bearer ' + credentials['accessToken']
    request = urllib.request.Request('http://127.0.0.1:2283/api' + path,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = response.read()
            return json.loads(payload) if payload else None
    except urllib.error.HTTPError as exc:
        raise RuntimeError('Immich API HTTP ' + str(exc.code) + '; timer can retry without repeating SMART') from None

def queue_states():
    states = api('GET', '/queues')
    if not isinstance(states, list):
        raise RuntimeError('unexpected Immich queues response')
    selected = {row['name']: row['isPaused'] for row in states if row.get('name') in QUEUES}
    if set(selected) != set(QUEUES):
        raise RuntimeError('required Immich queues are missing')
    return selected

def flush_destination(ready):
    """Make the copied files durable on the verified SSD before issuing proof."""
    local_guard()
    before = readiness()
    if not before.get('ready') or before['copy_status_sha256'] != ready['copy_status_sha256']:
        raise RuntimeError('copy must be successful and idle before SSD flush')
    started = now()
    result = subprocess.run(['/usr/bin/sync', '-f', str(DEST)], capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise RuntimeError('destination SSD filesystem flush failed: exit ' + str(result.returncode))
    local_guard()
    after = readiness()
    if not after.get('ready') or after['copy_status_sha256'] != ready['copy_status_sha256']:
        raise RuntimeError('copy state changed during SSD flush')
    record = {'completed': True, 'started_at': started, 'finished_at': now(),
              'copy_status_sha256': ready['copy_status_sha256'], 'method': 'sync -f destination', 'timeout_seconds': 180}
    save('data-sync.json', record)
    return record

def verify_copy(ready):
    proof_path = STATE / 'verification.json'
    if proof_path.exists():
        old = json.loads(proof_path.read_text())
        if old.get('verified') is True and old.get('copy_status_sha256') == ready['copy_status_sha256'] and old.get('data_sync', {}).get('completed') is True:
            return old  # Private immutable copy; reuse proof for API-only retries.
    proof = {'verified': False, 'started_at': now(), 'copy_status_sha256': ready['copy_status_sha256']}
    save('verification.json', proof)
    source = remote('manifest')
    destination = {name: manifest(DEST / name) for name in FOLDERS}
    mismatches = {}
    for name in FOLDERS:
        left, right = source[name], destination[name]
        if left != right:
            mismatches[name] = {'missing': sorted(set(left) - set(right)), 'extra': sorted(set(right) - set(left)),
                                'size_mismatch': sorted(path for path in left.keys() & right.keys() if left[path] != right[path])}
    if mismatches:
        proof.update(failed_at=now(), mismatches=mismatches)
        save('verification.json', proof)
        raise RuntimeError('archive relative file names or sizes differ; see private verification report')
    selection = {}
    for name in FOLDERS:
        candidates = sorted(path for path, size in source[name].items()
                            if Path(path).suffix.lower() in ('.jpg', '.jpeg') and 0 < size <= 16 * 1024**2)
        if not candidates:
            raise RuntimeError('no bounded JPEG sample available in ' + name)
        selection[name] = [candidates[index] for index in sorted({0, len(candidates) // 2, len(candidates) - 1})]
    source_hashes = remote('hash', selection)
    destination_hashes = {name: {path: hash_sample(DEST / name / path) for path in selection[name]} for name in FOLDERS}
    proof.update(sample_source=source_hashes, sample_destination=destination_hashes)
    if source_hashes != destination_hashes:
        proof.update(failed_at=now(), reason='sample SHA256 mismatch')
        save('verification.json', proof)
        raise RuntimeError('archive JPEG sample SHA256 mismatch')
    proof['data_sync'] = flush_destination(ready)
    remote('guard')
    after = readiness()
    if not after.get('ready') or after['copy_status_sha256'] != ready['copy_status_sha256']:
        raise RuntimeError('copy state changed during verification')
    proof.update(verified=True, finished_at=now(),
                 folders={name: {'regular_files': len(source[name]), 'bytes': sum(source[name].values()),
                                 'manifest_sha256': hashlib.sha256(json.dumps(source[name], sort_keys=True).encode()).hexdigest()}
                          for name in FOLDERS},
                 sample_files=sum(len(paths) for paths in selection.values()),
                 sample_bytes=sum(item['size'] for paths in source_hashes.values() for item in paths.values()))
    save('verification.json', proof)
    return proof

def finish(ready):
    remote('guard')
    queue_states()  # Detect expired credentials before archive reads or SMART.
    proof = verify_copy(ready)
    local_guard()
    current = readiness()
    if not current.get('ready') or current['copy_status_sha256'] != ready['copy_status_sha256']:
        raise RuntimeError('copy changed before final actions')
    remote('guard')
    marker_path = STATE / 'smart-start.json'
    marker = json.loads(marker_path.read_text()) if marker_path.exists() else {}
    if marker.get('state') not in ('started', 'observed-existing-in-progress', 'completed-after-request'):
        if not marker:
            save('smart-before.json', remote('smart'))
            save('smart-start.json', {'state': 'requested', 'at': now()})
        response = remote('start-long')
        save('smart-start-response.json', response)
        marker = {'state': response.get('state'), 'at': now(), 'remote_marker': '/root/storage-diagnostics-20261207-photos/archive-finalizer-smart.json'}
        save('smart-start.json', marker)
        if marker['state'] not in ('started', 'observed-existing-in-progress', 'completed-after-request'):
            raise RuntimeError('SMART start could not be confirmed; duplicate launch is blocked')
    for name in QUEUES:
        api('PUT', '/queues/' + name, {'isPaused': False})
    queues = queue_states()
    if any(queues.values()):
        raise RuntimeError('not all requested queues resumed; timer will retry')
    result = {'state': 'complete', 'at': now(), 'copy_status_sha256': ready['copy_status_sha256'],
              'verified_folders': proof['folders'], 'sample_files': proof['sample_files'],
              'smart': marker['state'], 'queues_paused': queues}
    save('completed.json', result)
    save('status.json', result)
    print(json.dumps(result))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--readiness-only', action='store_true', help='No source scan, SMART, or API mutation')
    args = parser.parse_args()
    os.umask(0o077)
    local_guard()
    if STATE.is_symlink():
        raise RuntimeError('private state directory must not be a symbolic link')
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    STATE.chmod(0o700)
    with (STATE / 'finalize.lock').open('a') as lock:
        os.chmod(lock.name, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({'state': 'already-running'}))
            return
        if (STATE / 'completed.json').exists():
            print(json.dumps({'state': 'already-complete'}))
            return
        try:
            ready = readiness()
            if args.readiness_only or not ready['ready']:
                result = {'state': 'ready' if ready['ready'] else 'waiting', 'at': now(), **ready,
                          'source_scanned': False, 'smart_started': False, 'queues_changed': False}
                save('status.json', result)
                print(json.dumps(result))
                return
            save('status.json', {'state': 'verifying', 'at': now()})
            finish(ready)
        except Exception as exc:
            save('status.json', {'state': 'failed', 'at': now(), 'error': str(exc)})
            raise

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(json.dumps({'state': 'failed', 'error': str(exc)}), file=sys.stderr)
        raise SystemExit(1)
