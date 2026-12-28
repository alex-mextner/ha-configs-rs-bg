# Copyright (C) 2026 alex-mextner
"""Run real hosted contracts and package their exact source/mode dependency closure."""

from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import importlib.metadata
import io
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import unittest
import zipfile
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
HA_VERSION = "2026.9.3"
HOST_PYTHON = "3.13.5"
WHEEL = "websocket_client-1.8.0-py3-none-any.whl"
WHEEL_SHA256 = "17b44cc997f5c498e809b22cdf2d9c7a9e71c02c8cc2b6c56e7c2d1239bfa526"
WHEEL_URL = (
    "https://files.pythonhosted.org/packages/5a/84/44687a29792a70e111c5c477230a72c4b957d88d16141199bf9acb7537a3/"
    + WHEEL
)
UPSTREAM_REPOSITORY = "giaur500/plugin.video.ytdlpcast"
UPSTREAM_COMMIT = "d35a41e1f665570a7a8a2638377e391a476bd276"
SMARTTUBE_REPOSITORY = "primez-x/plugin.video.smarttube"
SMARTTUBE_COMMIT = "97520cdb1c37ad78a3c3346b867bfed68c12de2a"
SMARTTUBE_LICENSE = "LICENSES/GPL-2.0-only"
SMARTTUBE_LICENSE_SHA256 = (
    "39db8f9acf036595a2566ea3fe560bc7bd65d8749f088e0f4a4ef2f8a6cb4b34"
)
MAX_DEPENDENCY_BYTES = 1024 * 1024
MAX_SOURCE_BYTES = 128 * 1024
MIN_LICENSE_BYTES = 100
HOST_MODULES = (
    "ha-host-actions.py",
    "ha_host_bundle.py",
    "ha_host_ambient_media.py",
    "ha_host_dnsmasq.py",
    "ha_host_audit.py",
    "ha_host_media.py",
    "ha_host_http.py",
    "ha_host_fireplace.py",
    "ha_host_media_intent.py",
    "ha_host_airplay.py",
    "ha_host_airplay_intent.py",
    "ha_kodi_fireplace.py",
    "ha_kodi_fireplace_rotation.py",
    "ha_kodi_fireplace_policy.py",
    "ha_kodi_fireplace_readiness.py",
    "ha_kodi_fireplace_events.py",
    "ha_kodi_youtube_manifest.py",
    "ha_kodi_youtube_resolve.py",
    "kodi_fireplaces.json",
    "ha_youtube_cast.py",
    "ha_youtube_cast_backend.py",
    "ha_youtube_cast_bridge.py",
    "ha_youtube_cast_host.py",
    "ha_youtube_cast_installation.py",
    "ha_youtube_cast_installation.json",
    "ha_youtube_cast_power.py",
    "ha_youtube_cast_websocket.py",
    "ha_youtube_cast_prepare.py",
    "ha_youtube_cast_runtime.py",
    "ha_youtube_cast_service.py",
    "ha_youtube_cast_upstream.py",
    "ha_youtube_cast_upstream.json",
    "ha-host-actions.service",
    "ha-youtube-cast.service",
)
EXTRA_SOURCE = {
    "LICENSE",
    "requirements/kodi-phone-host.txt",
    "packages/living_room_fireplace.yaml",
    "packages/ambient_media.yaml",
    "scripts/ha/morskie_svinki_na_proektore.json",
    "tests/fireplace_media/fixtures/guinea-pig-playback-before.json",
    "scripts/host/guinea_pig_discover.py",
    "docs/kodi-phone-casting.md",
    "docs/kodi-phone-favourite.json",
    "scripts/ci/phone_runtime_artifact.py",
    ".github/workflows/kodi-phone-artifact.yml",
}
SOURCE_PREFIXES = (
    "scripts/host/kodi/plugin.video.hayoutube/",
    "scripts/host/kodi/service.ha.fireplace/",
    "custom_components/ekf_appliances/",
    "tests/kodi_fireplace/",
    "tests/kodi_fireplace_ha/",
)
REQUIRED_MODULES = {
    "host": {
        "test_phone_isolated_runtime",
        "test_phone_isolated_dependency",
        "test_phone_real_fireplace",
        "test_phone_cast_upstream",
        "test_airplay_coordinator",
        "test_airplay_bridge",
        "test_phone_http",
        "test_phone_artifact_gate",
    },
    "ha": {"test_phone_power_contract", "test_living_room_fireplace"},
}
MIN_TESTS = {"host": 500, "ha": 20}


