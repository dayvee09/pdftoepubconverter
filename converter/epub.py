from __future__ import annotations

import io
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from .models import Block, Chapter, ConvertOptions, ImageItem
from .textutil import split_authors, xml_escape

CSS_PATH = Path(__file__).with_name("book.css")


def _xhtml(title: str, language: str, body: str, css_href: str = "../styles/book.css") -> str:
    lang = xml_escape(language or "en")
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<!DOCTYPE html>\n"
        f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
        f'lang="{lang}" xml:lang="{lang}">\n'
        "<head>\n"
        f"  <title>{xml_escape(title)}</title>\n"
        '  <meta charset="utf-8" />\n'
        f'  <link rel="stylesheet" type="text/css" href="{css_href}" />\n'
        "</head>\n"
        f"<body>\n{body}\n</body>\n"
        "</html>\n"
    )


def _runs_html(block: Block) -> str:
    parts: list[str] = []
    for run in block.runs:
        text = xml_escape(run.text)
        if not text:
            continue
        if run.bold and run.italic:
            text = f"<strong><em>{text}</em></strong>"
        elif run.bold:
            text = f"<strong>{text}</strong>"
        elif run.italic:
            text = f"<em>{text}</em>"
        parts.append(text)
    return "".join(parts).strip()


def _image_name(image: ImageItem, index: int) -> str:
    ext = "jpg" if image.ext in {"jpg", "jpeg"} else image.ext
    return f"image-{index:03d}.{ext}"


def _jpeg_bytes(data: bytes, ext: str) -> tuple[bytes, str]:
    if ext in {"jpg", "jpeg"}:
        return data, "jpg"
    try:
        image = Image.open(io.BytesIO(data))
        if image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=86, optimize=True)
        return buffer.getvalue(), "jpg"
    except Exception:
        return data, ext or "png"


def render_cover_image(path: str | None, fallback: bytes | None) -> tuple[bytes, str] | None:
    if path:
        raw = Path(path).read_bytes()
        return _jpeg_bytes(raw, Path(path).suffix.lstrip(".").lower() or "jpg")
    if fallback:
        return _jpeg_bytes(fallback, "jpg")
    return None


def first_page_cover(pdf_path: str) -> bytes:
    import pymupdf

    doc = pymupdf.open(pdf_path)
    try:
        page = doc[0]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(1.8, 1.8), alpha=False)
        return pix.tobytes("jpeg")
    finally:
        doc.close()


