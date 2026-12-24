#!/usr/bin/env python3
"""Exercise SMART admission decisions with isolated recorded-data fixtures.
No remote commands, device access, service mutations or cleanup are performed.
"""
import copy
import datetime
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

STAGE = Path(__file__).resolve().parents[1]
BASELINE = STAGE.parents[1] / 'odroid/diagnostics/smart-bot-full.json'
sys.path.insert(0, str(STAGE))
import provision as module
recorded = json.loads(BASELINE.read_text())
assert recorded['model_name'] == module.MODEL and recorded['serial_number'] == module.SERIAL

class DeviceFixture:
    def __init__(self, name): self.name = name
    def exists(self): return True
    def resolve(self): return Path('/dev') / self.name
    def __str__(self): return '/dev/' + self.name

module.DISK = DeviceFixture('fixture-disk')
module.PARTITION = DeviceFixture('fixture-partition')
module.save = lambda *args, **kwargs: None
current = {'data': None, 'return_code': 96}

def isolated_run(command, **kwargs):
    if command[0] == 'lsblk':
        return subprocess.CompletedProcess(command, 0, 'fixture-disk\n', '')
    if command[0] == module.SMART:
        return subprocess.CompletedProcess(command, current['return_code'], json.dumps(current['data']), '')
    raise AssertionError('Unexpected command: ' + str(command))
module.run = isolated_run

started = '2026-12-07T21:00:00+00:00'
receipt = {'verification_finished_at': '2026-12-07T20:59:00+00:00'}
baseline = copy.deepcopy(recorded)
baseline['ata_smart_self_test_log'] = {'standard': {'count': 0, 'table': []}}
hours = baseline['power_on_time']['hours']

def passed():
    value = copy.deepcopy(baseline)
    value['ata_smart_data']['self_test']['status'] = {'value': 0, 'string': 'The previous self-test routine completed without error or no self-test has ever been run.'}
    value['ata_smart_self_test_log'] = {'standard': {'count': 1, 'table': [{'type': {'value': 2, 'string': 'Extended offline'}, 'status': {'value': 0, 'string': 'Completed without error', 'passed': True}, 'lifetime_hours': hours + 3}]}}
    return value

def attribute(value, number, raw):
    next(row for row in value['ata_smart_attributes']['table'] if row['id'] == number)['raw']['value'] = raw

cases = []
with tempfile.TemporaryDirectory(prefix='family-photo-smart-gate-') as folder:
    marker = Path(folder) / 'marker.json'
    module.SMART_MARKER = marker
    record = {'state': 'started', 'at': started, 'prior_test_count': 0, 'before': {'data': baseline}}
    marker.write_text(json.dumps(record))
    def check(name, data, expected, return_code=96):
        current.update(data=data, return_code=return_code)
        try:
            result = module.smart_gate(receipt)
            actual = 'admitted' if result['extended_test']['status']['passed'] else 'unexpected-result'
        except module.Blocked as error:
            actual = error.code
        assert actual == expected, (name, expected, actual)
        cases.append({'case': name, 'expected': expected, 'observed': actual, 'passed': True})
    check('default-zero-status-with-no-test-log', baseline, 'new_self_test_log_missing')
    value = passed(); value['ata_smart_self_test_log']['standard']['table'][0]['type']['value'] = 1
    check('short-test-cannot-admit-cleanup', value, 'long_test_not_passed')
    value = passed(); value['ata_smart_data']['self_test']['status'] = {'value': 248, 'string': 'Self-test in progress'}
    check('unfinished-test-cannot-admit-cleanup', value, 'long_test_in_progress')
    value = passed(); value['ata_smart_self_test_log']['standard']['table'][0]['status'] = {'value': 32, 'passed': False, 'string': 'Interrupted (host reset)'}
    check('interrupted-test-cannot-admit-cleanup', value, 'long_test_not_passed')
    value = passed(); value['ata_smart_self_test_log']['standard']['count'] = 0
    check('old-log-cannot-admit-cleanup', value, 'new_self_test_log_missing')
    value = passed(); value['ata_smart_self_test_log']['standard']['table'][0]['lifetime_hours'] = hours - 1
    check('test-before-recorded-launch-rejected', value, 'long_test_predates_launch')
    value = passed(); attribute(value, 187, 3)
    check('new-uncorrectable-report-rejected', value, 'new_error_counters')
    value = passed(); attribute(value, 199, 8)
    check('new-crc-report-rejected', value, 'new_error_counters')
    value = passed(); attribute(value, 197, 1)
    check('pending-sector-rejected', value, 'current_media_errors')
    value = passed(); value['serial_number'] = 'fixture-wrong-drive'
    check('different-physical-disk-rejected', value, 'smart_identity_mismatch')
    check('transport-error-bit-rejected', passed(), 'smart_command_error', 100)
    check('new-successful-long-with-historical-bits-admitted', passed(), 'admitted', 96)
report = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'scope': 'isolated SMART admission tests only', 'case_count': len(cases), 'all_passed': True, 'device_or_service_access': False, 'actual_extended_test_completed': False, 'cases': cases}
print(json.dumps(report, indent=2))