def require(condition: Any, message: str) -> None:
    """Reject an unmet artifact contract with a fixed diagnostic."""
    if not condition:
        raise RuntimeError(message)


def json_bytes(value: Any) -> bytes:
    """Serialize evidence deterministically for byte and digest comparison."""
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()


def sha256(payload: bytes) -> str:
    """Identify exact source, dependency, and artifact payload bytes."""
    return hashlib.sha256(payload).hexdigest()


def git(*arguments: str) -> bytes:
    """Inspect the checked out commit without executing shell text."""
    executable = shutil.which("git")
    require(executable, "git_missing")
    return subprocess.check_output([executable, *arguments], cwd=ROOT)  # noqa: S603 - fixed git inspection commands, never a shell.


def hosted_context() -> tuple[str, str]:
    """Require the actual hosted runner and the requested exact checkout."""
    require(os.environ.get("GITHUB_ACTIONS") == "true", "genuine_hosted_ci_required")
    require(
        os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
        "hosted_runner_required",
    )
    head = git("rev-parse", "HEAD").decode().strip()
    require(head == os.environ.get("PHONE_SOURCE_SHA"), "checkout_commit_mismatch")
    return os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]


def source_manifest() -> dict[str, Any]:
    """Bind every tracked source byte and its actual filesystem mode before testing."""
    git("diff", "HEAD", "--exit-code", "--quiet")
    files = []
    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        header, raw_path = record.split(b"\t", 1)
        mode, blob, stage = header.decode().split()
        require(stage == "0", "unmerged_source_index")
        relative = raw_path.decode()
        path = ROOT / relative
        if mode == "160000":
            digest = sha256(blob.encode())
        elif mode == "120000":
            require(path.is_symlink(), "source_symlink_mode_drift")
            digest = sha256(os.readlink(path).encode())  # noqa: PTH115 - preserve the exact unnormalized symlink target bytes.
        else:
            expected_mode = {"100644": 0o644, "100755": 0o755}.get(mode)
            metadata = path.lstat()
            require(
                stat.S_ISREG(metadata.st_mode)
                and stat.S_IMODE(metadata.st_mode) == expected_mode,
                "source_file_mode_drift:" + relative,
            )
            digest = sha256(path.read_bytes())
        files.append(
            {"path": relative, "mode": mode, "git_blob": blob, "sha256": digest}
        )
    return {
        "schema": "phone-source-manifest/v1",
        "head": git("rev-parse", "HEAD").decode().strip(),
        "tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
        "files": files,
    }


def test_ids(suite: unittest.TestSuite) -> list[str]:
    """Record every discovered test identity before the runner consumes it."""
    result = []
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            result.extend(test_ids(item))
        else:
            result.append(item.id())
    return result


def runtime_versions(kind: str) -> dict[str, str]:
    """Check real installed versions before the relevant tests execute."""
    version = platform.python_version()
    if kind == "host":
        require(version == HOST_PYTHON, "wrong_host_python")
        return {"python": version}
    require(version.startswith("3.14."), "wrong_native_ha_python")
    actual_ha = importlib.metadata.version("homeassistant")
    require(actual_ha == HA_VERSION, "wrong_native_homeassistant")
    return {"python": version, "homeassistant": actual_ha}


