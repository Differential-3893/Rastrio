from __future__ import annotations

import ctypes
import gc
import os
import stat
import sys
import threading
import weakref
from pathlib import Path
from typing import Callable

import pymupdf
import pytest
from pptx import Presentation

from rastrio_app import converter
from rastrio_app.converter import (
    ConversionCancelled,
    ConversionError,
    ConversionOptions,
    EncryptedPdfError,
    convert_pdf_to_pptx,
    default_output_path,
    inspect_pdf,
)


def make_pdf(path: Path, page_sizes: list[tuple[float, float]]) -> None:
    document = pymupdf.open()
    for index, (width, height) in enumerate(page_sizes, start=1):
        page = document.new_page(width=width, height=height)
        page.draw_rect(page.rect, color=(0.1, 0.2, 0.8), width=2)
        page.insert_text((24, 36), f"Slide {index}", fontsize=18)
    document.save(path)
    document.close()


def temporary_outputs(destination: Path) -> list[Path]:
    return list(destination.parent.glob(f".{destination.stem}.*.pptx"))


class PresentationProxy:
    def __init__(self, wrapped, save: Callable[[Path], None]):  # type: ignore[no-untyped-def]
        object.__setattr__(self, "_wrapped", wrapped)
        object.__setattr__(self, "_save", save)

    def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
        return getattr(self._wrapped, name)

    def __setattr__(self, name: str, value) -> None:  # type: ignore[no-untyped-def]
        setattr(self._wrapped, name, value)

    def save(self, path: Path) -> None:
        self._save(path)


def test_inspect_and_default_output(tmp_path: Path) -> None:
    source = tmp_path / "발표 자료.pdf"
    make_pdf(source, [(160, 90), (160, 90)])

    info = inspect_pdf(source)

    assert info.page_count == 2
    assert info.aspect_label == "16:9"
    assert info.has_mixed_page_ratios is False
    assert info.pixel_size_at(220) == (489, 275)
    assert default_output_path(source) == tmp_path / "발표 자료.pptx"


@pytest.mark.parametrize(
    ("broken_page_index", "message"),
    [
        (0, "first PDF page"),
        (1, "page 2"),
    ],
)
def test_inspect_normalizes_page_read_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    broken_page_index: int,
    message: str,
) -> None:
    class ReadablePage:
        rect = pymupdf.Rect(0, 0, 160, 90)

    class BrokenDocument:
        page_count = 2

        def __init__(self) -> None:
            self.closed = False

        def __getitem__(self, page_index: int) -> ReadablePage:
            if page_index == broken_page_index:
                raise RuntimeError("damaged page tree")
            return ReadablePage()

        def close(self) -> None:
            self.closed = True

    document = BrokenDocument()
    monkeypatch.setattr(converter, "_open_pdf", lambda _path: document)

    with pytest.raises(converter.InvalidPdfError, match=message):
        inspect_pdf(tmp_path / "damaged.pdf")

    assert document.closed


def test_convert_16_9_pdf_and_progress(tmp_path: Path) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90), (160, 90), (160, 90)])
    events = []

    result = convert_pdf_to_pptx(
        source,
        destination,
        options=ConversionOptions(dpi=72),
        progress=events.append,
    )

    presentation = Presentation(destination)
    assert result.page_count == 3
    assert len(presentation.slides) == 3
    assert presentation.slide_width / presentation.slide_height == pytest.approx(16 / 9, rel=1e-5)
    assert [event.phase for event in events] == [
        "opening",
        "rendering",
        "rendering",
        "rendering",
        "finalizing",
        "done",
    ]
    assert events[-1].completed == 3
    for slide in presentation.slides:
        assert len(slide.shapes) == 2


@pytest.mark.parametrize("dpi", [150, 220, 300, 450])
def test_matching_page_ratio_is_exactly_full_bleed(
    tmp_path: Path,
    dpi: int,
) -> None:
    source = tmp_path / f"matching-ratio-{dpi}.pdf"
    destination = tmp_path / f"matching-ratio-{dpi}.pptx"
    # 160 mm x 90 mm expressed in PDF points: an ordinary 16:9 PDF page.
    make_pdf(source, [(453.54331, 255.1181)])

    convert_pdf_to_pptx(
        source,
        destination,
        options=ConversionOptions(dpi=dpi),
    )

    presentation = Presentation(destination)
    picture = presentation.slides[0].shapes[1]
    assert picture.left == 0
    assert picture.top == 0
    assert picture.width == presentation.slide_width
    assert picture.height == presentation.slide_height


