from __future__ import annotations

import argparse
from pathlib import Path

from .inspect import inspect_pdf
from .models import ConvertOptions
from .pipeline import convert_pdf
from .textutil import language_to_ocr


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert a PDF book to a reflowable EPUB.")
    parser.add_argument("pdf", help="Input PDF path")
    parser.add_argument("-o", "--output", help="Output EPUB path")
    parser.add_argument("--title", default="")
    parser.add_argument("--authors", default="")
    parser.add_argument("--language", default="")
    parser.add_argument("--publisher", default="")
    parser.add_argument("--series", default="")
    parser.add_argument("--cover", default="")
    parser.add_argument("--no-ocr", action="store_true", help="Do not OCR scanned pages")
    args = parser.parse_args()

    pdf = Path(args.pdf)
    info = inspect_pdf(str(pdf))
    output = Path(args.output) if args.output else pdf.with_suffix(".epub")
    language = args.language or info.language or "en"
    options = ConvertOptions(
        title=args.title or info.title,
        authors=args.authors or info.authors,
        language=language,
        publisher=args.publisher,
        series=args.series,
        ocr=not args.no_ocr,
        ocr_language=language_to_ocr(language),
        cover_path=args.cover or None,
    )

    def progress(stage: str, current: int, total: int, message: str) -> None:
        print(f"[{stage}] {message}")

    convert_pdf(str(pdf), str(output), options, progress=progress)
    print(f"Wrote {output}")


if __name__ == "__main__":
    main()
