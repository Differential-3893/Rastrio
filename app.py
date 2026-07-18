from __future__ import annotations

import os
import stat
import sys
import tempfile
from pathlib import Path


def _self_test() -> int:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

    import pymupdf
    import PySide6
    from PySide6.QtCore import Qt
    from pptx import Presentation

    from rastrio_app import converter
    from rastrio_app.converter import ConversionOptions, convert_pdf_to_pptx
    from rastrio_app.gui import MainWindow, RastrioApplication

    expected_pdf_engine = ("1.28.0", "1.28.0")
    expected_mupdf_location = "../../mupdf/mupdf-1.28.0-source"
    if pymupdf.version[:2] != expected_pdf_engine:
        print(
            "Unexpected PyMuPDF/MuPDF versions: "
            f"{pymupdf.version[:2]!r}; expected {expected_pdf_engine!r}",
            file=sys.stderr,
        )
        return 1
    if pymupdf.mupdf_location != expected_mupdf_location:
        print(
            "Unexpected PyMuPDF build provenance: "
            f"{pymupdf.mupdf_location!r}; expected "
            f"{expected_mupdf_location!r}",
            file=sys.stderr,
        )
        return 1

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

        original_mkstemp = converter.tempfile.mkstemp

        def hidden_mkstemp(*args, **kwargs):  # type: ignore[no-untyped-def]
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
            converter.tempfile.mkstemp = original_mkstemp

        presentation = Presentation(destination)
        if len(presentation.slides) != 1:
            return 1
        if destination.stat().st_flags & stat.UF_HIDDEN:
            return 1

        window = MainWindow()
        window.load_pdf(str(source))
        for scheme in (Qt.ColorScheme.Light, Qt.ColorScheme.Dark):
            window.apply_color_scheme(scheme)
            window.show()
            application.processEvents()
            if window.grab().isNull():
                return 1
        if window.source_path != source.resolve() or not window.convert_button.isEnabled():
            return 1
        window.close()
        application.processEvents()

    print(f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")
    print(f"PyMuPDF {pymupdf.version[0]} / MuPDF {pymupdf.version[1]}")
    print(f"PySide6 {PySide6.__version__}")
    print("PDF → PPTX self-test: OK")
    print("Offscreen GUI self-test: OK")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(_self_test())

    from rastrio_app.gui import main

    raise SystemExit(main())
