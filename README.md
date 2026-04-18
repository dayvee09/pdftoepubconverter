# PDF to EPUB Converter for Kindle Paperwhite

A simple Python GUI application that converts text-selectable PDF books to EPUB format optimized for Kindle Paperwhite 10. Uses Calibre's `ebook-convert` CLI, which automatically detects and removes repeated headers and footers. Supports book cover image and full metadata embedding for direct Kindle upload.

## Quick Start

1. Ensure **Calibre** is installed and `ebook-convert` is in your PATH.
2. Run the app:
   ```
   python main.py
   ```
3. Select your PDF file.
4. Optionally select a cover image (JPG/PNG recommended: ~1560x2400px).
5. Enter book metadata (title, authors as comma-separated, etc.).
6. Specify output EPUB path.
7. Click **Convert** and monitor the log.

The resulting EPUB includes TOC, embedded metadata, and is Kindle-ready.

## Features

- Intuitive Tkinter GUI
- Real-time conversion log and progress indicator
- Validates inputs and Calibre availability
- Handles large files asynchronously (no GUI freeze)
- No Python dependencies beyond standard library

## Screenshots / Design

See [`plans/process.md`](plans/process.md) for GUI mockup, Mermaid flowcharts, and detailed architecture.

## Troubleshooting

- **ebook-convert not found**: Add Calibre to PATH or reinstall.
- **Conversion errors**: Check log for Calibre output; ensure PDF is text-based.
- **Cover issues**: Use standard image formats; Calibre auto-optimizes.

## Customization

Edit [`main.py`](main.py) to add options like `--pdf-page-numbers`, `--dehyphenate`.

Built following best practices from [`plans/process.md`](plans/process.md).
