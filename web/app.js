const form = document.getElementById("convert-form");
const dropzone = document.getElementById("dropzone");
const pdfInput = document.getElementById("pdf-input");
const coverInput = document.getElementById("cover-input");
const dropEmpty = document.getElementById("drop-empty");
const dropFile = document.getElementById("drop-file");
const pdfName = document.getElementById("pdf-name");
const pdfMeta = document.getElementById("pdf-meta");
const pdfThumb = document.getElementById("pdf-thumb");
const clearPdf = document.getElementById("clear-pdf");
const coverPreview = document.getElementById("cover-preview");
const coverThumb = document.getElementById("cover-thumb");
const titleInput = document.getElementById("title");
const authorsInput = document.getElementById("authors");
const languageInput = document.getElementById("language");
const ocrInput = document.getElementById("ocr");
const ocrNote = document.getElementById("ocr-note");
const convertBtn = document.getElementById("convert-btn");
const downloadBtn = document.getElementById("download-btn");
const statusBox = document.getElementById("status");
const statusMessage = document.getElementById("status-message");
const statusPercent = document.getElementById("status-percent");
const statusBar = document.getElementById("status-bar");
const errorBox = document.getElementById("error");

let pdfFile = null;
let coverFile = null;
let pollTimer = null;
let ocrAvailable = true;

function showError(message) {
  errorBox.hidden = !message;
  errorBox.textContent = message || "";
}

function setBusy(busy) {
  convertBtn.disabled = busy || !pdfFile;
  convertBtn.textContent = busy ? "Converting…" : "Convert to EPUB";
  pdfInput.disabled = busy;
  coverInput.disabled = busy;
}

function setStatus(progress, message) {
  statusBox.hidden = false;
  const value = Math.max(0, Math.min(100, Number(progress) || 0));
  statusPercent.textContent = `${value}%`;
  statusBar.style.width = `${value}%`;
  statusMessage.textContent = message || "Working";
}

function resetDownload() {
  downloadBtn.hidden = true;
  downloadBtn.removeAttribute("href");
}

async function readError(response) {
  try {
    const data = await response.json();
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail) && data.detail[0]?.msg) return data.detail[0].msg;
  } catch (_err) {
    /* ignore */
  }
  return `Request failed (${response.status})`;
}

async function inspectPdf(file) {
  const body = new FormData();
  body.append("pdf", file);
  const response = await fetch("/api/inspect", { method: "POST", body });
  if (!response.ok) throw new Error(await readError(response));
  return response.json();
}

function paintPdf(file, info) {
  pdfFile = file;
  dropEmpty.hidden = true;
  dropFile.hidden = false;
  pdfName.textContent = file.name;
  const pages = info?.page_count ? `${info.page_count} pages` : "PDF";
  const kind = info?.scanned ? "Scanned" : "Text PDF";
  pdfMeta.textContent = `${pages} · ${kind}`;
  if (info?.thumbnail_data_url) {
    pdfThumb.src = info.thumbnail_data_url;
    pdfThumb.hidden = false;
  } else {
    pdfThumb.hidden = true;
  }
  if (info?.title && !titleInput.value) titleInput.value = info.title;
  if (info?.authors && !authorsInput.value) authorsInput.value = info.authors;
  if (info?.language) {
    const option = [...languageInput.options].find((item) => item.value === info.language);
    if (option) languageInput.value = info.language;
  }
  ocrAvailable = info?.ocr_available !== false;
  ocrInput.checked = Boolean(info?.scanned);
  ocrInput.disabled = !ocrAvailable;
  ocrNote.textContent = ocrAvailable
    ? "Uses the page images when a PDF has no selectable text."
    : "OCR is unavailable on this server. Scanned pages will be kept as images.";
  convertBtn.disabled = false;
}

function clearPdfSelection() {
  pdfFile = null;
  pdfInput.value = "";
  dropEmpty.hidden = false;
  dropFile.hidden = true;
  pdfThumb.removeAttribute("src");
  convertBtn.disabled = true;
  resetDownload();
}

async function handlePdf(file) {
  showError("");
  resetDownload();
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") {
    showError("Please choose a PDF file.");
    return;
  }
  setBusy(true);
  convertBtn.textContent = "Reading PDF…";
  try {
    const info = await inspectPdf(file);
    paintPdf(file, info);
  } catch (err) {
    clearPdfSelection();
    showError(err.message || "Could not read that PDF.");
  } finally {
    setBusy(false);
  }
}

dropzone.addEventListener("click", (event) => {
  if (event.target.closest("#clear-pdf")) return;
  pdfInput.click();
});

dropzone.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    pdfInput.click();
  }
});

["dragenter", "dragover"].forEach((name) => {
  dropzone.addEventListener(name, (event) => {
    event.preventDefault();
    dropzone.classList.add("is-over");
  });
});

["dragleave", "drop"].forEach((name) => {
  dropzone.addEventListener(name, (event) => {
    event.preventDefault();
    dropzone.classList.remove("is-over");
  });
});

dropzone.addEventListener("drop", (event) => {
  const file = event.dataTransfer?.files?.[0];
  handlePdf(file);
});

pdfInput.addEventListener("change", () => handlePdf(pdfInput.files?.[0]));
clearPdf.addEventListener("click", (event) => {
  event.stopPropagation();
  clearPdfSelection();
});

coverInput.addEventListener("change", () => {
  coverFile = coverInput.files?.[0] || null;
  if (!coverFile) {
    coverPreview.hidden = true;
    coverThumb.removeAttribute("src");
    return;
  }
  coverThumb.src = URL.createObjectURL(coverFile);
  coverPreview.hidden = false;
});

async function pollJob(jobId) {
  const response = await fetch(`/api/jobs/${jobId}`);
  if (!response.ok) throw new Error(await readError(response));
  const job = await response.json();
  setStatus(job.progress, job.message);
  if (job.status === "done") {
    setBusy(false);
    downloadBtn.hidden = false;
    downloadBtn.href = `/api/jobs/${jobId}/download`;
    downloadBtn.setAttribute("download", job.filename || "book.epub");
    return;
  }
  if (job.status === "error") {
    setBusy(false);
    throw new Error(job.error || "Conversion failed.");
  }
  pollTimer = window.setTimeout(() => {
    pollJob(jobId).catch((err) => {
      setBusy(false);
      showError(err.message);
    });
  }, 600);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  showError("");
  resetDownload();
  if (!pdfFile) {
    showError("Choose a PDF before converting.");
    return;
  }
  if (!titleInput.value.trim()) {
    showError("Title is required.");
    titleInput.focus();
    return;
  }

  const body = new FormData();
  body.append("pdf", pdfFile);
  if (coverFile) body.append("cover", coverFile);
  body.append("title", titleInput.value.trim());
  body.append("authors", authorsInput.value.trim());
  body.append("language", languageInput.value);
  body.append("publisher", document.getElementById("publisher").value.trim());
  body.append("series", document.getElementById("series").value.trim());
  body.append("ocr", ocrInput.checked ? "true" : "false");

  setBusy(true);
  setStatus(4, "Uploading book");
  try {
    const response = await fetch("/api/convert", { method: "POST", body });
    if (!response.ok) throw new Error(await readError(response));
    const job = await response.json();
    await pollJob(job.id);
  } catch (err) {
    setBusy(false);
    showError(err.message || "Conversion failed.");
  }
});

window.addEventListener("beforeunload", () => {
  if (pollTimer) window.clearTimeout(pollTimer);
});
