"""Rastrio desktop application."""

from .converter import (
    ConversionCancelled,
    ConversionError,
    ConversionOptions,
    ConversionResult,
    PdfInfo,
    convert_pdf_to_pptx,
    default_output_path,
    inspect_pdf,
)

__all__ = [
    "ConversionCancelled",
    "ConversionError",
    "ConversionOptions",
    "ConversionResult",
    "PdfInfo",
    "convert_pdf_to_pptx",
    "default_output_path",
    "inspect_pdf",
]

__version__ = "0.4.0-beta.1"
