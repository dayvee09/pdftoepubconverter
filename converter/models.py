from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Literal, Optional


ProgressFn = Callable[[str, int, int, str], None]


@dataclass
class ConvertOptions:
    title: str
    authors: str = ""
    language: str = "en"
    publisher: str = ""
    series: str = ""
    ocr: bool = True
    ocr_language: str = "eng+fra"
    cover_path: Optional[str] = None
    use_first_page_cover: bool = True


@dataclass
class InspectResult:
    title: str
    authors: str
    language: str
    page_count: int
    scanned: bool
    scanned_pages: int
    thumbnail_data_url: str
    ocr_available: bool


@dataclass
class Span:
    text: str
    font: str
    size: float
    bold: bool
    italic: bool
    superscript: bool
    bbox: tuple[float, float, float, float]


@dataclass
class Line:
    spans: list[Span]
    bbox: tuple[float, float, float, float]
    text: str
    size: float
    bold: bool
    italic: bool
    page: int

    @property
    def x0(self) -> float:
        return self.bbox[0]

    @property
    def y0(self) -> float:
        return self.bbox[1]

    @property
    def x1(self) -> float:
        return self.bbox[2]

    @property
    def y1(self) -> float:
        return self.bbox[3]


@dataclass
class ImageItem:
    data: bytes
    ext: str
    bbox: tuple[float, float, float, float]
    page: int
    width: int
    height: int


@dataclass
class PageContent:
    number: int
    width: float
    height: float
    lines: list[Line] = field(default_factory=list)
    images: list[ImageItem] = field(default_factory=list)
    scanned: bool = False
    used_ocr: bool = False


@dataclass
class InlineRun:
    text: str
    bold: bool = False
    italic: bool = False


@dataclass
class Block:
    kind: Literal["heading", "paragraph", "list_item", "quote", "scene", "image", "caption"]
    runs: list[InlineRun] = field(default_factory=list)
    level: int = 1
    list_kind: Literal["ul", "ol"] = "ul"
    image: Optional[ImageItem] = None
    page: int = 0

    @property
    def text(self) -> str:
        if self.kind == "image":
            return ""
        return "".join(run.text for run in self.runs).strip()


@dataclass
class Chapter:
    title: str
    blocks: list[Block] = field(default_factory=list)
    filename: str = ""
    href: str = ""
