"""One guarded cleanup/provision operation; the Ubuntu controller owns scheduling."""
import datetime
import fcntl
import grp
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import sys
import time
from common import (ARCHIVES, BASE_MOUNT, CREDENTIAL, DELETE_ROOTS, DEVICE_UNIT, DISK, HEALTH_SERVICE, HEALTH_TIMER,
                    MEDIA, MODEL, OLD_MOUNT, OPERATION_ID, PARTITION, ROOT, SERIAL,
                    SHARE_GUARD, SMART, SMART_MARKER, SMB_CONF, SMB_UNIT, STATE,
                    STORAGE, UUID, VIEWS_UNIT, mount_entry, now, run, same_volume,
                    save, sync_directory, verify_base, verify_views)

MODULE = Path('/usr/local/lib/family_photos_upload')
UNITS = Path('/etc/systemd/system')
BACKUP = STATE / 'before'
WRITER = 'familyphotosupload'
READ_GROUP = 'familyphotosread'

class Blocked(Exception):
    def __init__(self, code, detail):
        self.code, self.detail = code, detail
        super().__init__(detail)

def require(condition, code, detail):
    if not condition:
        raise Blocked(code, detail)

def receipt_guard(request):
    proof, complete = request.get('verification'), request.get('completed')
    require(isinstance(proof, dict) and proof.get('verified') is True,
            'archive_verification_missing', 'A verified archive-copy receipt is required')
    require(isinstance(complete, dict) and complete.get('state') == 'complete',
            'archive_completion_missing', 'Archive finalization has not completed')
    digest = proof.get('copy_status_sha256', '')
    require(isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest) is not None and
            complete.get('copy_status_sha256') == digest,
            'archive_receipt_mismatch', 'Archive receipts do not identify the same successful copy')
    require(set(proof.get('folders', {})) == set(ARCHIVES) and
            complete.get('verified_folders') == proof['folders'] and
            all(row.get('regular_files', 0) > 0 and row.get('bytes', 0) > 0 for row in proof['folders'].values()) and
            proof.get('sample_files', 0) >= 2 and proof.get('sample_source') == proof.get('sample_destination') and
            bool(proof.get('sample_source')),
            'archive_proof_incomplete', 'File-list, size and sample-hash verification is incomplete')
    require(bool(proof.get('finished_at')), 'archive_timestamp_missing', 'Verification completion time is required')
    durability = proof.get('data_sync')
    require(isinstance(durability, dict) and durability.get('completed') is True and
            durability.get('copy_status_sha256') == digest,
            'archive_data_sync_missing', 'The verified SSD copy has not completed its durable filesystem flush')
    return {'copy_status_sha256': digest, 'verification_finished_at': proof['finished_at'],
            'folders': proof['folders'], 'sample_files': proof['sample_files']}

def layout_guard():
    old, new = mount_entry(ROOT), mount_entry(STORAGE)
    require(not (old and new), 'duplicate_storage_mounts', 'Both legacy and new storage roots are mounted')
    if old:
        require(same_volume(old) and old.get('fsroot') == '/' and 'ro' in old['options'].split(',') and
                'rw' not in old['options'].split(','), 'legacy_mount_mismatch', 'Legacy archive mount identity/flags mismatch')
        source = ROOT
        layout = 'legacy-readonly'
    else:
        require(new is not None, 'photo_disk_absent', 'Expected photo volume is not mounted')
        verify_base(require_rw=True)
        source, layout = STORAGE, 'upload-layout'
    require(not source.is_symlink(), 'mount_path_symlink', 'Volume root must not be a symbolic link')
    for folder in ARCHIVES.values():
        path = source / folder
        require(path.is_dir() and not path.is_symlink() and path.stat().st_dev == source.stat().st_dev,
                'archive_root_mismatch', 'An existing archive directory is missing or outside the expected volume')
    require(not (source / '.NTFS-3G/UserMapping').exists(), 'ntfs_usermapping_present',
            'Existing NTFS user mapping requires separate review before changing mount ownership')
    return layout

