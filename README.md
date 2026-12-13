# PDF to EPUB Converter

Browser app that turns a PDF book into a reflowable EPUB. The converter rebuilds chapters, paragraphs, a table of contents, and book typography instead of copying PDF line breaks.

## Quick start

From this folder:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app:app --host 0.0.0.0 --port 8090
```

Open [http://localhost:8090/](http://localhost:8090/).

Command-line conversion:

```bash
.venv/bin/python -m converter book.pdf -o book.epub --title "Book title"
```

## What the EPUB includes

- Cover page, title page, and EPUB 3 navigation plus NCX
- One XHTML file per chapter
- Paragraphs with first-line indent, chapter openers, and book CSS
- Metadata: title, authors, language, publisher, series
- Embedded images and captions when the PDF contains figures
- Optional cover upload; otherwise the first PDF page is used

## Scanned PDFs

If pages have no selectable text, enable OCR. This needs Tesseract:

```bash
sudo apt-get install tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra
```

On Windows, install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and add it to `PATH`.

## Tests

```bash
.venv/bin/pytest
```
