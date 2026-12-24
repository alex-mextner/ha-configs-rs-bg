#!/usr/bin/python3
"""Copy new Immich SQL gzip dumps to Odroid; preserve all existing backup files."""
import argparse, datetime, fcntl, gzip, hashlib, json, os, re, shlex, shutil, subprocess, time
from pathlib import Path

BASE = Path("/mnt/models/family-photos")
SOURCE = BASE / "data/backups"
OPS = BASE / "ops"
STATUS = OPS / "backup-status.json"
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
       "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3", "root@odroidn2"]
RECEIVER = "/usr/local/libexec/family-photos-backup-receive"
REQUIRED = {"public.asset", "public.album", "public.user"}

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def save_status(value):
    temporary = STATUS.with_suffix(".json.tmp")
    with temporary.open("w") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")
    os.replace(temporary, STATUS)

def inspect(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024**2), b""):
            digest.update(block)
    tables = set()
    header = complete = False
    with gzip.open(path, "rt", encoding="utf-8", errors="strict") as stream:
        for line in stream:
            if line.startswith("-- PostgreSQL database"):
                header = True
                if "dump complete" in line:
                    complete = True
            match = re.match(r"CREATE TABLE\s+(\S+)\s*\(", line)
            if match:
                tables.add(match.group(1).replace('"', ""))
    if not header or not complete or not REQUIRED <= tables:
        raise RuntimeError("invalid gzip/SQL structure: " + path.name)
    return digest.hexdigest(), path.stat().st_size, len(tables)

def snapshot():
    if shutil.disk_usage(SOURCE).free < 2 * 1024**3:
        raise RuntimeError("source SSD has less than 2 GiB free")
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = SOURCE / ("immich-manual-" + stamp + ".sql.gz")
    partial = target.with_suffix(".gz.partial")
    error_file = OPS / ("pg-dump-" + stamp + ".stderr")
    with partial.open("xb") as raw, error_file.open("xb") as errors:
        process = subprocess.Popen(
            ["docker", "exec", "family-photos-postgres", "pg_dump", "-U", "postgres", "immich"],
            stdout=subprocess.PIPE, stderr=errors)
        try:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0) as compressed:
                shutil.copyfileobj(process.stdout, compressed, length=1024**2)
            process.stdout.close()
            code = process.wait()
            if code:
                raise RuntimeError("pg_dump failed; private stderr file: " + error_file.name)
            raw.flush()
            os.fsync(raw.fileno())
        except Exception:
            process.kill()
            process.wait()
            raise
    inspect(partial)
    os.link(partial, target)
    partial.unlink()
    return target

def remote(action, path, digest, size, stream=None):
    command = " ".join(shlex.quote(x) for x in [RECEIVER, action, path.name, digest, str(size)])
    result = subprocess.run(SSH + [command], stdin=stream, capture_output=True, timeout=1800)
    if result.returncode:
        raise RuntimeError("Odroid verification/copy failed: " + result.stderr.decode(errors="replace")[-700:].strip())
    return json.loads(result.stdout)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", action="store_true", help="create and verify a manual pg_dump before copying")
    args = parser.parse_args()
    os.umask(0o077)
    subprocess.run([
        "/usr/bin/python3", "/home/ultra/.local/libexec/family-photos-storage-guard.py",
        str(BASE), str(SOURCE), str(OPS)
    ], check=True, capture_output=True, text=True, timeout=15)
    OPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    previous = json.loads(STATUS.read_text()) if STATUS.exists() else {}
    state = {"ok": False, "last_attempt_at": now(), "last_success_at": previous.get("last_success_at"),
             "source": str(SOURCE), "destination": "odroidn2:/var/backups/family-photos",
             "copied": [], "verified_existing": [], "auto_delete": False}
    with (OPS / "backup-copy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            if SOURCE.is_symlink() or not SOURCE.is_dir():
                raise RuntimeError("database backup source must be an existing real directory")
            # Automatic Immich dumps may be root-owned and readable by this
            # operator; a private parent directory blocks access by other users.
            SOURCE.chmod(0o700)
            created = snapshot() if args.snapshot else None
            files = [p for p in sorted(SOURCE.glob("*.sql.gz")) if p.is_file() and not p.is_symlink()
                     and re.fullmatch(r"[A-Za-z0-9._-]+\.sql\.gz", p.name)
                     and (p == created or time.time() - p.stat().st_mtime >= 120)]
            if not files:
                raise RuntimeError("no completed SQL gzip backup found")
            latest = max(files, key=lambda p:p.stat().st_mtime)
            if time.time() - latest.stat().st_mtime > 30 * 3600:
                raise RuntimeError("newest database backup is older than 30 hours")
            state["latest_backup"] = latest.name
            state["latest_backup_mtime"] = datetime.datetime.fromtimestamp(latest.stat().st_mtime, datetime.timezone.utc).isoformat()
            for path in files:
                before = path.stat()
                digest, size, tables = inspect(path)
                after = path.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise RuntimeError("backup changed during validation: " + path.name)
                sidecar = SOURCE / (path.name + ".sha256")
                expected = digest + "  " + path.name + "\n"
                if sidecar.exists():
                    if sidecar.read_text() != expected:
                        raise RuntimeError("local checksum sidecar differs: " + path.name)
                else:
                    with sidecar.open("x") as stream:
                        stream.write(expected)
                result = remote("status", path, digest, size)
                if result["status"] == "new":
                    with path.open("rb") as stream:
                        result = remote("receive", path, digest, size, stream)
                    state["copied"].append(path.name)
                else:
                    state["verified_existing"].append(path.name)
                if result.get("sha256") != digest or result.get("tables") != tables:
                    raise RuntimeError("remote validation differs: " + path.name)
            state.update(ok=True, last_success_at=now())
            save_status(state)
            print(json.dumps(state))
        except Exception as error:
            state["error"] = str(error)
            save_status(state)
            print(json.dumps(state))
            raise SystemExit(1)

if __name__ == "__main__":
    main()
