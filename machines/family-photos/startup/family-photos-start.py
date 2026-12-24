#!/usr/bin/python3
"""Start family photos only with their verified read-only SSD archive."""
import argparse
import datetime
import hashlib
import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

BASE = Path("/mnt/models/family-photos")
PRIVATE = Path("/home/ultra/.config/family-photos")
GUARD = Path("/home/ultra/.local/libexec/family-photos-storage-guard.py")
COMPOSE_ENV = PRIVATE / "compose.env"
DOCKER = ["/usr/bin/docker", "--host", "unix:///var/run/docker.sock"]
CONTAINERS = {"family-photos-postgres": "database", "family-photos-redis": "redis", "family-photos-server": "immich-server"}
BACKOFF = [0, 5, 15, 30, 60, 60]
ARCHIVE = Path("/mnt/models/family-photos-original-backup-20261207")
RECEIPTS = BASE / "ops/archive-finalization"
ARCHIVE_FOLDERS = ("photographs", "snaps")

class StartupNotReady(RuntimeError):
    def __init__(self, message, *, permanent=False):
        super().__init__(message)
        self.permanent = permanent

def report(event, **fields):
    print(json.dumps({"time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                      "event": event, **fields}), flush=True)

def run(command, *, timeout=20):
    environment = os.environ.copy()
    for name in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"):
        environment.pop(name, None)
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, env=environment)

def local_storage():
    paths = [BASE, BASE / "compose.yaml", BASE / "data", BASE / "postgres", BASE / "redis"]
    result = run(["/usr/bin/python3", str(GUARD), *map(str, paths)], timeout=12)
    if result.returncode:
        # Compose errors can contain CIFS credentials; only guard metadata is logged.
        try:
            reason = json.loads(result.stdout).get("reason", "SSD guard failed")
        except (ValueError, AttributeError):
            reason = "SSD guard could not run"
        raise StartupNotReady(reason, permanent=result.returncode in (2, 78))

def private_environment():
    if not PRIVATE.is_dir() or PRIVATE.is_symlink() or PRIVATE.stat().st_mode & 0o077:
        raise StartupNotReady("Private environment directory must have mode0700", permanent=True)
    for path in (COMPOSE_ENV, PRIVATE / "server.env"):
        try:
            identity = path.lstat()
        except FileNotFoundError as error:
            raise StartupNotReady("Required private environment file is missing", permanent=True) from error
        if not stat.S_ISREG(identity.st_mode) or identity.st_uid != os.getuid() or identity.st_mode & 0o077:
            raise StartupNotReady("Environment files must be private regular files owned by the operator", permanent=True)

def archive_manifest(root):
    """Read SSD metadata only; match the original copy verifier's path/size digest."""
    expected_device = ARCHIVE.stat().st_dev
    found = {}
    def walk(folder):
        with os.scandir(folder) as entries:
            for item in entries:
                info = item.stat(follow_symlinks=False)
                if info.st_dev != expected_device or stat.S_ISLNK(info.st_mode):
                    raise StartupNotReady("Archive contains a mount or symbolic link", permanent=True)
                if stat.S_ISDIR(info.st_mode):
                    walk(Path(item.path))
                elif stat.S_ISREG(info.st_mode):
                    found[str(Path(item.path).relative_to(root))] = info.st_size
                else:
                    raise StartupNotReady("Archive contains a non-regular file", permanent=True)
    walk(root)
    return {"regular_files": len(found), "bytes": sum(found.values()),
            "manifest_sha256": hashlib.sha256(json.dumps(found, sort_keys=True).encode()).hexdigest()}

def validate_archive_receipts(raw_status, verification, completed):
    digest = hashlib.sha256(raw_status).hexdigest()
    status = json.loads(raw_status)
    sync = verification.get("data_sync", {})
    if (verification.get("verified") is not True
            or completed.get("state") != "complete"
            or sync.get("completed") is not True
            or sync.get("method") != "sync -f destination"
            or any(item.get("copy_status_sha256") != digest for item in (verification, completed, sync))
            or len(status) != len(ARCHIVE_FOLDERS)
            or {item.get("folder") for item in status} != set(ARCHIVE_FOLDERS)
            or any(item.get("exit_code") != 0 for item in status)
            or set(verification.get("folders", {})) != set(ARCHIVE_FOLDERS)
            or verification["folders"] != completed.get("verified_folders")):
        raise StartupNotReady("Verified durable archive receipts do not agree", permanent=True)
    try:
        start = datetime.datetime.fromisoformat(sync["started_at"])
        finish = datetime.datetime.fromisoformat(sync["finished_at"])
        if start.tzinfo is None or finish.tzinfo is None or finish < start:
            raise ValueError("invalid flush timestamps")
    except (KeyError, TypeError, ValueError) as error:
        raise StartupNotReady("Archive durability timestamp is invalid", permanent=True) from error
    return verification["folders"]

def validate_archive_mounts(mounts, *, compose=False):
    target_key, source_key = ("target", "source") if compose else ("Destination", "Source")
    selected = [item for item in mounts if str(item.get(target_key, "")).startswith("/external/lena")]
    expected = {"/external/lena/" + name: str(ARCHIVE / name) for name in ARCHIVE_FOLDERS}
    if len(selected) != len(expected) or {item.get(target_key) for item in selected} != set(expected):
        raise StartupNotReady("External archive mount targets do not match", permanent=True)
    for item in selected:
        correct = (item.get("type" if compose else "Type") == "bind"
                   and item.get(source_key) == expected[item[target_key]])
        if compose:
            # Compose's normalized JSON omits this option when it is false.
            correct = correct and item.get("read_only") is True and item.get("bind", {}).get("create_host_path", False) is False
        else:
            correct = correct and item.get("RW") is False
        if not correct:
            raise StartupNotReady("External archive must use the verified read-only SSD binds", permanent=True)

def readonly_source():
    receipt_paths = [ARCHIVE / "status.json", RECEIPTS / "verification.json", RECEIPTS / "completed.json"]
    paths = [ARCHIVE, *(ARCHIVE / name for name in ARCHIVE_FOLDERS), *receipt_paths]
    result = run(["/usr/bin/python3", str(GUARD), *map(str, paths)], timeout=12)
    if result.returncode:
        raise StartupNotReady("Verified SSD archive paths are unavailable or unsafe", permanent=result.returncode in (2, 78))
    try:
        for path in receipt_paths:
            if not stat.S_ISREG(path.lstat().st_mode):
                raise ValueError("receipt is not a regular file")
        verification = json.loads((RECEIPTS / "verification.json").read_text())
        completed = json.loads((RECEIPTS / "completed.json").read_text())
        folders = validate_archive_receipts((ARCHIVE / "status.json").read_bytes(), verification, completed)
        if any(archive_manifest(ARCHIVE / name) != folders[name] for name in ARCHIVE_FOLDERS):
            raise ValueError("archive metadata differs from the verified copy")
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise StartupNotReady("Verified SSD archive metadata is invalid", permanent=True) from error
    # Compose interpolation may contain credentials. Capture it without logging it.
    result = run(DOCKER + ["compose", "--env-file", str(COMPOSE_ENV), "--file", str(BASE / "compose.yaml"),
                          "config", "--format", "json"], timeout=20)
    if result.returncode:
        raise StartupNotReady("Photo Compose configuration could not be validated", permanent=True)
    try:
        validate_archive_mounts(json.loads(result.stdout)["services"]["immich-server"]["volumes"], compose=True)
    except (KeyError, TypeError, ValueError) as error:
        raise StartupNotReady("Photo Compose archive bindings are invalid", permanent=True) from error

def container_states():
    template = ('{{.Name}}|{{.State.Status}}|{{.State.Running}}|{{.State.Paused}}|'
                '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}|'
                '{{index .Config.Labels "com.docker.compose.project"}}|'
                '{{index .Config.Labels "com.docker.compose.service"}}')
    states = {}
    for name, service in CONTAINERS.items():
        result = run(DOCKER + ["inspect", "--type", "container", "--format", template, name])
        if result.returncode:
            states[name] = {"running": False, "health": "missing"}
            continue
        fields = result.stdout.strip().split("|")
        if len(fields) != 7 or fields[0] != "/" + name or fields[5] != "family-photos" or fields[6] != service:
            raise StartupNotReady("An expected container belongs to another stack", permanent=True)
        if fields[3] == "true":
            raise StartupNotReady("A photo container was explicitly paused; leaving it unchanged", permanent=True)
        if name == "family-photos-server":
            mounts = run(DOCKER + ["inspect", "--type", "container", "--format", "{{json .Mounts}}", name])
            if mounts.returncode:
                raise StartupNotReady("Photo container mounts could not be inspected")
            try:
                validate_archive_mounts(json.loads(mounts.stdout))
            except (TypeError, ValueError) as error:
                raise StartupNotReady("Photo container mount data is invalid", permanent=True) from error
        states[name] = {"running": fields[2] == "true", "health": fields[4]}
    return states

def ready(states):
    return all(item["running"] and item["health"] in ("healthy", "none") for item in states.values())

def attempt(*, check_only=False):
    local_storage()
    private_environment()
    if run(DOCKER + ["info", "--format", "{{.ServerVersion}}" ]).returncode:
        raise StartupNotReady("Local Docker daemon is not available")
    readonly_source()
    states = container_states()
    if ready(states):
        return {"action": "none", "containers": states}
    if check_only:
        raise StartupNotReady("Photo containers are not all running and healthy")
    if all(item["running"] for item in states.values()):
        raise StartupNotReady("Waiting for existing photo containers to become healthy")
    local_storage()
    result = run(DOCKER + ["compose", "--env-file", str(COMPOSE_ENV), "--file", str(BASE / "compose.yaml"),
                          "up", "--detach", "--no-recreate", "--wait", "--wait-timeout", "90"], timeout=120)
    if result.returncode:
        raise StartupNotReady(f"Compose could not start the existing stack (exit {result.returncode})")
    states = container_states()
    if not ready(states):
        raise StartupNotReady("Photo containers have not become healthy")
    return {"action": "started-existing-stack", "containers": states}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true", help="read-only checks; never invoke compose up")
    args = parser.parse_args()
    delays = [0] if args.check_only else BACKOFF
    for index, delay in enumerate(delays, 1):
        if delay:
            time.sleep(delay)
        try:
            report("ready", **attempt(check_only=args.check_only))
            return 0
        except StartupNotReady as error:
            report("blocked", attempt=index, reason=str(error), permanent=error.permanent)
            if error.permanent:
                return 78
        except (OSError, subprocess.TimeoutExpired) as error:
            report("blocked", attempt=index, reason=type(error).__name__, permanent=False)
    report("retry-batch-finished", attempts=len(delays))
    return 1

if __name__ == "__main__":
    sys.exit(main())
