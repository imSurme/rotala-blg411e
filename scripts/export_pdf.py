"""Export a Markdown course document to an A4 PDF and count its words (WBS-11.1, #102).

Usage, from the repository root (Microsoft Edge and pdftotext installed; Git for Windows has
pdftotext in `C:\\Program Files\\Git\\mingw64\\bin`):

    uv run --with markdown python scripts/export_pdf.py <input.md> <output-dir>

Writes `<name>.pdf`, `<name>.html` and `<name>.txt` to the output folder, where `<name>` is the
input's file name without `.md`, then prints the PDF's word count and a split per heading
(levels 1 to 4). The count is that of `pdftotext -enc UTF-8 <name>.pdf - | wc -w` with Git for
Windows' `wc`: words are separated by ASCII white space and no-break spaces. Without `-enc UTF-8`,
Git for Windows' pdftotext writes Latin-1 and drops characters such as a standalone em dash.

Images resolve from the input's own folder; a missing local image stops the export before
anything is printed. The three files are replaced only when the whole export succeeds.

The print CSS asks Edge to keep headings, paragraphs that start in bold and list labels with the
next block, a table's header and a group row (bold first cell, the others empty) with the row after
them, and images and table rows whole. IDs (capital letters, a hyphen and a number: FR-40, WBS-10.1)
and ISO dates do not wrap at their hyphen: the printed HTML, not the Markdown, puts them in a
no-wrap span. A non-breaking hyphen (U+2011) would do the same, but Arial has none, and a search for
"FR-40" in the PDF would not find it. A whole ID counts as one word, while a wrapped one could count
as two. The name of a test (`test_a.py::test_b`, `test_SC09_a_card`) of up to 52 characters stays on
one line; a longer one breaks after its file first. Other code of more than 40 characters without a
space wraps anywhere in a table cell, because the table would run off the page otherwise. Other
hyphenated words still wrap, and pdftotext may read a wrapped one as one or two words depending on
the layout. Table headers are not repeated on later pages, so page breaks add no words. For a page
break, put
`<div style="break-before: page"></div>` on a line of its own between blank lines (GitHub shows
nothing). A table of contents that lists headings on lines of their own takes their place in the
split. Set EDGE when msedge.exe is installed somewhere else or not on PATH. In some shells
msedge.exe returns before the PDF is written, so the export waits up to two minutes for the whole
file. `markdown` is not a project dependency, so `uv run --with markdown` adds it.
"""

import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

DEFAULT_EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
EDGE_TIMEOUT_SECONDS = 120
PDF_POLL_SECONDS = 0.05
HEADING_TAGS = {"h1", "h2", "h3", "h4"}
BEFORE_FIRST_HEADING = "(before the first heading)"
# What `wc -w` (GNU coreutils 8.32 in Git for Windows) splits on, measured over every character
# that Python's str.split() treats as white space.
WORD_SEPARATORS = re.compile(r"[\t\n\v\f\r \xa0]+")
LINE_BREAKS = re.compile(r"[\n\v\f\r]+")
WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
# What the print page marks: a paragraph's bold start, the name of a test (`<file>::<title>`, or a
# scenario test `test_SC09_...` without its file), and an ID or ISO date in the text. Comments, raw
# elements and other tags match without these groups; every attribute stays as written.
TAG_END = r"(?:[^<>\"']|\"[^\"]*\"|'[^']*')*>"
MARKED = re.compile(
    r"<!--.*?-->"
    r"|(?i:<(script|style|svg|textarea)(?=[\s/>]).*?</\1\s*>)"
    rf"|(?P<title><p(?=[\s>]){TAG_END}\s*<strong)(?P<title_end>(?=[\s>]){TAG_END})"
    r"|<code>(?P<test_file>[^<\s]+\.(?:py|tsx?)::|(?=test_SC\d+_))(?=(?P<test_title>[^<]+)</code>)"
    rf"|<[!/?a-zA-Z]{TAG_END}"
    r"|(?P<token>\b[A-Z]+-\d+(?:\.\d+)*|(?<!\d)\d{4}-\d{2}-\d{2}(?!\d))",
    re.DOTALL,
)

# Code without a space that is too long for a table column.
LONG_CODE = re.compile(r"[^<]*[^<\s]{41}")
# The name of a test of up to so many characters stays on one line; the widest column needs them.
ONE_LINE_CHARACTERS = 52

