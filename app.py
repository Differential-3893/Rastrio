from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any


SELF_TEST_REPORT_FLAG = "--self-test-report"


def _console_print(message: str, *, error: bool = False) -> None:
    """Write to an attached console, if this executable has one."""
    stream = sys.stderr if error else sys.stdout
    if stream is not None:
        try:
            print(message, file=stream)
        except UnicodeEncodeError:
            encoding = getattr(stream, "encoding", None) or "ascii"
            safe_message = message.encode(
                encoding,
                errors="backslashreplace",
            ).decode(encoding)
            print(safe_message, file=stream)


def _new_self_test_report() -> dict[str, str]:
    from rastrio_app import __version__

    return {
        "version": __version__,
        "platform": sys.platform,
        "pdf": "not_run",
        "gui": "not_run",
        "status": "failed",
    }


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    """Replace a self-test report only after its complete JSON is on disk."""
    destination = path.expanduser().resolve()
    file_descriptor: int | None = None
    temporary_path: Path | None = None
    try:
        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
        )
        temporary_path = Path(temporary_name)
        with os.fdopen(
            file_descriptor,
            "w",
            encoding="utf-8",
            newline="\n",
        ) as stream:
            file_descriptor = None
            json.dump(payload, stream, ensure_ascii=False, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, destination)
        temporary_path = None
    finally:
        if file_descriptor is not None:
            try:
                os.close(file_descriptor)
            except OSError:
                pass
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except OSError:
                pass


def _self_test_report_path(arguments: list[str]) -> Path | None:
    positions = [
        index
        for index, argument in enumerate(arguments)
        if argument == SELF_TEST_REPORT_FLAG
    ]
    if not positions:
        return None
    if len(positions) != 1:
        raise ValueError(f"{SELF_TEST_REPORT_FLAG} may be provided only once.")
    position = positions[0]
    if position + 1 >= len(arguments) or arguments[position + 1].startswith("--"):
        raise ValueError(f"{SELF_TEST_REPORT_FLAG} requires an output path.")
    return Path(arguments[position + 1])


def _self_test_failure(report: dict[str, str], message: str) -> int:
    report["error"] = message
    _console_print(message, error=True)
    return 1


def _perform_self_test(report: dict[str, str]) -> int:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    report["pdf"] = "failed"

    import pymupdf
    import PySide6
    from PySide6.QtCore import Qt
    from pptx import Presentation

    from rastrio_app import __version__, converter
    from rastrio_app.converter import ConversionOptions, convert_pdf_to_pptx
    from rastrio_app.gui import MainWindow, RastrioApplication

    report["version"] = __version__
    expected_pdf_engine = ("1.28.0", "1.28.0")
    expected_mupdf_location = "../../mupdf/mupdf-1.28.0-source"
    if pymupdf.version[:2] != expected_pdf_engine:
        return _self_test_failure(
            report,
            "Unexpected PyMuPDF/MuPDF versions: "
            f"{pymupdf.version[:2]!r}; expected {expected_pdf_engine!r}",
        )
    if (
        sys.platform in {"darwin", "win32"}
        and pymupdf.mupdf_location != expected_mupdf_location
    ):
        return _self_test_failure(
            report,
            "Unexpected PyMuPDF build provenance: "
            f"{pymupdf.mupdf_location!r}; expected "
            f"{expected_mupdf_location!r}",
        )

    application = RastrioApplication(["Rastrio", "--self-test"])

    with tempfile.TemporaryDirectory(prefix="rastrio-self-test-") as temp_directory:
        temp_path = Path(temp_directory)
        source = temp_path / "self-test.pdf"
        destination = temp_path / "self-test.pptx"

        document = pymupdf.open()
        page = document.new_page(width=160, height=90)
        page.insert_text((16, 28), "Rastrio self-test", fontsize=12)
        document.save(source)
        document.close()

        macos_file_flags_available = (
            sys.platform == "darwin"
            and hasattr(os, "chflags")
            and hasattr(stat, "UF_HIDDEN")
        )
        original_mkstemp = None

        if macos_file_flags_available:
            original_mkstemp = converter.tempfile.mkstemp

            def hidden_mkstemp(*args, **kwargs):  # type: ignore[no-untyped-def]
                assert original_mkstemp is not None
                file_descriptor, filename = original_mkstemp(*args, **kwargs)
                file_stat = os.stat(filename)
                os.chflags(filename, file_stat.st_flags | stat.UF_HIDDEN)
                return file_descriptor, filename

            converter.tempfile.mkstemp = hidden_mkstemp
        try:
            convert_pdf_to_pptx(
                source,
                destination,
                options=ConversionOptions(dpi=72),
            )
        finally:
            if original_mkstemp is not None:
                converter.tempfile.mkstemp = original_mkstemp

        presentation = Presentation(destination)
        if len(presentation.slides) != 1:
            return _self_test_failure(
                report,
                "PDF self-test created an unexpected number of slides.",
            )
        if converter._has_hidden_file_attribute(destination):
            return _self_test_failure(
                report,
                "PDF self-test output retained a platform hidden-file attribute.",
            )
        report["pdf"] = "passed"
        report["gui"] = "failed"

        window = MainWindow()
        window.load_pdf(str(source))
        for scheme in (Qt.ColorScheme.Light, Qt.ColorScheme.Dark):
            window.apply_color_scheme(scheme)
            window.show()
            application.processEvents()
            if window.grab().isNull():
                return _self_test_failure(
                    report,
                    "Offscreen GUI rendering failed.",
                )
        if (
            window.source_path != source.resolve()
            or not window.convert_button.isEnabled()
        ):
            return _self_test_failure(
                report,
                "Offscreen GUI state validation failed.",
            )
        window.close()
        application.processEvents()
        report["gui"] = "passed"

    _console_print(
        f"Python "
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )
    _console_print(f"PyMuPDF {pymupdf.version[0]} / MuPDF {pymupdf.version[1]}")
    _console_print(f"PySide6 {PySide6.__version__}")
    _console_print("PDF → PPTX self-test: OK")
    _console_print("Offscreen GUI self-test: OK")
    return 0


def _self_test(report_path: Path | None = None) -> int:
    report = _new_self_test_report()
    try:
        exit_code = _perform_self_test(report)
    except Exception as exc:
        message = f"Self-test failed unexpectedly ({type(exc).__name__}): {exc}"
        report["error"] = message
        _console_print(message, error=True)
        exit_code = 1

    report["status"] = "passed" if exit_code == 0 else "failed"
    if report_path is not None:
        try:
            _write_json_atomic(report_path, report)
        except Exception as exc:
            _console_print(f"Could not write the self-test report: {exc}", error=True)
            return 1
    return exit_code


if __name__ == "__main__":
    try:
        self_test_report = _self_test_report_path(sys.argv[1:])
    except ValueError as exc:
        _console_print(str(exc), error=True)
        raise SystemExit(2) from exc
    if "--self-test" in sys.argv or self_test_report is not None:
        raise SystemExit(_self_test(self_test_report))

    from rastrio_app.gui import main

    raise SystemExit(main())