def receipt(kind: str, destination: Path) -> None:
    """Run the real unittest loader and runner; record their observed counts."""
    run_id, attempt = hosted_context()
    versions = runtime_versions(kind)
    destination.mkdir(parents=True, exist_ok=True)
    before = source_manifest()
    started = datetime.now(UTC).isoformat()
    timer = time.monotonic()
    directory = "tests/kodi_fireplace" if kind == "host" else "tests/kodi_fireplace_ha"
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / directory), pattern="test_*.py"
    )
    identities = test_ids(suite)
    modules = dict(
        sorted(Counter(name.split(".", 1)[0] for name in identities).items())
    )
    require(
        REQUIRED_MODULES[kind] <= modules.keys(), "required_contract_module_missing"
    )
    require(len(identities) >= MIN_TESTS[kind], "incomplete_contract_discovery")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    after = source_manifest()
    unchanged = before == after
    value = {
        "schema": "phone-ci-receipt/v1",
        "kind": kind,
        "head": before["head"],
        "tree": before["tree"],
        "source_manifest_sha256": sha256(json_bytes(before)),
        "run_id": run_id,
        "run_attempt": attempt,
        "versions": versions,
        "tests": result.testsRun,
        "discovered": len(identities),
        "modules": modules,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skips": len(result.skipped),
        "success": result.wasSuccessful() and not result.skipped and unchanged,
        "source_unchanged": unchanged,
        "started_at": started,
        "finished_at": datetime.now(UTC).isoformat(),
        "seconds": round(time.monotonic() - timer, 3),
    }
    (destination / (kind + "-source-manifest.json")).write_bytes(json_bytes(before))
    (destination / (kind + "-receipt.json")).write_bytes(json_bytes(value))
    sys.stdout.write(
        json.dumps(
            {
                key: value[key]
                for key in (
                    "kind",
                    "head",
                    "tests",
                    "failures",
                    "errors",
                    "skips",
                    "success",
                )
            }
        )
        + "\n"
    )
    require(
        value["success"] and result.testsRun == len(identities),
        "actual_contract_failed",
    )


def validate_receipt(
    value: dict[str, Any], kind: str, manifest: dict[str, Any], context: tuple[str, str]
) -> None:
    """Require actual same-run host and native-HA success for this source and modes."""
    expected = {
        "schema": "phone-ci-receipt/v1",
        "kind": kind,
        "head": manifest["head"],
        "tree": manifest["tree"],
        "source_manifest_sha256": sha256(json_bytes(manifest)),
        "run_id": context[0],
        "run_attempt": context[1],
        "success": True,
        "source_unchanged": True,
        "failures": 0,
        "errors": 0,
        "skips": 0,
    }
    require(
        all(
            type(value.get(key)) is type(item) and value.get(key) == item
            for key, item in expected.items()
        ),
        "receipt_source_or_result_mismatch",
    )
    count, modules = value.get("tests"), value.get("modules")
    require(
        type(count) is int
        and count >= MIN_TESTS[kind]
        and value.get("discovered") == count,
        "receipt_test_count_invalid",
    )
    require(
        isinstance(modules, dict) and REQUIRED_MODULES[kind] <= modules.keys(),
        "receipt_module_missing",
    )
    require(
        all(type(number) is int and number > 0 for number in modules.values())
        and sum(modules.values()) == count,
        "receipt_module_count_invalid",
    )
    versions = value.get("versions", {})
    if kind == "host":
        require(versions.get("python") == HOST_PYTHON, "receipt_host_python_mismatch")
    else:
        require(
            versions.get("python", "").startswith("3.14.")
            and versions.get("homeassistant") == HA_VERSION,
            "receipt_native_ha_mismatch",
        )


def fetch(url: str, expected: str, maximum: int) -> bytes:
    """Download a bounded immutable dependency and require its exact digest."""
    require(urlsplit(url).scheme == "https", "dependency_scheme_invalid")
    with urlopen(url, timeout=20) as response:  # noqa: S310, RUF100 - exact HTTPS source plus mandatory reviewed SHA-256 and byte cap.
        require(
            urlsplit(response.url).hostname
            in {"raw.githubusercontent.com", "files.pythonhosted.org"},
            "dependency_redirect_invalid",
        )
        payload = response.read(maximum + 1)
    require(
        len(payload) <= maximum and sha256(payload) == expected,
        "dependency_digest_mismatch",
    )
    return payload