PRINT_CSS = """
@page { size: A4; margin: 18mm 15mm; }
body { font-family: Arial, sans-serif; font-size: 10pt; line-height: 1.35; }
table { border-collapse: collapse; width: 100%; font-size: 8.5pt; }
th, td { border: 1px solid #999; padding: 2px 4px; vertical-align: top; }
img { max-width: 100%; display: block; margin: 0 auto; break-inside: avoid; }
h1, h2, h3, h4, h5 { break-after: avoid; page-break-after: avoid; }
p:has(> strong.keep-next) { break-after: avoid; }
li > ol, li > ul { break-before: avoid; }
p:has(> img) { break-inside: avoid; }
tr { break-inside: avoid; }
tr:has(> td:first-child > strong):not(:has(> td + td:not(:empty))) { break-after: avoid; }
thead { display: table-row-group; break-after: avoid; }
code { font-size: 9pt; }
td code.long, td code.test { font-size: 7.5pt; overflow-wrap: anywhere; }
.one-line { white-space: nowrap; }
"""


class ExportError(Exception):
    """A problem the user can fix; `main` prints it and exits with status 1."""


class Outputs(NamedTuple):
    html: Path
    pdf: Path
    txt: Path


class Report(NamedTuple):
    total: int
    sections: list[tuple[str, int]]
    not_found: list[str]


def outputs_for(document: Path, output_dir: Path) -> Outputs:
    """Name the output files after the document. Implements #102 (WBS-11.1)."""
    stem = document.stem
    return Outputs(
        output_dir / f"{stem}.html", output_dir / f"{stem}.pdf", output_dir / f"{stem}.txt"
    )


def render_markdown(text: str) -> str:
    """Convert the document to an HTML body, as the Requirements Analysis export did (#68)."""
    try:
        import markdown  # not a project dependency
    except ImportError as error:
        raise ExportError(
            "the markdown package is missing; run the script with `uv run --with markdown`"
        ) from error
    return markdown.markdown(text, extensions=["tables", "fenced_code", "toc"])


def _words(text: str) -> list[str]:
    return [word for word in WORD_SEPARATORS.split(text) if word]


class _Collector(HTMLParser):
    """Collect heading texts (levels 1 to 4) and image sources from an HTML body."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.headings: list[str] = []
        self.images: list[str] = []
        self._heading: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in HEADING_TAGS:
            self._heading = []
        elif tag == "img":
            src = dict(attrs).get("src")
            if src:
                self.images.append(src)

    def handle_endtag(self, tag: str) -> None:
        if tag in HEADING_TAGS and self._heading is not None:
            self.headings.append(" ".join(_words("".join(self._heading))))
            self._heading = None

    def handle_data(self, data: str) -> None:
        if self._heading is not None:
            self._heading.append(data)


def _collect(body_html: str) -> _Collector:
    collector = _Collector()
    collector.feed(body_html)
    collector.close()
    return collector


def headings_of(body_html: str) -> list[str]:
    """Plain text of the level 1 to 4 headings, in document order. Implements #102."""
    return _collect(body_html).headings


def _folder_uri(folder: Path) -> str:
    return folder.resolve().as_uri() + "/"


def _local_path(src: str, base: str, root: str) -> Path | None:
    """The file Edge loads for an image source, or None when it is not a local file."""
    if WINDOWS_DRIVE.match(src):  # Edge on Windows reads "C:/..." as a drive, not a URL scheme
        return Path(src[:2] + unquote(urlsplit(src[2:]).path))
    try:
        parts = urlsplit(urljoin(base, src))
    except ValueError:  # a malformed address such as "http://[" is not a local file
        return None
    if parts.scheme != "file":
        return None
    try:
        return Path.from_uri(urlunsplit(parts._replace(query="", fragment="")))
    except ValueError:  # "/img.png" on Windows: Edge keeps the document's drive
        if parts.netloc:  # another host, e.g. "//server/x.png" on Linux: not checked
            return None
        return Path(root) / unquote(parts.path).lstrip("/")


def missing_images(body_html: str, folder: Path) -> list[tuple[str, Path]]:
    """Local images that do not exist, as (source as written, resolved path).

    Sources resolve from the document's folder, the way the print page's base does; remote
    (http, https) and inline (data:) images are not checked. Implements #102 (WBS-11.1).
    """
    base = _folder_uri(folder)
    root = folder.resolve().anchor
    missing = []
    for src in _collect(body_html).images:
        path = _local_path(src, base, root)
        if path is not None and not path.is_file():
            missing.append((src, path))
    return missing


