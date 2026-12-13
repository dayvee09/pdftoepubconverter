from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app import app
from tests.helpers import write_sample_pdf


client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_index_page():
    response = client.get("/")
    assert response.status_code == 200
    assert "Convert to EPUB" in response.text
    assert 'href="/"' in response.text
    assert "Portfolio" in response.text
    assert response.headers.get("cache-control") == "no-store"


def test_inspect_rejects_non_pdf(tmp_path: Path):
    fake = tmp_path / "notes.txt"
    fake.write_text("not a pdf", encoding="utf-8")
    with fake.open("rb") as handle:
        response = client.post("/api/inspect", files={"pdf": ("notes.txt", handle, "text/plain")})
    assert response.status_code == 400


def test_convert_and_download(tmp_path: Path):
    pdf = write_sample_pdf(tmp_path / "sample.pdf")
    with pdf.open("rb") as handle:
        inspect = client.post(
            "/api/inspect",
            files={"pdf": ("sample.pdf", handle, "application/pdf")},
        )
    assert inspect.status_code == 200
    payload = inspect.json()
    assert payload["title"] == "Sample Book"
    assert payload["page_count"] == 3

    with pdf.open("rb") as handle:
        convert = client.post(
            "/api/convert",
            files={"pdf": ("sample.pdf", handle, "application/pdf")},
            data={
                "title": "Sample Book",
                "authors": "A. Writer",
                "language": "en",
                "ocr": "false",
            },
        )
    assert convert.status_code == 200
    job_id = convert.json()["id"]

    status = None
    for _ in range(40):
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["status"] in {"done", "error"}:
            break
    assert status is not None
    assert status["status"] == "done", status

    download = client.get(f"/api/jobs/{job_id}/download")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/epub+zip")
    assert download.content[:2] == b"PK"
