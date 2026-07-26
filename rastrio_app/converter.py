from __future__ import annotations

import ctypes
import errno
import os
import stat
import sys
import tempfile
import threading
from contextlib import suppress
from dataclasses import dataclass
from io import BytesIO
from math import isclose
from pathlib import Path
from typing import Callable

import pymupdf
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches


ProgressCallback = Callable[["ProgressEvent"], None]
PAGE_RATIO_REL_TOLERANCE = 1e-4
PAGE_RATIO_ABS_TOLERANCE = 1e-6


class ConversionError(RuntimeError):
    """Base exception for conversion errors that can be shown to a user."""


class InvalidPdfError(ConversionError):
    """Raised when the source cannot be opened as a usable PDF."""


class EncryptedPdfError(ConversionError):
    """Raised when a PDF requires a password."""


class ConversionCancelled(ConversionError):
    """Raised after a user requests cancellation."""


@dataclass(frozen=True, slots=True)
class ConversionOptions:
    dpi: int = 220
    overwrite: bool = True
    # Standard 16:9 presentation pages stay below 9 MP at the 600 DPI API limit.
    max_pixels_per_page: int = 25_000_000
    # python-pptx retains encoded image parts until the final package is saved.
    max_total_image_bytes: int = 256 * 1024 * 1024
    background_rgb: tuple[int, int, int] = (255, 255, 255)


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    phase: str
    completed: int
    total: int
    message: str
    page_number: int | None = None


@dataclass(frozen=True, slots=True)
class PdfInfo:
    path: Path
    page_count: int
    width_points: float
    height_points: float
    aspect_ratio: float
    aspect_label: str
    has_mixed_page_ratios: bool

    def pixel_size_at(self, dpi: int) -> tuple[int, int]:
        return (
            max(1, round(self.width_points * dpi / 72)),
            max(1, round(self.height_points * dpi / 72)),
        )


@dataclass(frozen=True, slots=True)
class ConversionResult:
    source: Path
    destination: Path
    page_count: int
    dpi: int
    slide_width_inches: float
    slide_height_inches: float


def _normalize_path(path: str | Path) -> Path:
    try:
        raw_path = os.fspath(path)
        if not isinstance(raw_path, str) or "\0" in raw_path:
            raise ValueError("path must be text without embedded NUL characters")
        return Path(raw_path).expanduser().resolve()
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ConversionError("The selected file path is invalid.") from exc


def _aspect_label(ratio: float) -> str:
    if abs(ratio - 16 / 9) <= 0.02:
        return "16:9"
    if abs(ratio - 4 / 3) <= 0.02:
        return "4:3"
    if abs(ratio - 3 / 2) <= 0.02:
        return "3:2"
    if abs(ratio - 1) <= 0.02:
        return "1:1"
    return f"{ratio:.3f}:1"


def _page_ratios_match(first_ratio: float, page_ratio: float) -> bool:
    """Return whether two source page ratios should share full-slide geometry."""
    return isclose(
        first_ratio,
        page_ratio,
        rel_tol=PAGE_RATIO_REL_TOLERANCE,
        abs_tol=PAGE_RATIO_ABS_TOLERANCE,
    )


def _open_pdf(path: Path) -> pymupdf.Document:
    if not path.is_file():
        raise InvalidPdfError(f"PDF file not found:\n{path}")
    try:
        document = pymupdf.open(path)
    except Exception as exc:
        raise InvalidPdfError(f"Unable to open PDF:\n{path.name}") from exc
    if not document.is_pdf:
        document.close()
        raise InvalidPdfError("The selected file is not a PDF.")
    if document.needs_pass:
        document.close()
        raise EncryptedPdfError(
            "Password-protected PDFs are not supported in this version."
        )
    if document.page_count < 1:
        document.close()
        raise InvalidPdfError("The PDF contains no pages.")
    return document


