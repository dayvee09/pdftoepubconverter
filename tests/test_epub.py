from __future__ import annotations

import zipfile
from pathlib import Path

from converter.inspect import inspect_pdf
from converter.models import ConvertOptions
from converter.pipeline import convert_pdf
from tests.helpers import write_sample_pdf, write_scanned_pdf, write_striped_figure_pdf


def _read_epub(path: Path) -> zipfile.ZipFile:
    archive = zipfile.ZipFile(path)
    names = archive.namelist()
    assert names[0] == "mimetype"
    assert archive.read("mimetype") == b"application/epub+zip"
    return archive


def test_sample_pdf_becomes_book_like_epub(tmp_path: Path):
    pdf = write_sample_pdf(tmp_path / "sample.pdf")
    info = inspect_pdf(str(pdf))
    assert info.page_count == 3
    assert info.title == "Sample Book"
    assert not info.scanned

    epub = tmp_path / "sample.epub"
    convert_pdf(
        str(pdf),
        str(epub),
        ConvertOptions(title="Sample Book", authors="A. Writer", language="en", ocr=False),
    )

    with _read_epub(epub) as archive:
        names = archive.namelist()
        assert "OEBPS/content.opf" in names
        assert "OEBPS/nav.xhtml" in names
        assert "OEBPS/toc.ncx" in names
        assert "OEBPS/styles/book.css" in names
        assert "OEBPS/images/cover.jpg" in names

        opf = archive.read("OEBPS/content.opf").decode()
        assert "Sample Book" in opf
        assert "A. Writer" in opf
        assert "<dc:language>en</dc:language>" in opf

        nav = archive.read("OEBPS/nav.xhtml").decode()
        assert "Chapter 1" in nav
        assert "Chapter 2" in nav

        chapters = [name for name in names if name.startswith("OEBPS/text/chapter-")]
        assert len(chapters) == 2
        chapter_one = archive.read(chapters[0]).decode()
        assert "example care" in chapter_one
        assert "exam-" not in chapter_one
        assert "Sample Book" not in chapter_one
        assert "<h1>Chapter 1</h1>" in chapter_one
        assert 'class="first"' in chapter_one
        assert "A second paragraph starts after a pause." in chapter_one

        css = archive.read("OEBPS/styles/book.css").decode()
        assert "text-indent: 1.35em" in css
        assert "page-break-before: always" in css


def test_superscript_footnote_markers_are_removed(tmp_path: Path):
    import pymupdf

    pdf = tmp_path / "notes.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_htmlbox(
        pymupdf.Rect(72, 72, 520, 220),
        "<p>They stood down at Angel Fields.<sup>12</sup> Litvan looked worried.</p>"
        "<p>This is a revolution!<sup>13</sup> The crowd began to thin out in 1962.</p>",
    )
    doc.save(pdf)
    doc.close()

    epub = tmp_path / "notes.epub"
    convert_pdf(str(pdf), str(epub), ConvertOptions(title="Notes", language="en", ocr=False))
    with _read_epub(epub) as archive:
        html = " ".join(
            archive.read(name).decode()
            for name in archive.namelist()
            if name.startswith("OEBPS/text/chapter-")
        )
        assert "Angel Fields." in html
        assert "Litvan looked worried." in html
        assert "Fields. 12" not in html
        assert "Fields.12" not in html
        assert "revolution! 13" not in html
        assert "revolution!13" not in html
        assert "1962" in html


def test_scanned_pdf_ocr_recovers_text(tmp_path: Path):
    pdf = write_scanned_pdf(tmp_path / "scan.pdf")
    info = inspect_pdf(str(pdf))
    assert info.scanned

    epub = tmp_path / "scan.epub"
    convert_pdf(
        str(pdf),
        str(epub),
        ConvertOptions(title="Scan Book", language="en", ocr=True),
    )
    with _read_epub(epub) as archive:
        chapter = next(name for name in archive.namelist() if "chapter-" in name)
        html = archive.read(chapter).decode()
        assert "scanned page still carries a full sentence" in html.lower()


def test_sliced_figure_is_rebuilt_into_the_epub(tmp_path: Path):
    pdf = write_striped_figure_pdf(tmp_path / "strips.pdf")
    epub = tmp_path / "strips.epub"
    convert_pdf(str(pdf), str(epub), ConvertOptions(title="Strips", language="en", ocr=False))
    with _read_epub(epub) as archive:
        images = [name for name in archive.namelist() if name.startswith("OEBPS/images/image-")]
        assert images
        html = " ".join(
            archive.read(name).decode()
            for name in archive.namelist()
            if name.startswith("OEBPS/text/chapter-")
        )
        assert "The verse is shown below." in html
        assert "The paragraph continues after the figure." in html
        assert "<img " in html
        assert ">1 2<" not in html
        assert "<p>1 2</p>" not in html
