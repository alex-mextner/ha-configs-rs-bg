#!/usr/bin/python3
"""Verify the family-photo SSD without mounting, writing, or starting anything."""
import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

EXPECTED_UUID = "7b6533f4-9421-4c6f-85e1-e3d92d8e25a5"
MOUNTPOINT = Path("/mnt/models")

class StorageNotReady(RuntimeError):
    def __init__(self, message, *, permanent=False):
        super().__init__(message)
        self.permanent = permanent

def verify_storage(paths=(), *, mountpoint=MOUNTPOINT, expected_uuid=EXPECTED_UUID):
    device = Path("/dev/disk/by-uuid") / expected_uuid
    try:
        identity = device.stat()
    except FileNotFoundError as error:
        raise StorageNotReady("Expected SSD UUID is unavailable") from error
    if not stat.S_ISBLK(identity.st_mode):
        raise StorageNotReady("SSD UUID does not resolve to a block device", permanent=True)
    result = subprocess.run(
        ["/usr/bin/findmnt", "--json", "--mountpoint", str(mountpoint),
         "--output", "TARGET,SOURCE,FSTYPE,OPTIONS,FSROOT,MAJ:MIN"],
        capture_output=True, text=True, timeout=8,
    )
    if result.returncode:
        raise StorageNotReady("Required SSD mount is absent")
    entries = json.loads(result.stdout).get("filesystems", [])
    if len(entries) != 1:
        raise StorageNotReady("SSD mount identity is ambiguous", permanent=True)
    entry = entries[0]
    number = f"{os.major(identity.st_rdev)}:{os.minor(identity.st_rdev)}"
    if (entry.get("target") != str(mountpoint)
            or entry.get("fstype") != "ext4"
            or entry.get("fsroot") != "/"
            or entry.get("maj:min") != number
            or Path(entry.get("source", "")).resolve() != device.resolve()):
        raise StorageNotReady("Mounted filesystem is not the expected SSD root", permanent=True)
    options = set(entry.get("options", "").split(","))
    if "rw" not in options or "ro" in options or "shutdown" in options:
        raise StorageNotReady("SSD mount is not writable", permanent=True)
    if mountpoint.stat().st_dev != identity.st_rdev:
        raise StorageNotReady("Visible SSD mount has a different device identity", permanent=True)
    verified = []
    for value in paths:
        path = Path(value)
        if not path.is_absolute() or not path.is_relative_to(mountpoint):
            raise StorageNotReady("Requested path is outside the SSD mount", permanent=True)
        current = path
        while current != mountpoint:
            if current.is_symlink():
                raise StorageNotReady("Requested SSD path contains a symbolic link", permanent=True)
            current = current.parent
        try:
            observed = path.stat()
        except FileNotFoundError as error:
            raise StorageNotReady("Required SSD path is missing", permanent=True) from error
        if observed.st_dev != identity.st_rdev:
            raise StorageNotReady("Requested path is on a different filesystem", permanent=True)
        verified.append(str(path))
    return {"ready": True, "uuid": expected_uuid, "mountpoint": str(mountpoint),
            "device": str(device.resolve()), "filesystem": "ext4", "paths": verified}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="existing paths that must remain on this SSD")
    args = parser.parse_args()
    try:
        print(json.dumps(verify_storage(args.paths)))
    except (StorageNotReady, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(json.dumps({"ready": False, "reason": str(error)}))
        return 78 if getattr(error, "permanent", False) else 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
