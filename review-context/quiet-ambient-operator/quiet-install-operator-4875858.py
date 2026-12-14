#!/usr/bin/env python3
"""One quiet Odroid release with a separately pinned, reviewed release manifest.

Prepared for manual execution through ssh -t. This runner never powers devices,
starts Kodi, reloads HA, changes credentials, or writes runtime files itself.
"""
from pathlib import Path
import argparse
import datetime
import hashlib
import json
import os
import re
import socket
import signal
import stat
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

RUNTIME_HOME = Path("/home/ultra")
AMBIENT = RUNTIME_HOME / ".local/state/ambient-release-4875858-20261206-b6ckfpg1"
YOUTUBE = RUNTIME_HOME / ".local/state/youtube-search-reviewed-D-20261206-z86ziq9g"
HEAD = "4875858e06c70b2c5969b9b6252ae8b8014ed167"
YOUTUBE_HELPER_SHA = "a9143e9b7c78c8132b78c849983c71d4b034127c1b95f5b3d77975924385ff12"
YOUTUBE_SPEC_SHA = "409c56e90aa5b354b3a95fa5a8be399f3b8a53e8986604184778f482dda6b299"
YOUTUBE_ZIP_SHA = "b77a4cb4dbb3eaa1d09b60e9dbf71345f763f3ef8ad6430553ba25abfa3998bd"
AMBIENT_HELPER = AMBIENT / "deploy-reviewed-ambient.py"
AMBIENT_PLAN = AMBIENT / "install-plan.final.json"
YOUTUBE_HELPER = YOUTUBE / "activate_search_sections.py"
YOUTUBE_SPEC = YOUTUBE / "activation-manifest.json"
YOUTUBE_ZIP = YOUTUBE / "plugin.video.youtube-7.4.4-local-repair-20261206.zip"
BRIDGE = "ha-host-actions.service"
CONFIG = RUNTIME_HOME / ".config/ha-host-actions"
context = {"phase": "preflight", "bridge_stop_requested": False,
           "ambient_backup": None, "youtube_backup": None, "youtube_log": None}


log_stream = None
log_path = None
started_at = time.monotonic()


def emit(message):
    text = str(message)
    print(text, flush=True)
    record = {"at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "elapsed_seconds": round(time.monotonic() - started_at, 3),
              "phase": context["phase"], "message": text}
    log_stream.write(json.dumps(record, sort_keys=True) + "\n")
    log_stream.flush()
    os.fsync(log_stream.fileno())


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def checked_file(path, digest):
    context["action"] = "verify file " + str(path)
    require(re.fullmatch(r"[0-9a-f]{64}", digest) is not None,
            "Final release is not bound: " + path.name)
    metadata = path.lstat()
    require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == 1000,
            "Unexpected file type/owner: " + str(path))
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, "SHA mismatch: " + str(path))
    emit("SHA verified: " + str(path) + " " + digest)
    return data


def unit(name):
    context["action"] = "systemctl show " + name
    result = subprocess.run(
        ["/usr/bin/systemctl", "show", name,
         "--property=LoadState,ActiveState,MainPID"],
        check=True, capture_output=True, text=True, timeout=5)
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_api(url, token_path, header, prefix=""):
    context["action"] = "GET " + url
    metadata = token_path.lstat()
    require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == 1000
            and stat.S_IMODE(metadata.st_mode) == 0o600, "Existing API token is not private")
    token = token_path.read_text().strip()
    require(0 < len(token) <= 4096 and "\r" not in token and "\n" not in token,
            "Existing API token is invalid")
    request = Request(url, headers={header: prefix + token})
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=3) as response:
        data = response.read(65537)
    require(len(data) <= 65536, "API response exceeds the bounded snapshot")
    return json.loads(data)


def bridge_off():
    status = read_api("http://172.20.0.1:8787/kodi/status", CONFIG / "token", "X-HA-Host-Token")
    require(status.get("ok") is True and status.get("state") == "off"
            and status.get("process_present") is False
            and status.get("active_state") in {"inactive", "failed"},
            "Native bridge Kodi power status is not OFF")


def require_bridge_pid(expected_pid):
    bridge = unit(BRIDGE)
    require(bridge.get("LoadState") == "loaded" and bridge.get("ActiveState") == "active"
            and bridge.get("MainPID") == expected_pid,
            "Bridge stopped or restarted during HTTP readiness")