def literal(path: Path, name: str) -> Any:
    """Read a reviewed dependency constant without executing source code."""
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name
            for target in node.targets
        ):
            return ast.literal_eval(node.value)
    message = "dependency_constant_missing"
    raise RuntimeError(message)


def dependencies() -> tuple[dict[str, tuple[bytes, int]], list[dict[str, Any]]]:
    """Fetch unchanged licensed dependencies only after both genuine jobs pass."""
    host = ROOT / "scripts/host"
    require(
        literal(host / "ha_youtube_cast_websocket.py", "WHEEL_SHA256") == WHEEL_SHA256,
        "wheel_source_contract_mismatch",
    )
    files = {
        "source/scripts/host/" + WHEEL: (
            fetch(WHEEL_URL, WHEEL_SHA256, MAX_DEPENDENCY_BYTES),
            0o644,
        )
    }
    with zipfile.ZipFile(io.BytesIO(files["source/scripts/host/" + WHEEL][0])) as wheel:
        license_paths = [
            name for name in wheel.namelist() if name.endswith(".dist-info/LICENSE")
        ]
        require(
            len(license_paths) == 1
            and len(wheel.read(license_paths[0])) > MIN_LICENSE_BYTES,
            "wheel_license_missing",
        )
    receipts = [
        {
            "name": "websocket-client",
            "version": "1.8.0",
            "url": WHEEL_URL,
            "sha256": WHEEL_SHA256,
            "license_location": license_paths[0],
        }
    ]
    upstream = json.loads((host / "ha_youtube_cast_upstream.json").read_text())
    require(
        upstream["repository"] == UPSTREAM_REPOSITORY
        and upstream["commit"] == UPSTREAM_COMMIT
        and upstream["license"] == "MIT",
        "receiver_dependency_changed",
    )
    expected_paths = {"LICENSE.txt"} | {
        "resources/lib/" + name + ".py"
        for name in (
            "diag",
            "fileutil",
            "httpserve",
            "cast_protocol",
            "cast_lounge",
            "cast_receiver",
            "cast_discovery",
        )
    }
    require(
        set(upstream["files"]) == expected_paths, "receiver_dependency_paths_changed"
    )
    for relative, expected in upstream["files"].items():
        url = f"https://raw.githubusercontent.com/{UPSTREAM_REPOSITORY}/{UPSTREAM_COMMIT}/{relative}"
        files["dependencies/ytdlpcast/" + relative] = (
            fetch(url, expected, MAX_SOURCE_BYTES),
            0o644,
        )
    receipts.append(upstream)
    provider = literal(host / "ha_kodi_youtube_resolve.py", "SMARTTUBE_FILES")
    require(
        set(provider) == {"innertube.py", "dash.py"},
        "provider_dependency_paths_changed",
    )
    for name, expected in provider.items():
        require(
            name in {"innertube.py", "dash.py"}, "provider_dependency_paths_changed"
        )
        relative = "resources/lib/" + name
        url = f"https://raw.githubusercontent.com/{SMARTTUBE_REPOSITORY}/{SMARTTUBE_COMMIT}/{relative}"
        files["dependencies/smarttube/" + relative] = (
            fetch(url, expected, MAX_SOURCE_BYTES),
            0o644,
        )
    license_url = f"https://raw.githubusercontent.com/{SMARTTUBE_REPOSITORY}/{SMARTTUBE_COMMIT}/{SMARTTUBE_LICENSE}"
    files["dependencies/smarttube/" + SMARTTUBE_LICENSE] = (
        fetch(license_url, SMARTTUBE_LICENSE_SHA256, MAX_SOURCE_BYTES),
        0o644,
    )
    receipts.append(
        {
            "repository": SMARTTUBE_REPOSITORY,
            "commit": SMARTTUBE_COMMIT,
            "license": "GPL-2.0-only",
            "files": {**provider, SMARTTUBE_LICENSE: SMARTTUBE_LICENSE_SHA256},
        }
    )
    return files, receipts