def _keep_together(body_html: str) -> str:
    """Mark what the print CSS keeps together; the text stays as written (WBS-11.1, #102).

    IDs and ISO dates get a no-wrap span. The bold start of a paragraph gets a class, because a
    CSS selector cannot tell it from bold words after plain text. Long code and the names of tests
    get a class too, so that a table with them wraps instead of growing past the page (#237).
    """

    def mark(match: re.Match[str]) -> str:
        if match["title"]:
            return f'{match["title"]} class="keep-next"{match["title_end"]}'
        if match["test_title"]:
            file = match["test_file"]
            if len(html.unescape(file + match["test_title"])) <= ONE_LINE_CHARACTERS:
                return f'<code class="test one-line">{file}'
            return f'<code class="test">{file}' + ("<wbr>" if file else "")
        if match[0] == "<code>" and LONG_CODE.match(body_html, match.end()):
            return '<code class="long">'
        if match["token"]:
            return f'<span class="one-line">{match["token"]}</span>'
        return match[0]

    return MARKED.sub(mark, body_html)


def page_html(body_html: str, folder: Path) -> str:
    """The page Edge prints: A4 print CSS, images based on the document's folder."""
    base = html.escape(_folder_uri(folder), quote=True)
    return (
        f'<!doctype html><html><head><meta charset="utf-8"><base href="{base}">'
        f"<style>{PRINT_CSS}</style></head><body>{_keep_together(body_html)}</body></html>"
    )


def count_words(text: str) -> int:
    """Count words as Git for Windows' `wc -w` does. Implements #102 (WBS-11.1)."""
    return len(_words(text))


def _words_and_line_edges(text: str) -> tuple[list[str], set[int], set[int]]:
    words: list[str] = []
    starts: set[int] = set()
    ends: set[int] = set()
    for line in LINE_BREAKS.split(text):
        line_words = _words(line)
        if line_words:
            starts.add(len(words))
            words.extend(line_words)
            ends.add(len(words) - 1)
    return words, starts, ends


def _find_heading(
    words: list[str], target: list[str], cursor: int, starts: set[int], ends: set[int]
) -> int | None:
    """First match from cursor that fills whole lines (as headings do), else the first match."""
    first = None
    for i in range(cursor, len(words) - len(target) + 1):
        if words[i : i + len(target)] == target:
            if i in starts and i + len(target) - 1 in ends:
                return i
            if first is None:
                first = i
    return first


def section_counts(text: str, headings: list[str]) -> tuple[list[tuple[str, int]], list[str]]:
    """Split the PDF text's words at the headings, each found after the previous one.

    Gives the words per heading (the heading's own words included; words before the first
    heading come first) and the headings not found, whose words count under the row before
    them (the first row when no heading before them was found). The counts add up to
    `count_words(text)`. Implements #102 (WBS-11.1).
    """
    words, starts, ends = _words_and_line_edges(text)
    found: list[tuple[int, str]] = []
    not_found: list[str] = []
    cursor = 0
    for heading in headings:
        target = _words(heading)
        index = _find_heading(words, target, cursor, starts, ends) if target else None
        if index is None:
            not_found.append(heading)
            continue
        found.append((index, heading))
        cursor = index + len(target)
    bounds = [*found, (len(words), "")]
    sections = [
        (heading, end - start) for (start, heading), (end, _) in zip(found, bounds[1:], strict=True)
    ]
    first = found[0][0] if found else len(words)
    if first:
        sections.insert(0, (BEFORE_FIRST_HEADING, first))
    return sections, not_found


def _is_complete(pdf: Path) -> bool:
    """Whether the whole PDF is there: its last line is the `%%EOF` marker."""
    try:
        with pdf.open("rb") as file:
            file.seek(-min(32, pdf.stat().st_size), os.SEEK_END)
            return file.read().rstrip().endswith(b"%%EOF")
    except OSError:  # not there yet, or Edge has it locked
        return False


def print_pdf(page: Path, pdf: Path, edge: Path) -> None:
    """Print the page to an A4 PDF with headless Edge (no header or footer).

    In some shells msedge.exe exits 0 at once and a detached Edge process prints, so this waits
    for a complete PDF, within the same time limit and before the profile folder is deleted.
    """
    deadline = time.monotonic() + EDGE_TIMEOUT_SECONDS
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        try:
            result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
                [
                    str(edge),
                    "--headless=new",
                    "--disable-gpu",
                    f"--user-data-dir={profile}",
                    "--no-pdf-header-footer",
                    "--allow-file-access-from-files",
                    f"--print-to-pdf={pdf}",
                    page.resolve().as_uri(),
                ],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=EDGE_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise ExportError(f"Edge did not finish within {EDGE_TIMEOUT_SECONDS} s") from error
        except OSError as error:
            raise ExportError(f"cannot run Edge at {edge}: {error}") from error
        while not (complete := _is_complete(pdf)):
            if result.returncode != 0 or time.monotonic() >= deadline:
                break
            time.sleep(PDF_POLL_SECONDS)
    if result.returncode != 0 or not complete:
        detail = result.stderr.strip().splitlines()[-1:] or ["no output"]
        raise ExportError(f"Edge did not write {pdf} (exit {result.returncode}): {detail[0]}")