def wait_bridge(baseline, expected_pid):
    """Type=simple becomes active before the HTTP listener is ready."""
    deadline = time.monotonic() + 10
    while True:
        require_bridge_pid(expected_pid)
        quiet(baseline)
        require(time.monotonic() < deadline, "Bridge HTTP readiness deadline expired")
        try:
            bridge_off()
            require_bridge_pid(expected_pid)
            return
        except HTTPError:
            raise  # An authenticated HTTP error is not a missing startup listener.
        except (URLError, TimeoutError):
            remaining = deadline - time.monotonic()
            require(remaining > 0, "Bridge HTTP readiness deadline expired")
            emit("Waiting for bridge HTTP listener; service and OFF intent unchanged")
            time.sleep(min(0.2, remaining))


def quiet(expected_snapshot=None, *, bridge_available=False):
    """Fresh native process, durable no-owner and supported HA read-only checks."""
    kodi = unit("kodi.service")
    require(kodi.get("LoadState") == "loaded" and kodi.get("MainPID") == "0"
            and kodi.get("ActiveState") in {"inactive", "failed"}, "Kodi is not inactive")
    process = subprocess.run(["pgrep", "-u", "1000", "-x", "kodi.bin"],
                             capture_output=True, text=True, timeout=3)
    require(process.returncode == 1 and not process.stdout and not process.stderr,
            "Kodi process exists or process check failed")
    context["action"] = "read media ownership records"
    owner = CONFIG / "fireplace-owner.json"
    require(not owner.exists() and not owner.is_symlink(), "Fireplace owner is present")
    intent_path = CONFIG / "media-intent.json"
    intent_digest = None
    if intent_path.exists() or intent_path.is_symlink():
        metadata = intent_path.lstat()
        require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == 1000,
                "Media intent is not a regular owner file")
        raw_intent = intent_path.read_bytes()
        intent_digest = hashlib.sha256(raw_intent).hexdigest()
        intent = json.loads(raw_intent)
        deliveries = intent.get("deliveries")
        require(intent.get("owner") == "none" and intent.get("phase") == "cancelled"
                and isinstance(deliveries, list)
                and all(isinstance(row, dict) and row.get("phase") in {"stopped", "ended"}
                        for row in deliveries), "Media admission or delivery remains owned")
    if bridge_available:
        bridge_off()
    projector = read_api("http://127.0.0.1:8123/api/states/media_player.projector",
                         CONFIG / "ha-token", "Authorization", "Bearer ")
    attributes = projector.get("attributes", {})
    revision = attributes.get("power_intent_revision")
    required = {"last_power_intent", "power_intent_revision", "power_sync_target", "power_sync_error"}
    require(required.issubset(attributes)
            and projector.get("entity_id") == "media_player.projector"
            and projector.get("state") == "off"
            and (attributes["last_power_intent"] is False or attributes["last_power_intent"] is None)
            and attributes.get("power_sync_target") is None
            and attributes.get("power_sync_error") is None
            and isinstance(revision, str) and 0 < len(revision) <= 80,
            "Projector OFF intent is not settled")
    current_snapshot = (revision, intent_digest)
    require(expected_snapshot is None or current_snapshot == expected_snapshot,
            "Human power or durable media intent changed; leave this operation for recovery")
    emit(json.dumps({"guard": "quiet", "projector": "off", "kodi": "off", "owner": "none",
                     "last_power_intent": attributes["last_power_intent"],
                     "media_intent_sha256": intent_digest,
                     "revision_sha256": hashlib.sha256(revision.encode()).hexdigest()}, sort_keys=True))
    return current_snapshot


def remember_helper_event(label, line):
    if label != "youtube-apply":
        return
    try:
        event = json.loads(line)
    except ValueError:
        return
    if not isinstance(event, dict):
        return
    if event.get("stage") == "start":
        context["youtube_log"] = event.get("log")
    if event.get("stage") in {"prepared", "applied"}:
        context["youtube_backup"] = event.get("backup")


