from __future__ import annotations

import io
import json
import os
from pathlib import Path

import pytest

import app
from rastrio_app import __version__


def _strict_cp1252_stream() -> tuple[io.BytesIO, io.TextIOWrapper]:
    buffer = io.BytesIO()
    return buffer, io.TextIOWrapper(buffer, encoding="cp1252", errors="strict")


def _read_cp1252_stream(
    buffer: io.BytesIO,
    stream: io.TextIOWrapper,
) -> str:
    stream.flush()
    return buffer.getvalue().decode("cp1252")


def test_console_print_preserves_unicode_on_capable_stdout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = io.StringIO()
    monkeypatch.setattr(app.sys, "stdout", stream)

    app._console_print("PDF → PPTX self-test: OK")

    assert stream.getvalue() == "PDF → PPTX self-test: OK\n"


def test_console_print_escapes_unencodable_stdout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer, stream = _strict_cp1252_stream()
    monkeypatch.setattr(app.sys, "stdout", stream)

    app._console_print("PDF → PPTX self-test: OK")

    assert _read_cp1252_stream(buffer, stream) == (
        f"PDF \\u2192 PPTX self-test: OK{os.linesep}"
    )


def test_console_print_escapes_unencodable_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stdout = io.StringIO()
    buffer, stderr = _strict_cp1252_stream()
    monkeypatch.setattr(app.sys, "stdout", stdout)
    monkeypatch.setattr(app.sys, "stderr", stderr)

    app._console_print("PDF → PPTX self-test: failed", error=True)

    assert stdout.getvalue() == ""
    assert _read_cp1252_stream(buffer, stderr) == (
        f"PDF \\u2192 PPTX self-test: failed{os.linesep}"
    )


def test_console_print_is_a_no_op_without_console_streams(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app.sys, "stdout", None)
    monkeypatch.setattr(app.sys, "stderr", None)

    app._console_print("PDF → PPTX self-test: OK")
    app._console_print("PDF → PPTX self-test: failed", error=True)


def test_successful_self_test_remains_passed_with_legacy_console_encoding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report_path = tmp_path / "legacy-console.json"
    buffer, stream = _strict_cp1252_stream()

    def successful_test(report: dict[str, str]) -> int:
        report["version"] = __version__
        report["pdf"] = "passed"
        report["gui"] = "passed"
        app._console_print("PDF → PPTX self-test: OK")
        return 0

    monkeypatch.setattr(app, "_perform_self_test", successful_test)
    monkeypatch.setattr(app.sys, "stdout", stream)

    assert app._self_test(report_path) == 0
    assert json.loads(report_path.read_text(encoding="utf-8")) == {
        "version": __version__,
        "platform": app.sys.platform,
        "pdf": "passed",
        "gui": "passed",
        "status": "passed",
    }
    assert _read_cp1252_stream(buffer, stream) == (
        f"PDF \\u2192 PPTX self-test: OK{os.linesep}"
    )


def test_self_test_writes_atomic_success_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report_path = tmp_path / "reports" / "self-test.json"
    report_path.parent.mkdir()

    def successful_test(report: dict[str, str]) -> int:
        report["version"] = __version__
        report["pdf"] = "passed"
        report["gui"] = "passed"
        return 0

    monkeypatch.setattr(app, "_perform_self_test", successful_test)

    assert app._self_test(report_path) == 0
    assert json.loads(report_path.read_text(encoding="utf-8")) == {
        "version": __version__,
        "platform": app.sys.platform,
        "pdf": "passed",
        "gui": "passed",
        "status": "passed",
    }
    assert list(report_path.parent.glob(f".{report_path.name}.*.tmp")) == []


def test_self_test_failure_report_contains_diagnostic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report_path = tmp_path / "failed.json"

    def failed_test(report: dict[str, str]) -> int:
        report["pdf"] = "failed"
        return app._self_test_failure(report, "PDF validation failed.")

    monkeypatch.setattr(app, "_perform_self_test", failed_test)

    assert app._self_test(report_path) == 1
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "failed"
    assert report["pdf"] == "failed"
    assert report["gui"] == "not_run"
    assert report["error"] == "PDF validation failed."


def test_atomic_report_write_preserves_existing_file_on_replace_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report_path = tmp_path / "self-test.json"
    report_path.write_text('{"status": "previous"}\n', encoding="utf-8")

    def fail_replace(_source: Path, _destination: Path) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(app.os, "replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        app._write_json_atomic(report_path, {"status": "passed"})

    assert json.loads(report_path.read_text(encoding="utf-8")) == {
        "status": "previous"
    }
    assert list(tmp_path.glob(f".{report_path.name}.*.tmp")) == []


def test_unexpected_self_test_error_is_recorded_without_a_console(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report_path = tmp_path / "unexpected.json"

    def unexpected_test(_report: dict[str, str]) -> int:
        raise RuntimeError("windowed failure")

    monkeypatch.setattr(app, "_perform_self_test", unexpected_test)
    monkeypatch.setattr(app.sys, "stdout", None)
    monkeypatch.setattr(app.sys, "stderr", None)

    assert app._self_test(report_path) == 1
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "failed"
    assert report["error"] == (
        "Self-test failed unexpectedly (RuntimeError): windowed failure"
    )


def test_self_test_report_flag_implies_self_test_output_path() -> None:
    arguments = ["--self-test-report", "result.json"]
    assert app._self_test_report_path(arguments) == Path("result.json")


@pytest.mark.parametrize(
    "arguments",
    [
        ["--self-test-report"],
        ["--self-test-report", "--self-test"],
        ["--self-test-report", "one.json", "--self-test-report", "two.json"],
    ],
)
def test_invalid_self_test_report_arguments_are_rejected(
    arguments: list[str],
) -> None:
    with pytest.raises(ValueError):
        app._self_test_report_path(arguments)