def count_tests(data):
    logs = data.get('ata_smart_self_test_log', {})
    return max([0] + [row.get('count', len(row.get('table', []))) for row in logs.values() if isinstance(row, dict)])

def smart_gate(receipt):
    require(PARTITION.exists() and DISK.exists(), 'disk_identity_missing', 'Expected UUID/by-id device is unavailable')
    parent = run(['lsblk', '--noheadings', '--nodeps', '--output', 'PKNAME', str(PARTITION)]).stdout.strip()
    require(parent and (Path('/dev') / parent).resolve() == DISK.resolve(),
            'partition_parent_mismatch', 'The NTFS UUID is not a partition of the expected Seagate disk')
    require(SMART_MARKER.is_file(), 'recorded_long_test_missing', 'The archive finalizer has not recorded a self-test')
    marker = json.loads(SMART_MARKER.read_text())
    require(marker.get('state') in ('started', 'completed-after-request', 'observed-existing-in-progress'),
            'long_test_start_unconfirmed', 'The recorded self-test start is not confirmed')
    result = run([SMART, '-d', 'sat', '-j', '-a', str(DISK)], check=False, timeout=90)
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise Blocked('smart_json_unavailable', 'SMART did not return valid JSON') from None
    save('smart-latest.json', {'at': now(), 'return_code': result.returncode, 'data': data, 'stderr': result.stderr})
    require(not result.returncode & 7, 'smart_command_error', 'SMART command/transport failure bits are set')
    require(data.get('model_name') == MODEL and data.get('serial_number') == SERIAL,
            'smart_identity_mismatch', 'SMART model/serial do not match the approved Seagate disk')
    status = data.get('ata_smart_data', {}).get('self_test', {}).get('status', {})
    require(isinstance(status.get('value'), int), 'self_test_status_missing', 'SMART self-test status is unavailable')
    require(status['value'] >> 4 != 15 and 'in progress' not in status.get('string', '').lower(),
            'long_test_in_progress', 'The recorded self-test is still in progress')
    baseline = (marker.get('before') or marker.get('observed') or {}).get('data', {})
    require(baseline.get('model_name') == MODEL and baseline.get('serial_number') == SERIAL,
            'test_marker_identity_mismatch', 'Recorded test marker belongs to a different or unknown disk')
    try:
        launched = datetime.datetime.fromisoformat(marker['at']).timestamp()
        verified = datetime.datetime.fromisoformat(receipt['verification_finished_at']).timestamp()
    except (KeyError, TypeError, ValueError):
        raise Blocked('test_marker_time_missing', 'Test/verification timestamps are unavailable') from None
    require(launched + 300 >= verified, 'test_before_archive_verification',
            'Recorded test launch predates this verified archive copy')
    prior_count = marker.get('prior_test_count', count_tests(baseline))
    logs = data.get('ata_smart_self_test_log', {})
    log = logs.get('extended') or logs.get('standard') or {}
    table = log.get('table', [])
    require(table and count_tests(data) > prior_count,
            'new_self_test_log_missing', 'No new actual self-test log entry exists after our recorded launch')
    entry = table[0]
    require(entry.get('type', {}).get('value') == 2 and entry.get('status', {}).get('value') == 0 and
            entry.get('status', {}).get('passed') is True,
            'long_test_not_passed', 'The newest test log is not a successfully completed extended offline test')
    start_hours = baseline.get('power_on_time', {}).get('hours')
    require(isinstance(start_hours, int) and entry.get('lifetime_hours', -1) >= start_hours,
            'long_test_predates_launch', 'Test lifetime does not match our recorded new self-test')
    require(data.get('smart_status', {}).get('passed') is True,
            'smart_health_failed', 'Current overall SMART health is not passing')
    attributes = {item['id']: item.get('raw', {}).get('value') for item in data.get('ata_smart_attributes', {}).get('table', [])}
    require(all(attributes.get(number) == 0 for number in (5, 197, 198)),
            'current_media_errors', 'Reallocated, pending or offline-uncorrectable sectors are present or unavailable')
    previous = {item['id']: item.get('raw', {}).get('value') for item in baseline.get('ata_smart_attributes', {}).get('table', [])}
    require(all(isinstance(attributes.get(number), int) and isinstance(previous.get(number), int) and
                attributes[number] <= previous[number] for number in (187, 199)),
            'new_error_counters', 'Reported uncorrectable or SATA CRC counters increased after backup')
    return {'model': MODEL, 'serial': SERIAL, 'smart_exit_status': result.returncode,
            'test_count': count_tests(data), 'prior_test_count': prior_count,
            'extended_test': entry, 'verified_at': now()}

