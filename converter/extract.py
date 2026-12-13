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


def _bbox_union(boxes: list[tuple[float, float, float, float]]) -> tuple[float, float, float, float]:
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def _strip_belongs(cluster: list[tuple[float, float, float, float]], bbox: tuple[float, float, float, float]) -> bool:
    union = _bbox_union(cluster)
    overlap = min(union[2], bbox[2]) - max(union[0], bbox[0])
    span = min(union[2] - union[0], bbox[2] - bbox[0])
    if span <= 0 or overlap / span < 0.7:
        return False
    gap = bbox[1] - union[3]
    return -1.0 <= gap <= 2.5


def _render_clip(page: pymupdf.Page, bbox: tuple[float, float, float, float], page_number: int) -> ImageItem:
    pad = 3
    rect = pymupdf.Rect(bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad) & page.rect
    pix = page.get_pixmap(matrix=pymupdf.Matrix(2.4, 2.4), clip=rect, alpha=False)
    return ImageItem(
        data=pix.tobytes("png"),
        ext="png",
        bbox=(float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)),
        page=page_number,
        width=pix.width,
        height=pix.height,
    )


def collect_page_images(page: pymupdf.Page, blocks: list[dict], page_number: int) -> list[ImageItem]:
    """Keep normal figures, and rebuild figures stored as one-pixel image strips."""
    images: list[ImageItem] = []
    strips: list[tuple[float, float, float, float]] = []
    for block in blocks:
        if block.get("type", 0) != 1:
            continue
        image = _image_from_block(block, page_number)
        if image is None:
            continue
        box_w = image.bbox[2] - image.bbox[0]
        box_h = image.bbox[3] - image.bbox[1]
        if box_h <= 3 and box_w >= 40:
            strips.append(image.bbox)
            continue
        if image.width >= 40 and image.height >= 40 and box_w >= 40 and box_h >= 40:
            images.append(image)

    strips.sort(key=lambda box: (box[1], box[0]))
    clusters: list[list[tuple[float, float, float, float]]] = []
    for bbox in strips:
        for cluster in clusters:
            if _strip_belongs(cluster, bbox):
                cluster.append(bbox)
                break
        else:
            clusters.append([bbox])

    for cluster in clusters:
        union = _bbox_union(cluster)
        if len(cluster) < 8:
            continue
        if union[2] - union[0] < 40 or union[3] - union[1] < 40:
            continue
        images.append(_render_clip(page, union, page_number))
    images.sort(key=lambda image: (image.bbox[1], image.bbox[0]))
    return images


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
    blocks = raw.get("blocks") or []
    for block in blocks:
        if block.get("type", 0) != 0:
            continue
        for raw_line in block.get("lines") or []:
            direction = raw_line.get("dir") or (1, 0)
            if abs(direction[0]) < 0.7:
                continue
            line = _line_from_dict(raw_line, page_number)
            if line:
                content.lines.append(line)
    if not content.used_ocr:
        content.images = collect_page_images(page, blocks, page_number)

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
