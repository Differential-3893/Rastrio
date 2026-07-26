from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import time

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "run_with_timeout.py"


def run_wrapper(
    *arguments: str,
    outer_timeout: float = 10,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            str(SCRIPT),
            *arguments,
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=outer_timeout,
    )


def isolated_python_command(code: str) -> list[str]:
    return [sys.executable, "-I", "-S", "-c", code]


def test_timeout_wrapper_streams_output_and_returns_child_status() -> None:
    completed = run_wrapper(
        "--timeout-seconds",
        "5",
        "--",
        *isolated_python_command(
            "print('live child output', flush=True); raise SystemExit(7)"
        ),
    )

    assert completed.returncode == 7
    assert completed.stdout == "live child output\n"
    assert completed.stderr == ""


def test_timeout_wrapper_terminates_a_timed_out_command() -> None:
    completed = run_wrapper(
        "--timeout-seconds",
        "1",
        "--grace-seconds",
        "0.5",
        "--",
        *isolated_python_command(
            "import time; print('before timeout', flush=True); time.sleep(30)"
        ),
    )

    assert completed.returncode == 124
    assert completed.stdout == "before timeout\n"
    assert "Command timed out after 1 seconds:" in completed.stderr


def test_timeout_wrapper_kills_the_child_process_tree(tmp_path: Path) -> None:
    sentinel = tmp_path / "grandchild-survived.txt"
    if os.name == "nt":
        ignore_interrupt = "signal.signal(signal.SIGBREAK, signal.SIG_IGN)"
    else:
        ignore_interrupt = "signal.signal(signal.SIGINT, signal.SIG_IGN)"
    grandchild_code = (
        f"import pathlib,signal,time; {ignore_interrupt}; time.sleep(2); "
        f"pathlib.Path({str(sentinel)!r}).write_text('survived')"
    )
    parent_code = (
        f"import signal,subprocess,sys,time; {ignore_interrupt}; "
        f"subprocess.Popen([sys.executable, '-I', '-S', '-c', {grandchild_code!r}]); "
        "print('grandchild started', flush=True); time.sleep(30)"
    )
    completed = run_wrapper(
        "--timeout-seconds",
        "1",
        "--grace-seconds",
        "0.5",
        "--",
        *isolated_python_command(parent_code),
    )

    assert completed.returncode == 124
    assert completed.stdout == "grandchild started\n"
    time.sleep(2.2)
    assert not sentinel.exists()


@pytest.mark.parametrize(
    "arguments",
    (
        ("--timeout-seconds", "0", "--", "command"),
        ("--timeout-seconds", "nan", "--", "command"),
        ("--timeout-seconds", "1"),
        ("--timeout-seconds", "1", "--", "--", "command"),
    ),
)
def test_timeout_wrapper_rejects_invalid_cli(arguments: tuple[str, ...]) -> None:
    completed = run_wrapper(*arguments)

    assert completed.returncode == 2
    assert "error:" in completed.stderr
