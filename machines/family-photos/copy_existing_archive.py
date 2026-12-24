#!/usr/bin/env python3
"""Copy the existing archive without altering source files."""
import datetime
import json
from pathlib import Path
import subprocess
DEST = Path("/mnt/models/family-photos-original-backup-20261207")
STORAGE_GUARD = "/home/ultra/.local/libexec/family-photos-storage-guard.py"
subprocess.run(["/usr/bin/python3", STORAGE_GUARD], check=True)
if DEST.exists() or DEST.is_symlink():
    subprocess.run(["/usr/bin/python3", STORAGE_GUARD, str(DEST)], check=True)
DEST.mkdir(mode=0o700, exist_ok=True)
DEST.chmod(0o700)
subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "root@odroidn2", "/usr/local/libexec/family-photos-share-guard"], check=True)
results = []
for name, original in [("snaps", "фотки"), ("photographs", "фотографии")]:
    target = DEST / name
    if target.exists() or target.is_symlink():
        subprocess.run(["/usr/bin/python3", STORAGE_GUARD, str(target)], check=True)
    target.mkdir(mode=0o700, exist_ok=True)
    with (DEST / (name + ".rsync.log")).open("a") as log:
        result = subprocess.run([
            "rsync", "-a", "--protect-args", "--one-file-system", "--ignore-existing",
            "--no-owner", "--no-group", "--no-perms", "--partial-dir=.rsync-partial",
            "--bwlimit=16000", "--timeout=60", "--stats",
            "-e", "ssh -o BatchMode=yes -o ConnectTimeout=10",
            "root@odroidn2:/mnt/family-photos/" + original + "/", str(target) + "/"
        ], stdout=log, stderr=subprocess.STDOUT)
    results.append({"folder": name, "exit_code": result.returncode, "finished": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    (DEST / "status.json").write_text(json.dumps(results, indent=2))
    if result.returncode:
        raise SystemExit(result.returncode)
print(json.dumps({"copied": True, "results": results}))