def base_response(status, *, ready=False, reason_codes=None):
    mounted = STORAGE if same_volume(mount_entry(STORAGE)) else ROOT if same_volume(mount_entry(ROOT)) else None
    free = os.statvfs(mounted) if mounted else None
    return {'operation_id': OPERATION_ID, 'status': status, 'ready': ready,
            'reason_codes': reason_codes or [], 'media_root': str(MEDIA),
            'share': '//100.116.57.66/family-uploads', 'free_bytes': free.f_bavail * free.f_frsize if free else None,
            'total_bytes': free.f_blocks * free.f_frsize if free else None,
            'credential_file': str(CREDENTIAL), 'backup_path': str(BACKUP), 'journal_path': str(STATE / 'operation.json')}

BACKUP_FILES = {'legacy-mount': UNITS / OLD_MOUNT, 'smb-service': UNITS / SMB_UNIT,
                'smb-conf': SMB_CONF, 'share-guard': SHARE_GUARD}

def atomic_file(path, data, mode=0o644):
    path = Path(path)
    temporary = path.with_name(path.name + '.upload-tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(data if isinstance(data, bytes) else data.encode())
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, mode)
    os.replace(temporary, path)
    sync_directory(path.parent)

def backup_configs():
    if (BACKUP / 'manifest.json').exists():
        require(not (BACKUP / 'manifest.json').is_symlink(), 'unsafe_config_manifest', 'Configuration manifest is a symbolic link')
        metadata = json.loads((BACKUP / 'manifest.json').read_text())
        require(metadata.get('operation_id') == OPERATION_ID and set(metadata.get('files', {})) == set(BACKUP_FILES),
                'config_manifest_mismatch', 'Configuration backup manifest does not match this operation')
        for name, path in BACKUP_FILES.items():
            saved, row = BACKUP / name, metadata['files'][name]
            require(saved.is_file() and not saved.is_symlink() and row.get('path') == str(path) and
                    hashlib.sha256(saved.read_bytes()).hexdigest() == row.get('sha256'),
                    'config_backup_corrupt', 'Existing original configuration backup is missing or changed')
        return
    BACKUP.mkdir(mode=0o700, parents=True, exist_ok=True)
    sync_directory(STATE)
    metadata = {'at': now(), 'files': {}, 'operation_id': OPERATION_ID}
    for name, path in BACKUP_FILES.items():
        require(path.is_file() and not path.is_symlink(), 'unexpected_config_path', 'Expected original configuration is missing or a symbolic link')
        content = path.read_bytes()
        saved = BACKUP / name
        if saved.exists() or saved.is_symlink():
            require(saved.is_file() and not saved.is_symlink(), 'unsafe_partial_config_backup',
                    'Existing partial configuration backup is not a regular file')
            require(saved.read_bytes() == content, 'partial_config_backup_mismatch',
                    'Existing partial backup differs from live configuration; preserving both')
        else:
            atomic_file(saved, content, 0o600)
        metadata['files'][name] = {'path': str(path), 'mode': stat.S_IMODE(path.stat().st_mode),
                                  'sha256': hashlib.sha256(content).hexdigest()}
    for unit in (OLD_MOUNT, SMB_UNIT):
        metadata[unit] = run(['systemctl', 'is-enabled', unit], check=False).stdout.strip()
    save('before/manifest.json', metadata)

