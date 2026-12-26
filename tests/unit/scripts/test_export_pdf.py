"""Unit tests for `scripts/export_pdf.py` (WBS-11.1, #102).

These cover the parts that need neither the markdown package nor Microsoft Edge, so they run
everywhere, CI included: output names, the image check, headings, the print page (with its IDs,
dates and titles that must not be split), word and section counts, and how `main` stops on a
missing input, image, package or Edge, keeping the previous export when a run fails. The real
export with Edge and pdftotext is in `tests/integration/scripts/test_export_pdf_cli.py`.
"""

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from scripts.export_pdf import (
    ExportError,
    count_words,
    headings_of,
    main,
    missing_images,
    outputs_for,
    page_html,
    print_pdf,
    section_counts,
)

MODULE = "scripts.export_pdf"


@pytest.fixture
def ready(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A one-heading document whose export needs no markdown, Edge or pdftotext."""
    document = tmp_path / "Doc.md"
    document.write_text("# Doc\n", encoding="utf-8")
    edge = tmp_path / "msedge.exe"
    edge.write_bytes(b"")
    monkeypatch.setenv("EDGE", str(edge))
    monkeypatch.setattr(f"{MODULE}.render_markdown", lambda text: "<h1>Doc</h1>")
    monkeypatch.setattr(f"{MODULE}.shutil.which", lambda name: name)  # CI has no pdftotext
    return document


def test_outputs_are_named_after_the_document(tmp_path: Path) -> None:
    outputs = outputs_for(Path("docs") / "DesignSpec.md", tmp_path)

    assert outputs.pdf == tmp_path / "DesignSpec.pdf"
    assert outputs.html == tmp_path / "DesignSpec.html"
    assert outputs.txt == tmp_path / "DesignSpec.txt"


def test_a_missing_local_image_is_reported_with_its_source_and_resolved_path(
    tmp_path: Path,
) -> None:
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "there.png").write_bytes(b"png")
    body = '<p><img alt="a" src="img/there.png"></p><p><img alt="b" src="img/missing.png"></p>'

    assert missing_images(body, tmp_path) == [
        ("img/missing.png", (tmp_path / "img" / "missing.png").resolve())
    ]


def test_images_resolve_from_the_document_folder_not_the_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "docs"
    (folder / "img").mkdir(parents=True)
    (folder / "img" / "flow.png").write_bytes(b"png")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    assert missing_images('<img src="img/flow.png">', folder) == []
    assert missing_images('<img src="img/flow.png">', elsewhere) != []


def test_percent_encoded_names_query_and_fragment_resolve_to_the_file(tmp_path: Path) -> None:
    (tmp_path / "my diagram.png").write_bytes(b"png")

    assert missing_images('<img src="my%20diagram.png?raw=true#top">', tmp_path) == []


def test_remote_and_inline_images_are_not_checked(tmp_path: Path) -> None:
    body = (
        '<img src="https://example.com/a.png">'
        '<img src="http://example.com/b.png">'
        '<img src="data:image/png;base64,iVBORw0KGgo=">'
    )

    assert missing_images(body, tmp_path) == []


def test_a_windows_drive_path_is_checked_as_a_file(tmp_path: Path) -> None:
    # Edge on Windows reads "Z:/..." as a drive, not as a URL scheme "z".
    assert missing_images('<img src="Z:/nope/x.png">', tmp_path) == [
        ("Z:/nope/x.png", Path("Z:/nope/x.png"))
    ]


def test_a_windows_drive_path_is_decoded_like_a_url(tmp_path: Path) -> None:
    src = "Z:/my%20docs/x.png?v=1#top"

    assert missing_images(f'<img src="{src}">', tmp_path) == [(src, Path("Z:/my docs/x.png"))]


def test_a_root_relative_path_is_checked_on_the_document_drive(tmp_path: Path) -> None:
    src = "/no-such-rotala-image.png"

    assert missing_images(f'<img src="{src}">', tmp_path) == [
        (src, Path(tmp_path.resolve().anchor) / "no-such-rotala-image.png")
    ]


def test_a_malformed_remote_address_is_not_a_local_image(tmp_path: Path) -> None:
    assert missing_images('<img src="http://[">', tmp_path) == []


def test_headings_one_to_four_come_as_plain_text_in_document_order() -> None:
    body = (
        "<h1>Design Spec</h1><p>x</p>"
        '<h2 id="21">2.1 <code>FR-01</code> <em>Log in</em> &amp; out</h2>'
        "<h3>3.1 Data</h3><h4>A\n  wrapped heading</h4><h5>Not counted</h5>"
    )

    assert headings_of(body) == [
        "Design Spec",
        "2.1 FR-01 Log in & out",
        "3.1 Data",
        "A wrapped heading",
    ]


def test_the_print_page_is_a4_with_the_document_folder_as_image_base(tmp_path: Path) -> None:
    folder = tmp_path / "güz docs"
    folder.mkdir()

    html = page_html("<h1>T</h1>", folder)

    assert "@page { size: A4;" in html
    assert f'<base href="{folder.resolve().as_uri()}/">' in html
    assert "<body><h1>T</h1></body>" in html


def test_a_group_row_of_a_table_stays_with_the_row_after_it(tmp_path: Path) -> None:
    # "| **UC-05** |  |  |" names the rows below it, so it must not be the last row of a page.
    group_row = "tr:has(> td:first-child > strong):not(:has(> td + td:not(:empty)))"

    assert f"{group_row} {{ break-after: avoid; }}" in page_html("", tmp_path)


def test_the_print_page_keeps_table_headers_off_later_pages_and_has_no_document_rules(
    tmp_path: Path,
) -> None:
    html = page_html("", tmp_path)

    # Repeated headers would make the count depend on where the pages break.
    assert "thead { display: table-row-group; break-after: avoid; }" in html
    assert "tr { break-inside: avoid; }" in html
    for rule in ("1-introduction", "level-2-validate-route", "RequirementsAnalysis"):
        assert rule not in html


def printed_body(body: str, folder: Path) -> str:
    """The body of the page that Edge prints for an HTML body."""
    page = page_html(body, folder)
    return page[page.index("<body>") + len("<body>") : page.index("</body>")]


@pytest.mark.parametrize(
    "token",
    [
        *("FR-40", "NFR-07", "US-01", "UC-11", "UT-01", "UI-08", "SC-06", "BR-12", "EI-04"),
        *("T-09", "D-1", "Q-80", "P-03", "A-2", "C-6", "R-01", "CR-03", "WBS-10.1"),
        "2026-11-29",
    ],
)
def test_an_id_or_iso_date_is_printed_on_one_line(token: str, tmp_path: Path) -> None:
    # The text itself stays as written, so a search for the ID in the PDF still finds it.
    assert printed_body(f"<td>{token}</td>", tmp_path) == (
        f'<td><span class="one-line">{token}</span></td>'
    )
    assert ".one-line { white-space: nowrap; }" in page_html("", tmp_path)


def test_each_id_of_a_list_or_range_gets_a_span_of_its_own(tmp_path: Path) -> None:
    assert printed_body("<td>T-04, T-09 (FR-50\u2013FR-53)</td>", tmp_path) == (
        '<td><span class="one-line">T-04</span>, <span class="one-line">T-09</span> '
        '(<span class="one-line">FR-50</span>\u2013<span class="one-line">FR-53</span>)</td>'
    )


def test_ids_in_inline_code_headings_and_links_are_kept_whole_too(tmp_path: Path) -> None:
    body = (
        '<h3 id="uc-01">UC-01: Log in</h3>'
        '<td><code>@SC-06</code></td><a href="#FR-40" title="FR-40">FR-40</a>'
    )

    assert printed_body(body, tmp_path) == (
        '<h3 id="uc-01"><span class="one-line">UC-01</span>: Log in</h3>'
        '<td><code>@<span class="one-line">SC-06</span></code></td>'
        '<a href="#FR-40" title="FR-40"><span class="one-line">FR-40</span></a>'
    )


@pytest.mark.parametrize(
    "body",
    [
        '<img alt="Level 2 > FR-40 on 2026-11-29" src="img/UI-01.png">',
        "<img alt='UT-01 \"x\" > UT-02' src='T-1.png'/>",
        "<!-- FR-40 changed on 2026-11-29 -->",
        "<!-- <p><strong>FR-40</strong></p> -->",
        '<img alt="<p><strong>FR-40" src="img/flow.png">',
        "<style>.T-1 { color: red; }</style>",
        "<STYLE>.T-1 { color: red; }</STYLE>",
        "<svg><text>FR-40</text></svg>",
        "<textarea>FR-40</textarea>",
        f'<a href="#x" title="<code>{"a" * 41}</code>">x</a>',
        '<a href="#x" title="<code>test_a.py::test_b</code>">x</a>',
        f"<td><code>{'a' * 40}</code></td>",
        "<p>e-mail, Top-100, ui-03, 60-minute, 2026-27, 12026-11-290</p>",
    ],
)
def test_attributes_comments_and_other_hyphens_are_left_as_written(
    body: str, tmp_path: Path
) -> None:
    assert printed_body(body, tmp_path) == body


def test_long_code_without_a_space_is_marked_to_wrap_in_a_table(tmp_path: Path) -> None:
    name = "test_register.py::" + "a" * 23
    prefixed = f"uv run pytest tests/{name}"
    assert printed_body(f"<td><code>{prefixed}</code></td>", tmp_path) == (
        f'<td><code class="long">{prefixed}</code></td>'
    )
    assert "td code.long, td code.test { font-size: 7.5pt; overflow-wrap: anywhere; }" in page_html(
        "", tmp_path
    )


@pytest.mark.parametrize(
    ("name", "printed"),
    [
        # up to 52 characters on one line, so that the column never cuts the name in two words
        ("test_a.py::" + "b" * 41, '<code class="test one-line">test_a.py::' + "b" * 41),
        ("test_SC09_a_card…[at 19:00]", '<code class="test one-line">test_SC09_a_card…[at 19:00]'),
        ("App.test.tsx::App &gt; " + "b" * 32, None),
        # a longer one breaks after the file first; an ID in a title still stays whole
        ("test_a.py::" + "b" * 42, '<code class="test">test_a.py::<wbr>' + "b" * 42),
        (
            "App.test.tsx::App &gt; after planning a trip (UC-03 step 9)",
            '<code class="test">App.test.tsx::<wbr>App &gt; after planning a trip '
            '(<span class="one-line">UC-03</span> step 9)',
        ),
    ],
)
def test_the_name_of_a_test_stays_on_one_line_or_breaks_after_its_file(
    name: str, printed: str | None, tmp_path: Path
) -> None:
    printed = printed or f'<code class="test one-line">{name}'
    assert printed_body(f"<td><code>{name}</code></td>", tmp_path) == (f"<td>{printed}</code></td>")


def test_a_list_label_stays_with_its_first_item(tmp_path: Path) -> None:
    assert "li > ol, li > ul { break-before: avoid; }" in page_html("", tmp_path)


def test_an_id_between_angle_brackets_in_the_text_is_not_taken_for_a_tag(tmp_path: Path) -> None:
    assert printed_body("<div>a < FR-40 > b</div>", tmp_path) == (
        '<div>a < <span class="one-line">FR-40</span> > b</div>'
    )


@pytest.mark.parametrize(
    ("start", "printed"),
    [
        ("<p><strong>", '<p><strong class="keep-next">'),
        ('<p align="center"><strong>', '<p align="center"><strong class="keep-next">'),
        ("<p>\n<strong>", '<p>\n<strong class="keep-next">'),
        ('<p><strong id="FR-40">', '<p><strong class="keep-next" id="FR-40">'),
        ('<p title="a > FR-40"><strong>', '<p title="a > FR-40"><strong class="keep-next">'),
    ],
)
def test_a_paragraph_that_starts_in_bold_stays_with_the_next_block(
    start: str, printed: str, tmp_path: Path
) -> None:
    rest = "Business rules.</strong></p><ul></ul>"

    assert printed_body(start + rest, tmp_path) == printed + rest
    assert "p:has(> strong.keep-next) { break-after: avoid; }" in page_html("", tmp_path)


def test_bold_words_inside_a_paragraph_do_not_tie_it_to_the_next_block(tmp_path: Path) -> None:
    body = "<p>Balances <strong>1.0</strong> with Level 1.</p><td><strong>x</strong></td>"

    assert printed_body(body, tmp_path) == body
    # `:first-child` looks at elements only, so it took "Balances **1.0** ..." for a title.
    assert "strong:first-child" not in page_html("", tmp_path)


def test_words_are_counted_like_wc_across_lines_and_pages() -> None:
    assert count_words("Section one\r\nAlpha beta.\r\n\r\n\fSection two\r\n") == 6
    assert count_words("") == 0


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("a\u00a0b", 2),  # no-break space separates
        ("a\u2009b", 1),  # thin space does not
        ("a\u202fb", 1),  # narrow no-break space does not
        ("a\u3000b", 1),  # ideographic space does not
        ("a\x1cb", 1),  # nor do the ASCII separators that Python treats as space
        ("a\vb\tc", 3),
    ],
)
def test_word_boundaries_are_those_of_git_for_windows_wc(text: str, words: int) -> None:
    # Measured with `wc -w` (GNU coreutils 8.32 in Git for Windows) on UTF-8 input.
    assert count_words(text) == words


def test_section_counts_use_the_same_word_boundaries_as_the_total() -> None:
    text = "One\nfirst\u2009half\nTwo\nsecond\u00a0part\n"

    sections, _ = section_counts(text, ["One", "Two"])

    assert sections == [("One", 2), ("Two", 3)]
    assert sum(words for _, words in sections) == count_words(text)


def test_sections_split_the_words_at_their_headings() -> None:
    text = "Cover page words\nSection one\nAlpha beta gamma\n\fSection two\nDelta epsilon\n"

    sections, not_found = section_counts(text, ["Section one", "Section two"])

    assert sections == [
        ("(before the first heading)", 3),
        ("Section one", 5),
        ("Section two", 4),
    ]
    assert sum(words for _, words in sections) == count_words(text)
    assert not_found == []


def test_a_heading_wrapped_over_two_lines_is_still_found() -> None:
    text = "Intro\nA rather long\nheading here\nbody words\n"

    sections, _ = section_counts(text, ["Intro", "A rather long heading here"])

    assert sections == [("Intro", 1), ("A rather long heading here", 7)]


def test_a_heading_matches_whole_lines_before_the_same_words_inside_a_paragraph() -> None:
    # pdftotext puts a heading on lines of its own; "Results" occurs inside a sentence first.
    text = "Method\nwe show Results later\nResults\nfour words in here\n"

    sections, _ = section_counts(text, ["Method", "Results"])

    assert sections == [("Method", 5), ("Results", 5)]


def test_repeated_headings_are_found_in_order_after_the_previous_one() -> None:
    text = "A\nOverview\nx\nB\nOverview\ny z\n"

    sections, _ = section_counts(text, ["A", "Overview", "B", "Overview"])

    assert sections == [("A", 1), ("Overview", 2), ("B", 1), ("Overview", 3)]


def test_a_heading_missing_from_the_pdf_text_is_reported_and_its_words_stay_above() -> None:
    text = "One\nalpha\nTwo\nbeta gamma\n"

    sections, not_found = section_counts(text, ["One", "Ghost", "Two"])

    assert sections == [("One", 2), ("Two", 3)]
    assert not_found == ["Ghost"]


def test_main_stops_when_the_input_does_not_exist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "Nope.md"

    assert main([str(missing), str(tmp_path / "out")]) == 1
    assert str(missing) in capsys.readouterr().err


def test_main_stops_before_printing_when_a_local_image_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    document = tmp_path / "Doc.md"
    document.write_text("# Doc\n\n![flow](img/flow.png)\n", encoding="utf-8")
    monkeypatch.setattr(
        f"{MODULE}.render_markdown", lambda text: '<h1>Doc</h1><p><img src="img/flow.png"></p>'
    )

    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("Edge must not run when an image is missing")

    monkeypatch.setattr(f"{MODULE}.print_pdf", never)

    assert main([str(document), str(tmp_path / "out")]) == 1
    err = capsys.readouterr().err
    assert "img/flow.png" in err
    assert str((tmp_path / "img" / "flow.png").resolve()) in err
    assert not (tmp_path / "out" / "Doc.pdf").exists()


def test_main_says_how_to_add_markdown_when_it_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    document = tmp_path / "Doc.md"
    document.write_text("# Doc\n", encoding="utf-8")
    monkeypatch.setitem(sys.modules, "markdown", None)  # import markdown now fails

    assert main([str(document), str(tmp_path / "out")]) == 1
    assert "uv run --with markdown" in capsys.readouterr().err


def test_main_names_a_document_that_is_not_utf8(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    document = tmp_path / "Doc.md"
    document.write_bytes(b"# Caf\xe9\n")

    assert main([str(document), str(tmp_path / "out")]) == 1
    err = capsys.readouterr().err
    assert str(document) in err
    assert "UTF-8" in err


def test_a_byte_order_mark_is_not_passed_on_to_markdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Notepad saves UTF-8 with a BOM, which would turn the first heading into a paragraph.
    document = tmp_path / "Doc.md"
    document.write_bytes(b"\xef\xbb\xbf# Doc\n")
    seen = []

    def record(text: str) -> str:
        seen.append(text)
        raise ExportError("stop here")

    monkeypatch.setattr(f"{MODULE}.render_markdown", record)

    assert main([str(document), str(tmp_path / "out")]) == 1
    assert seen == ["# Doc\n"]


def test_main_looks_edge_up_on_path_like_the_original_script(
    ready: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_path = tmp_path / "bin" / "msedge.exe"
    on_path.parent.mkdir()
    on_path.write_bytes(b"")
    monkeypatch.setenv("EDGE", "msedge")
    monkeypatch.setattr(
        f"{MODULE}.shutil.which", lambda name: str(on_path) if name == "msedge" else name
    )
    used = []

    def record(page: Path, pdf: Path, edge: Path) -> None:
        used.append(edge)
        raise ExportError("stop here")

    monkeypatch.setattr(f"{MODULE}.print_pdf", record)

    assert main([str(ready), str(tmp_path / "out")]) == 1
    assert used == [on_path]


def test_a_successful_export_writes_the_three_files_and_no_staging_folder(
    ready: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    monkeypatch.setattr(f"{MODULE}.print_pdf", lambda page, pdf, edge: pdf.write_bytes(b"%PDF new"))
    monkeypatch.setattr(f"{MODULE}.pdf_text", lambda pdf, tool: "Doc\nthree more words\n")

    assert main([str(ready), str(out)]) == 0
    assert sorted(p.name for p in out.iterdir()) == ["Doc.html", "Doc.pdf", "Doc.txt"]
    assert (out / "Doc.pdf").read_bytes() == b"%PDF new"
    assert (out / "Doc.txt").read_text(encoding="utf-8") == "Doc\nthree more words\n"
    assert "<base href=" in (out / "Doc.html").read_text(encoding="utf-8")
    assert capsys.readouterr().out == "TOTAL 4\n     4  Doc\n"


def test_a_relative_output_folder_reaches_edge_as_an_absolute_path(
    ready: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    targets = []

    def record(page: Path, pdf: Path, edge: Path) -> None:
        targets.append(pdf)
        raise ExportError("stop here")

    monkeypatch.setattr(f"{MODULE}.print_pdf", record)

    assert main([str(ready), "out"]) == 1
    assert targets[0].is_absolute()
    assert targets[0].parent.parent == (tmp_path / "out").resolve()


def test_a_failed_export_keeps_the_previous_files(
    ready: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "Doc.pdf").write_bytes(b"%PDF old")
    (out / "Doc.txt").write_text("old", encoding="utf-8")

    def fail(page: Path, pdf: Path, edge: Path) -> None:
        raise ExportError("Edge did not write the PDF")

    monkeypatch.setattr(f"{MODULE}.print_pdf", fail)

    assert main([str(ready), str(out)]) == 1
    assert sorted(p.name for p in out.iterdir()) == ["Doc.pdf", "Doc.txt"]
    assert (out / "Doc.pdf").read_bytes() == b"%PDF old"


def test_an_output_that_cannot_be_replaced_is_reported_without_a_traceback(
    ready: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    (out / "Doc.pdf").mkdir(parents=True)  # stands in for a PDF that a viewer keeps open
    monkeypatch.setattr(f"{MODULE}.print_pdf", lambda page, pdf, edge: pdf.write_bytes(b"%PDF"))
    monkeypatch.setattr(f"{MODULE}.pdf_text", lambda pdf, tool: "Doc\n")

    assert main([str(ready), str(out)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("export_pdf: ")
    assert str(out / "Doc.pdf") in err


class FakeEdge:
    """An Edge that returns at once while a detached process prints, on a clock of its own.

    Each poll of `print_pdf` brings the PDF to the next of `states` (None: not there yet).
    """

    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        code: int,
        *states: bytes | None,
        running: float = 0.0,
    ) -> None:
        self.code = code
        self.running = running  # seconds until msedge.exe itself returns
        self.states = iter(states)
        self.clock = 0.0
        self.profile_kept: list[bool] = []
        monkeypatch.setattr(f"{MODULE}.subprocess.run", self.run)
        monkeypatch.setattr(
            f"{MODULE}.time", SimpleNamespace(sleep=self.sleep, monotonic=lambda: self.clock)
        )

    def run(self, args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        self.clock += self.running
        options = dict(arg.split("=", 1) for arg in args if "=" in arg)
        self.pdf, self.profile = Path(options["--print-to-pdf"]), Path(options["--user-data-dir"])
        return subprocess.CompletedProcess(args, self.code, stdout="", stderr="")

    def sleep(self, seconds: float) -> None:
        self.clock += seconds
        self.profile_kept.append(self.profile.is_dir())
        state = next(self.states, None)
        if state is not None:
            self.pdf.write_bytes(state)


def test_print_pdf_waits_for_an_edge_that_returns_before_it_has_written_the_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # In some shells msedge.exe exits 0 at once and a detached Edge process does the printing.
    half = b"%PDF-1.4\n" + b"half of the pages " * 50
    whole = half + b"and the rest\n%%EOF\n"
    edge = FakeEdge(monkeypatch, 0, None, b"", half, half, whole)
    pdf = tmp_path / "Doc.pdf"

    print_pdf(tmp_path / "Doc.html", pdf, Path("msedge.exe"))

    assert pdf.read_bytes() == whole
    assert edge.profile_kept == [True] * 5  # Edge uses its profile until the PDF is whole


def test_print_pdf_waits_while_edge_has_the_pdf_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edge = FakeEdge(monkeypatch, 0, b"%PDF-1.4\n%%EOF\n")
    pdf = tmp_path / "Doc.pdf"
    real_open = Path.open

    def locked_for_a_second(path: Path, *args: Any, **kwargs: Any) -> Any:
        if path == pdf and args == ("rb",) and edge.clock < 1:
            raise PermissionError(13, "The process cannot access the file")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", locked_for_a_second)

    print_pdf(tmp_path / "Doc.html", pdf, Path("msedge.exe"))

    assert edge.clock == pytest.approx(1, abs=0.1)


@pytest.mark.parametrize("running", [0, 100])
@pytest.mark.parametrize("states", [(), (b"",), (b"%PDF-1.4\nhalf",)])
def test_print_pdf_gives_up_when_the_pdf_is_not_complete_in_time(
    states: tuple[bytes, ...], running: float, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edge = FakeEdge(monkeypatch, 0, *states, running=running)

    with pytest.raises(ExportError, match=r"Edge did not write .*Doc\.pdf"):
        print_pdf(tmp_path / "Doc.html", tmp_path / "Doc.pdf", Path("msedge.exe"))

    assert edge.clock == pytest.approx(120, abs=0.1)  # Edge's own run counts too


def test_print_pdf_does_not_wait_after_an_edge_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edge = FakeEdge(monkeypatch, 13)

    with pytest.raises(ExportError, match="exit 13"):
        print_pdf(tmp_path / "Doc.html", tmp_path / "Doc.pdf", Path("msedge.exe"))

    assert edge.clock == 0


def test_main_reports_an_edge_that_does_not_finish_in_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    document = tmp_path / "Doc.md"
    document.write_text("# Doc\n", encoding="utf-8")
    edge = tmp_path / "msedge.exe"
    edge.write_bytes(b"")
    monkeypatch.setenv("EDGE", str(edge))
    monkeypatch.setattr(f"{MODULE}.render_markdown", lambda text: "<h1>Doc</h1>")

    def hang(args: list[str], **kwargs: object) -> None:
        raise subprocess.TimeoutExpired(args, 120)

    monkeypatch.setattr(f"{MODULE}.shutil.which", lambda name: name)  # CI has no pdftotext
    monkeypatch.setattr(f"{MODULE}.subprocess.run", hang)

    assert main([str(document), str(tmp_path / "out")]) == 1
    assert "Edge did not finish within 120 s" in capsys.readouterr().err


def test_main_names_the_edge_path_and_the_variable_when_edge_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    document = tmp_path / "Doc.md"
    document.write_text("# Doc\n", encoding="utf-8")
    monkeypatch.setattr(f"{MODULE}.render_markdown", lambda text: "<h1>Doc</h1>")
    no_edge = tmp_path / "no" / "msedge.exe"
    monkeypatch.setenv("EDGE", str(no_edge))

    assert main([str(document), str(tmp_path / "out")]) == 1
    err = capsys.readouterr().err
    assert str(no_edge) in err
    assert "EDGE" in err
