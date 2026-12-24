"""Fixed identities and read-only guards for family-photo storage."""
import datetime
import json
import os
from pathlib import Path
import subprocess

UUID = '3E72E49772E454E5'
PARTITION = Path('/dev/disk/by-uuid') / UUID
DISK = Path('/dev/disk/by-id/ata-ST1000LM035-1RK172_WKP9VZBN')
MODEL, SERIAL = 'ST1000LM035-1RK172', 'WKP9VZBN'
ROOT = Path('/mnt/family-photos')
STORAGE = Path('/mnt/family-photos-storage')
MEDIA = STORAGE / 'ImmichMedia'
ARCHIVES = {'snaps': 'фотки', 'photographs': 'фотографии'}
DELETE_ROOTS = ('Games', 'Игры')
OPERATION_ID = 'family-photo-upload-20261207'
STATE = Path('/root/storage-diagnostics-20261207-photos/upload-provision')
SMART = '/root/storage-diagnostics-20261207-photos/tools/extracted/usr/sbin/smartctl'
SMART_MARKER = Path('/root/storage-diagnostics-20261207-photos/archive-finalizer-smart.json')
CREDENTIAL = Path('/etc/family-photos/upload-smb-credentials')
OLD_MOUNT = r'mnt-family\x2dphotos.mount'
BASE_MOUNT = r'mnt-family\x2dphotos\x2dstorage.mount'
DEVICE_UNIT = r'dev-disk-by\x2duuid-3E72E49772E454E5.device'
VIEWS_UNIT = 'family-photos-readonly-views.service'
SMB_UNIT = 'family-photos-smb.service'
HEALTH_SERVICE = 'family-photos-disk-health.service'
HEALTH_TIMER = 'family-photos-disk-health.timer'
SMB_CONF = Path('/etc/samba/family-photos.conf')
SHARE_GUARD = Path('/usr/local/libexec/family-photos-share-guard')

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def run(command, *, timeout=60, check=True, input=None):
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=check, input=input)

def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)

def save(name, data):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    STATE.chmod(0o700)
    path = STATE / name
    temporary = path.with_suffix('.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as handle:
        json.dump(data, handle, indent=2, ensure_ascii=True)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    sync_directory(path.parent)

def mount_entry(path, *, containing=False):
    result = run(['findmnt', '--json', '--target' if containing else '--mountpoint', str(path),
                  '--output', 'SOURCE,TARGET,FSTYPE,FSROOT,OPTIONS,UUID'], check=False)
    if result.returncode == 1:
        return None
    if result.returncode:
        raise RuntimeError('cannot inspect mount metadata')
    entries = json.loads(result.stdout).get('filesystems', [])
    if len(entries) != 1:
        raise RuntimeError('expected exactly one matching mount')
    return entries[0]

def same_volume(entry):
    return bool(entry and PARTITION.exists() and
                Path(entry['source'].split('[', 1)[0]).resolve() == PARTITION.resolve() and
                entry.get('uuid') in (None, '', UUID))

def verify_base(*, require_rw=False):
    if STORAGE.is_symlink():
        raise RuntimeError('storage mount path is a symbolic link')
    entry = mount_entry(STORAGE)
    if not same_volume(entry) or entry.get('fsroot') != '/':
        raise RuntimeError('storage root UUID/source/filesystem-root mismatch')
    options = set(entry['options'].split(','))
    if require_rw and ('rw' not in options or 'ro' in options):
        raise RuntimeError('storage root is not read/write')
    return entry

def verify_views(*, uploads=False):
    verify_base()
    for folder in ARCHIVES.values():
        source, view = STORAGE / folder, ROOT / folder
        if source.is_symlink() or view.is_symlink() or not source.is_dir() or not view.is_dir():
            raise RuntimeError('expected archive directory is missing or a symbolic link')
        entry = mount_entry(view)
        if not same_volume(entry):
            raise RuntimeError('archive view is not mounted from the expected volume')
        options = set(entry['options'].split(','))
        if 'ro' not in options or 'rw' in options:
            raise RuntimeError('archive bind view is not read-only')
        left, right = source.stat(), view.stat()
        if (left.st_dev, left.st_ino) != (right.st_dev, right.st_ino):
            raise RuntimeError('archive bind view points to a different directory')
    if uploads:
        if MEDIA.is_symlink() or not MEDIA.is_dir() or MEDIA.stat().st_dev != STORAGE.stat().st_dev:
            raise RuntimeError('upload directory missing or outside the data volume')
        entry = mount_entry(MEDIA, containing=True)
        options = set(entry['options'].split(',')) if entry else set()
        if not same_volume(entry) or 'rw' not in options or 'ro' in options:
            raise RuntimeError('upload directory is not on a writable expected volume')
    return {'uuid': UUID, 'archive_views_readonly': True, 'upload_writable': uploads}
