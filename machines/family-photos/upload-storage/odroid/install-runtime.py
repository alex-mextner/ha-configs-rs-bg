#!/usr/bin/python3
"""Install inactive helpers and credentials without changing the live disk layout."""
import ast
import base64
import grp
import hashlib
import json
import os
from pathlib import Path
import pwd
import secrets
import stat
import subprocess
import sys

os.umask(0o077)
assert os.geteuid() == 0
bundle = json.load(sys.stdin)
package = Path('/usr/local/lib/family_photos_upload')
package.mkdir(mode=0o755, parents=True, exist_ok=True)
live_guard = Path('/usr/local/libexec/family-photos-share-guard')
subprocess.run([str(live_guard)], check=True, capture_output=True)
tracked = [live_guard, Path('/etc/samba/family-photos.conf'),
           Path('/etc/systemd/system/family-photos-smb.service'),
           Path(r'/etc/systemd/system/mnt-family\x2dphotos.mount')]
def hashes():
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in tracked}
def smb_pid():
    return subprocess.check_output(['systemctl', 'show', 'family-photos-smb.service', '-p', 'MainPID', '--value'], text=True).strip()
before, pid_before = hashes(), smb_pid()
for name in ['common.py', 'provision.py', 'share_guard.py', 'views.py', 'health.py',
             'provision-wrapper', 'share-guard-wrapper', 'views-wrapper', 'health-wrapper',
             'family-photos-disk-health.service', 'family-photos-disk-health.timer']:
    payload = base64.b64decode(bundle[name])
    if name.endswith('.py') or name.endswith('-wrapper'):
        ast.parse(payload)
    target = package / name
    temporary = target.with_suffix('.tmp')
    temporary.write_bytes(payload)
    temporary.chmod(0o644)
    os.replace(temporary, target)
for source, target in [('provision-wrapper', '/usr/local/libexec/family-photos-upload-provision'),
                       ('views-wrapper', '/usr/local/libexec/family-photos-readonly-views'),
                       ('health-wrapper', '/usr/local/libexec/family-photos-disk-health')]:
    path = Path(target)
    temporary = path.with_suffix('.tmp')
    temporary.write_bytes((package / source).read_bytes())
    temporary.chmod(0o750)
    os.replace(temporary, path)
sys.path.insert(0, str(package))
from common import CREDENTIAL, ROOT, STATE, mount_entry, now, run, save
from provision import READ_GROUP, WRITER, backup_configs, render_configs
entry = mount_entry(ROOT)
assert entry and 'ro' in entry['options'].split(',') and 'rw' not in entry['options'].split(',')
backup_configs()
try:
    read_group = grp.getgrnam(READ_GROUP)
except KeyError:
    run(['/usr/sbin/groupadd', '--system', READ_GROUP])
    read_group = grp.getgrnam(READ_GROUP)
assert read_group.gr_gid != 0 and set(read_group.gr_mem) <= {'familyphotosro', WRITER}
try:
    writer = pwd.getpwnam(WRITER)
except KeyError:
    run(['/usr/sbin/useradd', '--system', '--no-create-home', '--home-dir', '/nonexistent',
         '--shell', '/usr/sbin/nologin', '--gid', READ_GROUP, WRITER])
    writer = pwd.getpwnam(WRITER)
assert writer.pw_uid != 0 and writer.pw_gid == read_group.gr_gid and writer.pw_shell.endswith('/nologin')
reader = pwd.getpwnam('familyphotosro')
if read_group.gr_gid not in os.getgrouplist(reader.pw_name, reader.pw_gid):
    run(['/usr/sbin/usermod', '--append', '--groups', READ_GROUP, reader.pw_name])
if not CREDENTIAL.exists():
    password = secrets.token_urlsafe(36)
    descriptor = os.open(CREDENTIAL, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as handle:
        handle.write('username=' + WRITER + '\npassword=' + password + '\ndomain=WORKGROUP\n')
        handle.flush()
        os.fsync(handle.fileno())
credentials = dict(line.split('=', 1) for line in CREDENTIAL.read_text().splitlines() if '=' in line)
assert not CREDENTIAL.is_symlink() and CREDENTIAL.stat().st_uid == 0 and stat.S_IMODE(CREDENTIAL.stat().st_mode) == 0o600
assert credentials['username'] == WRITER and credentials['password']
run(['/usr/bin/smbpasswd', '-c', '/etc/samba/family-photos.conf', '-s', '-a', WRITER],
    input=credentials['password'] + '\n' + credentials['password'] + '\n')
preview = render_configs()
preview_dir = STATE / 'preview'
preview_dir.mkdir(mode=0o700, exist_ok=True)
for name, content in preview.items():
    (preview_dir / name).write_text(content)
    (preview_dir / name).chmod(0o600)
run(['/usr/bin/testparm', '--suppress-prompt', str(preview_dir / 'family-photos.conf')])
checked = run(['/usr/local/libexec/family-photos-upload-provision', 'check'], input='{}', check=False)
check = json.loads(checked.stdout)
assert checked.returncode == 3 and check['reason_codes'] == ['archive_verification_missing']
assert not (STATE / 'smart-latest.json').exists()
assert hashes() == before and smb_pid() == pid_before
proof = {'installed_at': now(), 'live_configs_unchanged': True, 'smb_pid_before': pid_before,
         'smb_pid_after': smb_pid(), 'safe_check': check, 'check_exit_status': checked.returncode,
         'smart_was_not_read': True, 'source_mount_options': mount_entry(ROOT)['options'],
         'writer_uid': writer.pw_uid, 'read_group_gid': read_group.gr_gid,
         'credential_mode': '0600', 'credential_file': str(CREDENTIAL), 'preview_testparm': 'passed'}
save('installation-proof.json', proof)
print(json.dumps({'proof': proof, 'previews': {name: base64.b64encode(content.encode()).decode() for name, content in preview.items()}}))
