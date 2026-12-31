import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "host" / "ha-resource-check.sh"
)


def run(
    tmp_path: Path,
    *,
    cpu="1.00",
    io="1.00",
    io_some="1.00",
    mem="0.00",
    mem_some="0.00",
    swap_free=50000,
    load="0.10",
    **env,
):
    (tmp_path / "pressure").mkdir(exist_ok=True)
    for name, full, some in (("io", io, io_some), ("memory", mem, mem_some)):
        if full is not None:
            (tmp_path / "pressure" / name).write_text(
                f"some avg10=0.00 avg60={some} avg300={some} total=1\nfull avg10=0.00 avg60={full} avg300={full} total=1\n"
            )
    (tmp_path / "pressure" / "cpu").write_text(
        f"some avg10=0.00 avg60={cpu} avg300={cpu} total=1\n"
    )
    (tmp_path / "meminfo").write_text(
        f"SwapTotal: 100000 kB\nSwapFree: {swap_free} kB\n"
    )
    (tmp_path / "loadavg").write_text(f"0.10 0.10 {load} 1/1 1\n")
    return subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        check=False,
        text=True,
        env={"PATH": os.environ["PATH"], "PROC_DIR": str(tmp_path), **env},
    )


def test_healthy_host_passes(tmp_path):
    assert run(tmp_path).returncode == 0
    assert (
        run(tmp_path, swap_free=500).returncode == 0
    )  # swap left full by an old spike
    stall = (
        tmp_path / "pressure" / "io"
    )  # a stall that has ended: high over 5 minutes, low over the last one
    run(tmp_path)
    stall.write_text(
        "some avg10=0.00 avg60=1.00 avg300=70.00 total=1\nfull avg10=0.00 avg60=1.00 avg300=70.00 total=1\n"
    )
    env = {"PATH": os.environ["PATH"], "PROC_DIR": str(tmp_path)}
    assert (
        subprocess.run(
            ["bash", str(SCRIPT)], env=env, capture_output=True, check=False
        ).returncode
        == 0
    )


@pytest.mark.parametrize(
    "kwargs, word",
    [
        ({"io": "31.00"}, "IO stalled"),
        ({"swap_free": 9500, "mem_some": "6.00"}, "swap 90.5%"),
        ({"mem_some": "51.00"}, "some task waited on memory"),
        ({"io_some": "61.00"}, "some task waited on IO"),
        ({"load": "9.00"}, "load15"),
        ({"cpu": "61.00"}, "waited for a CPU"),
        ({"io": None}, "cannot read io"),
        ({"RESOURCE_CHECK_TEST": "1"}, "drill"),
    ],
)
def test_pressure_or_missing_reading_fails(tmp_path, kwargs, word):
    result = run(tmp_path, **kwargs)
    assert result.returncode == 1 and word in result.stderr
