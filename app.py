from __future__ import annotations

import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from converter.inspect import inspect_pdf
from converter.models import ConvertOptions
from converter.ocr import tesseract_available
from converter.pipeline import convert_pdf
from converter.textutil import language_to_ocr

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
WORK_DIR = Path(tempfile.gettempdir()) / "pdftoepubconverter"
WORK_DIR.mkdir(parents=True, exist_ok=True)

MAX_PDF_BYTES = 80 * 1024 * 1024
MAX_COVER_BYTES = 8 * 1024 * 1024
JOB_TTL_SECONDS = 2 * 60 * 60
ALLOWED_COVER_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}

app = FastAPI(title="PDF to EPUB Converter", docs_url=None, redoc_url=None)

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def _cleanup_jobs() -> None:
    now = time.time()
    stale: list[str] = []
    with _jobs_lock:
        for job_id, job in _jobs.items():
            if now - job["created"] > JOB_TTL_SECONDS:
                stale.append(job_id)
        for job_id in stale:
            job = _jobs.pop(job_id)
            shutil.rmtree(job["dir"], ignore_errors=True)


def _safe_name(name: str, fallback: str) -> str:
    cleaned = Path(name or fallback).name
    return cleaned or fallback


async def _save_upload(upload: UploadFile, dest: Path, max_bytes: int, kind: str) -> None:
    size = 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as handle:
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                handle.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"{kind} is too large.")
            handle.write(chunk)
    if size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"{kind} is empty.")


def _require_pdf(path: Path) -> None:
    with path.open("rb") as handle:
        header = handle.read(5)
    if header != b"%PDF-":
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")


def _job_public(job: dict) -> dict:
    return {
        "id": job["id"],
        "status": job["status"],
        "stage": job["stage"],
        "progress": job["progress"],
        "message": job["message"],
        "error": job["error"],
        "filename": job["filename"],
        "chapters": job.get("chapters"),
    }


def _set_job(job_id: str, **fields) -> None:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job:
            job.update(fields)


def _progress_value(stage: str, current: int, total: int) -> int:
    total = max(total, 1)
    ratio = min(max(current / total, 0), 1)
    if stage == "inspect":
        return 6
    if stage == "extract":
        return 10 + int(ratio * 62)
    if stage == "structure":
        return 78
    if stage == "epub":
        return 90
    if stage == "done":
        return 100
    return 8


def _run_job(job_id: str, pdf_path: Path, epub_path: Path, options: ConvertOptions) -> None:
    def progress(stage: str, current: int, total: int, message: str) -> None:
        _set_job(
            job_id,
            status="running",
            stage=stage,
            progress=_progress_value(stage, current, total),
            message=message,
        )

    try:
        convert_pdf(str(pdf_path), str(epub_path), options, progress=progress)
        _set_job(
            job_id,
            status="done",
            stage="done",
            progress=100,
            message="Your EPUB is ready to download.",
            output=str(epub_path),
        )
    except Exception as exc:
        _set_job(
            job_id,
            status="error",
            stage="error",
            message="Conversion failed.",
            error=str(exc),
        )


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "ocr_available": tesseract_available()}


@app.post("/api/inspect")
async def inspect(pdf: UploadFile = File(...)) -> dict:
    _cleanup_jobs()
    suffix = Path(pdf.filename or "book.pdf").suffix.lower()
    if suffix != ".pdf":
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")
    inspect_dir = Path(tempfile.mkdtemp(prefix="inspect-", dir=WORK_DIR))
    pdf_path = inspect_dir / "source.pdf"
    try:
        await _save_upload(pdf, pdf_path, MAX_PDF_BYTES, "PDF")
        _require_pdf(pdf_path)
        info = inspect_pdf(str(pdf_path))
        return {
            "title": info.title,
            "authors": info.authors,
            "language": info.language,
            "page_count": info.page_count,
            "scanned": info.scanned,
            "scanned_pages": info.scanned_pages,
            "thumbnail_data_url": info.thumbnail_data_url,
            "ocr_available": info.ocr_available,
            "filename": _safe_name(pdf.filename or "book.pdf", "book.pdf"),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        shutil.rmtree(inspect_dir, ignore_errors=True)


@app.post("/api/convert")
async def convert(
    pdf: UploadFile = File(...),
    cover: UploadFile | None = File(None),
    title: str = Form(""),
    authors: str = Form(""),
    language: str = Form("en"),
    publisher: str = Form(""),
    series: str = Form(""),
    ocr: str = Form("true"),
) -> dict:
    _cleanup_jobs()
    suffix = Path(pdf.filename or "book.pdf").suffix.lower()
    if suffix != ".pdf":
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")

    job_id = uuid.uuid4().hex
    job_dir = WORK_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = job_dir / "source.pdf"
    await _save_upload(pdf, pdf_path, MAX_PDF_BYTES, "PDF")
    _require_pdf(pdf_path)

    cover_path = None
    if cover is not None and cover.filename:
        content_type = (cover.content_type or "").lower()
        if content_type and content_type not in ALLOWED_COVER_TYPES:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise HTTPException(status_code=400, detail="Cover must be a JPG, PNG, WEBP, or GIF image.")
        cover_path = job_dir / _safe_name(cover.filename, "cover.jpg")
        await _save_upload(cover, cover_path, MAX_COVER_BYTES, "Cover image")

    language = (language or "en").strip() or "en"
    options = ConvertOptions(
        title=(title or Path(pdf.filename or "book").stem).strip(),
        authors=authors.strip(),
        language=language,
        publisher=publisher.strip(),
        series=series.strip(),
        ocr=str(ocr).lower() in {"1", "true", "yes", "on"},
        ocr_language=language_to_ocr(language),
        cover_path=str(cover_path) if cover_path else None,
        use_first_page_cover=cover_path is None,
    )
    if not options.title:
        raise HTTPException(status_code=400, detail="Title is required.")

    filename = Path(_safe_name(pdf.filename or "book.pdf", "book.pdf")).stem + ".epub"
    epub_path = job_dir / filename
    job = {
        "id": job_id,
        "status": "queued",
        "stage": "queued",
        "progress": 2,
        "message": "Queued for conversion",
        "error": None,
        "filename": filename,
        "created": time.time(),
        "dir": str(job_dir),
        "output": None,
    }
    with _jobs_lock:
        _jobs[job_id] = job

    thread = threading.Thread(
        target=_run_job,
        args=(job_id, pdf_path, epub_path, options),
        daemon=True,
    )
    thread.start()
    return _job_public(job)


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict:
    _cleanup_jobs()
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Conversion job not found.")
        return _job_public(job)


@app.get("/api/jobs/{job_id}/download")
def job_download(job_id: str):
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Conversion job not found.")
        if job["status"] != "done" or not job.get("output"):
            raise HTTPException(status_code=409, detail="EPUB is not ready yet.")
        output = Path(job["output"])
        filename = job["filename"]
    if not output.is_file():
        raise HTTPException(status_code=404, detail="EPUB file is missing.")
    return FileResponse(
        output,
        media_type="application/epub+zip",
        filename=filename,
    )


@app.get("/")
def index() -> FileResponse:
    return FileResponse(
        WEB_DIR / "index.html",
        headers={"Cache-Control": "no-store"},
    )


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