def helper(label, command):
    """Finish the existing helper before any recovery handoff; never launch twice."""
    context["action"] = label
    emit(label + " started")
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, errors="replace")
    try:
        for line in process.stdout:
            remember_helper_event(label, line)
            emit(label + ": " + line.rstrip())
        code = process.wait()
    except BaseException:
        # Ctrl-C also reaches the existing child. Let its own transaction finish or
        # roll back. A logging error likewise must not abandon a live file writer.
        previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            tail, _ = process.communicate()
            for line in (tail or "").splitlines():
                remember_helper_event(label, line)
            context["settled_helper"] = {"label": label, "return_code": process.wait()}
        finally:
            process.wait()
            signal.signal(signal.SIGINT, previous)
        raise
    emit(label + " return_code=" + str(code))
    if code:
        raise subprocess.CalledProcessError(code, label)


def safe_error(error):
    details = {"type": type(error).__name__, "action": context.get("action")}
    if isinstance(error, RuntimeError):
        details["reason"] = str(error)
    elif isinstance(error, HTTPError):
        details["http_status"] = error.code
    elif isinstance(error, URLError):
        details.update(reason_type=type(error.reason).__name__, errno=getattr(error.reason, "errno", None))
    elif isinstance(error, subprocess.CalledProcessError):
        details.update(command=error.cmd, return_code=error.returncode)
        if error.stderr:
            details["diagnostic"] = str(error.stderr)[-1600:]
    elif isinstance(error, OSError):
        details.update(errno=error.errno, filename=error.filename)
    elif isinstance(error, json.JSONDecodeError):
        details.update(line=error.lineno, column=error.colno)
    return details


