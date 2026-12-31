"""The nightly AirPlay recycle kills only an idle receiver of the service."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "host" / "ha-airplay-recycle.sh"
)
BASH = shutil.which("bash") or "/bin/bash"


class AirplayRecycleTest(unittest.TestCase):
    """Run the script with stand-ins for systemctl, pgrep, ss and kill."""

    def killed(self, ss: str) -> bool:
        """Whether the receiver (pid 4242) was signalled, given what `ss` does."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        for name, body in (
            ("systemctl", "echo 100"),
            ("pgrep", "echo 4242"),
            ("ss", ss),
        ):
            (root / name).write_text(f"#!/bin/sh\n{body}\n")
            (root / name).chmod(0o755)
        # `kill` is a shell builtin: a function of that name takes its place
        marker = root / "killed"
        env = {"PATH": f"{root}:/usr/bin:/bin", "RECYCLE_GAP_S": "0"}
        env["BASH_FUNC_kill%%"] = f"() {{ echo $1 > {marker}; }}"
        subprocess.run(  # noqa: S603 - our own script, fixed arguments
            [BASH, str(SCRIPT)], env=env, capture_output=True, check=False
        )
        return marker.exists()

    def test_only_a_known_idle_receiver_is_restarted(self) -> None:
        """A session, or socket state that cannot be read, leaves it alone."""
        self.assertTrue(self.killed("true"))
        self.assertFalse(
            self.killed("echo '0 0 a:7000 b:5 users:((\"uxplay\",pid=4242,fd=3))'")
        )
        self.assertFalse(self.killed("exit 1"))
