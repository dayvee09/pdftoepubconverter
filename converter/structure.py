from __future__ import annotations

import statistics
from collections import Counter

from .models import Block, Chapter, ImageItem, InlineRun, Line, PageContent
from .textutil import (
    collapse_ws,
    ends_sentence,
    is_list_item,
    is_ordered_list_item,
    is_page_number,
    is_pdf_chrome,
    is_scene_break,
    join_hyphenated,
    looks_like_chapter_title,
    slugify,
)


def body_size(pages: list[PageContent]) -> float:
    sizes = [line.size for page in pages for line in page.lines if line.size > 0]
    if not sizes:
        return 12.0
    return float(statistics.median(sizes))


def left_margin(pages: list[PageContent], size: float) -> float:
    xs = [
        line.x0
        for page in pages
        for line in page.lines
        if abs(line.size - size) <= size * 0.18
    ]
    if not xs:
        xs = [line.x0 for page in pages for line in page.lines]
    if not xs:
        return 72.0
    return float(statistics.median(xs))


def content_bounds(page: PageContent, size: float) -> tuple[float, float]:
    candidates = [
        line
        for line in page.lines
        if line.size >= size * 0.8
        and len(line.text) >= 18
        and page.height * 0.10 < line.y0 < page.height * 0.90
    ]
    if len(candidates) >= 2:
        return min(line.y0 for line in candidates), max(line.y1 for line in candidates)
    return page.height * 0.12, page.height * 0.88


def _in_margin_zone(line: Line, top: float, bottom: float) -> bool:
    return line.y1 <= top + 2.0 or line.y0 >= bottom - 2.0


def running_key(text: str) -> str:
    if is_page_number(text):
        return "#"
    return collapse_ws(text).lower()


def detect_running_matter(pages: list[PageContent], size: float | None = None) -> set[str]:
    body = size if size is not None else body_size(pages)
    counts: Counter[str] = Counter()
    for page in pages:
        top, bottom = content_bounds(page, body)
        page_keys: set[str] = set()
        for line in page.lines:
            if looks_like_chapter_title(line.text):
                continue
            if not _in_margin_zone(line, top, bottom):
                continue
            key = running_key(line.text)
            if key:
                page_keys.add(key)
        for key in page_keys:
            counts[key] += 1

    if len(pages) < 2:
        return {key for key, count in counts.items() if count >= 1 and key == "#"}

    threshold = 2 if len(pages) < 6 else max(3, int(len(pages) * 0.08))
    return {key for key, count in counts.items() if count >= threshold}


def is_running_line(
    line: Line,
    page: PageContent,
    running: set[str],
    top: float | None = None,
    bottom: float | None = None,
) -> bool:
    if is_pdf_chrome(line.text):
        return True
    if looks_like_chapter_title(line.text):
        return False
    if top is None or bottom is None:
        top, bottom = content_bounds(page, line.size or 12.0)
    if not _in_margin_zone(line, top, bottom):
        return False
    if is_page_number(line.text):
        return True
    return running_key(line.text) in running


def detect_two_columns(page: PageContent) -> bool:
    lines = [line for line in page.lines if line.text]
    if len(lines) < 8:
        return False
    mid = page.width / 2
    gutter = page.width * 0.04
    left = [line for line in lines if line.x1 <= mid + gutter]
    right = [line for line in lines if line.x0 >= mid - gutter]
    spanning = [line for line in lines if line.x0 < mid - gutter and line.x1 > mid + gutter]
    if len(spanning) > len(lines) * 0.25:
        return False
    return len(left) >= 4 and len(right) >= 4


def _inline_note_number(line: Line, page: PageContent, size: float) -> bool:
    tokens = line.text.split()
    if not tokens or any(not token.isdigit() or len(token) > 3 for token in tokens):
        return False
    if size and line.size > size * 0.75:
        return False
    return page.height * 0.10 < line.y0 < page.height * 0.88


def ordered_lines(page: PageContent, running: set[str], size: float | None = None) -> list[Line]:
    body = size or body_size([page])
    top, bottom = content_bounds(page, body)
    lines = [
        line
        for line in page.lines
        if not is_running_line(line, page, running, top, bottom)
        and not _inline_note_number(line, page, body)
    ]
    if not detect_two_columns(page):
        return sorted(lines, key=lambda line: (round(line.y0, 1), line.x0))

    mid = page.width / 2
    gutter = page.width * 0.04
    spanning = [
        line
        for line in lines
        if line.x0 < mid - gutter and line.x1 > mid + gutter
    ]
    left = [line for line in lines if line not in spanning and line.x0 < mid]
    right = [line for line in lines if line not in spanning and line.x0 >= mid]
    spanning.sort(key=lambda line: line.y0)
    left.sort(key=lambda line: (line.y0, line.x0))
    right.sort(key=lambda line: (line.y0, line.x0))

    ordered: list[Line] = []
    remaining_left = list(left)
    remaining_right = list(right)
    cursor = 0.0
    for span_line in spanning + [None]:
        limit = span_line.y0 if span_line else page.height + 1
        chunk_left = [line for line in remaining_left if cursor <= line.y0 < limit]
        chunk_right = [line for line in remaining_right if cursor <= line.y0 < limit]
        ordered.extend(chunk_left)
        ordered.extend(chunk_right)
        remaining_left = [line for line in remaining_left if line.y0 >= limit]
        remaining_right = [line for line in remaining_right if line.y0 >= limit]
        if span_line:
            ordered.append(span_line)
            cursor = span_line.y1
    return ordered


