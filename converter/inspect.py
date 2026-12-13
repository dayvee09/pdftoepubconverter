from __future__ import annotations

import base64
from pathlib import Path

import pymupdf

from .models import InspectResult
from .ocr import page_has_native_text, tesseract_available


def _language_from_meta(meta: dict) -> str:
    raw = (meta.get("language") or meta.get("lang") or "").strip()
    if not raw:
        return "en"
    return raw.split("-")[0].split("_")[0].lower()[:8] or "en"


def inspect_pdf(path: str) -> InspectResult:
    pdf = Path(path)
    if not pdf.is_file():
        raise FileNotFoundError(f"PDF not found: {path}")
    doc = pymupdf.open(pdf)
    try:
        if doc.is_encrypted and not doc.authenticate(""):
            raise ValueError("This PDF is password-protected.")
        meta = doc.metadata or {}
        title = (meta.get("title") or pdf.stem).strip() or pdf.stem
        authors = (meta.get("author") or "").strip()
        language = _language_from_meta(meta)
        scanned_pages = 0
        sample_indexes = list(range(doc.page_count))
        if doc.page_count > 12:
            step = max(1, doc.page_count // 12)
            sample_indexes = list(range(0, doc.page_count, step))[:12]
        for index in sample_indexes:
            if not page_has_native_text(doc[index]):
                scanned_pages += 1
        scanned = bool(sample_indexes) and scanned_pages >= max(1, int(len(sample_indexes) * 0.6))
        thumb = ""
        if doc.page_count:
            pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(0.35, 0.35), alpha=False)
            thumb = "data:image/jpeg;base64," + base64.b64encode(pix.tobytes("jpeg")).decode("ascii")
        return InspectResult(
            title=title,
            authors=authors,
            language=language,
            page_count=doc.page_count,
            scanned=scanned,
            scanned_pages=scanned_pages,
            thumbnail_data_url=thumb,
            ocr_available=tesseract_available(),
        )
    finally:
        doc.close()
