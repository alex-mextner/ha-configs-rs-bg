#!/usr/bin/python3
"""Isolated receipt/power-state regressions: no live devices, services or SSH."""
import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import provision
import health

digest = 'a' * 64
folders = {name: {'regular_files': 1, 'bytes': 1} for name in provision.ARCHIVES}
sample = {'fixture.jpg': {'size': 1, 'sha256': 'b' * 64}}
verification = {'verified': True, 'copy_status_sha256': digest, 'folders': folders,
                'sample_files': 2, 'sample_source': sample, 'sample_destination': sample,
                'finished_at': '2026-12-07T20:00:00+00:00',
                'data_sync': {'completed': True, 'copy_status_sha256': digest}}
request = {'verification': verification, 'completed': {'state': 'complete',
           'copy_status_sha256': digest, 'verified_folders': folders}}
cases = []
for name, durability in [('valid-durable-receipt', verification['data_sync']),
                         ('missing-durability', 'missing'), ('null-durability', None),
                         ('false-completion', {'completed': False, 'copy_status_sha256': digest}),
                         ('wrong-copy-digest', {'completed': True, 'copy_status_sha256': 'c' * 64}),
                         ('missing-copy-digest', {'completed': True}),
                         ('string-is-not-receipt', 'completed')]:
    fixture = copy.deepcopy(request)
    if durability == 'missing':
        fixture['verification'].pop('data_sync')
    else:
        fixture['verification']['data_sync'] = durability
    try:
        provision.receipt_guard(fixture)
        actual = 'admitted'
    except provision.Blocked as exc:
        actual = exc.code
    expected = 'admitted' if name == 'valid-durable-receipt' else 'archive_data_sync_missing'
    assert actual == expected, (name, actual, expected)
    cases.append({'case': name, 'result': actual, 'passed': True})

class DiskFixture:
    def exists(self): return True
    def resolve(self): return SimpleNamespace(name=None)
    def __str__(self): return '/dev/unused-test-fixture'

for code, expected in [(96, 'checked-awake'), (3, 'skipped-standby'), (5, 'unsupported-or-unknown')]:
    data = {'model_name': health.MODEL, 'serial_number': health.SERIAL,
            'smart_status': {'passed': True}, 'temperature': {'current': 40},
            'ata_smart_attributes': {'table': [{'id': key, 'raw': {'value': value}} for key, value in
                                              {5: 0, 187: 2, 197: 0, 198: 0, 199: 7}.items()]}} if code == 96 else {}
    def isolated_run(command, **kwargs):
        if command[0] == health.SMART:
            assert command[command.index('-n') + 1] == 'standby,3,5'
            return subprocess.CompletedProcess(command, code, json.dumps(data), '')
        assert command[0] == 'journalctl', command
        return subprocess.CompletedProcess(command, 0, '', '')
    with tempfile.TemporaryDirectory(prefix='family-photo-health-fixture-') as folder, contextlib.ExitStack() as stack:
        statfs = Mock(return_value=SimpleNamespace(f_bavail=25, f_frsize=4096, f_blocks=100))
        views = Mock(return_value={})
        for name, value in [('STATE', Path(folder)), ('DISK', DiskFixture()), ('run', isolated_run),
                            ('save', lambda *args: None), ('same_volume', lambda entry: True),
                            ('mount_entry', lambda path: {'options': 'rw'}), ('verify_views', views)]:
            stack.enter_context(patch.object(health, name, value))
        stack.enter_context(patch.object(health.os, 'statvfs', statfs))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            health.main()
        report = json.loads(output.getvalue())
        assert report['power_query_status'] == expected and report['smart_collected'] is (code == 96)
        if code != 96:
            statfs.assert_not_called()
            views.assert_not_called()
            assert 'smart-command-or-transport-error' not in report['warnings']
        if code == 5:
            assert 'power-query-unsupported-smart-not-collected' in report['warnings']
        cases.append({'case': 'health-' + expected, 'filesystem_reads_skipped': code != 96, 'passed': True})
print(json.dumps({'all_passed': True, 'case_count': len(cases), 'live_device_or_service_access': False, 'cases': cases}, indent=2))
