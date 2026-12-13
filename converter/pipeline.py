from __future__ import annotations

from pathlib import Path

import pymupdf

from .epub import EpubBuilder, first_page_cover, render_cover_image
from .extract import document_outline, extract_document
from .inspect import inspect_pdf
from .models import ConvertOptions, ProgressFn
from .ocr import tesseract_available
from .structure import build_book_blocks, split_chapters
from .textutil import language_to_ocr


def convert_pdf(
    pdf_path: str,
    output_path: str,
    options: ConvertOptions,
    progress: ProgressFn | None = None,
) -> str:
    source = Path(pdf_path)
    if not source.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    def report(stage: str, current: int, total: int, message: str) -> None:
        if progress:
            progress(stage, current, total, message)

    report("inspect", 0, 1, "Opening PDF")
    info = inspect_pdf(str(source))
    if not options.title:
        options.title = info.title
    if not options.language:
        options.language = info.language
    if options.ocr and not options.ocr_language:
        options.ocr_language = language_to_ocr(options.language)
    if options.ocr and info.scanned and not tesseract_available():
        raise RuntimeError(
            "This PDF looks scanned, and Tesseract is not installed. "
            "Install tesseract-ocr to convert image-only books."
        )

    doc = pymupdf.open(source)
    try:
        if doc.is_encrypted and not doc.authenticate(""):
            raise ValueError("This PDF is password-protected.")
        report("extract", 0, doc.page_count, "Extracting book text")
        pages = extract_document(
            doc,
            ocr=options.ocr,
            ocr_language=options.ocr_language or language_to_ocr(options.language),
            progress=progress,
        )
        outline = document_outline(doc)
    finally:
        doc.close()

    report("structure", 0, 1, "Rebuilding chapters and paragraphs")
    blocks = build_book_blocks(pages)
    chapters = split_chapters(blocks, options.title, outline)
    report("structure", 1, 1, f"Built {len(chapters)} chapter{'s' if len(chapters) != 1 else ''}")

    cover = None
    if options.cover_path:
        cover = render_cover_image(options.cover_path, None)
    elif options.use_first_page_cover:
        cover = render_cover_image(None, first_page_cover(str(source)))

    report("epub", 0, 1, "Writing EPUB")
    EpubBuilder(options, chapters, cover).write(output_path)
    report("done", 1, 1, "EPUB ready")
    return output_path
