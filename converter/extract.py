from __future__ import annotations

from typing import Optional

import pymupdf

from .models import ImageItem, Line, PageContent, Span
from .ocr import ocr_textpage, page_has_native_text
from .textutil import collapse_ws, is_note_marker, normalize_text, repair_ce_letters

TEXT_FLAGS = pymupdf.TEXTFLAGS_DICT


def _is_bold(font: str, flags: int) -> bool:
    name = (font or "").lower()
    return bool(flags & pymupdf.TEXT_FONT_BOLD) or "bold" in name or "black" in name or "heavy" in name


def _is_italic(font: str, flags: int) -> bool:
    name = (font or "").lower()
    return bool(flags & pymupdf.TEXT_FONT_ITALIC) or "italic" in name or "oblique" in name


def _is_superscript(flags: int) -> bool:
    return bool(flags & pymupdf.TEXT_FONT_SUPERSCRIPT)


def _drop_note_markers(spans: list[Span]) -> list[Span]:
    if not spans:
        return spans
    body_size = max((span.size for span in spans if not span.superscript), default=max(span.size for span in spans))
    kept: list[Span] = []
    for span in spans:
        marker = is_note_marker(span.text)
        smaller = body_size > 0 and span.size <= body_size * 0.75
        if marker and (span.superscript or smaller):
            continue
        kept.append(span)
    return kept


def _line_from_dict(raw: dict, page_number: int) -> Optional[Line]:
    spans: list[Span] = []
    for item in raw.get("spans") or []:
        font = item.get("font") or ""
        text = repair_ce_letters(normalize_text(item.get("text") or ""), font)
        if not text:
            continue
        bbox = tuple(item.get("bbox") or (0, 0, 0, 0))
        flags = int(item.get("flags") or 0)
        size = float(item.get("size") or 0)
        spans.append(
            Span(
                text=text,
                font=font,
                size=size,
                bold=_is_bold(font, flags),
                italic=_is_italic(font, flags),
                superscript=_is_superscript(flags),
                bbox=bbox,  # type: ignore[arg-type]
            )
        )
    spans = _drop_note_markers(spans)
    if not spans:
        return None
    text = collapse_ws(" ".join(span.text for span in spans))
    if not text:
        return None
    bbox = tuple(raw.get("bbox") or spans[0].bbox)
    size = max(span.size for span in spans)
    bold = all(span.bold for span in spans) or (
        sum(1 for span in spans if span.bold) >= max(1, len(spans) // 2)
        and size >= max(span.size for span in spans)
    )
    italic = all(span.italic for span in spans)
    return Line(
        spans=spans,
        bbox=bbox,  # type: ignore[arg-type]
        text=text,
        size=size,
        bold=bool(bold),
        italic=bool(italic),
        page=page_number,
    )


def _image_from_block(block: dict, page_number: int) -> Optional[ImageItem]:
    data = block.get("image")
    if not data:
        return None
    width = int(block.get("width") or 0)
    height = int(block.get("height") or 0)
    if width < 40 or height < 40:
        return None
    bbox = tuple(block.get("bbox") or (0, 0, 0, 0))
    ext = (block.get("ext") or "png").lower()
    if ext == "jpeg":
        ext = "jpg"
    return ImageItem(
        data=data,
        ext=ext if ext in {"png", "jpg", "gif", "webp"} else "png",
        bbox=bbox,  # type: ignore[arg-type]
        page=page_number,
        width=width,
        height=height,
    )


def _render_page_image(page: pymupdf.Page) -> ImageItem:
    pix = page.get_pixmap(matrix=pymupdf.Matrix(1.6, 1.6), alpha=False)
    data = pix.tobytes("jpeg")
    return ImageItem(
        data=data,
        ext="jpg",
        bbox=(0, 0, page.rect.width, page.rect.height),
        page=page.number + 1,
        width=pix.width,
        height=pix.height,
    )


def extract_page(
    page: pymupdf.Page,
    *,
    ocr: bool,
    ocr_language: str,
) -> PageContent:
    page_number = page.number + 1
    content = PageContent(
        number=page_number,
        width=float(page.rect.width),
        height=float(page.rect.height),
    )
    native = page_has_native_text(page)
    content.scanned = not native
    textpage = None
    if content.scanned and ocr:
        textpage = ocr_textpage(page, ocr_language)
        content.used_ocr = True

    raw = page.get_text("dict", flags=TEXT_FLAGS, textpage=textpage)
    for block in raw.get("blocks") or []:
        kind = block.get("type", 0)
        if kind == 0:
            for raw_line in block.get("lines") or []:
                direction = raw_line.get("dir") or (1, 0)
                if abs(direction[0]) < 0.7:
                    continue
                line = _line_from_dict(raw_line, page_number)
                if line:
                    content.lines.append(line)
        elif kind == 1 and not content.used_ocr:
            image = _image_from_block(block, page_number)
            if image:
                content.images.append(image)

    if content.scanned and not ocr:
        content.images = [_render_page_image(page)]
        content.lines = []
    elif content.scanned and ocr and not content.lines:
        content.images = [_render_page_image(page)]

    content.lines.sort(key=lambda line: (round(line.y0, 1), line.x0))
    content.images.sort(key=lambda image: (image.bbox[1], image.bbox[0]))
    return content


def extract_document(
    doc: pymupdf.Document,
    *,
    ocr: bool,
    ocr_language: str,
    progress=None,
) -> list[PageContent]:
    pages: list[PageContent] = []
    total = doc.page_count
    for index, page in enumerate(doc):
        if progress:
            progress("extract", index + 1, total, f"Reading page {index + 1} of {total}")
        pages.append(extract_page(page, ocr=ocr, ocr_language=ocr_language))
    return pages


def document_outline(doc: pymupdf.Document) -> list[tuple[int, str, int]]:
    outline: list[tuple[int, str, int]] = []
    try:
        toc = doc.get_toc(simple=True) or []
    except Exception:
        return outline
    for entry in toc:
        if len(entry) < 3:
            continue
        level, title, page = entry[0], str(entry[1] or "").strip(), int(entry[2] or 0)
        if title and page > 0:
            outline.append((int(level), title, page))
    return outline