def test_mixed_ratio_page_is_letterboxed(tmp_path: Path) -> None:
    source = tmp_path / "mixed.pdf"
    destination = tmp_path / "mixed.pptx"
    make_pdf(source, [(160, 90), (120, 90)])

    info = inspect_pdf(source)
    convert_pdf_to_pptx(source, destination, options=ConversionOptions(dpi=220))

    presentation = Presentation(destination)
    second_picture = presentation.slides[1].shapes[1]
    assert info.has_mixed_page_ratios is True
    assert second_picture.height == presentation.slide_height
    assert second_picture.width < presentation.slide_width
    assert second_picture.left > 0
    assert second_picture.top == 0
    assert second_picture.width / second_picture.height == pytest.approx(
        4 / 3,
        rel=1e-6,
    )


def test_cancel_before_start_preserves_existing_output(tmp_path: Path) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    destination.write_bytes(b"existing")
    cancel_event = threading.Event()
    cancel_event.set()

    with pytest.raises(ConversionCancelled):
        convert_pdf_to_pptx(
            source,
            destination,
            cancel_event=cancel_event,
        )

    assert destination.read_bytes() == b"existing"


def test_mid_conversion_cancel_preserves_output_and_leaves_no_temp(
    tmp_path: Path,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90), (160, 90), (160, 90)])
    destination.write_bytes(b"existing")
    cancel_event = threading.Event()

    def cancel_after_first_page(event) -> None:  # type: ignore[no-untyped-def]
        if event.phase == "rendering" and event.completed == 1:
            cancel_event.set()

    with pytest.raises(ConversionCancelled):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=True),
            progress=cancel_after_first_page,
            cancel_event=cancel_event,
        )

    assert destination.read_bytes() == b"existing"
    assert temporary_outputs(destination) == []


def test_finalizing_cancel_skips_save_and_leaves_no_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90), (160, 90)])
    destination.write_bytes(b"existing")
    cancel_event = threading.Event()
    save_calls: list[Path] = []
    original_presentation = converter.Presentation

    def presentation_factory():  # type: ignore[no-untyped-def]
        wrapped = original_presentation()
        return PresentationProxy(wrapped, save_calls.append)

    def cancel_when_finalizing(event) -> None:  # type: ignore[no-untyped-def]
        if event.phase == "finalizing":
            cancel_event.set()

    monkeypatch.setattr(converter, "Presentation", presentation_factory)

    with pytest.raises(ConversionCancelled):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=True),
            progress=cancel_when_finalizing,
            cancel_event=cancel_event,
        )

    assert save_calls == []
    assert destination.read_bytes() == b"existing"
    assert temporary_outputs(destination) == []


def test_cancel_requested_during_blocking_save_preserves_output_and_cleans_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    destination.write_bytes(b"existing")
    cancel_event = threading.Event()
    save_completed = False
    original_presentation = converter.Presentation

    def presentation_factory():  # type: ignore[no-untyped-def]
        wrapped = original_presentation()

        def save_after_cancel_requested(path: Path) -> None:
            nonlocal save_completed
            # python-pptx save is monolithic: cancellation is observed as soon as
            # this blocking call returns, not while it is writing the ZIP package.
            cancel_event.set()
            wrapped.save(path)
            save_completed = True

        return PresentationProxy(wrapped, save_after_cancel_requested)

    monkeypatch.setattr(converter, "Presentation", presentation_factory)

    with pytest.raises(ConversionCancelled):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=True),
            cancel_event=cancel_event,
        )

    assert save_completed is True
    assert destination.read_bytes() == b"existing"
    assert temporary_outputs(destination) == []


def test_rejects_invalid_dpi(tmp_path: Path) -> None:
    source = tmp_path / "slides.pdf"
    make_pdf(source, [(160, 90)])

    with pytest.raises(ConversionError, match="DPI"):
        convert_pdf_to_pptx(
            source,
            tmp_path / "slides.pptx",
            options=ConversionOptions(dpi=60),
        )


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (ConversionOptions(dpi=220.0), "DPI"),  # type: ignore[arg-type]
        (ConversionOptions(overwrite=1), "overwrite"),  # type: ignore[arg-type]
        (
            ConversionOptions(max_pixels_per_page=1.5),  # type: ignore[arg-type]
            "pixel limit",
        ),
        (
            ConversionOptions(max_total_image_bytes=True),  # type: ignore[arg-type]
            "image-data limit",
        ),
        (
            ConversionOptions(background_rgb=(1.5, 2, 3)),  # type: ignore[arg-type]
            "background color",
        ),
    ],
)
def test_rejects_invalid_option_types(
    tmp_path: Path,
    options: ConversionOptions,
    message: str,
) -> None:
    source = tmp_path / "slides.pdf"
    make_pdf(source, [(160, 90)])

    with pytest.raises(ConversionError, match=message):
        convert_pdf_to_pptx(source, tmp_path / "slides.pptx", options=options)