class EpubBuilder:
    def __init__(self, options: ConvertOptions, chapters: list[Chapter], cover: tuple[bytes, str] | None):
        self.options = options
        self.chapters = chapters
        self.cover = cover
        self.book_id = f"urn:uuid:{uuid.uuid4()}"
        self.images: list[tuple[str, bytes, str]] = []

    def _collect_images(self) -> None:
        index = 1
        for chapter in self.chapters:
            for block in chapter.blocks:
                if block.kind != "image" or not block.image:
                    continue
                data, ext = _jpeg_bytes(block.image.data, block.image.ext)
                name = _image_name(block.image, index)
                if ext == "jpg" and not name.endswith(".jpg"):
                    name = f"image-{index:03d}.jpg"
                media = "image/jpeg" if ext == "jpg" else f"image/{ext}"
                block.image.ext = name  # reuse field as stored filename
                self.images.append((name, data, media))
                index += 1

    def _chapter_body(self, chapter: Chapter) -> str:
        parts: list[str] = []
        list_open: str | None = None
        first_para = True

        def close_list() -> None:
            nonlocal list_open
            if list_open:
                parts.append(f"</{list_open}>")
                list_open = None

        for block in chapter.blocks:
            if block.kind == "list_item":
                kind = block.list_kind
                if list_open != kind:
                    close_list()
                    parts.append(f"<{kind}>")
                    list_open = kind
                parts.append(f"  <li>{_runs_html(block)}</li>")
                first_para = False
                continue
            close_list()
            if block.kind == "heading":
                level = 1 if block.level <= 1 else min(block.level, 3)
                parts.append(f"<h{level}>{_runs_html(block)}</h{level}>")
                first_para = True
            elif block.kind == "quote":
                parts.append(f"<blockquote><p>{_runs_html(block)}</p></blockquote>")
                first_para = False
            elif block.kind == "scene":
                parts.append('<p class="scene">* * *</p>')
                first_para = True
            elif block.kind == "image" and block.image:
                src = xml_escape(f"../images/{block.image.ext}")
                parts.append(f'<figure><img src="{src}" alt="" /></figure>')
                first_para = True
            elif block.kind == "caption":
                parts.append(f'<p class="caption">{_runs_html(block)}</p>')
                first_para = True
            else:
                css = ' class="first"' if first_para else ""
                parts.append(f"<p{css}>{_runs_html(block)}</p>")
                first_para = False
        close_list()
        if not parts:
            parts.append("<p class=\"first\"></p>")
        return "\n".join(parts)

    def _nav(self) -> str:
        items = ['    <li><a href="text/title.xhtml">Title page</a></li>']
        for chapter in self.chapters:
            items.append(
                f'    <li><a href="{xml_escape(chapter.href)}">{xml_escape(chapter.title)}</a></li>'
            )
        body = (
            '<nav epub:type="toc" id="toc">\n'
            "  <h1>Contents</h1>\n"
            "  <ol>\n"
            + "\n".join(items)
            + "\n  </ol>\n"
            "</nav>"
        )
        return _xhtml("Contents", self.options.language, body, css_href="styles/book.css")

    def _ncx(self) -> str:
        points = [
            (
                "navpoint-title",
                1,
                "Title page",
                "text/title.xhtml",
            )
        ]
        for index, chapter in enumerate(self.chapters, start=2):
            points.append((f"navpoint-{index}", index, chapter.title, chapter.href))
        nav_xml = []
        for ident, order, label, src in points:
            nav_xml.append(
                f'    <navPoint id="{ident}" playOrder="{order}">\n'
                f"      <navLabel><text>{xml_escape(label)}</text></navLabel>\n"
                f'      <content src="{xml_escape(src)}" />\n'
                "    </navPoint>"
            )
        return (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
            "  <head>\n"
            f'    <meta name="dtb:uid" content="{xml_escape(self.book_id)}" />\n'
            '    <meta name="dtb:depth" content="1" />\n'
            '    <meta name="dtb:totalPageCount" content="0" />\n'
            '    <meta name="dtb:maxPageNumber" content="0" />\n'
            "  </head>\n"
            f"  <docTitle><text>{xml_escape(self.options.title)}</text></docTitle>\n"
            "  <navMap>\n"
            + "\n".join(nav_xml)
            + "\n  </navMap>\n"
            "</ncx>\n"
        )

    def _opf(self) -> str:
        modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        authors = split_authors(self.options.authors) or (
            [self.options.authors] if self.options.authors else []
        )
        meta = [
            f'    <dc:identifier id="bookid">{xml_escape(self.book_id)}</dc:identifier>',
            f"    <dc:title>{xml_escape(self.options.title)}</dc:title>",
            f"    <dc:language>{xml_escape(self.options.language or 'en')}</dc:language>",
            f'    <meta property="dcterms:modified">{modified}</meta>',
        ]
        for author in authors:
            meta.append(f"    <dc:creator>{xml_escape(author)}</dc:creator>")
        if self.options.publisher:
            meta.append(f"    <dc:publisher>{xml_escape(self.options.publisher)}</dc:publisher>")
        if self.options.series:
            meta.append(
                f'    <meta property="belongs-to-collection" id="series">{xml_escape(self.options.series)}</meta>'
            )
            meta.append('    <meta refines="#series" property="collection-type">series</meta>')
        if self.cover:
            meta.append('    <meta name="cover" content="cover-image" />')

        manifest = [
            '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav" />',
            '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml" />',
            '    <item id="css" href="styles/book.css" media-type="text/css" />',
            '    <item id="title" href="text/title.xhtml" media-type="application/xhtml+xml" />',
        ]
        spine = ['    <itemref idref="title" />']
        if self.cover:
            ext = self.cover[1]
            media = "image/jpeg" if ext == "jpg" else f"image/{ext}"
            manifest.append(
                f'    <item id="cover-image" href="images/cover.{ext}" media-type="{media}" properties="cover-image" />'
            )
            manifest.append(
                '    <item id="cover" href="text/cover.xhtml" media-type="application/xhtml+xml" />'
            )
            spine.insert(0, '    <itemref idref="cover" />')
        for index, chapter in enumerate(self.chapters, start=1):
            manifest.append(
                f'    <item id="chap{index}" href="{xml_escape(chapter.href)}" media-type="application/xhtml+xml" />'
            )
            spine.append(f'    <itemref idref="chap{index}" />')
        for index, (name, _data, media) in enumerate(self.images, start=1):
            manifest.append(
                f'    <item id="img{index}" href="images/{xml_escape(name)}" media-type="{media}" />'
            )

        return (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="bookid" version="3.0" xml:lang="'
            + xml_escape(self.options.language or "en")
            + '">\n'
            '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
            + "\n".join(meta)
            + "\n  </metadata>\n"
            "  <manifest>\n"
            + "\n".join(manifest)
            + "\n  </manifest>\n"
            '  <spine toc="ncx">\n'
            + "\n".join(spine)
            + "\n  </spine>\n"
            "</package>\n"
        )

    def write(self, output_path: str) -> None:
        self._collect_images()
        css = CSS_PATH.read_text(encoding="utf-8")
        title_bits = [
            '<section class="title-page" epub:type="titlepage">',
            f"  <h1>{xml_escape(self.options.title)}</h1>",
        ]
        if self.options.authors:
            title_bits.append(f'  <p class="authors">{xml_escape(self.options.authors)}</p>')
        if self.options.series:
            title_bits.append(f'  <p class="series">{xml_escape(self.options.series)}</p>')
        if self.options.publisher:
            title_bits.append(f'  <p class="publisher">{xml_escape(self.options.publisher)}</p>')
        title_bits.append("</section>")

        cover_xhtml = None
        if self.cover:
            ext = self.cover[1]
            cover_xhtml = _xhtml(
                "Cover",
                self.options.language,
                f'<div class="cover"><img src="../images/cover.{ext}" alt="{xml_escape(self.options.title)}" /></div>',
            )

        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            archive.writestr(
                "META-INF/container.xml",
                '<?xml version="1.0" encoding="utf-8"?>\n'
                '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                "  <rootfiles>\n"
                '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml" />\n'
                "  </rootfiles>\n"
                "</container>\n",
                compress_type=zipfile.ZIP_DEFLATED,
            )
            archive.writestr("OEBPS/content.opf", self._opf(), compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr("OEBPS/nav.xhtml", self._nav(), compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr("OEBPS/toc.ncx", self._ncx(), compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr("OEBPS/styles/book.css", css, compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr(
                "OEBPS/text/title.xhtml",
                _xhtml(self.options.title, self.options.language, "\n".join(title_bits)),
                compress_type=zipfile.ZIP_DEFLATED,
            )
            if cover_xhtml and self.cover:
                archive.writestr("OEBPS/text/cover.xhtml", cover_xhtml, compress_type=zipfile.ZIP_DEFLATED)
                archive.writestr(
                    f"OEBPS/images/cover.{self.cover[1]}",
                    self.cover[0],
                    compress_type=zipfile.ZIP_DEFLATED,
                )
            for chapter in self.chapters:
                archive.writestr(
                    f"OEBPS/{chapter.href}",
                    _xhtml(chapter.title, self.options.language, self._chapter_body(chapter)),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
            for name, data, _media in self.images:
                archive.writestr(f"OEBPS/images/{name}", data, compress_type=zipfile.ZIP_DEFLATED)
