"""Read-only exact-device SMART, kernel-error and capacity status; no self-tests."""
import datetime
import json
import os
from pathlib import Path
import re
from common import DISK, MODEL, ROOT, SERIAL, SMART, STATE, STORAGE, mount_entry, now, run, same_volume, save, verify_views

def power_query_status(return_code, identity):
    # smartctl 7.4 documents distinct -n standby,STATUS,STATUS2 exit codes.
    if return_code == 3:
        return 'skipped-standby'
    if return_code == 5:
        return 'unsupported-or-unknown'
    return 'checked-awake' if identity and not return_code & 7 else 'read-error'

def main():
    old_path = STATE / 'health-status.json'
    old = json.loads(old_path.read_text()) if old_path.exists() else {}
    baseline_path = STATE / 'health-counter-baseline.json'
    baseline = json.loads(baseline_path.read_text()) if baseline_path.exists() else old.get('counters', {})
    report = {'observed_at': now(), 'expected_model': MODEL, 'expected_serial': SERIAL,
              'device_by_id': str(DISK), 'warnings': []}
    disk_name = DISK.resolve().name if DISK.exists() else old.get('kernel_device_name')
    report['kernel_device_name'] = disk_name
    deferred_for_power = False
    if DISK.exists():
        result = run([SMART, '-d', 'sat', '-n', 'standby,3,5', '-j', '-a', str(DISK)], check=False, timeout=90)
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError:
            data = {}
        save('health-smart.json', {'at': report['observed_at'], 'return_code': result.returncode,
                                   'data': data, 'stderr': result.stderr})
        report.update(smart_exit_status=result.returncode, power_mode=data.get('power_mode'))
        identity = data.get('model_name') == MODEL and data.get('serial_number') == SERIAL
        power = power_query_status(result.returncode, identity)
        report['power_query_status'] = power
        deferred_for_power = power in ('skipped-standby', 'unsupported-or-unknown')
        report['identity_verified'] = identity
        report['smart_collected'] = power == 'checked-awake'
        if report['smart_collected']:
            report['overall_passed'] = data.get('smart_status', {}).get('passed')
            report['temperature_celsius'] = data.get('temperature', {}).get('current')
            report['counters'] = {str(row['id']): row.get('raw', {}).get('value') for row in
                                  data.get('ata_smart_attributes', {}).get('table', []) if row['id'] in (5, 187, 197, 198, 199)}
            report['counter_increases'] = {key: value - baseline[key] for key, value in report['counters'].items()
                                           if isinstance(value, int) and isinstance(baseline.get(key), int) and value > baseline[key]}
            if report['smart_collected'] and not baseline_path.exists():
                save('health-counter-baseline.json', report['counters'])
            if any(report['counters'].get(key) != 0 for key in ('5', '197', '198')) or report['overall_passed'] is not True:
                report['warnings'].append('current-smart-health-or-sector-warning')
            if report['counter_increases']:
                report['warnings'].append('smart-error-counter-increased')
        elif power == 'unsupported-or-unknown':
            report['warnings'].append('power-query-unsupported-smart-not-collected')
        elif power != 'skipped-standby':
            report['warnings'].append('smart-not-collected-or-identity-unavailable')
        if result.returncode & 7 and result.returncode not in (3, 5):
            report['warnings'].append('smart-command-or-transport-error')
    else:
        report['warnings'].append('expected-device-absent')
    location = STORAGE if same_volume(mount_entry(STORAGE)) else ROOT if same_volume(mount_entry(ROOT)) else None
    if location and not deferred_for_power:
        space = os.statvfs(location)
        report.update(free_bytes=space.f_bavail * space.f_frsize, total_bytes=space.f_blocks * space.f_frsize)
        report['free_percent'] = round(100 * space.f_bavail / space.f_blocks, 2) if space.f_blocks else 0
        if report['free_percent'] < 10:
            report['warnings'].append('free-space-below-ten-percent')
        if location == STORAGE:
            try:
                verify_views()  # Service filesystem sandbox is read-only; inspect archive protection only.
                report['protected_views_ok'] = True
            except Exception:
                report['protected_views_ok'] = False
                report['warnings'].append('photo-view-mount-guard-failed')
        else:
            report['legacy_source_readonly'] = 'ro' in mount_entry(ROOT)['options'].split(',')
    elif location:
        report['filesystem_checks'] = 'skipped-to-avoid-waking-disk'
    else:
        report['warnings'].append('expected-volume-not-mounted')
    since = old.get('observed_at', '2026-12-07T18:44:28+00:00')
    since_arg = datetime.datetime.fromisoformat(since).astimezone(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    journal = run(['journalctl', '-k', '--since', since_arg, '--no-pager', '-n', '5000', '-o', 'short-iso'], check=False)
    ports = []
    if disk_name:
        ports = [part for part in (Path('/sys/class/block') / disk_name / 'device').resolve().parts
                 if re.fullmatch(r'\d+-\d+(?:\.\d+)*', part)]
    events = []
    for line in journal.stdout.splitlines():
        related = bool(disk_name and re.search(r'\b' + re.escape(disk_name) + r'\d*\b', line)) or any('usb ' + port + ':' in line for port in ports)
        if related and re.search(r'error|reset|abort|failed|disconnect|rejecting I/O', line, re.I):
            events.append(line)
    report['kernel_window_start'] = since
    report['kernel_error_event_count'] = len(events)
    if events:
        report['warnings'].append('new-kernel-device-errors')
    if journal.returncode:
        report['warnings'].append('kernel-journal-read-failed')
    save('health-kernel.json', {'since': since, 'through': report['observed_at'], 'events': events[-100:]})
    save('health-status.json', report)
    print(json.dumps(report, ensure_ascii=True))
