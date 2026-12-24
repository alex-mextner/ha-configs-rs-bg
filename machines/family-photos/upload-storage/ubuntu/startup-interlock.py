#!/usr/bin/env python3
"""Systemd ExecCondition: leave startup ownership with an interrupted migration."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
parser = argparse.ArgumentParser()
parser.add_argument('--config', required=True)
args = parser.parse_args()
try:
    config = json.loads(Path(args.config).read_text())
    directory = Path(config['state_dir'])
    result = subprocess.run(['/usr/bin/python3', config['ssd_guard'], str(directory.parent)], capture_output=True, timeout=20)
    if result.returncode:
        print('Photo startup deferred: required SSD is not ready')
        sys.exit(255)
    path = directory / 'state.json'
    state = json.loads(path.read_text()) if path.exists() else {}
    if state.get('phase') not in (None, 'active', 'rolled-back'):
        print('Photo startup deferred: storage activation owns the service window')
        sys.exit(1)
except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
    print('Photo startup deferred: activation state could not be verified')
    sys.exit(255)
sys.exit(0)
