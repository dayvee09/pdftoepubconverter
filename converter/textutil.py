from __future__ import annotations

import html
import re
import unicodedata


LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
}

PAGE_NUMBER_RE = re.compile(
    r"^(?:page\s*)?(?:\d{1,4}|[ivxlcdm]{1,8}|[IVXLCDM]{1,8})$"
)
DECORATED_PAGE_RE = re.compile(
    r"^[\-\u2013\u2014.\s]*(?:\d{1,4}|[ivxlcdm]{1,8})[\-\u2013\u2014.\s]*$",
    re.IGNORECASE,
)
LIST_RE = re.compile(
    r"^(?:[\u2022\u2023\u25E6\u2043\u2219\-\*\u2013\u2014]\s+|"
    r"(?:\d{1,3}|[a-zA-Z]|[ivxlcdm]{1,6})[.)]\s+)"
)
ORDERED_LIST_RE = re.compile(r"^(?:\d{1,3}|[a-zA-Z]|[ivxlcdm]{1,6})[.)]\s+")
SCENE_RE = re.compile(r"^[\*\u2022.\-\u2013\u2014\s]{3,}$")
CHAPTER_RE = re.compile(
    r"^(?:chapter|chapitre|part|partie|book|livre|prologue|epilogue|"
    r"épilogue|introduction|preface|préface|foreword|avant-propos|"
    r"conclusion|afterword|appendix|annexe|contents|table des matières|"
    r"sommaire)\b",
    re.IGNORECASE,
)
SENTENCE_END_RE = re.compile(r'[.!?…]["\'”’)\]]*$')
HYPHEN_END_RE = re.compile(r"[\wÀ-ÿ][\-\u00ad]$")
NOTE_MARKER_RE = re.compile(r"^(?:\d{1,3}|[*†‡§#]+)$")
PDF_CHROME_RE = re.compile(
    r"(?:this\s+pdf\s+version|pdf\s+version\s*:|report\s+errors|"
    r"click\s+(?:here\s+)?to\s+report|for the work she put into preparing this book for the pdf)",
    re.IGNORECASE,
)


def repair_pdf_text(value: str) -> str:
    text = value or ""
    text = re.sub(r"\ufffd(?:\.\ufffd){2}\.?", "…", text)
    text = re.sub(r"\.\ufffd\.\ufffd\.", "…", text)
    text = text.replace("S.S.S.", "…").replace("S.S.S", "…")
    text = text.replace(".…", "…")
    return text


def repair_ce_letters(value: str, font: str) -> str:
    if "CE" not in (font or ""):
        return value
    # Times CE fonts in older PDFs often decode ő/Ő as the OE ligature.
    return value.replace("Œ", "ő").replace("œ", "ő")


def normalize_text(value: str) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value)
    for src, dst in LIGATURES.items():
        text = text.replace(src, dst)
    text = repair_pdf_text(text)
    text = text.replace("\u00a0", " ").replace("\u00ad", "")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def collapse_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def is_note_marker(text: str) -> bool:
    return bool(NOTE_MARKER_RE.match(collapse_ws(text)))


def is_pdf_chrome(text: str) -> bool:
    value = collapse_ws(text)
    if not value:
        return False
    return bool(PDF_CHROME_RE.search(value))


def is_page_number(text: str) -> bool:
    value = collapse_ws(text)
    if not value or len(value) > 16:
        return False
    return bool(PAGE_NUMBER_RE.match(value) or DECORATED_PAGE_RE.match(value))


def is_scene_break(text: str) -> bool:
    value = collapse_ws(text)
    if not value:
        return False
    if value in {"*", "* * *", "***", "⁂", "—", "–", "...", "· · ·"}:
        return True
    return bool(SCENE_RE.match(value) and len(value) <= 12)


def is_list_item(text: str) -> bool:
    return bool(LIST_RE.match(collapse_ws(text)))


def is_ordered_list_item(text: str) -> bool:
    return bool(ORDERED_LIST_RE.match(collapse_ws(text)))


def looks_like_chapter_title(text: str) -> bool:
    value = collapse_ws(text)
    if not value or len(value) > 120:
        return False
    return bool(CHAPTER_RE.match(value))


def ends_sentence(text: str) -> bool:
    return bool(SENTENCE_END_RE.search(collapse_ws(text)))


def should_join_hyphen(left: str, right: str) -> bool:
    left = left.rstrip()
    right = right.lstrip()
    if not left or not right:
        return False
    if not HYPHEN_END_RE.search(left):
        return False
    first = right[0]
    return first.islower() or first in "àâäéèêëïîôùûüçœæ"


def join_hyphenated(left: str, right: str) -> str:
    left = left.rstrip()
    right = right.lstrip()
    if should_join_hyphen(left, right):
        return left[:-1] + right
    if left.endswith("-") or left.endswith("\u00ad"):
        return left + right
    if not left:
        return right
    if not right:
        return left
    if left.endswith((" ", "\u00a0")) or right.startswith((" ", "\u00a0")):
        return left + right
    return f"{left} {right}"


def header_key(text: str) -> str:
    value = collapse_ws(text).lower()
    value = re.sub(r"\d+", "#", value)
    return value


def xml_escape(value: str) -> str:
    return html.escape(value or "", quote=True)


def slugify(value: str, fallback: str = "chapter") -> str:
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:48] or fallback


def split_authors(value: str) -> list[str]:
    if not value:
        return []
    parts = re.split(r"\s*(?:,|;|&| and | et )\s*", value, flags=re.IGNORECASE)
    return [part.strip() for part in parts if part.strip()]


def language_to_ocr(language: str) -> str:
    code = (language or "en").strip().lower().split("-")[0].split("_")[0]
    mapping = {
        "en": "eng",
        "fr": "fra",
        "de": "deu",
        "es": "spa",
        "it": "ita",
        "pt": "por",
        "nl": "nld",
    }
    primary = mapping.get(code, "eng")
    langs = [primary]
    if "eng" not in langs:
        langs.append("eng")
    if "fra" not in langs:
        langs.append("fra")
    return "+".join(langs)
