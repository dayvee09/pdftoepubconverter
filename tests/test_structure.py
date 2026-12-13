from converter.textutil import join_hyphenated, should_join_hyphen
from converter.structure import content_bounds, detect_running_matter, is_running_line
from converter.models import Line, PageContent
from converter.textutil import is_pdf_chrome, repair_ce_letters, repair_pdf_text


def test_broken_ellipsis_and_ce_letters_are_repaired():
    assert repair_pdf_text("streetS.S.S. My friend") == "street… My friend"
    assert repair_pdf_text("street\ufffd.\ufffd.\ufffd. My friend") == "street… My friend"
    assert repair_pdf_text("“.S.S.S. And that") == "“… And that"
    assert repair_ce_letters("GerŒ and PetŒfi", "TimesCE-Roman") == "Gerő and Petőfi"
    assert repair_ce_letters("manœuvre", "Times-Roman") == "manœuvre"


def test_hyphen_join_lowercase_continuation():
    assert should_join_hyphen("exam-", "ple")
    assert join_hyphenated("exam-", "ple care") == "example care"


def test_hyphen_keeps_compound_break():
    assert not should_join_hyphen("well-", "Known")
    assert join_hyphenated("well-", "Known") == "well-Known"


def _line(text: str, y0: float, y1: float, page: int) -> Line:
    return Line(
        spans=[],
        bbox=(72, y0, 200, y1),
        text=text,
        size=10,
        bold=False,
        italic=False,
        page=page,
    )


def test_running_headers_and_page_numbers_are_detected():
    pages = []
    for number in range(1, 5):
        page = PageContent(number=number, width=595, height=842)
        page.lines = [
            _line("The Silent Ridge", 30, 42, number),
            _line("Body text on the page.", 120, 136, number),
            _line(str(number), 800, 812, number),
        ]
        pages.append(page)
    running = detect_running_matter(pages)
    header = pages[0].lines[0]
    footer = pages[0].lines[2]
    body = pages[0].lines[1]
    top, bottom = content_bounds(pages[0], 10)
    assert is_running_line(header, pages[0], running, top, bottom)
    assert is_running_line(footer, pages[0], running, top, bottom)
    assert not is_running_line(body, pages[0], running, top, bottom)


def test_pdf_edition_chrome_and_tight_headers_are_removed():
    pages = []
    for number in range(1, 9):
        page = PageContent(number=number, width=442, height=663)
        page.lines = [
            _line(str(number), 56.7, 67.7, number),
            _line("One Nation’s Nightmare: Hungary 1956", 56.9, 67.9, number),
            _line("Body text continues across the printed page.", 78.7, 88.7, number),
            _line("A second body line keeps the paragraph going.", 93.7, 103.7, number),
            _line("This PDF version: © Parforce UK Ltd 2001", 596.5, 603.3, number),
            _line("Report", 605.9, 614.1, number),
            _line("errors", 613.0, 621.3, number),
        ]
        pages.append(page)
    running = detect_running_matter(pages, 10)
    page = pages[0]
    top, bottom = content_bounds(page, 10)
    assert is_pdf_chrome(page.lines[4].text)
    assert is_running_line(page.lines[0], page, running, top, bottom)
    assert is_running_line(page.lines[1], page, running, top, bottom)
    assert is_running_line(page.lines[4], page, running, top, bottom)
    assert is_running_line(page.lines[5], page, running, top, bottom)
    assert not is_running_line(page.lines[2], page, running, top, bottom)