def render_configs():
    writer, group = pwd.getpwnam(WRITER), grp.getgrnam(READ_GROUP)
    require(writer.pw_shell.endswith('/nologin') and writer.pw_uid != 0,
            'upload_account_invalid', 'Upload account must be a dedicated noninteractive user')
    base_unit = f'''[Unit]
Description=Family photo NTFS storage with protected archive views
BindsTo={DEVICE_UNIT}
After={DEVICE_UNIT}

[Mount]
What={PARTITION}
Where={STORAGE}
Type=ntfs-3g
Options=rw,norecover,nosuid,nodev,noexec,uid={writer.pw_uid},gid={group.gr_gid},dmask=0027,fmask=0137
DirectoryMode=0750
TimeoutSec=60

[Install]
WantedBy={DEVICE_UNIT}
'''
    views_unit = f'''[Unit]
Description=Read-only views of the two existing photo archives
Requires={BASE_MOUNT}
BindsTo={BASE_MOUNT}
After={BASE_MOUNT}

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/libexec/family-photos-readonly-views start
ExecStop=/usr/local/libexec/family-photos-readonly-views stop
TimeoutStartSec=60
TimeoutStopSec=60
UMask=0077

[Install]
WantedBy={BASE_MOUNT}
'''
    smb = (BACKUP / 'smb-conf').read_text()
    require('[family-uploads]' not in smb and 'server smb encrypt = required' in smb and
            'hosts allow = 127.0.0.1 100.75.131.84' in smb,
            'unexpected_samba_config', 'Original isolated Samba configuration differs from the reviewed policy')
    smb += f'''
[family-uploads]
    path = {MEDIA}
    browseable = no
    read only = no
    valid users = {WRITER}
    force user = {WRITER}
    force group = {READ_GROUP}
    create mask = 0640
    directory mask = 0750
    follow symlinks = no
    wide links = no
    smb encrypt = required
'''
    service = (BACKUP / 'smb-service').read_text()
    substitutions = {
        'Description=Read-only family photos for the Immich catalogue': 'Description=Protected archive and isolated upload shares for family photos',
        'Requires=' + OLD_MOUNT: 'Requires=' + BASE_MOUNT + ' ' + VIEWS_UNIT,
        'BindsTo=' + OLD_MOUNT: 'BindsTo=' + BASE_MOUNT + ' ' + VIEWS_UNIT,
        'After=' + OLD_MOUNT: 'After=' + BASE_MOUNT + ' ' + VIEWS_UNIT,
        'ConditionPathIsMountPoint=' + str(ROOT): 'ConditionPathIsMountPoint=' + str(STORAGE),
        'ExecStartPre=' + str(SHARE_GUARD): 'ExecStartPre=' + str(SHARE_GUARD) + ' --uploads',
        'ReadOnlyPaths=' + str(ROOT): 'ReadOnlyPaths=' + str(ROOT) + ' ' + str(STORAGE),
        'ReadWritePaths=/var/lib/family-photos-samba': 'ReadWritePaths=' + str(MEDIA) + ' /var/lib/family-photos-samba',
        'WantedBy=' + OLD_MOUNT: 'WantedBy=' + VIEWS_UNIT,
    }
    for old, new in substitutions.items():
        require(service.count(old) == 1, 'samba_service_changed', 'Original photo service no longer matches its reviewed configuration')
        service = service.replace(old, new)
    return {BASE_MOUNT: base_unit, VIEWS_UNIT: views_unit, 'family-photos.conf': smb,
            HEALTH_SERVICE: (MODULE / HEALTH_SERVICE).read_text(), HEALTH_TIMER: (MODULE / HEALTH_TIMER).read_text(),
            SMB_UNIT: service, 'family-photos-share-guard': (MODULE / 'share-guard-wrapper').read_text()}