def _runs_from_line(line: Line) -> list[InlineRun]:
    runs: list[InlineRun] = []
    for span in line.spans:
        text = span.text
        if not text:
            continue
        if runs and runs[-1].bold == span.bold and runs[-1].italic == span.italic:
            joiner = "" if runs[-1].text.endswith("-") else " "
            if runs[-1].text.endswith((" ", "\u00a0")) or text.startswith(" "):
                joiner = ""
            runs[-1].text += joiner + text
        else:
            prefix = ""
            if runs and not runs[-1].text.endswith((" ", "-", "\u00a0")) and not text.startswith(" "):
                prefix = " "
            runs.append(InlineRun(text=prefix + text, bold=span.bold, italic=span.italic))
    if not runs:
        runs.append(InlineRun(text=line.text, bold=line.bold, italic=line.italic))
    return runs


def _merge_runs(existing: list[InlineRun], incoming: list[InlineRun], hyphen: bool) -> list[InlineRun]:
    if not existing:
        return incoming
    if not incoming:
        return existing
    left = existing[-1]
    right = incoming[0]
    joined = join_hyphenated(left.text, right.text) if hyphen or left.text.endswith("-") else (
        left.text.rstrip() + ("" if right.text.startswith(" ") else " ") + right.text.lstrip()
    )
    if hyphen and left.text.rstrip().endswith("-"):
        joined = join_hyphenated(left.text, right.text)
    if left.bold == right.bold and left.italic == right.italic:
        left.text = joined
        existing.extend(incoming[1:])
    else:
        if hyphen and left.text.rstrip().endswith("-"):
            left.text = left.text.rstrip()[:-1]
            existing.append(InlineRun(text=right.text, bold=right.bold, italic=right.italic))
            existing.extend(incoming[1:])
        else:
            if not left.text.endswith(" "):
                left.text += " "
            existing.extend(incoming)
    return existing


def heading_level(line: Line, size: float) -> int:
    text = collapse_ws(line.text)
    if not text or len(text) > 140:
        return 0
    ratio = line.size / max(size, 1)
    short = len(text) <= 90
    if looks_like_chapter_title(text) and (ratio >= 1.05 or line.bold or short):
        return 1
    if ratio >= 1.45 and short:
        return 1
    if ratio >= 1.22 and (line.bold or short):
        return 2
    if line.bold and short and ratio >= 1.08 and not ends_sentence(text) and len(text.split()) <= 12:
        return 2
    return 0


def _is_quote(line: Line, margin: float, size: float) -> bool:
    indent = line.x0 - margin
    return indent > size * 1.8 and (line.italic or indent > size * 2.4)


def lines_to_blocks(
    lines: list[Line],
    images: list[ImageItem],
    page: PageContent,
    size: float,
    margin: float,
) -> list[Block]:
    events: list[tuple[float, str, object]] = []
    for line in lines:
        events.append((line.y0, "line", line))
    page_area = page.width * page.height
    for image in images:
        area = max(0.0, (image.bbox[2] - image.bbox[0]) * (image.bbox[3] - image.bbox[1]))
        if area >= page_area * 0.92 and lines:
            continue
        events.append((image.bbox[1], "image", image))
    events.sort(key=lambda item: (item[0], 0 if item[1] == "image" else 1))

    blocks: list[Block] = []
    current: Block | None = None
    prev_line: Line | None = None

    def flush() -> None:
        nonlocal current
        if current and (current.kind == "image" or current.text):
            blocks.append(current)
        current = None

    for _, kind, payload in events:
        if kind == "image":
            flush()
            blocks.append(Block(kind="image", image=payload, page=page.number))  # type: ignore[arg-type]
            prev_line = None
            continue

        line: Line = payload  # type: ignore[assignment]
        text = collapse_ws(line.text)
        if not text:
            continue
        if is_scene_break(text):
            flush()
            blocks.append(Block(kind="scene", runs=[InlineRun(text="* * *")], page=page.number))
            prev_line = line
            continue

        level = heading_level(line, size)
        if level:
            flush()
            blocks.append(
                Block(
                    kind="heading",
                    runs=_runs_from_line(line),
                    level=level,
                    page=page.number,
                )
            )
            prev_line = line
            continue

        if is_list_item(text):
            flush()
            blocks.append(
                Block(
                    kind="list_item",
                    runs=_runs_from_line(line),
                    list_kind="ol" if is_ordered_list_item(text) else "ul",
                    page=page.number,
                )
            )
            prev_line = line
            continue

        quote = _is_quote(line, margin, size)
        new_para = current is None or current.kind not in {"paragraph", "quote"}
        hyphen = False
        if current and current.kind in {"paragraph", "quote"} and prev_line:
            gap = line.y0 - prev_line.y1
            indent = line.x0 - prev_line.x0
            hyphen = prev_line.text.rstrip().endswith("-")
            if quote != (current.kind == "quote"):
                new_para = True
            elif gap > size * 0.85:
                new_para = True
            elif indent > size * 0.7 and not hyphen:
                new_para = True
            elif ends_sentence(prev_line.text) and gap > size * 0.35 and indent > size * 0.45:
                new_para = True
            elif abs(line.size - prev_line.size) > size * 0.2:
                new_para = True
            else:
                new_para = False

        if new_para:
            flush()
            current = Block(
                kind="quote" if quote else "paragraph",
                runs=_runs_from_line(line),
                page=page.number,
            )
        else:
            assert current is not None
            current.runs = _merge_runs(current.runs, _runs_from_line(line), hyphen)
        prev_line = line

    flush()
    return _attach_captions(blocks)