def main(args):
    require(os.getuid() == os.geteuid() == os.getgid() == os.getegid() == 1000
            and socket.gethostname() == "odroidn2", "Run as ultra on odroidn2, never as root")
    require(sys.stdin.isatty(), "Use ssh -t for the native sudo password prompt")
    pins = json.loads(checked_file(args.release_pins, args.release_pins_sha256))
    require(pins.get("schema") == "quiet-ambient-release-pins/v1"
            and pins.get("state") == "reviewed-green-ci" and pins.get("commit") == HEAD
            and pins.get("artifact_sha256") == "f8a1847bdc4221a5e1d00f514b6c5cecaa7424f947a761ad7f873ba9c011f58a",
            "Release pin manifest is not finalized")
    checked_file(Path(__file__).absolute(), pins["operator_sha256"])
    checked_file(AMBIENT_HELPER, pins["ambient_helper_sha256"])
    plan = json.loads(checked_file(AMBIENT_PLAN, pins["ambient_plan_sha256"]))
    require(plan.get("state") == "reviewed-green-ci" and plan.get("commit") == HEAD
            and plan.get("host") == "odroidn2"
            and isinstance(plan.get("ci_receipts"), list) and len(plan["ci_receipts"]) >= 3,
            "Ambient release plan is not finalized")
    checked_file(YOUTUBE_HELPER, YOUTUBE_HELPER_SHA)
    checked_file(YOUTUBE_SPEC, YOUTUBE_SPEC_SHA)
    checked_file(YOUTUBE_ZIP, YOUTUBE_ZIP_SHA)
    a = ["python3", str(AMBIENT_HELPER)]
    a_inputs = ["--home", str(RUNTIME_HOME), "--manifest", str(AMBIENT_PLAN),
                "--bundle", str(AMBIENT / "install-files")]
    b = ["python3", str(YOUTUBE_HELPER)]
    b_inputs = ["--spec", str(YOUTUBE_SPEC), "--spec-sha256", YOUTUBE_SPEC_SHA]
    helper("ambient-verify", a + ["verify"] + a_inputs)
    helper("youtube-check", b + ["check"] + b_inputs + ["--archive", str(YOUTUBE_ZIP)])
    bridge = unit(BRIDGE)
    require(bridge.get("LoadState") == "loaded" and bridge.get("ActiveState") == "active"
            and int(bridge.get("MainPID", "0")) > 0, "Bridge is not active; use the recovery handoff")
    baseline = quiet(bridge_available=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = AMBIENT / ("backup-ambient-" + stamp + "-" + str(os.getpid()))
    require(not backup.exists() and not backup.is_symlink(), "Backup path already exists")
    context["ambient_backup"] = str(backup)
    emit("Preflight passed. sudo may request your password; no device will be powered on.")
    emit("Ambient backup: " + str(backup))
    context.update(phase="authorizing-service-control", action="sudo -v")
    subprocess.run(["sudo", "-v"], check=True)
    quiet(baseline, bridge_available=True)  # No human prompt may follow this guard.
    context.update(phase="stopping-bridge", action="sudo -n systemctl stop " + BRIDGE,
                   bridge_stop_requested=True)
    subprocess.run(["sudo", "-n", "/usr/bin/systemctl", "stop", BRIDGE],
                   check=True, capture_output=True, text=True)
    stopped = unit(BRIDGE)
    require(stopped.get("ActiveState") == "inactive" and stopped.get("MainPID") == "0",
            "Bridge stop is not confirmed")
    quiet(baseline)  # Recheck after any delay at the manual sudo prompt, before writes.
    context["phase"] = "installing-ambient"
    helper("ambient-install", a + ["install"] + a_inputs + ["--backup", str(backup)])
    context["phase"] = "installing-youtube"
    quiet(baseline)
    helper("youtube-apply", b + ["apply"] + b_inputs + ["--archive", str(YOUTUBE_ZIP)])
    require(context["youtube_backup"], "YouTube backup receipt missing; use its exact private log")
    context["phase"] = "full-readback"
    for row in plan["rows"]:
        target = RUNTIME_HOME / row["target_relative_to_home"]
        checked_file(target, row["candidate_sha256"])
        metadata = target.lstat()
        require(metadata.st_gid == 1000 and stat.S_IMODE(metadata.st_mode) == int(row["mode"], 8),
                "Installed metadata mismatch: " + str(target))
    helper("youtube-verify-after", b + ["verify-after"] + b_inputs)
    quiet(baseline)
    stopped = unit(BRIDGE)
    require(stopped.get("ActiveState") == "inactive" and stopped.get("MainPID") == "0",
            "Bridge is no longer inactive")
    context.update(phase="starting-bridge", action="sudo -n systemctl start " + BRIDGE)
    subprocess.run(["sudo", "-n", "/usr/bin/systemctl", "start", BRIDGE],
                   check=True, capture_output=True, text=True)
    bridge = unit(BRIDGE)
    require(bridge.get("ActiveState") == "active" and int(bridge.get("MainPID", "0")) > 0,
            "Bridge start is not confirmed")
    wait_bridge(baseline, bridge["MainPID"])
    quiet(baseline, bridge_available=True)
    require_bridge_pid(bridge["MainPID"])
    context["phase"] = "complete"
    emit("Quiet installation complete: all source postimages verified; bridge active; devices still OFF.")
    emit(json.dumps(context, sort_keys=True))
    emit("HA package reload/config API updates and live acceptance remain with the coordinator.")
    emit("SUCCESS log: " + str(log_path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-pins", required=True, type=Path)
    parser.add_argument("--release-pins-sha256", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        descriptor, log_path = tempfile.mkstemp(prefix="ambient-release-operator-", suffix=".log", dir="/tmp")
        log_stream = os.fdopen(descriptor, "w", encoding="utf-8")
        emit("START log: " + str(log_path))
        main(args)
    except BaseException as error:
        code = error.returncode if isinstance(error, subprocess.CalledProcessError) else 130 if isinstance(error, KeyboardInterrupt) else 1
        code = code if code >= 0 else 128 - code
        context["exit_code"] = code
        lines = [
            "STOPPED: " + json.dumps(safe_error(error), sort_keys=True),
            json.dumps(context, sort_keys=True),
            "ERROR log: " + str(log_path),
            "No automatic restart or rollback is attempted. If stop was requested, leave the bridge "
            "for the coordinator to inspect. Preserve exact backup paths and the YouTube private log "
            "printed above; do not choose the newest backup or rerun this installer.",
        ]
        for line in lines:
            print(line, file=sys.stderr, flush=True)
        if log_stream is not None:
            try:
                record = {"at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                          "elapsed_seconds": round(time.monotonic() - started_at, 3),
                          "phase": context["phase"], "return_code": code, "messages": lines}
                log_stream.write(json.dumps(record, sort_keys=True) + "\n")
                log_stream.flush()
                os.fsync(log_stream.fileno())
            except OSError:
                pass
        raise SystemExit(code)
    finally:
        if log_stream is not None:
            log_stream.close()
