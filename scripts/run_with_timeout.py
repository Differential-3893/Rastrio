#!/usr/bin/env python3
"""Run a command with live output and a cross-platform process-tree timeout."""

from __future__ import annotations

import argparse
import math
import os
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Sequence


TIMEOUT_EXIT_CODE = 124
START_FAILURE_EXIT_CODE = 127
INTERRUPTED_EXIT_CODE = 130


def positive_seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return seconds


def _posix_process_group_exists(process_group: int) -> bool:
    try:
        os.killpg(process_group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _force_kill_windows_tree(
    process: subprocess.Popen[bytes],
    timeout_seconds: float,
) -> None:
    try:
        result = subprocess.run(
            [
                "taskkill",
                "/PID",
                str(process.pid),
                "/T",
                "/F",
            ],
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout_seconds,
        )
    except (OSError, subprocess.TimeoutExpired):
        if process.poll() is None:
            process.kill()
        return
    if result.returncode != 0 and process.poll() is None:
        process.kill()


def terminate_process_tree(
    process: subprocess.Popen[bytes],
    grace_seconds: float,
) -> None:
    """Interrupt a command tree, then force-kill it after the grace period."""
    if process.poll() is not None:
        return

    if os.name == "nt":
        # GitHub's faulthandler deadline prints Python thread stacks before this
        # hard timeout. Kill the Windows tree while its root PID still identifies
        # every descendant; a soft CTRL_BREAK can let the root exit first.
        _force_kill_windows_tree(process, grace_seconds)
    else:
        try:
            os.killpg(process.pid, signal.SIGINT)
        except ProcessLookupError:
            return
        except OSError:
            process.terminate()
        deadline = time.monotonic() + grace_seconds
        while (
            _posix_process_group_exists(process.pid)
            and time.monotonic() < deadline
        ):
            time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
        if _posix_process_group_exists(process.pid):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except OSError:
                if process.poll() is None:
                    process.kill()

    try:
        process.wait(timeout=grace_seconds)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def run_with_timeout(
    command: Sequence[str],
    *,
    timeout_seconds: float,
    grace_seconds: float,
) -> int:
    creation_options: dict[str, object]
    if os.name == "nt":
        creation_options = {
            "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP,
        }
    else:
        creation_options = {"start_new_session": True}

    try:
        process = subprocess.Popen(command, **creation_options)
    except OSError as exc:
        print(
            f"Could not start command {command[0]!r}: {exc}",
            file=sys.stderr,
            flush=True,
        )
        return START_FAILURE_EXIT_CODE

    try:
        return process.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        print(
            f"Command timed out after {timeout_seconds:g} seconds: "
            f"{shlex.join(command)}",
            file=sys.stderr,
            flush=True,
        )
        terminate_process_tree(process, grace_seconds)
        return TIMEOUT_EXIT_CODE
    except KeyboardInterrupt:
        print(
            f"Command interrupted: {shlex.join(command)}",
            file=sys.stderr,
            flush=True,
        )
        terminate_process_tree(process, grace_seconds)
        return INTERRUPTED_EXIT_CODE


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run a command with live output and a hard timeout.",
    )
    parser.add_argument(
        "--timeout-seconds",
        required=True,
        type=positive_seconds,
        help="maximum command runtime in seconds",
    )
    parser.add_argument(
        "--grace-seconds",
        default=5.0,
        type=positive_seconds,
        help="POSIX interrupt grace and final process-cleanup timeout",
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="command to run, normally preceded by --",
    )
    return parser


def main(arguments: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(arguments)
    command = list(args.command)
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        parser.error("a command is required after --")
    if command[:1] == ["--"]:
        parser.error("only one -- command separator is allowed")
    return run_with_timeout(
        command,
        timeout_seconds=args.timeout_seconds,
        grace_seconds=args.grace_seconds,
    )


if __name__ == "__main__":
    raise SystemExit(main())