def write_configs():
    rendered = render_configs()
    candidate = STATE / 'samba-candidate.conf'
    atomic_file(candidate, rendered['family-photos.conf'], 0o600)
    run(['/usr/bin/testparm', '--suppress-prompt', str(candidate)])
    atomic_file(UNITS / BASE_MOUNT, rendered[BASE_MOUNT])
    atomic_file(UNITS / VIEWS_UNIT, rendered[VIEWS_UNIT])
    atomic_file(UNITS / HEALTH_SERVICE, rendered[HEALTH_SERVICE])
    atomic_file(UNITS / HEALTH_TIMER, rendered[HEALTH_TIMER])
    atomic_file(SMB_CONF, rendered['family-photos.conf'])
    atomic_file(UNITS / SMB_UNIT, rendered[SMB_UNIT])
    atomic_file(SHARE_GUARD, rendered['family-photos-share-guard'], 0o750)
    run(['systemctl', 'daemon-reload'])

def nested_mount_guard():
    data = json.loads(run(['findmnt', '--json', '--list', '--output', 'TARGET']).stdout)
    for entry in data.get('filesystems', []):
        target = entry['target']
        for folder in DELETE_ROOTS:
            path = str(STORAGE / folder)
            require(target != path and not target.startswith(path + '/'),
                    'nested_cleanup_mount', 'A mount exists inside an authorized cleanup directory')

def tree_metadata(fd, expected_device):
    counts = {'regular_files': 0, 'directories': 1, 'symlinks': 0, 'bytes': 0}
    for entry in os.scandir(fd):
        info = entry.stat(follow_symlinks=False)
        require(info.st_dev == expected_device, 'cleanup_crosses_filesystem', 'Cleanup tree crosses a filesystem boundary')
        if stat.S_ISDIR(info.st_mode):
            child = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            try:
                nested = tree_metadata(child, expected_device)
            finally:
                os.close(child)
            for key, value in nested.items():
                counts[key] += value
        elif stat.S_ISREG(info.st_mode):
            counts['regular_files'] += 1
            counts['bytes'] += info.st_size
        elif stat.S_ISLNK(info.st_mode):
            counts['symlinks'] += 1  # Deleted as links; their destinations are never followed.
        else:
            raise Blocked('cleanup_special_file', 'Cleanup tree contains an unexpected special file')
    return counts