def pdf_text(pdf: Path, pdftotext: str) -> str:
    """The PDF's text as `pdftotext -enc UTF-8` gives it, pages separated by form feeds."""
    try:
        result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
            [pdftotext, "-enc", "UTF-8", str(pdf), "-"], capture_output=True, check=False
        )
    except OSError as error:
        raise ExportError(f"cannot run pdftotext at {pdftotext}: {error}") from error
    if result.returncode != 0:
        raise ExportError(f"pdftotext failed on {pdf}: {result.stderr.decode(errors='replace')}")
    return result.stdout.decode("utf-8", errors="replace")


def _read(document: Path) -> str:
    if not document.is_file():
        raise ExportError(f"input not found: {document}")
    try:
        return document.read_text(encoding="utf-8-sig")  # a BOM would hide the first heading
    except UnicodeDecodeError as error:
        raise ExportError(f"{document} is not UTF-8 text (byte {error.start})") from error


def _edge() -> Path:
    value = os.environ.get("EDGE", DEFAULT_EDGE)
    edge = Path(shutil.which(value) or value)  # a name on PATH works, as in the original
    if not edge.is_file():
        raise ExportError(f"Microsoft Edge not found at {value}; set EDGE to msedge.exe")
    return edge


def export(document: Path, output_dir: Path) -> Report:
    """Export the document to a PDF and count its words. Implements #102 (WBS-11.1).

    Every check (input, images, Edge, pdftotext) runs before any file is written. The files
    are made in a staging folder inside the output folder and replace the old ones (PDF
    first) only after pdftotext has read the new PDF, so a failed run keeps the last export.
    """
    body = render_markdown(_read(document))
    folder = document.resolve().parent
    missing = missing_images(body, folder)
    if missing:
        lines = "\n".join(f"  {src} ({path})" for src, path in missing)
        raise ExportError(f"image not found, relative to {folder}:\n{lines}")
    edge = _edge()
    pdftotext = shutil.which("pdftotext")
    if pdftotext is None:
        raise ExportError("pdftotext not found on PATH; Git for Windows has it in mingw64\\bin")

    outputs = outputs_for(document, output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        dir=output_dir, prefix=".export-", ignore_cleanup_errors=True
    ) as staging:
        staged = outputs_for(document, Path(staging))
        staged.html.write_text(page_html(body, folder), encoding="utf-8")
        print_pdf(staged.html, staged.pdf, edge)
        text = pdf_text(staged.pdf, pdftotext)
        staged.txt.write_text(text, encoding="utf-8")
        for source, target in ((staged.pdf, outputs.pdf), (staged.txt, outputs.txt)):
            _replace(source, target)
        _replace(staged.html, outputs.html)
    sections, not_found = section_counts(text, headings_of(body))
    return Report(count_words(text), sections, not_found)


def _replace(source: Path, target: Path) -> None:
    try:
        os.replace(source, target)
    except OSError as error:
        raise ExportError(
            f"cannot replace {target}: {error.strerror}; close it if a viewer has it open"
        ) from error


def main(argv: list[str] | None = None) -> int:
    """Command line entry; returns the exit status. Implements #102 (WBS-11.1)."""
    parser = argparse.ArgumentParser(
        description="Export a Markdown document to an A4 PDF and count its words."
    )
    parser.add_argument("input", type=Path, help="the Markdown document, e.g. docs/DesignSpec.md")
    parser.add_argument("output_dir", type=Path, help="folder for the PDF, HTML and text")
    args = parser.parse_args(argv)
    try:
        report = export(args.input, args.output_dir)
    except (ExportError, OSError) as error:
        print(f"export_pdf: {error}", file=sys.stderr)
        return 1
    print(f"TOTAL {report.total}")
    for heading, words in report.sections:
        print(f"{words:6d}  {heading[:80]}")
    for heading in report.not_found:
        print(
            f"export_pdf: heading not found in the PDF text, so it has no line: {heading}",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # a console code page may lack ş or ı
            stream.reconfigure(errors="replace")
    sys.exit(main())
