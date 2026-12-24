import os
import sys
from common import ARCHIVES, ROOT, STORAGE, mount_entry, run, same_volume, verify_base, verify_views

def start():
    verify_base(require_rw=True)
    if ROOT.is_symlink() or mount_entry(ROOT):
        raise RuntimeError('legacy archive root must be an ordinary directory before bind setup')
    ROOT.mkdir(mode=0o755, exist_ok=True)
    if any(path.name not in ARCHIVES.values() for path in ROOT.iterdir()):
        raise RuntimeError('unexpected fallback data below the archive view root')
    for folder in ARCHIVES.values():
        source, target = STORAGE / folder, ROOT / folder
        if source.is_symlink() or not source.is_dir() or source.stat().st_dev != STORAGE.stat().st_dev:
            raise RuntimeError('archive source directory is missing or outside expected volume')
        if mount_entry(target):
            continue  # The full exact-source/read-only check below must still pass.
        if target.is_symlink() or (target.exists() and (not target.is_dir() or any(target.iterdir()))):
            raise RuntimeError('refusing to hide existing fallback data under a bind mount')
        target.mkdir(mode=0o755, exist_ok=True)
        run(['mount', '--bind', str(source), str(target)])
        try:
            run(['mount', '-o', 'remount,bind,ro,nosuid,nodev,noexec', str(target)])
        except Exception:
            run(['umount', str(target)], check=False)
            raise
    verify_views()

def stop():
    for folder in reversed(tuple(ARCHIVES.values())):
        target = ROOT / folder
        entry = mount_entry(target)
        if entry:
            if not same_volume(entry):
                raise RuntimeError('refusing to unmount an unexpected archive volume')
            run(['umount', str(target)])  # No force, lazy unmount, or process killing.

def main():
    try:
        if sys.argv[1:] == ['start']:
            start()
        elif sys.argv[1:] == ['stop']:
            stop()
        else:
            raise RuntimeError('expected start or stop')
    except Exception as exc:
        raise SystemExit(str(exc))