def selected_source(manifest: dict[str, Any]) -> dict[str, tuple[bytes, int]]:
    """Collect the complete runtime closure with its canonical source modes."""
    exact = EXTRA_SOURCE | {"scripts/host/" + name for name in HOST_MODULES}
    rows = {row["path"]: row for row in manifest["files"]}
    require(exact <= rows.keys(), "runtime_closure_source_missing")
    result = {}
    for path, row in rows.items():
        if path not in exact and not path.startswith(SOURCE_PREFIXES):
            continue
        require(
            row["mode"] in {"100644", "100755"}, "runtime_closure_symlink_forbidden"
        )
        payload = (ROOT / path).read_bytes()
        require(sha256(payload) == row["sha256"], "runtime_source_changed")
        result["source/" + path] = (
            payload,
            0o755 if row["mode"] == "100755" else 0o644,
        )
    return result


def archive(path: Path, files: dict[str, tuple[bytes, int]]) -> None:
    """Write deterministic members and verify the finished archive."""
    with (
        path.open("wb") as output,
        gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode="w") as bundle,
    ):
        for name, (payload, mode) in sorted(files.items()):
            require(
                not name.startswith("/") and ".." not in Path(name).parts,
                "artifact_path_invalid",
            )
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(payload), mode, 0
            bundle.addfile(info, io.BytesIO(payload))
    verify_archive(path, files)


def verify_archive(path: Path, files: dict[str, tuple[bytes, int]]) -> None:
    """Reject any extra member, changed payload, or installation mode drift."""
    with tarfile.open(path, "r:gz") as bundle:
        members = bundle.getmembers()
        require(
            len(members) == len(files)
            and {item.name for item in members} == files.keys(),
            "artifact_member_mismatch",
        )
        for item in members:
            expected, mode = files[item.name]
            require(
                item.isfile()
                and item.mode == mode
                and bundle.extractfile(item).read() == expected,
                "artifact_byte_or_mode_mismatch",
            )


def probe_packaged(files: dict[str, tuple[bytes, int]]) -> None:
    """Import the actual archive closure under -I/-S, with no fixture search path."""
    source = ROOT / "tests/kodi_fireplace/test_phone_isolated_runtime.py"
    namespace: dict[str, Any] = {
        "__file__": str(source),
        "__name__": "packaged_probe_definition",
    }
    exec(compile(source.read_bytes(), str(source), "exec"), namespace)  # noqa: S102 - reviewed test probe from the exact bound source tree.
    with tempfile.TemporaryDirectory(prefix="phone-packaged-closure-") as directory:
        root = Path(directory)
        for name, (payload, mode) in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
            path.chmod(mode)
        home = root / "private-home"
        home.mkdir()
        for entry in (
            "ha-host-actions.py",
            "ha_youtube_cast_service.py",
            "ha_youtube_cast_prepare.py",
        ):
            subprocess.run(  # noqa: S603 - exact interpreter and reviewed isolated probe
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-c",
                    namespace["PROBE"],
                    str(root / "source/scripts/host" / entry),
                    str(home),
                ],
                cwd=home,
                env={"PATH": os.defpath, "LANG": "C.UTF-8"},
                capture_output=True,
                text=True,
                timeout=20,
                check=True,
            )