def inspect_pdf(path: str | Path) -> PdfInfo:
    source = _normalize_path(path)
    document = _open_pdf(source)
    try:
        try:
            first_rect = document[0].rect
        except (OSError, RuntimeError, ValueError) as exc:
            raise InvalidPdfError("Unable to read the first PDF page.") from exc
        if first_rect.width <= 0 or first_rect.height <= 0:
            raise InvalidPdfError("The first page has an invalid size.")
        first_ratio = first_rect.width / first_rect.height
        mixed = False
        for page_index in range(1, document.page_count):
            page_number = page_index + 1
            try:
                rect = document[page_index].rect
            except (OSError, RuntimeError, ValueError) as exc:
                raise InvalidPdfError(
                    f"Unable to read page {page_number} of the PDF."
                ) from exc
            if rect.width <= 0 or rect.height <= 0:
                raise InvalidPdfError("One or more pages have an invalid size.")
            if not _page_ratios_match(first_ratio, rect.width / rect.height):
                mixed = True
        return PdfInfo(
            path=source,
            page_count=document.page_count,
            width_points=first_rect.width,
            height_points=first_rect.height,
            aspect_ratio=first_ratio,
            aspect_label=_aspect_label(first_ratio),
            has_mixed_page_ratios=mixed,
        )
    finally:
        document.close()


def default_output_path(source: str | Path) -> Path:
    return _normalize_path(source).with_suffix(".pptx")


def _slide_size_for_ratio(ratio: float) -> tuple[float, float]:
    if ratio <= 0:
        raise ConversionError("The slide aspect ratio is invalid.")
    if ratio >= 1:
        height = 7.5
        width = height * ratio
    else:
        width = 7.5
        height = width / ratio
    if max(width, height) > 56 or min(width, height) < 1:
        raise ConversionError(
            "This page aspect ratio is outside PowerPoint's supported slide-size range."
        )
    return width, height


def _fit_inside(
    container_width: int,
    container_height: int,
    image_width: float,
    image_height: float,
) -> tuple[int, int, int, int]:
    if image_width <= 0 or image_height <= 0:
        raise ConversionError("The rendered page size is invalid.")
    if image_width * container_height >= image_height * container_width:
        width = container_width
        height = max(1, round(container_width * image_height / image_width))
        left = 0
        top = (container_height - height) // 2
    else:
        height = container_height
        width = max(1, round(container_height * image_width / image_height))
        left = (container_width - width) // 2
        top = 0
    return left, top, width, height


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise ConversionCancelled("Conversion was canceled.")


def _notify(callback: ProgressCallback | None, event: ProgressEvent) -> None:
    if callback is None:
        return
    try:
        callback(event)
    except ConversionError:
        raise
    except Exception as exc:
        if event.phase == "done":
            raise ConversionError(
                "The PowerPoint file was created successfully, but the app could "
                "not report completion."
            ) from exc
        raise ConversionError(
            "The app could not update conversion progress."
        ) from exc


def _validate_options(options: ConversionOptions) -> None:
    if not isinstance(options.overwrite, bool):
        raise ConversionError("The overwrite option must be true or false.")
    if (
        isinstance(options.dpi, bool)
        or not isinstance(options.dpi, int)
        or not 72 <= options.dpi <= 600
    ):
        raise ConversionError("DPI must be between 72 and 600.")
    if (
        isinstance(options.max_pixels_per_page, bool)
        or not isinstance(options.max_pixels_per_page, int)
        or options.max_pixels_per_page < 1
    ):
        raise ConversionError("The page pixel limit is invalid.")
    if (
        isinstance(options.max_total_image_bytes, bool)
        or not isinstance(options.max_total_image_bytes, int)
        or options.max_total_image_bytes < 1
    ):
        raise ConversionError("The total image-data limit is invalid.")
    if not isinstance(options.background_rgb, (tuple, list)) or len(
        options.background_rgb
    ) != 3:
        raise ConversionError("The background color is invalid.")
    if any(
        isinstance(channel, bool)
        or not isinstance(channel, int)
        or not 0 <= channel <= 255
        for channel in options.background_rgb
    ):
        raise ConversionError("The background color is invalid.")


def _clear_macos_hidden_flag(path: Path) -> None:
    """Remove UF_HIDDEN from a generated file without touching other flags."""
    hidden_flag = getattr(stat, "UF_HIDDEN", 0)
    change_flags = getattr(os, "chflags", None)
    if not hidden_flag or change_flags is None:
        return
    try:
        current_flags = getattr(path.stat(), "st_flags", 0)
        if not current_flags & hidden_flag:
            return
        change_flags(path, current_flags & ~hidden_flag)
    except OSError as exc:
        raise ConversionError(
            "Could not remove the macOS hidden-file attribute from the PowerPoint "
            "file. Choose a different output folder."
        ) from exc


_FILE_ATTRIBUTE_HIDDEN = 0x00000002
_INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF


def _windows_file_attributes(path: Path) -> int:
    """Read Windows attributes without interpreting or changing other bits."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_file_attributes = kernel32.GetFileAttributesW
    get_file_attributes.argtypes = [ctypes.c_wchar_p]
    get_file_attributes.restype = ctypes.c_uint32
    attributes = int(get_file_attributes(str(path)))
    if attributes == _INVALID_FILE_ATTRIBUTES:
        error_number = ctypes.get_last_error() or errno.EIO
        raise OSError(error_number, ctypes.FormatError(error_number), path)
    return attributes


def _clear_windows_hidden_flag(path: Path) -> None:
    """Remove FILE_ATTRIBUTE_HIDDEN while preserving every other attribute."""
    if sys.platform != "win32":
        return
    try:
        attributes = _windows_file_attributes(path)
        if not attributes & _FILE_ATTRIBUTE_HIDDEN:
            return
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        set_file_attributes = kernel32.SetFileAttributesW
        set_file_attributes.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
        set_file_attributes.restype = ctypes.c_int
        if not set_file_attributes(
            str(path),
            attributes & ~_FILE_ATTRIBUTE_HIDDEN,
        ):
            error_number = ctypes.get_last_error() or errno.EIO
            raise OSError(error_number, ctypes.FormatError(error_number), path)
    except OSError as exc:
        raise ConversionError(
            "Could not remove the Windows hidden-file attribute from the "
            "PowerPoint file. Choose a different output folder."
        ) from exc


def _has_hidden_file_attribute(path: Path) -> bool:
    """Return whether a generated file is hidden by platform file metadata."""
    if sys.platform == "darwin":
        return bool(
            getattr(path.stat(), "st_flags", 0)
            & getattr(stat, "UF_HIDDEN", 0)
        )
    if sys.platform == "win32":
        return bool(_windows_file_attributes(path) & _FILE_ATTRIBUTE_HIDDEN)
    return False


def _clear_hidden_file_attribute(path: Path) -> None:
    _clear_macos_hidden_flag(path)
    _clear_windows_hidden_flag(path)


_AT_FDCWD = -2
_RENAME_EXCL = 0x00000004
_COPY_BUFFER_SIZE = 1024 * 1024
_UNSUPPORTED_EXCLUSIVE_RENAME_ERRNOS = {
    errno.EINVAL,
    errno.ENOSYS,
    getattr(errno, "ENOTSUP", errno.EINVAL),
    getattr(errno, "EOPNOTSUPP", errno.EINVAL),
}


def _macos_rename_exclusive(source: Path, destination: Path) -> bool:
    """Atomically rename without replacement, or return False if unsupported."""
    if sys.platform != "darwin":
        return False
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        renameatx_np = libc.renameatx_np
    except (AttributeError, OSError):
        return False

    renameatx_np.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    ]
    renameatx_np.restype = ctypes.c_int
    ctypes.set_errno(0)
    result = renameatx_np(
        _AT_FDCWD,
        os.fsencode(source),
        _AT_FDCWD,
        os.fsencode(destination),
        _RENAME_EXCL,
    )
    if result == 0:
        return True

    error_number = ctypes.get_errno() or errno.EIO
    if error_number == errno.EEXIST:
        raise FileExistsError(
            error_number,
            os.strerror(error_number),
            destination,
        )
    if error_number in _UNSUPPORTED_EXCLUSIVE_RENAME_ERRNOS:
        return False
    raise OSError(error_number, os.strerror(error_number), destination)


def _path_matches_file_identity(path: Path, identity: os.stat_result) -> bool:
    try:
        return os.path.samestat(os.stat(path, follow_symlinks=False), identity)
    except OSError:
        return False


def _unlink_if_same_file(path: Path, identity: os.stat_result) -> None:
    if not _path_matches_file_identity(path, identity):
        return
    with suppress(OSError):
        path.unlink()


def _copy_file_exclusive(
    source: Path,
    destination: Path,
    cancel_event: threading.Event | None,
) -> None:
    """Copy through an O_EXCL descriptor without ever replacing a destination."""
    source_descriptor: int | None = None
    destination_descriptor: int | None = None
    destination_identity: os.stat_result | None = None
    completed = False
    cloexec = getattr(os, "O_CLOEXEC", 0)
    binary = getattr(os, "O_BINARY", 0)
    try:
        source_descriptor = os.open(source, os.O_RDONLY | cloexec | binary)
        source_mode = stat.S_IMODE(os.fstat(source_descriptor).st_mode)
        destination_descriptor = os.open(
            destination,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | cloexec | binary,
            source_mode,
        )
        destination_identity = os.fstat(destination_descriptor)

        while True:
            _check_cancel(cancel_event)
            chunk = os.read(source_descriptor, _COPY_BUFFER_SIZE)
            if not chunk:
                break
            remaining = memoryview(chunk)
            while remaining:
                written = os.write(destination_descriptor, remaining)
                if written <= 0:
                    raise OSError(errno.EIO, "Could not write the output file")
                remaining = remaining[written:]

        os.fsync(destination_descriptor)
        _check_cancel(cancel_event)
        if not _path_matches_file_identity(destination, destination_identity):
            raise ConversionError(
                "The output filename changed while the PowerPoint file was being "
                "created. No existing file was overwritten."
            )
        completed = True
    finally:
        if destination_descriptor is not None:
            with suppress(OSError):
                os.close(destination_descriptor)
        if source_descriptor is not None:
            with suppress(OSError):
                os.close(source_descriptor)
        if not completed and destination_identity is not None:
            _unlink_if_same_file(destination, destination_identity)


def _sync_file(path: Path) -> None:
    descriptor = os.open(
        path,
        os.O_WRONLY
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_BINARY", 0),
    )
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _sync_directory_best_effort(path: Path) -> None:
    """Persist the directory entry where supported by the destination volume."""
    descriptor: int | None = None
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY
            | getattr(os, "O_DIRECTORY", 0)
            | getattr(os, "O_CLOEXEC", 0),
        )
        os.fsync(descriptor)
    except OSError:
        # Some network and FileProvider volumes do not support directory fsync.
        pass
    finally:
        if descriptor is not None:
            with suppress(OSError):
                os.close(descriptor)


def convert_pdf_to_pptx(
    source: str | Path,
    destination: str | Path,
    *,
    options: ConversionOptions = ConversionOptions(),
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> ConversionResult:
    _validate_options(options)
    source_path = _normalize_path(source)
    destination_path = _normalize_path(destination)
    if destination_path.suffix.lower() != ".pptx":
        raise ConversionError("The output file must use the .pptx extension.")
    if destination_path.exists() and destination_path.is_dir():
        raise ConversionError(
            f"The output path points to a folder, not a file:\n{destination_path}"
        )
    if destination_path.exists() and not options.overwrite:
        raise ConversionError(f"The output file already exists:\n{destination_path}")
    if not destination_path.parent.is_dir():
        raise ConversionError(
            f"The output folder could not be found:\n{destination_path.parent}"
        )

    _check_cancel(cancel_event)
    document = _open_pdf(source_path)
    temp_path: Path | None = None
    try:
        total = document.page_count
        try:
            first_rect = document[0].rect
        except (OSError, RuntimeError, ValueError) as exc:
            raise InvalidPdfError("Unable to read the first PDF page.") from exc
        if first_rect.width <= 0 or first_rect.height <= 0:
            raise InvalidPdfError("The first page has an invalid size.")
        deck_ratio = first_rect.width / first_rect.height
        slide_width_inches, slide_height_inches = _slide_size_for_ratio(deck_ratio)

        try:
            presentation = Presentation()
            presentation.slide_width = Inches(slide_width_inches)
            presentation.slide_height = Inches(slide_height_inches)
            blank_layout = presentation.slide_layouts[6]
        except MemoryError as exc:
            raise ConversionError(
                "There is not enough memory to create the PowerPoint presentation."
            ) from exc
        except (OSError, RuntimeError, ValueError) as exc:
            raise ConversionError(
                "Could not initialize the PowerPoint presentation."
            ) from exc

        total_image_bytes = 0

        _notify(
            progress,
            ProgressEvent("opening", 0, total, "Checking PDF…"),
        )

        for index in range(total):
            _check_cancel(cancel_event)
            page_number = index + 1
            try:
                page = document[index]
                rect = page.rect
            except (OSError, RuntimeError, ValueError) as exc:
                raise InvalidPdfError(
                    f"Unable to read page {page_number} of the PDF."
                ) from exc
            if rect.width <= 0 or rect.height <= 0:
                raise InvalidPdfError(
                    f"Page {page_number} has an invalid size."
                )
            estimated_width = max(1, round(rect.width * options.dpi / 72))
            estimated_height = max(1, round(rect.height * options.dpi / 72))
            if estimated_width * estimated_height > options.max_pixels_per_page:
                raise ConversionError(
                    f"The estimated image for page {page_number} is too large. "
                    "Choose a lower quality setting."
                )

            pixmap: pymupdf.Pixmap | None = None
            png_bytes: bytes | None = None
            image_stream: BytesIO | None = None
            try:
                try:
                    pixmap = page.get_pixmap(
                        dpi=options.dpi,
                        colorspace=pymupdf.csRGB,
                        alpha=False,
                        annots=True,
                    )
                except MemoryError as exc:
                    raise ConversionError(
                        f"There is not enough memory to render page {page_number}. "
                        "Choose a lower quality setting."
                    ) from exc
                except (OSError, RuntimeError, ValueError) as exc:
                    raise ConversionError(
                        f"Could not render page {page_number} of the PDF."
                    ) from exc

                _check_cancel(cancel_event)
                if pixmap.width * pixmap.height > options.max_pixels_per_page:
                    raise ConversionError(
                        f"The rendered image for page {page_number} is too large. "
                        "Choose a lower quality setting."
                    )

                try:
                    png_bytes = pixmap.tobytes("png")
                except MemoryError as exc:
                    raise ConversionError(
                        f"There is not enough memory to encode page {page_number}. "
                        "Choose a lower quality setting."
                    ) from exc
                except (OSError, RuntimeError, ValueError) as exc:
                    raise ConversionError(
                        f"Could not encode page {page_number} as an image."
                    ) from exc
                finally:
                    # Do not retain the large native RGB buffer while python-pptx
                    # copies and stores the encoded image data.
                    pixmap = None

                total_image_bytes += len(png_bytes)
                if total_image_bytes > options.max_total_image_bytes:
                    raise ConversionError(
                        "The rendered images would make this presentation too large. "
                        "Choose a lower quality setting or split the PDF."
                    )

                _check_cancel(cancel_event)
                try:
                    image_stream = BytesIO(png_bytes)
                except MemoryError as exc:
                    raise ConversionError(
                        f"There is not enough memory to assemble page {page_number}. "
                        "Choose a lower quality setting."
                    ) from exc
                finally:
                    # BytesIO owns the temporary encoded copy from this point.
                    png_bytes = None

                try:
                    slide = presentation.slides.add_slide(blank_layout)
                    background = slide.shapes.add_shape(
                        MSO_SHAPE.RECTANGLE,
                        0,
                        0,
                        presentation.slide_width,
                        presentation.slide_height,
                    )
                    background.fill.solid()
                    background.fill.fore_color.rgb = RGBColor(
                        *options.background_rgb
                    )
                    background.line.fill.background()

                    page_ratio = rect.width / rect.height
                    if _page_ratios_match(deck_ratio, page_ratio):
                        left, top = 0, 0
                        width = presentation.slide_width
                        height = presentation.slide_height
                    else:
                        left, top, width, height = _fit_inside(
                            presentation.slide_width,
                            presentation.slide_height,
                            rect.width,
                            rect.height,
                        )
                    slide.shapes.add_picture(
                        image_stream,
                        left,
                        top,
                        width=width,
                        height=height,
                    )
                except MemoryError as exc:
                    raise ConversionError(
                        f"There is not enough memory to assemble page {page_number}. "
                        "Choose a lower quality setting."
                    ) from exc
                except (OSError, RuntimeError, ValueError) as exc:
                    raise ConversionError(
                        f"Could not add page {page_number} to the presentation."
                    ) from exc
            finally:
                if image_stream is not None:
                    image_stream.close()
                image_stream = None
                png_bytes = None
                pixmap = None

            _check_cancel(cancel_event)

            completed = page_number
            _notify(
                progress,
                ProgressEvent(
                    "rendering",
                    completed,
                    total,
                    f"Converted {completed} of {total} pages.",
                    page_number=completed,
                ),
            )

        _check_cancel(cancel_event)
        _notify(
            progress,
            ProgressEvent("finalizing", total, total, "Saving PowerPoint file…"),
        )
        _check_cancel(cancel_event)

        try:
            file_descriptor, temp_name = tempfile.mkstemp(
                prefix=f".{destination_path.stem}.",
                suffix=".pptx",
                dir=destination_path.parent,
            )
        except MemoryError as exc:
            raise ConversionError(
                "There is not enough memory to prepare the output file."
            ) from exc
        except PermissionError as exc:
            raise ConversionError(
                "Could not save the output file. Check your write permission for "
                "the output folder."
            ) from exc
        except (OSError, ValueError) as exc:
            raise ConversionError(
                "Could not create a temporary output file. Check the output path "
                "and available disk space."
            ) from exc
        temp_path = Path(temp_name)
        try:
            os.close(file_descriptor)
        except (OSError, ValueError) as exc:
            raise ConversionError(
                "Could not prepare the temporary output file."
            ) from exc

        _check_cancel(cancel_event)
        try:
            presentation.save(temp_path)
        except MemoryError as exc:
            raise ConversionError(
                "There is not enough memory to save the PowerPoint file. "
                "Choose a lower quality setting or split the PDF."
            ) from exc
        except PermissionError as exc:
            raise ConversionError(
                "Could not save the output file. Check whether it is open in "
                "PowerPoint or you have write permission for the folder."
            ) from exc
        except (OSError, RuntimeError, ValueError) as exc:
            raise ConversionError(
                "Could not save the PowerPoint file. Check the output path, "
                "available disk space, and file permissions."
            ) from exc

        # python-pptx writes the package in one blocking call. Honor cancellation
        # immediately after it returns, before any destination can be changed.
        _check_cancel(cancel_event)

        # Finder can mark a dot-prefixed temporary file with UF_HIDDEN, and some
        # Windows locations can attach FILE_ATTRIBUTE_HIDDEN. Promotion keeps
        # those attributes, so remove only the hidden bit before it happens.
        _clear_hidden_file_attribute(temp_path)

        try:
            _sync_file(temp_path)
        except MemoryError as exc:
            raise ConversionError(
                "There is not enough memory to finish writing the PowerPoint file."
            ) from exc
        except PermissionError as exc:
            raise ConversionError(
                "Could not finish writing the PowerPoint file. Check your write "
                "permission for the output folder."
            ) from exc
        except (OSError, ValueError) as exc:
            raise ConversionError(
                "Could not safely finish writing the PowerPoint file. Check the "
                "storage device and available disk space."
            ) from exc

        _check_cancel(cancel_event)
        if options.overwrite:
            try:
                os.replace(temp_path, destination_path)
            except MemoryError as exc:
                raise ConversionError(
                    "There is not enough memory to finish the output file."
                ) from exc
            except PermissionError as exc:
                raise ConversionError(
                    "Could not replace the output file. Check whether it is open "
                    "in PowerPoint or you have write permission for the folder."
                ) from exc
            except (OSError, ValueError) as exc:
                raise ConversionError(
                    "Could not finish the output file. Check the destination path "
                    "and storage device."
                ) from exc
            temp_path = None
        else:
            try:
                renamed = _macos_rename_exclusive(temp_path, destination_path)
                if not renamed:
                    # exFAT, some network shares, and some FileProvider volumes do
                    # not support renameatx_np(RENAME_EXCL). O_EXCL reserves the
                    # destination name without ever replacing a competing file.
                    _copy_file_exclusive(
                        temp_path,
                        destination_path,
                        cancel_event,
                    )
            except MemoryError as exc:
                raise ConversionError(
                    "There is not enough memory to finish the output file."
                ) from exc
            except ConversionCancelled:
                raise
            except ConversionError:
                raise
            except FileExistsError as exc:
                raise ConversionError(
                    f"A file with the same name was created during conversion. "
                    f"The existing file was not overwritten:\n{destination_path}"
                ) from exc
            except (OSError, ValueError) as exc:
                raise ConversionError(
                    "Could not safely create the output file on this storage device. "
                    "Choose a different output folder."
                ) from exc
            if not renamed:
                try:
                    temp_path.unlink()
                except (OSError, ValueError) as exc:
                    raise ConversionError(
                        "The PowerPoint file was created, but its temporary file could "
                        "not be removed."
                    ) from exc
            temp_path = None

        _sync_directory_best_effort(destination_path.parent)

        _notify(
            progress,
            ProgressEvent("done", total, total, "Conversion complete."),
        )
        return ConversionResult(
            source=source_path,
            destination=destination_path,
            page_count=total,
            dpi=options.dpi,
            slide_width_inches=slide_width_inches,
            slide_height_inches=slide_height_inches,
        )
    finally:
        with suppress(Exception):
            document.close()
        if temp_path is not None:
            with suppress(OSError):
                temp_path.unlink(missing_ok=True)