def test_total_encoded_image_limit_fails_cleanly(tmp_path: Path) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])

    with pytest.raises(ConversionError, match="too large"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, max_total_image_bytes=1),
        )

    assert not destination.exists()
    assert temporary_outputs(destination) == []


def test_page_pixel_limit_fails_before_rendering(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    render_calls = 0
    original_get_pixmap = pymupdf.Page.get_pixmap

    def tracked_get_pixmap(page, *args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal render_calls
        render_calls += 1
        return original_get_pixmap(page, *args, **kwargs)

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", tracked_get_pixmap)

    with pytest.raises(ConversionError, match="page 1 is too large"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, max_pixels_per_page=100),
        )

    assert render_calls == 0
    assert not destination.exists()


def test_releases_each_native_pixmap_before_rendering_the_next_page(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90), (160, 90), (160, 90)])
    original_get_pixmap = pymupdf.Page.get_pixmap
    previous_pixmap: weakref.ReferenceType[pymupdf.Pixmap] | None = None
    retained_before_next_render: list[bool] = []

    def tracked_get_pixmap(page, *args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal previous_pixmap
        gc.collect()
        if previous_pixmap is not None:
            retained_before_next_render.append(previous_pixmap() is not None)
        pixmap = original_get_pixmap(page, *args, **kwargs)
        previous_pixmap = weakref.ref(pixmap)
        return pixmap

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", tracked_get_pixmap)

    convert_pdf_to_pptx(
        source,
        destination,
        options=ConversionOptions(dpi=72),
    )

    assert retained_before_next_render == [False, False]


@pytest.mark.skipif(sys.platform != "darwin", reason="renameatx_np is macOS-only")
def test_macos_exclusive_rename_never_replaces_existing_file(tmp_path: Path) -> None:
    source = tmp_path / "temporary.pptx"
    destination = tmp_path / "slides.pptx"
    source.write_bytes(b"new")
    destination.write_bytes(b"existing")

    with pytest.raises(FileExistsError):
        converter._macos_rename_exclusive(source, destination)

    assert source.read_bytes() == b"new"
    assert destination.read_bytes() == b"existing"

    destination.unlink()
    assert converter._macos_rename_exclusive(source, destination) is True
    assert not source.exists()
    assert destination.read_bytes() == b"new"


def test_unsupported_exclusive_rename_uses_exfat_network_safe_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])

    monkeypatch.setattr(
        converter,
        "_macos_rename_exclusive",
        lambda _source, _destination: False,
    )

    def forbidden_hard_link(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("the compatibility fallback must not require hard links")

    monkeypatch.setattr(converter.os, "link", forbidden_hard_link)

    convert_pdf_to_pptx(
        source,
        destination,
        options=ConversionOptions(dpi=72, overwrite=False),
    )

    assert len(Presentation(destination).slides) == 1
    assert temporary_outputs(destination) == []


def test_fallback_loses_creation_race_without_overwriting_competing_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    original_open = converter.os.open
    race_injected = False

    monkeypatch.setattr(
        converter,
        "_macos_rename_exclusive",
        lambda _source, _destination: False,
    )

    def racing_open(path, flags, mode=0o777, *, dir_fd=None):  # type: ignore[no-untyped-def]
        nonlocal race_injected
        if (
            not race_injected
            and Path(path) == destination
            and flags & os.O_CREAT
            and flags & os.O_EXCL
        ):
            race_injected = True
            destination.write_bytes(b"created-by-another-process")
        if dir_fd is None:
            return original_open(path, flags, mode)
        return original_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(converter.os, "open", racing_open)

    with pytest.raises(ConversionError, match="was not overwritten"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=False),
        )

    assert race_injected is True
    assert destination.read_bytes() == b"created-by-another-process"
    assert temporary_outputs(destination) == []


def test_new_file_created_during_conversion_is_not_overwritten(tmp_path: Path) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])

    def create_competing_file(event) -> None:  # type: ignore[no-untyped-def]
        if event.phase == "finalizing":
            destination.write_bytes(b"created-by-another-process")

    with pytest.raises(ConversionError, match="was not overwritten"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=False),
            progress=create_competing_file,
        )

    assert destination.read_bytes() == b"created-by-another-process"


def test_explicit_overwrite_replaces_existing_output(tmp_path: Path) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    destination.write_bytes(b"old")

    convert_pdf_to_pptx(
        source,
        destination,
        options=ConversionOptions(dpi=72, overwrite=True),
    )

    presentation = Presentation(destination)
    assert len(presentation.slides) == 1


