#!/usr/bin/env python3
"""Guarded one-time Immich migration; site inputs and audit evidence stay private."""
import argparse
import copy
import datetime
import fcntl
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import secrets
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
import zlib
import yaml

DERIVED = ('thumbs', 'encoded-video', 'profile', 'backups')
GIB = 1024 ** 3

class Blocked(Exception):
    pass

def need(value, code):
    if not value:
        raise Blocked(code)

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def digest(data):
    return hashlib.sha256(data).hexdigest()

def atomic(path, value, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = value if isinstance(value, bytes) else (json.dumps(value, indent=2) + '\n').encode()
    temp = path.with_name(path.name + '.tmp-' + secrets.token_hex(4))
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def quota_plan(total, free, usages, previous, policy):
    """Physical free already excludes existing archives and migrated originals."""
    need(total > 0 and 0 <= free <= total, 'invalid_capacity_measurement')
    reserve = max(policy.get('reserve_bytes', 64 * GIB), math.ceil(total * policy.get('reserve_fraction', .10)))
    primary, secondary = policy['primary'], policy['secondary']
    budget = free - reserve + sum(usages.values())
    primary_min = max(policy.get('primary_min_bytes', 600_000_000_000), usages[primary])
    secondary_min = max(previous[secondary] or 0, usages[secondary], policy.get('secondary_min_bytes', 5 * GIB))
    need(budget >= primary_min + secondary_min, 'insufficient_capacity_after_reserve')
    secondary_quota = min(max(secondary_min, policy.get('secondary_target_bytes', 50_000_000_000)), budget - primary_min)
    primary_quota = min(max(primary_min, policy.get('primary_target_bytes', primary_min)), budget - secondary_quota)
    return {'quotas': {primary: primary_quota, secondary: secondary_quota}, 'reserve_bytes': reserve,
            'total_bytes': total, 'free_bytes': free, 'managed_usage_bytes': usages,
            'unallocated_bytes': budget - primary_quota - secondary_quota}

class UnixHTTP(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect('/var/run/docker.sock')

class Controller:
    def __init__(self, config_path):
        self.c = json.loads(Path(config_path).read_text())
        self.state_dir = Path(self.c['state_dir'])
        self.code_dir = Path(__file__).resolve().parent
        self.compose_path = Path(self.c['compose'])
        self.ssd_guard()
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.state_path = self.state_dir / 'state.json'
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else {}
        self.key = json.loads(Path(self.c['api_key_file']).read_text())['secret']
        self.accounts = json.loads(Path(self.c['accounts_file']).read_text())
        self.humans = self.c['human_accounts']
        need(set(self.humans) == {self.c['policy']['primary'], self.c['policy']['secondary']}, 'unexpected_human_scope')

    def ssd_guard(self):
        paths = [self.code_dir, self.compose_path.parent, self.state_dir.parent, Path(self.c['data_dir'])]
        paths += [Path(self.c['data_dir']) / name for name in DERIVED]
        paths += [Path(value) for value in self.c['database_paths']]
        if self.state_dir.exists():
            paths.append(self.state_dir)
        result = subprocess.run(['/usr/bin/python3', self.c['ssd_guard'], *map(str, paths)], capture_output=True, text=True, timeout=20)
        need(result.returncode == 0, 'local_ssd_identity_guard_failed')

    def save(self, **changes):
        self.ssd_guard()
        self.state.update(changes)
        self.state['updated_at'] = now()
        atomic(self.state_path, self.state)

    def write_status(self, result):
        try:
            self.ssd_guard()
        except Blocked:
            return
        atomic(self.state_dir / 'status.json', {**result, 'at': now()})

    def command(self, args, *, timeout=120, input=None, check=True):
        environment = os.environ.copy()
        for key in ('DOCKER_HOST', 'DOCKER_CONTEXT', 'DOCKER_TLS_VERIFY', 'DOCKER_CERT_PATH'):
            environment.pop(key, None)
        if args[0] == 'docker':
            args = ['docker', '--host', 'unix:///var/run/docker.sock', *args[1:]]
        result = subprocess.run(args, input=input, text=True, capture_output=True, timeout=timeout, env=environment)
        if result.returncode and check:
            self.ssd_guard()
            atomic(self.state_dir / 'last-command-error.json', {'at': now(), 'program': args[0], 'returncode': result.returncode, 'stderr': result.stderr})
            raise Blocked('command_failed_' + Path(args[0]).name)
        return result

    def api(self, method, path, body=None, *, token=None, raw=None, content_type=None, binary=False):
        headers = {'Authorization': 'Bearer ' + token} if token else {'x-api-key': self.key}
        if raw is not None:
            data = raw
            headers['Content-Type'] = content_type
        elif body is not None:
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
        else:
            data = None
        request = urllib.request.Request(self.c['api'] + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                result = response.read()
        except urllib.error.HTTPError as error:
            raise Blocked('api_http_' + str(error.code)) from None
        except (OSError, urllib.error.URLError):
            raise Blocked('api_unavailable') from None
        if binary:
            return result
        return json.loads(result) if result else None

    def users(self):
        users = {u['id']: u for u in self.api('GET', '/admin/users')}
        result = {}
        for label in self.humans:
            user_id = self.accounts[label]['id']
            need(user_id in users and not users[user_id].get('deletedAt'), 'human_account_unavailable')
            result[label] = users[user_id]
        display = users.get(self.accounts['display']['id'])
        need(display is not None and display.get('quotaSizeInBytes') == 0, 'display_quota_not_zero')
        known = {self.accounts[label]['id'] for label in self.humans + ['display']}
        smoke_id = self.state.get('smoke', {}).get('user_id')
        need(not any(u['id'] not in known and u['id'] != smoke_id and not u.get('deletedAt') and u.get('quotaSizeInBytes') != 0 for u in users.values()), 'other_upload_accounts_need_review')
        return result

    def set_quota(self, label, value):
        self.api('PUT', '/admin/users/' + self.accounts[label]['id'], {'quotaSizeInBytes': value})

    def receipts(self):
        result = {}
        for name in ('verification', 'completed'):
            path = Path(self.c[name + '_file'])
            need(path.is_file(), 'archive_' + name + '_missing')
            result[name] = json.loads(path.read_text())
        need(result['verification'].get('verified') is True and result['completed'].get('state') == 'complete', 'archive_incomplete')
        need(result['verification'].get('copy_status_sha256') == result['completed'].get('copy_status_sha256'), 'archive_receipt_mismatch')
        return result

    def remote(self, action, receipts=None):
        payload = copy.deepcopy(receipts if receipts is not None else self.receipts())
        if action == 'apply':
            payload.update(quiesced=True, operation_id=self.c['operation_id'])
        result = self.command(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', self.c['remote_host'], self.c['remote_helper'], action], input=json.dumps(payload), timeout=3700 if action == 'apply' else 180, check=False)
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError:
            raise Blocked('remote_helper_invalid_response') from None
        self.ssd_guard()
        atomic(self.state_dir / ('remote-' + action + '.json'), data)
        if result.returncode or data.get('ready') is not True:
            raise Blocked('remote_' + ','.join(str(reason) for reason in data.get('reason_codes') or ['gate_failed']))
        need(data.get('operation_id') == self.c['operation_id'] and data.get('share') == self.c['share'], 'remote_identity_mismatch')
        return data

    def compose(self, *args, timeout=180):
        return self.command(['docker', 'compose', '--env-file', self.c['compose_env'], '-f', str(self.compose_path), *args], timeout=timeout)

    def inspect(self, name):
        result = self.command(['docker', 'inspect', name], check=False)
        need(result.returncode == 0, 'container_missing_' + name)
        return json.loads(result.stdout)[0]

    def wait_api(self):
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            try:
                if self.api('GET', '/server/ping').get('res') == 'pong':
                    return
            except Blocked:
                pass
            time.sleep(3)
        raise Blocked('api_start_timeout')

    def make_volume(self, response):
        need(response.get('credential_file') == self.c['remote_credential_file'], 'unexpected_credential_path')
        result = self.command(['ssh', '-o', 'BatchMode=yes', self.c['remote_host'], 'cat', self.c['remote_credential_file']], timeout=30)
        credential = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
        username, password = credential.get('username', ''), credential.get('password', '')
        need(username and password and all(ch not in username + password for ch in ',\n\r\x00'), 'invalid_cifs_credential_characters')
        options = {'type': 'cifs', 'device': self.c['share'], 'o': f"addr={self.c['share'].split('/')[2]},username={username},password={password},vers=3.1.1,seal,rw,nosuid,nodev,noexec,uid=0,gid=0,file_mode=0640,dir_mode=0750"}
        connection = UnixHTTP('localhost', timeout=30)
        connection.request('GET', '/volumes/' + self.c['volume_name'])
        response = connection.getresponse()
        found = json.loads(response.read())
        if response.status == 200:
            need(found.get('Driver') == 'local' and found.get('Options') == options, 'existing_volume_options_mismatch')
        else:
            need(response.status == 404, 'docker_volume_lookup_failed')
            connection.request('POST', '/volumes/create', body=json.dumps({'Name': self.c['volume_name'], 'Driver': 'local', 'DriverOpts': options, 'Labels': {'family-photos.operation': self.c['operation_id']}}), headers={'Content-Type': 'application/json'})
            response = connection.getresponse()
            response.read()
            need(response.status == 201, 'docker_volume_create_failed')
        connection.close()

    def worker(self, action='copy'):
        self.ssd_guard()
        args = ['docker', 'run', '--rm', '--name', self.c['worker_name'], '--label', 'family-photos.operation=' + self.c['operation_id'], '--network', 'none', '--cpus', '1', '--memory', '512m',
                '--mount', f"type=bind,src={self.c['data_dir']},dst=/old,readonly",
                '--mount', f"type=volume,src={self.c['volume_name']},dst=/new,volume-nocopy",
                '--mount', f'type=bind,src={self.code_dir},dst=/code,readonly',
                '--mount', f"type=bind,src={self.state['attempt_dir']},dst=/work",
                '--entrypoint', 'node', self.c['image'], '/code/migrate-media.mjs']
        if action == 'space':
            args.append('space')
        result = self.command(args, timeout=7200 if action == 'copy' else 120)
        return json.loads(result.stdout.strip().splitlines()[-1])

    def flush_remote_media(self):
        # CIFS directory fsync is not implemented by every server/filesystem.
        # Flush the exact storage filesystem on the server before publishing names.
        self.command(['ssh', '-o', 'BatchMode=yes', self.c['remote_host'], 'sync', '-f', '--', self.c['remote_media_root']], timeout=180)

    def candidate(self, old):
        before = yaml.safe_load(old)
        result = copy.deepcopy(before)
        server = result['services'][self.c['service']]
        need(server.get('image') == self.c['image'], 'unexpected_server_version')
        need(not server.get('command') and not server.get('entrypoint'), 'unexpected_startup_override')
        data_mounts = [v for v in server['volumes'] if isinstance(v, dict) and v.get('target') == '/data']
        need(len(data_mounts) == 1 and data_mounts[0].get('source') == self.c['data_dir'] and data_mounts[0].get('type') == 'bind', 'unexpected_previous_data_mount')
        original_external = [v for v in server['volumes'] if v not in data_mounts]
        server['volumes'] = original_external + [{'type': 'volume', 'source': 'managed-media', 'target': '/data', 'volume': {'nocopy': True}}]
        for name in DERIVED:
            server['volumes'].append({'type': 'bind', 'source': str(Path(self.c['data_dir']) / name), 'target': '/data/' + name, 'read_only': False, 'bind': {'create_host_path': False}})
        for name in ('media-guard.mjs', 'store-identity.json'):
            source = str(self.code_dir / name) if name.endswith('.mjs') else str(Path(self.state['attempt_dir']) / name)
            server['volumes'].append({'type': 'bind', 'source': source, 'target': '/opt/family-photos/' + name, 'read_only': True, 'bind': {'create_host_path': False}})
        server['command'] = ['node /opt/family-photos/media-guard.mjs && exec start.sh']
        result.setdefault('volumes', {})['managed-media'] = {'external': True, 'name': self.c['volume_name']}
        for name, value in before['services'].items():
            if name != self.c['service']:
                need(result['services'][name] == value, 'unrelated_service_change')
        need(all(v in server['volumes'] for v in original_external), 'external_mount_changed')
        return yaml.safe_dump(result, sort_keys=False, allow_unicode=True).encode()

    def stop_readers(self):
        self.command(['systemctl', '--user', 'stop', self.c['startup_unit']], timeout=30)
        for name in self.c['reader_containers']:
            if self.inspect(name)['State']['Running']:
                self.command(['docker', 'stop', '-t', '60', name], timeout=90)

    def restart_companions(self):
        for name, was_running in self.state.get('reader_running', {}).items():
            if name != self.c['server_container'] and was_running:
                self.command(['docker', 'start', name])
    def restore_startup_owner(self):
        if self.state.get('startup_was_active'):
            self.command(['systemctl', '--user', 'start', '--no-block', self.c['startup_unit']], timeout=30)

    def smoke(self):
        # A new isolated account cannot access either person's originals.
        smoke = self.state.get('smoke')
        if not smoke:
            smoke = {'email': 'storage-check-' + secrets.token_hex(10) + '@local.invalid', 'password': secrets.token_urlsafe(32)}
            self.save(smoke=smoke)
        if not smoke.get('user_id'):
            created = self.api('POST', '/admin/users', {'email': smoke['email'], 'name': 'Storage verification', 'password': smoke['password'], 'isAdmin': False, 'notify': False, 'shouldChangePassword': False, 'quotaSizeInBytes': 32 * 1024 ** 2})
            smoke['user_id'] = created['id']
            self.save(smoke=smoke)
        token = self.api('POST', '/auth/login', {'email': smoke['email'], 'password': smoke['password']})['accessToken']
        def chunk(kind, data):
            return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data) & 0xffffffff)
        pixels = b''.join(b'\x00' + secrets.token_bytes(24) for _ in range(8))
        png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', 8, 8, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')
        boundary = 'storage-check-' + secrets.token_hex(16)
        parts = []
        for name, value in {'fileCreatedAt': now(), 'fileModifiedAt': now()}.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="assetData"; filename="storage-check.png"\r\nContent-Type: image/png\r\n\r\n'.encode() + png + f'\r\n--{boundary}--\r\n'.encode())
        uploaded = self.api('POST', '/assets', token=token, raw=b''.join(parts), content_type='multipart/form-data; boundary=' + boundary)
        smoke['asset_id'] = uploaded['id']
        self.save(smoke=smoke)
        need(uploaded.get('status') == 'created', 'smoke_upload_not_created')
        asset = self.api('GET', '/assets/' + smoke['asset_id'], token=token)
        need(asset.get('ownerId') == smoke['user_id'], 'smoke_owner_mismatch')
        original = asset.get('originalPath', '')
        need(original.startswith('/data/upload/') or original.startswith('/data/library/'), 'smoke_not_managed_storage')
        downloaded = self.api('GET', '/assets/' + smoke['asset_id'] + '/original', token=token, binary=True)
        need(downloaded == png, 'smoke_download_mismatch')
        code = "const f=require('fs'),c=require('crypto'),p=process.argv[1];if(f.statSync('/data').dev!==f.statSync(p).dev)process.exit(3);console.log(c.createHash('sha256').update(f.readFileSync(p)).digest('hex'))"
        result = self.command(['docker', 'exec', self.c['server_container'], 'node', '-e', code, original])
        need(result.stdout.strip() == digest(png), 'smoke_not_on_new_media_device')
        self.api('DELETE', '/assets', {'ids': [smoke['asset_id']], 'force': True}, token=token)
        removed = False
        for _ in range(30):
            check = self.command(['docker', 'exec', self.c['server_container'], 'node', '-e', "process.exit(require('fs').existsSync(process.argv[1])?1:0)", original], check=False)
            if check.returncode == 0:
                removed = True
                break
            time.sleep(2)
        need(removed, 'smoke_delete_not_completed')
        self.api('PUT', '/admin/users/' + smoke['user_id'], {'quotaSizeInBytes': 0})
        self.api('DELETE', '/admin/users/' + smoke['user_id'], {'force': True})
        self.save(smoke={**smoke, 'passed': True, 'download_sha256': digest(png), 'original_removed': True, 'retired': True, 'finished_at': now()})

    def rollback(self):
        need(not self.state.get('committed') and not self.state.get('storage_switched'), 'automatic_rollback_forbidden_after_store_switch')
        self.ssd_guard()
        self.stop_readers()
        worker = self.command(['docker', 'inspect', self.c['worker_name']], check=False)
        if worker.returncode == 0:
            metadata = json.loads(worker.stdout)[0]
            need(metadata['Config'].get('Labels', {}).get('family-photos.operation') == self.c['operation_id'], 'unrelated_worker_name_collision')
            self.command(['docker', 'rm', '-f', self.c['worker_name']])
        current = self.compose_path.read_bytes()
        need(digest(current) in {self.state.get('before_sha256'), self.state.get('candidate_sha256')}, 'compose_changed_requires_manual_recovery')
        before = (Path(self.state['attempt_dir']) / 'compose.before.yaml').read_bytes()
        need(digest(before) == self.state['before_sha256'], 'backup_compose_corrupt')
        atomic(self.compose_path, before, 0o644)
        self.compose('up', '-d', '--no-deps', self.c['service'])
        self.wait_api()
        for label, quota in self.state['previous_quotas'].items():
            self.set_quota(label, quota)
        smoke = self.state.get('smoke', {})
        if smoke.get('user_id') and not smoke.get('retired'):
            try:
                self.api('PUT', '/admin/users/' + smoke['user_id'], {'quotaSizeInBytes': 0})
                self.api('DELETE', '/admin/users/' + smoke['user_id'], {'force': True})
            except Blocked:
                pass
        self.restart_companions()
        self.save(phase='rolled-back', needs_review=True, rollback_at=now())
        self.restore_startup_owner()

    def finish_switched(self):
        """The verified new store stays authoritative even before quotas are raised."""
        need(self.state.get('storage_switched') and not self.state.get('committed'), 'storage_switch_barrier_missing')
        self.ssd_guard()
        self.remote('check')
        current = digest(self.compose_path.read_bytes())
        need(current in {self.state['before_sha256'], self.state['candidate_sha256']}, 'switched_compose_changed')
        candidate = (Path(self.state['attempt_dir']) / 'compose.candidate.yaml').read_bytes()
        need(digest(candidate) == self.state['candidate_sha256'], 'candidate_backup_corrupt')
        self.command(['systemctl', '--user', 'stop', self.c['startup_unit']], timeout=30)
        atomic(self.compose_path, candidate, 0o644)
        self.compose('up', '-d', '--no-deps', self.c['service'])
        self.save(phase='candidate-started')
        self.wait_api()
        self.command(['docker', 'exec', self.c['server_container'], 'node', '/opt/family-photos/media-guard.mjs'])
        if not self.state.get('smoke', {}).get('passed'):
            self.smoke()
        fresh = self.users()
        need(all(user.get('quotaSizeInBytes') == 0 for user in fresh.values()), 'human_quota_changed_during_migration')
        space = self.worker('space')
        usages = {label: int(user.get('quotaUsageInBytes') or 0) for label, user in fresh.items()}
        plan = quota_plan(space['total_bytes'], space['free_bytes'], usages, self.state['previous_quotas'], self.c['policy'])
        self.flush_remote_media()
        self.remote('check')
        self.save(committed=True, phase='committed', committed_at=now(), plan=plan, quotas_applied=[])
        return self.finish_committed()

    def finish_committed(self):
        need(self.state.get('committed') is True, 'commit_barrier_missing')
        self.ssd_guard()
        self.remote('check')
        need(digest(self.compose_path.read_bytes()) == self.state['candidate_sha256'], 'committed_compose_changed')
        self.compose('up', '-d', '--no-deps', self.c['service'])
        self.wait_api()
        self.command(['docker', 'exec', self.c['server_container'], 'node', '/opt/family-photos/media-guard.mjs'])
        for label, quota in self.state['plan']['quotas'].items():
            if label not in self.state.get('quotas_applied', []):
                self.set_quota(label, quota)
                self.save(quotas_applied=self.state.get('quotas_applied', []) + [label])
        observed = self.users()
        need(all(observed[label].get('quotaSizeInBytes') == quota for label, quota in self.state['plan']['quotas'].items()), 'quota_readback_mismatch')
        self.restart_companions()
        self.save(phase='active', active_at=now(), needs_review=False)
        self.restore_startup_owner()
        return {'status': 'active', 'plan': self.state['plan'], 'smoke_passed': self.state['smoke'].get('passed') is True}

    def run(self, dry_run=False):
        if self.state.get('phase') == 'active':
            if not dry_run:
                self.restore_startup_owner()
            return {'status': 'active', 'plan': self.state['plan']}
        if self.state.get('committed'):
            if dry_run:
                return {'status': 'committed-quota-activation-pending'}
            return self.finish_committed()
        if self.state.get('storage_switched'):
            if dry_run:
                return {'status': 'new-storage-verification-pending', 'human_uploads_frozen': True}
            return self.finish_switched()
        if self.state.get('needs_review'):
            raise Blocked('previous_attempt_requires_review')
        if self.state.get('phase') in ('preparing', 'frozen', 'quiesced', 'copied', 'candidate-started'):
            if dry_run:
                raise Blocked('interrupted_attempt_requires_recovery')
            self.rollback()
            raise Blocked('interrupted_attempt_rolled_back')
        receipt = self.receipts()
        remote = self.remote('check', receipt)
        users = self.users()
        old = self.compose_path.read_bytes()
        server = self.inspect(self.c['server_container'])
        need(server['State']['Running'], 'current_server_not_running')
        need(server['Config']['Entrypoint'] == ['tini', '--', '/bin/bash', '-c'] and server['Config']['Cmd'] == ['start.sh'], 'unexpected_server_start_command')
        previous = {label: user.get('quotaSizeInBytes') for label, user in users.items()}
        if dry_run:
            return {'status': 'ready-for-service-window', 'armed': self.c.get('armed') is True, 'previous_quotas': previous, 'remote_free_bytes_before_cleanup': remote.get('free_bytes')}
        need(self.c.get('armed') is True, 'activation_not_armed')
        attempt = self.state_dir / 'attempts' / str(uuid.uuid4())
        attempt.mkdir(parents=True, mode=0o700)
        atomic(attempt / 'compose.before.yaml', old)
        identity_path = self.state_dir / 'store-identity.json'
        identity = json.loads(identity_path.read_text()) if identity_path.exists() else {'share': self.c['share'], 'operation_id': self.c['operation_id'], 'store_id': str(uuid.uuid4()), 'host_uid': os.getuid(), 'host_gid': os.getgid()}
        need(identity['share'] == self.c['share'] and identity['operation_id'] == self.c['operation_id'], 'stored_identity_config_mismatch')
        atomic(identity_path, identity)
        atomic(attempt / 'store-identity.json', identity)
        running = {name: self.inspect(name)['State']['Running'] for name in self.c['reader_containers']}
        owner = self.command(['systemctl', '--user', 'is-active', self.c['startup_unit']], check=False).stdout.strip()
        need(owner in ('active', 'inactive', 'failed'), 'startup_owner_busy')
        self.state = {'phase': 'preparing', 'committed': False, 'storage_switched': False, 'attempt_dir': str(attempt), 'before_sha256': digest(old), 'previous_quotas': previous, 'reader_running': running, 'startup_was_active': owner == 'active', 'started_at': now()}
        self.save()
        try:
            for label in self.humans:
                self.set_quota(label, 0)
            self.save(phase='frozen')
            self.stop_readers()
            self.save(phase='quiesced')
            need(not any(self.inspect(name)['State']['Running'] for name in self.c['reader_containers']), 'reader_still_running')
            self.command(['/usr/bin/python3', self.c['database_backup_script'], '--snapshot'], timeout=600)
            self.save(database_snapshot_completed_at=now())
            provisioned = self.remote('apply', receipt)
            need(provisioned.get('media_root') == self.c['remote_media_root'], 'unexpected_remote_media_root')
            self.make_volume(provisioned)
            space = self.worker('space')
            usages = {label: int(user.get('quotaUsageInBytes') or 0) for label, user in users.items()}
            quota_plan(space['total_bytes'], space['free_bytes'] - sum(usages.values()), usages, previous, self.c['policy'])
            migration = self.worker()
            need(migration.get('verified') is True, 'migration_not_verified')
            self.flush_remote_media()
            self.save(phase='copied', migration=migration)
            self.remote('check', receipt)
            plan = quota_plan(migration['total_bytes'], migration['free_bytes'], usages, previous, self.c['policy'])
            candidate = self.candidate(old)
            atomic(attempt / 'compose.candidate.yaml', candidate)
            self.command(['docker', 'compose', '--env-file', self.c['compose_env'], '-f', str(attempt / 'compose.candidate.yaml'), 'config', '--quiet'])
            self.save(candidate_sha256=digest(candidate), plan=plan)
            need(digest(self.compose_path.read_bytes()) == self.state['before_sha256'], 'compose_changed_before_activation')
            self.ssd_guard()
            # Background jobs can change original paths as soon as the app starts.
            # Cross the no-rollback barrier BEFORE publishing its new configuration.
            self.save(storage_switched=True, phase='storage-switched', storage_switched_at=now())
            return self.finish_switched()
        except Exception as error:
            self.save(last_error=type(error).__name__ + ':' + str(error))
            if not self.state.get('committed') and not self.state.get('storage_switched'):
                try:
                    self.rollback()
                except Exception as recovery_error:
                    self.save(phase='recovery-required', needs_review=True, recovery_error=type(recovery_error).__name__ + ':' + str(recovery_error))
            raise

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('check', 'run', 'status'))
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    try:
        c = Controller(args.config)
    except (Blocked, OSError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'blocked', 'reason': str(error) if isinstance(error, Blocked) else type(error).__name__}))
        return 3
    with open(c.state_dir / 'activation.lock', 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({'status': 'busy'}))
            return 0
        if args.action == 'status':
            result = {key: c.state.get(key) for key in ('phase', 'storage_switched', 'committed', 'updated_at', 'needs_review', 'plan')}
        else:
            try:
                result = c.run(dry_run=args.action == 'check')
            except Blocked as error:
                result = {'status': 'blocked', 'reason': str(error), 'phase': c.state.get('phase', 'waiting'), 'storage_switched': bool(c.state.get('storage_switched')), 'committed': bool(c.state.get('committed'))}
                c.write_status(result)
                print(json.dumps(result))
                return 3
            except Exception as error:
                result = {'status': 'error', 'reason': type(error).__name__, 'committed': bool(c.state.get('committed'))}
                c.write_status(result)
                print(json.dumps(result))
                return 1
        c.write_status(result)
        print(json.dumps(result))
        return 0

if __name__ == '__main__':
    sys.exit(main())
