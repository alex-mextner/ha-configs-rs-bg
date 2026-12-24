#!/usr/bin/env python3
"""Read the two archive directories; launch at most one guarded SMART self-test."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

ROOT = Path('/mnt/family-photos')
FOLDERS = {'snaps': 'фотки', 'photographs': 'фотографии'}
GUARD = '/usr/local/libexec/family-photos-share-guard'
SMART = '/root/storage-diagnostics-20261207-photos/tools/extracted/usr/sbin/smartctl'
DEVICE = '/dev/disk/by-id/ata-ST1000LM035-1RK172_WKP9VZBN'
MODEL, SERIAL = 'ST1000LM035-1RK172', 'WKP9VZBN'
STATE = Path('/root/storage-diagnostics-20261207-photos/archive-finalizer-smart.json')

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def guard():
    result = subprocess.run([GUARD], capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError('source UUID/read-only mount guard failed')

def save(value):
    tmp = STATE.with_suffix('.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as out:
        json.dump(value, out, indent=2)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, STATE)

def manifest(root):
    device = root.stat().st_dev
    found = {}
    def walk(folder):
        for item in os.scandir(folder):
            info = item.stat(follow_symlinks=False)
            if info.st_dev != device or stat.S_ISLNK(info.st_mode):
                raise RuntimeError('unexpected mount or symbolic link in archive')
            if stat.S_ISDIR(info.st_mode):
                walk(Path(item.path))
            elif stat.S_ISREG(info.st_mode):
                found[str(Path(item.path).relative_to(root))] = info.st_size
            else:
                raise RuntimeError('unexpected special file in archive')
    walk(root)
    return found

def hash_file(path, root):
    relative = path.relative_to(root)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise RuntimeError('sample symbolic link refused')
    fd = os.open(current, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as source:
        before = os.fstat(source.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_dev != root.stat().st_dev or not 0 < before.st_size <= 16 * 1024**2:
            raise RuntimeError('sample outside allowed file bounds')
        digest = hashlib.sha256()
        while chunk := source.read(1024**2):
            digest.update(chunk)
        after = os.fstat(source.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise RuntimeError('sample changed while reading')
    return {'size': before.st_size, 'sha256': digest.hexdigest()}

def hashes(request):
    if set(request) != set(FOLDERS):
        raise RuntimeError('invalid sample folder names')
    result = {}
    for name, selections in request.items():
        if not isinstance(selections, list) or not 1 <= len(selections) <= 3:
            raise RuntimeError('invalid sample count')
        root = ROOT / FOLDERS[name]
        result[name] = {}
        for relative in selections:
            path = Path(relative)
            if path.is_absolute() or '..' in path.parts or not path.parts or path.suffix.lower() not in ('.jpg', '.jpeg'):
                raise RuntimeError('invalid sample path')
            result[name][relative] = hash_file(root / path, root)
    return result

def smart(*options):
    if not stat.S_ISBLK(os.stat(DEVICE).st_mode):
        raise RuntimeError('expected Seagate by-id is not a block device')
    result = subprocess.run([SMART, '-d', 'sat', '-j', *options, DEVICE], capture_output=True, text=True, timeout=60)
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError('smartctl did not return JSON') from None
    return {'collected_at': now(), 'return_code': result.returncode, 'data': data, 'stderr': result.stderr}

def identity(snapshot):
    data = snapshot['data']
    if data.get('model_name') != MODEL or data.get('serial_number') != SERIAL:
        raise RuntimeError('SMART disk model/serial identity mismatch')

def running(snapshot):
    status = snapshot['data'].get('ata_smart_data', {}).get('self_test', {}).get('status', {})
    if snapshot['return_code'] & 7:
        raise RuntimeError('SMART command/transport failure bits set; self-test launch refused')
    if not isinstance(status.get('value'), int) or not 0 <= status['value'] <= 255 or not isinstance(status.get('string'), str):
        raise RuntimeError('SMART self-test status missing; self-test launch refused')
    return status['value'] >> 4 == 15 or 'in progress' in status['string'].lower()

def test_count(snapshot):
    logs = snapshot['data'].get('ata_smart_self_test_log', {})
    return max([0] + [value.get('count', len(value.get('table', []))) for value in logs.values() if isinstance(value, dict)])

def start_long():
    with STATE.with_suffix('.lock').open('a') as lock:
        os.chmod(lock.name, 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        before = smart('-a')
        identity(before)
        if STATE.exists():
            record = json.loads(STATE.read_text())
            if record.get('state') in ('started', 'observed-existing-in-progress', 'completed-after-request'):
                return record
            if running(before):
                record.update(state='observed-existing-in-progress', observed=before, updated_at=now())
                save(record)
                return record
            if test_count(before) > record.get('prior_test_count', test_count(before)):
                record.update(state='completed-after-request', observed=before, updated_at=now())
                save(record)
                return record
            raise RuntimeError('previous SMART start is uncertain; duplicate test refused')
        if running(before):
            record = {'state': 'observed-existing-in-progress', 'at': now(), 'observed': before}
            save(record)
            return record
        record = {'state': 'requested', 'at': now(), 'device': DEVICE, 'model': MODEL, 'serial': SERIAL,
                  'before': before, 'prior_test_count': test_count(before)}
        save(record)
        # Non-captive: deliberately no -C, raw surface read, or source writes.
        command = smart('-t', 'long')
        record['command'] = command
        save(record)
        after = smart('-a')
        record['after'] = after
        save(record)
        identity(after)
        record.update(command=command, after=after, updated_at=now(),
                      state='started' if running(after) else 'start-unconfirmed')
        if not running(after) and test_count(after) > test_count(before):
            record['state'] = 'completed-after-request'
        save(record)
        return record

def main():
    os.umask(0o077)
    guard()
    action = sys.argv[1] if len(sys.argv) == 2 else ''
    if action == 'guard':
        result = {'source_guard': 'passed'}
    elif action == 'manifest':
        result = {name: manifest(ROOT / directory) for name, directory in FOLDERS.items()}
    elif action == 'hash':
        result = hashes(json.load(sys.stdin))
    elif action == 'smart':
        result = smart('-a')
        identity(result)
    elif action == 'start-long':
        result = start_long()
    else:
        raise RuntimeError('unsupported action')
    print(json.dumps(result, ensure_ascii=True))

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        raise SystemExit(1)