def test_saved_package_and_destination_directory_are_synced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    destination.write_bytes(b"old")
    original_fsync = converter.os.fsync
    synced_kinds: list[str] = []

    def tracked_fsync(file_descriptor: int) -> None:
        mode = os.fstat(file_descriptor).st_mode
        synced_kinds.append("directory" if stat.S_ISDIR(mode) else "file")
        original_fsync(file_descriptor)

    monkeypatch.setattr(converter.os, "fsync", tracked_fsync)

    convert_pdf_to_pptx(
        source,
        destination,
        options=ConversionOptions(dpi=72, overwrite=True),
    )

    assert "file" in synced_kinds
    if os.name != "nt":
        assert "directory" in synced_kinds
    assert len(Presentation(destination).slides) == 1


def test_rejects_directory_destination_before_rendering(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "folder.pptx"
    make_pdf(source, [(160, 90)])
    destination.mkdir()
    render_calls = 0
    original_get_pixmap = pymupdf.Page.get_pixmap

    def tracked_get_pixmap(page, *args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal render_calls
        render_calls += 1
        return original_get_pixmap(page, *args, **kwargs)

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", tracked_get_pixmap)

    with pytest.raises(ConversionError, match="points to a folder"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=True),
        )

    assert render_calls == 0
    assert destination.is_dir()


def test_render_failure_is_normalized_and_preserves_existing_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    destination.write_bytes(b"existing")

    def fail_render(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise RuntimeError("damaged page stream")

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", fail_render)

    with pytest.raises(ConversionError, match="render page 1"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=True),
        )

    assert destination.read_bytes() == b"existing"
    assert temporary_outputs(destination) == []


def test_png_failure_is_normalized_and_releases_the_pixmap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    original_get_pixmap = pymupdf.Page.get_pixmap
    pixmap_reference: weakref.ReferenceType[pymupdf.Pixmap] | None = None

    class FailingPixmap:
        def __init__(self, wrapped: pymupdf.Pixmap) -> None:
            self._wrapped = wrapped
            self.width = wrapped.width
            self.height = wrapped.height

        def tobytes(self, output: str) -> bytes:
            raise ValueError(f"cannot encode {output}")

    def failing_get_pixmap(page, *args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal pixmap_reference
        pixmap = original_get_pixmap(page, *args, **kwargs)
        pixmap_reference = weakref.ref(pixmap)
        return FailingPixmap(pixmap)

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", failing_get_pixmap)

    with pytest.raises(ConversionError, match="encode page 1"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72),
        )

    gc.collect()
    assert pixmap_reference is not None
    assert pixmap_reference() is None
    assert not destination.exists()
    assert temporary_outputs(destination) == []


def test_malformed_path_is_normalized_as_conversion_error(tmp_path: Path) -> None:
    source = tmp_path / "slides.pdf"
    make_pdf(source, [(160, 90)])

    with pytest.raises(ConversionError, match="path is invalid"):
        inspect_pdf("broken\0path.pdf")

    with pytest.raises(ConversionError, match="path is invalid"):
        convert_pdf_to_pptx(source, "broken\0path.pptx")


def test_progress_callback_failure_is_normalized_and_preserves_output(
    tmp_path: Path,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    destination.write_bytes(b"existing")

    def fail_progress(_event) -> None:  # type: ignore[no-untyped-def]
        raise RuntimeError("receiver was deleted")

    with pytest.raises(ConversionError, match="update conversion progress"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=True),
            progress=fail_progress,
        )

    assert destination.read_bytes() == b"existing"
    assert temporary_outputs(destination) == []


def test_done_callback_failure_reports_that_output_was_created(tmp_path: Path) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])

    def fail_done(event) -> None:  # type: ignore[no-untyped-def]
        if event.phase == "done":
            raise RuntimeError("receiver was deleted")

    with pytest.raises(ConversionError, match="created successfully"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=False),
            progress=fail_done,
        )

    assert len(Presentation(destination).slides) == 1
    assert temporary_outputs(destination) == []


def test_save_failure_is_normalized_and_removes_temp_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    destination.write_bytes(b"existing")
    original_presentation = converter.Presentation

    def fail_save(path: Path) -> None:
        raise OSError("disk full")

    def presentation_factory():  # type: ignore[no-untyped-def]
        return PresentationProxy(original_presentation(), fail_save)

    monkeypatch.setattr(converter, "Presentation", presentation_factory)

    with pytest.raises(ConversionError, match="save the PowerPoint"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=True),
        )

    assert destination.read_bytes() == b"existing"
    assert temporary_outputs(destination) == []


