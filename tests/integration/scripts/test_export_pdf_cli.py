"""The PDF export run with the command CONTRIBUTING documents (WBS-11.1, #102).

`uv run --with markdown python scripts/export_pdf.py <input.md> <output-dir>` on a two-section
fixture with one image, in a folder whose name has a space and a non-ASCII letter, like the
team's course folder. The export tests need Microsoft Edge (or EDGE) and pdftotext and are
skipped without them; CI runs on Linux without Edge. The missing-image test needs only uv.
"""

import os
import re
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = Path("scripts") / "export_pdf.py"
EDGE = Path(os.environ.get("EDGE", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"))
UV = shutil.which("uv")
PDFTOTEXT = shutil.which("pdftotext")
WC = shutil.which("wc")

needs_uv = pytest.mark.skipif(UV is None, reason="uv is not on PATH")
needs_edge = pytest.mark.skipif(
    UV is None or PDFTOTEXT is None or not EDGE.is_file(),
    reason="needs uv, Microsoft Edge (set EDGE) and pdftotext on PATH",
)

FIXTURE = """# Section one

Alpha beta — gamma delta.

![A small square](img/square.png)

<div style="break-before: page"></div>

# Section two — İstanbul

Epsilon zeta eta theta iota.
"""
# Words in the PDF text: each heading and its paragraph (the alt text is not text in a PDF). The
# em dashes count as words; pdftotext without `-enc UTF-8` drops them (Git for Windows: Latin-1).
SECTIONS = [("Section one", 7), ("Section two — İstanbul", 9)]
A4_POINTS = (595.28, 841.89)

# A printed page holds 740 pt (A4 less the margins) and a body line is 13.5 pt, so each spacer
# ("Space A" ...) leaves a known rest of the page for what follows it.
LAYOUT = f"""# Changes

| Date | ID | Change | T | SC |
|---|---|---|---|---|
| 2026-11-29 | UT-01 | {"The traveler sees the day and its stops. " * 12} | T-04, T-09 | `@SC-06` |

<div style="break-before: page; height: 712pt">Space A</div>

- Alternative flows:
    1. First step.

<div style="break-before: page; height: 660pt">Space B</div>

Balances **1.0** with Level 1. {"The process reads the trip. " * 12}Last words.

<div style="break-inside: avoid; height: 100pt"></div>

<div style="break-before: page; height: 680pt">Space C</div>

**Business rules.** They follow.

<div style="break-inside: avoid; height: 100pt">Rule table.</div>
"""


def png(width: int, height: int) -> bytes:
    """A plain red PNG, built here so that the repository holds no binary fixture."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = (b"\x00" + b"\xcc\x22\x22" * width) * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )


def run_export(document: Path, out: Path) -> subprocess.CompletedProcess[str]:
    assert UV is not None
    return subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [UV, "run", "--with", "markdown", "python", str(SCRIPT), str(document), str(out)],
        cwd=REPO,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
        timeout=300,
        check=False,
    )


@pytest.fixture(scope="module")
def exported(tmp_path_factory: pytest.TempPathFactory) -> tuple[str, Path]:
    """Export the fixture once; give the script's output and the output folder."""
    base = tmp_path_factory.mktemp("export")
    folder = base / "güz docs"
    (folder / "img").mkdir(parents=True)
    (folder / "img" / "square.png").write_bytes(png(40, 30))
    document = folder / "Fixture.md"
    document.write_text(FIXTURE, encoding="utf-8")
    out = base / "out"

    result = run_export(document, out)

    assert result.returncode == 0, result.stderr
    return result.stdout, out


def printed_total(stdout: str) -> int:
    match = re.search(r"^TOTAL (\d+)$", stdout, re.MULTILINE)
    assert match, stdout
    return int(match.group(1))


@needs_edge
def test_exports_an_a4_pdf_named_after_the_document_that_contains_the_image(
    exported: tuple[str, Path],
) -> None:
    _, out = exported
    pdf = (out / "Fixture.pdf").read_bytes()

    boxes = re.findall(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf)
    assert len(boxes) == 2  # one per page
    for width, height in boxes:
        assert float(width) == pytest.approx(A4_POINTS[0], abs=1)
        assert float(height) == pytest.approx(A4_POINTS[1], abs=1)
    image = re.search(rb"<<[^>]*/Subtype /Image[^>]*>>", pdf)
    assert image, "no image object in the PDF"
    assert re.search(rb"/Width 40\b", image.group())
    assert re.search(rb"/Height 30\b", image.group())


@needs_edge
def test_printed_total_is_the_fixture_word_count(exported: tuple[str, Path]) -> None:
    stdout, _ = exported

    assert printed_total(stdout) == sum(words for _, words in SECTIONS)


@needs_edge
@pytest.mark.skipif(WC is None, reason="wc is not on PATH (Git for Windows has it)")
def test_printed_total_matches_utf8_pdftotext_piped_to_wc(exported: tuple[str, Path]) -> None:
    stdout, out = exported
    assert PDFTOTEXT is not None
    assert WC is not None

    text = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [PDFTOTEXT, "-enc", "UTF-8", str(out / "Fixture.pdf"), "-"], capture_output=True, check=True
    ).stdout
    words = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [WC, "-w"],
        input=text,
        # Git Bash sets a UTF-8 locale; without one, wc does not count an em dash as a word.
        env={**os.environ, "LC_ALL": "C.UTF-8"},
        capture_output=True,
        check=True,
    ).stdout

    assert printed_total(stdout) == int(words.split()[0])


