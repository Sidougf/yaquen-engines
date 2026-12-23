"""PDF-RTL Access: tags, reading order, language and real text for Arabic, Persian, Urdu and Hebrew PDFs."""

from .remediate import PdfError, Report, remediate

__all__ = ["PdfError", "Report", "remediate"]