def test_promote_failure_is_normalized_and_removes_temp_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    destination.write_bytes(b"existing")

    def fail_replace(source_path: Path, destination_path: Path) -> None:
        raise OSError(f"cannot replace {source_path} with {destination_path}")

    monkeypatch.setattr(converter.os, "replace", fail_replace)

    with pytest.raises(ConversionError, match="finish the output"):
        convert_pdf_to_pptx(
            source,
            destination,
            options=ConversionOptions(dpi=72, overwrite=True),
        )

    assert destination.read_bytes() == b"existing"
    assert temporary_outputs(destination) == []


@pytest.mark.skipif(
    not hasattr(os, "chflags") or not hasattr(stat, "UF_HIDDEN"),
    reason="macOS file flags are unavailable",
)
@pytest.mark.parametrize("overwrite", [False, True])
def test_final_output_clears_hidden_temp_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    overwrite: bool,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source, [(160, 90)])
    if overwrite:
        destination.write_bytes(b"old")

    original_mkstemp = converter.tempfile.mkstemp

    def hidden_mkstemp(*args, **kwargs):  # type: ignore[no-untyped-def]
        file_descriptor, filename = original_mkstemp(*args, **kwargs)
        file_stat = os.stat(filename)
        os.chflags(filename, file_stat.st_flags | stat.UF_HIDDEN)
        return file_descriptor, filename

    monkeypatch.setattr(converter.tempfile, "mkstemp", hidden_mkstemp)

    convert_pdf_to_pptx(
        source,
        destination,
        options=ConversionOptions(dpi=72, overwrite=overwrite),
    )

    assert not destination.stat().st_flags & stat.UF_HIDDEN
    assert len(Presentation(destination).slides) == 1


def test_raw_exclusive_copy_opens_both_files_in_binary_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "binary-source.pptx"
    destination = tmp_path / "binary-destination.pptx"
    source.write_bytes(b"PK\\r\\n\x1a\x00binary-payload")
    real_open = converter.os.open
    native_binary_flag = getattr(converter.os, "O_BINARY", 0)
    binary_flag = native_binary_flag or (1 << 29)
    observed_flags: list[int] = []

    def recording_open(  # type: ignore[no-untyped-def]
        path,
        flags,
        mode=0o777,
        *,
        dir_fd=None,
    ):
        observed_flags.append(flags)
        native_flags = flags if native_binary_flag else flags & ~binary_flag
        if dir_fd is None:
            return real_open(path, native_flags, mode)
        return real_open(path, native_flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(converter.os, "O_BINARY", binary_flag, raising=False)
    monkeypatch.setattr(converter.os, "open", recording_open)

    converter._copy_file_exclusive(source, destination, None)
    converter._sync_file(destination)

    assert destination.read_bytes() == source.read_bytes()
    assert len(observed_flags) >= 3
    assert all(flags & binary_flag for flags in observed_flags[:3])
    access_mode_mask = os.O_WRONLY | os.O_RDWR
    assert observed_flags[2] & access_mode_mask == os.O_WRONLY


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="Windows file attributes are unavailable",
)
def test_windows_hidden_flag_is_cleared_without_changing_other_attributes(
    tmp_path: Path,
) -> None:
    output = tmp_path / "attribute-test.pptx"
    output.write_bytes(b"test")
    not_content_indexed = 0x00002000
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_file_attributes = kernel32.GetFileAttributesW
    get_file_attributes.argtypes = [ctypes.c_wchar_p]
    get_file_attributes.restype = ctypes.c_uint32
    set_file_attributes = kernel32.SetFileAttributesW
    set_file_attributes.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
    set_file_attributes.restype = ctypes.c_int

    initial_attributes = int(get_file_attributes(str(output)))
    requested_attributes = (
        initial_attributes
        | converter._FILE_ATTRIBUTE_HIDDEN
        | not_content_indexed
    )
    assert set_file_attributes(str(output), requested_attributes)

    converter._clear_windows_hidden_flag(output)

    final_attributes = int(get_file_attributes(str(output)))
    assert not final_attributes & converter._FILE_ATTRIBUTE_HIDDEN
    assert final_attributes & not_content_indexed


def test_rejects_encrypted_pdf(tmp_path: Path) -> None:
    source = tmp_path / "secret.pdf"
    document = pymupdf.open()
    document.new_page(width=160, height=90)
    document.save(
        source,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner-password",
        user_pw="user-password",
    )
    document.close()

    with pytest.raises(EncryptedPdfError):
        inspect_pdf(source)