def delete_approved_roots(journal):
    verify_base(require_rw=True)
    nested_mount_guard()
    require(shutil.rmtree.avoids_symlink_attacks, 'unsafe_rmtree_platform', 'This platform lacks fd-safe recursive deletion')
    fd = os.open(STORAGE, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        device = os.fstat(fd).st_dev
        inventories = {}
        for folder in DELETE_ROOTS:
            try:
                info = os.stat(folder, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                inventories[folder] = {'already_absent': True}
                continue
            require(stat.S_ISDIR(info.st_mode) and info.st_dev == device,
                    'cleanup_root_invalid', 'Authorized cleanup root is not an ordinary same-volume directory')
            child = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            try:
                inventories[folder] = tree_metadata(child, device)
            finally:
                os.close(child)
        journal.update(phase='deleting-approved-roots', inventories=inventories)
        save('operation.json', journal)
        for folder in DELETE_ROOTS:
            if not inventories[folder].get('already_absent'):
                shutil.rmtree(folder, dir_fd=fd)
            journal.setdefault('deleted_roots', [])
            if folder not in journal['deleted_roots']:
                journal['deleted_roots'].append(folder)
            save('operation.json', journal)
    finally:
        os.close(fd)

def stop_layout():
    run(['systemctl', 'stop', SMB_UNIT])
    run(['systemctl', 'stop', HEALTH_TIMER, HEALTH_SERVICE], check=False)
    run(['systemctl', 'disable', HEALTH_TIMER], check=False)
    for unit in (SMB_UNIT, VIEWS_UNIT, BASE_MOUNT, OLD_MOUNT):
        run(['systemctl', 'disable', unit], check=False)
    run(['systemctl', 'stop', VIEWS_UNIT], check=False)
    from views import stop
    stop()
    if mount_entry(STORAGE):
        run(['systemctl', 'stop', BASE_MOUNT], timeout=90)
    if mount_entry(ROOT):
        run(['systemctl', 'stop', OLD_MOUNT], timeout=90)
    require(not mount_entry(STORAGE) and not mount_entry(ROOT),
            'clean_unmount_failed', 'The old storage layout could not be cleanly unmounted')

def rollback_to_readonly():
    # Data already removed from the two approved roots cannot be restored here.
    # Roll back only service/configuration state; never delete backup/upload data.
    stop_layout()
    metadata = json.loads((BACKUP / 'manifest.json').read_text())
    for name, row in metadata['files'].items():
        content = (BACKUP / name).read_bytes()
        require(hashlib.sha256(content).hexdigest() == row['sha256'],
                'config_backup_corrupt', 'Original configuration backup checksum mismatch')
        atomic_file(row['path'], content, row['mode'])
    run(['systemctl', 'daemon-reload'])
    run(['systemctl', 'enable', OLD_MOUNT, SMB_UNIT])
    run(['systemctl', 'start', OLD_MOUNT], timeout=90)
    run([str(SHARE_GUARD)])
    run(['systemctl', 'start', SMB_UNIT], timeout=90)

def apply(request, receipt, smart, layout):
    require(request.get('quiesced') is True and request.get('operation_id') == OPERATION_ID,
            'service_window_not_confirmed', 'The Ubuntu controller must confirm its stopped-reader window')
    require(CREDENTIAL.is_file() and CREDENTIAL.stat().st_uid == 0 and
            not stat.S_IMODE(CREDENTIAL.stat().st_mode) & 0o077,
            'upload_credentials_missing', 'Private dedicated upload credentials are missing or unsafe')
    journal_path = STATE / 'operation.json'
    previous = json.loads(journal_path.read_text()) if journal_path.exists() else None
    source = ROOT if layout == 'legacy-readonly' else STORAGE
    existing_media = source / 'ImmichMedia'
    require(not existing_media.exists() or (previous and previous.get('operation_id') == OPERATION_ID),
            'unexpected_upload_directory', 'An untracked upload directory already exists; refusing to adopt it')
    if existing_media.exists():
        require(existing_media.is_dir() and not existing_media.is_symlink() and existing_media.stat().st_dev == source.stat().st_dev,
                'upload_directory_invalid', 'Existing upload directory is not an ordinary same-volume directory')
    backup_configs()
    if layout == 'legacy-readonly':
        require(all(path.read_bytes() == (BACKUP / name).read_bytes() for name, path in BACKUP_FILES.items()),
                'live_config_changed', 'Live photo configuration changed after its preserved backup; review required')
    journal = previous or {'operation_id': OPERATION_ID, 'started_at': now(), 'authorized_roots': list(DELETE_ROOTS)}
    journal.update(phase='service-window', receipt=receipt, smart_gate=smart, updated_at=now())
    save('operation.json', journal)
    save('archive-receipts.json', request)
    try:
        stop_layout()
        require(not STORAGE.is_symlink() and (not STORAGE.exists() or not any(STORAGE.iterdir())),
                'storage_fallback_data', 'Refusing to hide data beneath the new storage mountpoint')
        STORAGE.mkdir(mode=0o750, exist_ok=True)
        write_configs()
        run(['systemctl', 'start', BASE_MOUNT], timeout=90)
        verify_base(require_rw=True)  # ntfs-3g norecover: dirty/hibernated volume must fail.
        if not MEDIA.exists():
            MEDIA.mkdir(mode=0o750)
        require(MEDIA.is_dir() and not MEDIA.is_symlink() and MEDIA.stat().st_dev == STORAGE.stat().st_dev,
                'upload_directory_invalid', 'Upload directory identity mismatch')
        run(['systemctl', 'start', VIEWS_UNIT], timeout=90)
        verify_views(uploads=True)
        journal.update(phase='protected-views-ready', updated_at=now())
        save('operation.json', journal)
        delete_approved_roots(journal)
        run(['sync', '-f', str(STORAGE)], timeout=180)
        verify_views(uploads=True)
        run(['systemctl', 'enable', BASE_MOUNT, VIEWS_UNIT, SMB_UNIT])
        run(['systemctl', 'start', SMB_UNIT], timeout=90)
        require(run(['systemctl', 'is-active', SMB_UNIT], check=False).stdout.strip() == 'active',
                'smb_not_active', 'Photo Samba service did not become active')
        run(['systemctl', 'enable', '--now', HEALTH_TIMER])
        journal.update(phase='provisioned', finished_at=now(), source_views_readonly=True, health_timer=HEALTH_TIMER)
        save('operation.json', journal)
        result = base_response('provisioned', ready=True)
        result.update(deleted_roots=journal['deleted_roots'], source_views_readonly=True)
        save('completed.json', result)
        return result
    except Exception as exc:
        journal.update(phase='failed', failed_at=now(), error=str(exc))
        save('operation.json', journal)
        try:
            rollback_to_readonly()
            journal['rollback'] = 'legacy-readonly-restored'
        except Exception as rollback_error:
            journal['rollback'] = 'manual-recovery-required'
            journal['rollback_error'] = str(rollback_error)
        save('operation.json', journal)
        raise

def main():
    os.umask(0o077)
    require(os.geteuid() == 0, 'root_required', 'This helper requires the existing trusted root SSH session')
    require(sys.argv[1:] in (['check'], ['apply']), 'invalid_action', 'Expected check or apply')
    action = sys.argv[1]
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / 'operation.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Blocked('operation_running', 'Another provision check/apply holds the operation lock') from None
        request = json.load(sys.stdin)
        require(isinstance(request, dict), 'invalid_receipt', 'Expected a JSON receipt object')
        receipt = receipt_guard(request)  # Always before SMART or any service/data mutation.
        if (STATE / 'completed.json').exists():
            verify_base(require_rw=True)
            verify_views(uploads=True)
            smart = smart_gate(receipt)
            if action == 'apply':
                require(request.get('quiesced') is True, 'service_window_not_confirmed', 'Stopped-reader window is required')
                run(['systemctl', 'start', SMB_UNIT], timeout=90)
            result = base_response('already-provisioned', ready=True)
            result['source_views_readonly'] = True
            result['smart_gate'] = smart
        else:
            layout = layout_guard()
            smart = smart_gate(receipt)
            save('passed-gates.json', {'at': now(), 'receipt': receipt, 'smart': smart, 'layout': layout})
            if action == 'check':
                result = base_response('ready-for-service-window', ready=True)
                result.update(smart_gate=smart, source_layout=layout)
            else:
                result = apply(request, receipt, smart, layout)
        save('last-result.json', result)
        print(json.dumps(result, ensure_ascii=True))

def entrypoint():
    try:
        main()
    except Blocked as exc:
        result = base_response('blocked', reason_codes=[exc.code])
        result['detail'] = exc.detail
        save('last-result.json', result)
        print(json.dumps(result, ensure_ascii=True))
        raise SystemExit(3)
    except Exception as exc:
        result = base_response('failed', reason_codes=['operation_error'])
        result['detail'] = str(exc)
        save('last-result.json', result)
        print(json.dumps(result, ensure_ascii=True))
        raise SystemExit(1)