def package(evidence: Path, destination: Path) -> None:
    """Bind both genuine receipts to one self-contained runtime archive."""
    context = hosted_context()
    require(platform.python_version() == HOST_PYTHON, "wrong_packaging_python")
    manifest = source_manifest()
    files = selected_source(manifest)
    for kind in ("host", "ha"):
        receipt_path = evidence / kind / (kind + "-receipt.json")
        source_path = evidence / kind / (kind + "-source-manifest.json")
        value = json.loads(receipt_path.read_bytes())
        require(
            source_path.read_bytes() == json_bytes(manifest),
            "downloaded_source_manifest_mismatch",
        )
        validate_receipt(value, kind, manifest, context)
        files["evidence/" + kind + "-receipt.json"] = (receipt_path.read_bytes(), 0o644)
    dependencies_files, dependency_receipts = dependencies()
    files.update(dependencies_files)
    files["evidence/source-manifest.json"] = (json_bytes(manifest), 0o644)
    files["evidence/dependencies.json"] = (json_bytes(dependency_receipts), 0o644)
    probe_packaged(files)
    require(source_manifest() == manifest, "packaging_source_changed")
    contents = [
        {
            "path": name,
            "sha256": sha256(payload),
            "mode": oct(mode),
            "bytes": len(payload),
        }
        for name, (payload, mode) in sorted(files.items())
    ]
    files["CONTENTS.json"] = (
        json_bytes({"head": manifest["head"], "files": contents}),
        0o644,
    )
    sums = "".join(
        sha256(payload) + "  " + name + "\n"
        for name, (payload, _mode) in sorted(files.items())
    )
    files["SHA256SUMS"] = (sums.encode(), 0o644)
    destination.mkdir(parents=True, exist_ok=True)
    name = f"phone-runtime-{manifest['head'][:12]}-{context[0]}.tar.gz"
    path = destination / name
    archive(path, files)
    proof = {
        "schema": "phone-runtime-artifact/v1",
        "head": manifest["head"],
        "tree": manifest["tree"],
        "run_id": context[0],
        "run_attempt": context[1],
        "source_manifest_sha256": sha256(json_bytes(manifest)),
        "archive": name,
        "archive_sha256": sha256(path.read_bytes()),
        "files": len(files),
        "packaged_isolated_entries": 3,
        "host_python": HOST_PYTHON,
        "homeassistant": HA_VERSION,
    }
    (destination / "artifact-receipt.json").write_bytes(json_bytes(proof))
    print(json.dumps(proof, sort_keys=True))  # noqa: T201 - public exact-artifact receipt, no runtime configuration.


def command() -> None:
    """Select real CI testing or gated artifact packaging."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    tests = sub.add_parser("receipt")
    tests.add_argument("kind", choices=("host", "ha"))
    tests.add_argument("--out", type=Path, required=True)
    build = sub.add_parser("package")
    build.add_argument("--evidence", type=Path, required=True)
    build.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "receipt":
        receipt(args.kind, args.out)
    else:
        package(args.evidence, args.out)


class LoggedStream:
    """Copy safe CI diagnostics without requiring a caller to supply redirection."""

    def __init__(self, stream: Any, log: Any) -> None:
        """Keep the terminal destination and automatic private diagnostic log."""
        self.stream, self.log = stream, log

    def write(self, value: str) -> int:
        """Send each safe diagnostic to both destinations."""
        self.log.write(value)
        return self.stream.write(value)

    def flush(self) -> None:
        """Flush both destinations before lifecycle boundaries."""
        self.log.flush()
        self.stream.flush()


def main() -> int:
    """Record stages and the real result to a unique private automatic /tmp log."""
    os.umask(0o077)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-")
    fd, path = tempfile.mkstemp(prefix="phone-runtime-artifact-" + stamp, suffix=".log")
    started, code = time.monotonic(), 1
    with (
        os.fdopen(fd, "w", encoding="utf-8") as log,
        redirect_stdout(LoggedStream(sys.stdout, log)),
        redirect_stderr(LoggedStream(sys.stderr, log)),
    ):
        sys.stderr.write(f"{datetime.now(UTC).isoformat()} start log={path}\n")
        try:
            command()
            code = 0
        except SystemExit as error:
            code = error.code if isinstance(error.code, int) else 1
        except subprocess.CalledProcessError as error:
            code = error.returncode
            traceback.print_exc()
        except Exception:  # noqa: BLE001 - diagnostic boundary preserves a failed exit
            traceback.print_exc()
        finally:
            sys.stderr.write(
                f"{datetime.now(UTC).isoformat()} complete rc={code} "
                f"elapsed={time.monotonic() - started:.3f}s log={path}\n"
            )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