@needs_edge
def test_both_section_counts_match_the_fixture(exported: tuple[str, Path]) -> None:
    stdout, _ = exported

    rows = [
        (heading, int(words)) for words, heading in re.findall(r"^ *(\d+)  (.+)$", stdout, re.M)
    ]

    assert rows == SECTIONS


@needs_edge
def test_a_page_break_line_starts_the_next_section_on_a_new_page(
    exported: tuple[str, Path],
) -> None:
    _, out = exported

    pages = (out / "Fixture.txt").read_text(encoding="utf-8").split("\f")

    assert pages[0].split()[:2] == ["Section", "one"]
    assert pages[1].split()[:2] == ["Section", "two"]


@pytest.fixture(scope="module")
def pages(tmp_path_factory: pytest.TempPathFactory) -> list[str]:
    """The text of each page of the exported LAYOUT document."""
    base = tmp_path_factory.mktemp("layout")
    document = base / "Layout.md"
    document.write_text(LAYOUT, encoding="utf-8")

    result = run_export(document, base / "out")

    assert result.returncode == 0, result.stderr
    return (base / "out" / "Layout.txt").read_text(encoding="utf-8").split("\f")


def page_with(text: str, pages: list[str]) -> int:
    found = [number for number, page in enumerate(pages, start=1) if text in page]
    assert len(found) == 1, f"{text!r} is on pages {found}"
    return found[0]


@needs_edge
@pytest.mark.parametrize("token", ["2026-11-29", "UT-01", "T-04", "T-09", "@SC-06"])
def test_a_narrow_table_cell_keeps_ids_and_dates_whole(token: str, pages: list[str]) -> None:
    assert page_with(token, pages) == 1


@needs_edge
def test_a_long_test_name_in_a_table_wraps_inside_the_page(tmp_path: Path) -> None:
    # The black-box cases name tests of more than 100 characters (#237). Without a wrap the
    # table grew past the margin, and the end of the name was cut off the page.
    name = "test_register.py::" + "a_rather_long_part_of_a_name_" * 5 + "END"
    document = tmp_path / "Cases.md"
    document.write_text(
        f"| ID | Expected result | Test |\n|---|---|---|\n| BB-80 | 422 | `{name}` |\n",
        encoding="utf-8",
    )

    result = run_export(document, tmp_path / "export")

    assert result.returncode == 0, result.stderr
    printed = (tmp_path / "export" / "Cases.txt").read_text(encoding="utf-8")
    assert name not in printed
    assert name in "".join(printed.split())


@needs_edge
def test_a_list_label_moves_to_the_page_of_its_first_item(pages: list[str]) -> None:
    next_page = page_with("Space A", pages) + 1

    assert page_with("First step.", pages) == next_page
    assert page_with("Alternative flows:", pages) == next_page


@needs_edge
def test_a_paragraph_with_bold_words_inside_is_not_dragged_to_the_next_page(
    pages: list[str],
) -> None:
    same_page = page_with("Space B", pages)

    assert page_with("Balances 1.0", pages) == same_page
    assert page_with("Last words.", pages) == same_page


@needs_edge
def test_a_bold_title_moves_to_the_page_of_the_block_after_it(pages: list[str]) -> None:
    next_page = page_with("Space C", pages) + 1

    assert page_with("Rule table.", pages) == next_page
    assert page_with("Business rules.", pages) == next_page


@needs_uv
def test_a_missing_local_image_stops_the_export_with_an_error_naming_the_path(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "güz docs"
    folder.mkdir()
    document = folder / "Broken.md"
    document.write_text("# Broken\n\n![gone](img/missing.png)\n", encoding="utf-8")

    result = run_export(document, tmp_path / "out")

    assert result.returncode != 0
    assert "img/missing.png" in result.stderr
    assert str((folder / "img" / "missing.png").resolve()) in result.stderr
    assert not (tmp_path / "out" / "Broken.pdf").exists()
