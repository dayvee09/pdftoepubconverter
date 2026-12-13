from __future__ import annotations

import shutil
from typing import Optional

import pymupdf


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def page_has_native_text(page: pymupdf.Page, min_chars: int = 40) -> bool:
    text = page.get_text("text") or ""
    letters = sum(1 for ch in text if ch.isalnum())
    return letters >= min_chars


def ocr_textpage(page: pymupdf.Page, language: str = "eng+fra") -> Optional[pymupdf.TextPage]:
    if not tesseract_available():
        raise RuntimeError(
            "Tesseract is required to read scanned PDFs. Install tesseract-ocr "
            "and the English/French language packs."
        )
    try:
        return page.get_textpage_ocr(language=language, dpi=300, full=True)
    except Exception as exc:  # pragma: no cover - depends on local Tesseract
        raise RuntimeError(f"OCR failed on page {page.number + 1}: {exc}") from exc