def _attach_captions(blocks: list[Block]) -> list[Block]:
    result: list[Block] = []
    index = 0
    while index < len(blocks):
        block = blocks[index]
        result.append(block)
        if block.kind == "image" and index + 1 < len(blocks):
            nxt = blocks[index + 1]
            text = nxt.text
            if nxt.kind == "paragraph" and text and len(text) < 180 and (
                text.lower().startswith(("figure", "fig.", "photo", "image", "illustration", "caption"))
                or (nxt.runs and all(run.italic for run in nxt.runs))
            ):
                nxt.kind = "caption"
                result.append(nxt)
                index += 2
                continue
        index += 1
    return result


def _plain(block: Block) -> str:
    return collapse_ws(block.text).lower()


def merge_across_pages(blocks: list[Block]) -> list[Block]:
    if not blocks:
        return []
    merged = [blocks[0]]
    for block in blocks[1:]:
        prev = merged[-1]
        if (
            prev.kind == "paragraph"
            and block.kind == "paragraph"
            and prev.text
            and block.text
            and not ends_sentence(prev.text)
            and (block.text[0].islower() or prev.text.endswith("-"))
        ):
            hyphen = prev.text.endswith("-")
            prev.runs = _merge_runs(prev.runs, block.runs, hyphen)
            continue
        merged.append(block)
    return merged


def _match_outline(title: str, outline_titles: list[str]) -> bool:
    needle = collapse_ws(title).lower()
    for item in outline_titles:
        hay = collapse_ws(item).lower()
        if needle == hay or needle in hay or hay in needle:
            return True
    return False


def split_chapters(
    blocks: list[Block],
    book_title: str,
    outline: list[tuple[int, str, int]],
) -> list[Chapter]:
    outline_titles = [title for level, title, _page in outline if level <= 2]
    chapters: list[Chapter] = []
    current = Chapter(title=book_title or "Front matter")

    def start_chapter(title: str, heading: Block | None = None) -> None:
        nonlocal current
        if current.blocks:
            chapters.append(current)
        current = Chapter(title=title or book_title)
        if heading:
            current.blocks.append(heading)

    for block in blocks:
        is_break = False
        if block.kind == "heading" and block.level == 1:
            is_break = True
        elif block.kind == "heading" and outline_titles and _match_outline(block.text, outline_titles):
            is_break = True
        elif block.kind == "paragraph" and looks_like_chapter_title(block.text) and len(block.text) < 80:
            block.kind = "heading"
            block.level = 1
            is_break = True

        if is_break:
            start_chapter(block.text or book_title, block)
        else:
            current.blocks.append(block)

    if current.blocks or not chapters:
        chapters.append(current)

    if len(chapters) > 1 and chapters[0].title == (book_title or "Front matter") and not any(
        block.kind == "heading" for block in chapters[0].blocks
    ):
        if len(chapters[0].blocks) <= 2:
            chapters[1].blocks = chapters[0].blocks + chapters[1].blocks
            chapters = chapters[1:]
        else:
            chapters[0].title = "Front matter"

    used: set[str] = set()
    for index, chapter in enumerate(chapters, start=1):
        slug = slugify(chapter.title, f"chapter-{index}")
        name = f"chapter-{index:03d}-{slug}"
        while name in used:
            name = f"{name}-{index}"
        used.add(name)
        chapter.filename = f"{name}.xhtml"
        chapter.href = f"text/{chapter.filename}"
        if not chapter.title:
            chapter.title = f"Chapter {index}"
    return chapters


def build_book_blocks(
    pages: list[PageContent],
) -> list[Block]:
    size = body_size(pages)
    margin = left_margin(pages, size)
    running = detect_running_matter(pages, size)
    blocks: list[Block] = []
    for page in pages:
        lines = ordered_lines(page, running, size)
        blocks.extend(lines_to_blocks(lines, page.images, page, size, margin))
    cleaned = [block for block in blocks if block.kind == "image" or not is_pdf_chrome(block.text)]
    return merge_across_pages(cleaned)
