from __future__ import annotations

import io
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw


def write_sample_pdf(path: Path) -> Path:
    doc = pymupdf.open()

    def add_page(chapter: str | None, lines: list[tuple[float, str]], page_no: int) -> None:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 40), "Sample Book", fontsize=9)
        y = 96
        if chapter:
            page.insert_text((72, y), chapter, fontsize=22)
            y += 42
        for indent, text in lines:
            page.insert_text((72 + indent, y), text, fontsize=12, fontname="times-roman")
            y += 16 if indent == 0 else 28
        page.insert_text((300, 810), str(page_no), fontsize=9)

    add_page(
        "Chapter 1",
        [
            (18, "The mountain kept its silence while the village woke."),
            (0, "Mara walked the ridge with exam-"),
            (0, "ple care, counting each stone under her boots."),
            (18, "A second paragraph starts after a pause."),
            (0, "The wind carried pine resin and the smell of rain."),
        ],
        1,
    )
    add_page(
        None,
        [
            (18, "The path continued down toward the river."),
            (0, "She remembered the old map and the missing bridge."),
        ],
        2,
    )
    add_page(
        "Chapter 2",
        [
            (18, "Morning arrived without ceremony."),
            (0, "The baker opened his shutters and the square filled."),
            (18, "By noon the clouds had gathered over the pass."),
        ],
        3,
    )
    doc.set_metadata({"title": "Sample Book", "author": "A. Writer"})
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    doc.close()
    return path


def write_striped_figure_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 90), "The verse is shown below.", fontsize=12)
    page.insert_text((300, 200), "1 2", fontsize=8)
    figure = Image.new("RGB", (280, 90), "white")
    ImageDraw.Draw(figure).rectangle((20, 30, 260, 48), fill=(20, 20, 20))
    top = 140
    for row in range(figure.height):
        strip = figure.crop((0, row, figure.width, row + 1))
        buffer = io.BytesIO()
        strip.save(buffer, format="PNG")
        y0 = top + row * 0.8
        page.insert_image(pymupdf.Rect(120, y0, 400, y0 + 0.8), stream=buffer.getvalue())
    page.insert_text((72, 250), "The paragraph continues after the figure.", fontsize=12)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    doc.close()
    return path


def write_scanned_pdf(path: Path) -> Path:
    src = pymupdf.open()
    page = src.new_page(width=595, height=842)
    page.insert_text((72, 90), "Chapter 1", fontsize=22)
    page.insert_text((72, 140), "The scanned page still carries a full sentence.", fontsize=14)
    pix = page.get_pixmap(dpi=180)
    scan = pymupdf.open()
    scan_page = scan.new_page(width=595, height=842)
    scan_page.insert_image(scan_page.rect, pixmap=pix)
    path.parent.mkdir(parents=True, exist_ok=True)
    scan.save(path)
    scan.close()
    src.close()
    return path
