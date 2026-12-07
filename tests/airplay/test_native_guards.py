# Copyright (c) 2026 alex-mextner
"""Bounded private-transport and URI-policy checks in the native CI target."""

from __future__ import annotations

import contextlib
import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator


@contextlib.contextmanager
def native_guard_case(
    mode: str,
) -> Iterator[tuple[subprocess.Popen, socket.socket, Path]]:
    """Use the real renderer fixture with an isolated private IPC reader."""
    with tempfile.TemporaryDirectory(prefix="airplay-native-guard-") as name:
        folder = Path(name)
        owned = folder / "owned-input.txt"
        owned.write_text("uri-policy-fixture\n")
        path = folder / "receiver.sock"
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
            listener.bind(str(path))
            path.chmod(0o600)
            listener.listen(1)
            listener.settimeout(5)
            with tempfile.TemporaryFile() as log:
                child = subprocess.Popen(  # noqa: S603 — fixed fixture executable/arguments.
                    [os.environ["UXPLAY_FIXTURE_BIN"], str(path), str(owned), mode],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                try:
                    connection, _ = listener.accept()
                    with connection:
                        connection.settimeout(4)
                        yield child, connection, folder
                finally:
                    if child.poll() is None:
                        child.terminate()
                    child.wait(timeout=5)


@unittest.skipUnless(
    os.environ.get("CI") and os.environ.get("UXPLAY_FIXTURE_BIN"),
    "requires the established native CI fixture",
)
class NativeGuardTests(unittest.TestCase):
    """Exercise bounded renderer policy at its private local interfaces."""

    def test_uri_policy_denies_non_network_lookups_but_keeps_paths(self) -> None:
        """Guard the GIO constructor used by adaptive demux, using our own file."""
        with native_guard_case("uri_policy") as (child, connection, _):
            self.assertEqual(json.loads(connection.recv(4096)[1:])["event"], "idle")
            self.assertEqual(child.wait(timeout=5), 0)

    def test_flv_origin_and_seek_keep_one_source_clock(self) -> None:
        """Check both arrival orders and source clocks without running media."""
        with native_guard_case("flv_clock_guards") as (child, connection, _):
            self.assertEqual(json.loads(connection.recv(4096)[1:])["event"], "idle")
            self.assertEqual(child.wait(timeout=2), 0)

    def test_bootstrap_waits_for_briefly_descheduled_reader(self) -> None:
        """A retained prefix larger than SO_SNDBUF arrives intact after a short pause."""
        with native_guard_case("bootstrap_backpressure") as (child, connection, _):
            self.assertEqual(json.loads(connection.recv(4096)[1:])["event"], "idle")
            time.sleep(0.15)
            captured = bytearray()
            while packet := connection.recv(65536):
                self.assertEqual(packet[:9], b"T" + (42).to_bytes(8, "big"))
                captured.extend(packet[9:])
            self.assertEqual(child.wait(timeout=5), 0)
            self.assertEqual(captured, (b"\x47" + b"\x55" * 187) * 3072)

    def test_bootstrap_has_a_finite_backpressure_deadline(self) -> None:
        """A reader that never resumes cannot hold the startup worker indefinitely."""
        with native_guard_case("bootstrap_backpressure") as (child, connection, _):
            self.assertEqual(json.loads(connection.recv(4096)[1:])["event"], "idle")
            self.assertEqual(child.wait(timeout=4), 11)


if __name__ == "__main__":
    unittest.main()
