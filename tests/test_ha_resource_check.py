"""The ODROID resource check fails on lasting pressure and on a reading it cannot take."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "host" / "ha-resource-check.sh"
)
BASH = shutil.which("bash") or "/bin/bash"
HEALTHY = {
    "io": ("1", "1"),  # avg60, avg300 of the "full" line
    "io_some": ("1", "1"),
    "memory": ("0", "0"),
    "memory_some": ("0", "0"),
    "cpu": ("1", "1"),
    "swap_free": "50000",
    "load": "0.10 0.10 0.10",
}


def psi(kind: str, avg60: str, avg300: str) -> str:
    """One line of a /proc/pressure file."""
    return f"{kind} avg10=0 avg60={avg60} avg300={avg300} total=1\n"


class ResourceCheckTest(unittest.TestCase):
    """Run the script against a made-up /proc."""

    def check(self, **changes: object) -> subprocess.CompletedProcess[str]:
        """Run the check with a healthy host, except for the given readings."""
        values = {**HEALTHY, **changes}
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        proc = Path(temporary.name)
        (proc / "pressure").mkdir()
        for name in ("io", "memory"):
            if values[name] is not None:
                lines = psi("some", *values[f"{name}_some"]) + psi(
                    "full", *values[name]
                )
                (proc / "pressure" / name).write_text(lines)
        (proc / "pressure" / "cpu").write_text(psi("some", *values["cpu"]))
        meminfo = f"SwapTotal: 100000 kB\nSwapFree: {values['swap_free']} kB\n"
        (proc / "meminfo").write_text(meminfo)
        one, five, fifteen = str(values["load"]).split()
        (proc / "loadavg").write_text(f"{one} {five} {fifteen} 1/1 1\n")
        env = {"PATH": "/usr/bin:/bin", "PROC_DIR": str(proc)}
        env["RESOURCE_CHECK_TEST"] = str(values.get("drill", "0"))
        return subprocess.run(  # noqa: S603 - our own script, fixed arguments
            [BASH, str(SCRIPT)], capture_output=True, text=True, env=env, check=False
        )

    def test_healthy_or_recovered_host_passes(self) -> None:
        """An old spike leaves swap full and a high 5-minute average behind."""
        for changes in (
            {},
            {"swap_free": "500"},
            {"io": ("1", "70")},
            {"load": "1 2 14"},  # a backlog that has cleared
        ):
            with self.subTest(changes):
                self.assertEqual(self.check(**changes).returncode, 0)

    def test_lasting_pressure_or_a_missing_reading_fails(self) -> None:
        """Every limit and every unreadable input is reported."""
        cases = (
            ({"io": ("31", "31")}, "IO stalled"),
            ({"io_some": ("41", "41")}, "some task waited on IO"),
            ({"memory_some": ("51", "51")}, "some task waited on memory"),
            ({"swap_free": "9500", "memory_some": ("6", "6")}, "swap 90.5%"),
            ({"load": "9 10 3"}, "load 9"),
            ({"cpu": ("61", "61")}, "waited for a CPU"),
            ({"io": None}, "cannot read io"),
            ({"drill": "1"}, "drill"),
        )
        for changes, word in cases:
            with self.subTest(word):
                result = self.check(**changes)
                self.assertEqual(result.returncode, 1)
                self.assertIn(word, result.stderr)
