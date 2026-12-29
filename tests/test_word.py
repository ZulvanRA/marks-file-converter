import sys
from pathlib import Path

import docx
import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
import make_samples as samples
from marks import targets
from marks.converter import ConvertError


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return samples.make_all(tmp_path_factory.mktemp("samples"))


def turn(path, out):
    notes = targets.make(path, "word", out)
    return docx.Document(out / "result.docx"), notes


def lines(d):
    return [(p.style.name, p.text) for p in d.paragraphs if p.text.strip()]


def test_structure(tmp_path):
    (tmp_path / "x.md").write_text(
        "# Title\n\nSome **bold**, *slanted* and `code` with a [link](https://example.com/a?b=1&c=2).\n\n"
        "1. one\n2. two\n   - inner\n\nBetween\n\n5. five\n6. six\n\n> Said\n\n```\na\n  b\n```\n\n"
        "| A | B |\n| --- | --- |\n| 1 | x<br>y |\n\n---\n\nEnd\n", "utf-8")
    d, notes = turn(tmp_path / "x.md", tmp_path / "o")
    found = lines(d)
    assert not notes
    assert ("Heading 1", "Title") in found and ("Quote", "Said") in found
    assert ("Normal", "Some bold, slanted and code with a link.") in found
    assert [t for s, t in found if s == "List Number"] == ["one", "two", "five", "six"]
    assert ("List Bullet 2", "inner") in found and ("Normal", "a\n  b") in found
    body = next(p for p in d.paragraphs if p.text.startswith("Some"))
    assert [r.text for r in body.runs if r.bold] == ["bold"] and [r.text for r in body.runs if r.italic] == ["slanted"]
    assert body.hyperlinks[0].address == "https://example.com/a?b=1&c=2"
    assert [[c.text for c in r.cells] for r in d.tables[0].rows] == [["A", "B"], ["1", "x\ny"]]
    numbers = [p._p.pPr.numPr.numId.val for p in d.paragraphs if p.style.name == "List Number"]
    assert numbers[0] == numbers[1] != numbers[2] == numbers[3]          # the second list starts again


def test_merged_cells_and_wide_tables(tmp_path):
    from marks import docx_writer
    docx_writer.write(targets.clean("<table><tr><th colspan=2>Head</th><th>C</th></tr><tr><td rowspan=2>L</td><td>1</td><td><ul><li>p</li><li>q</li></ul></td></tr>"
                                     "<tr><td>2</td><td>3</td></tr></table>"), {}, tmp_path / "m.docx", "x")
    d = docx.Document(tmp_path / "m.docx")
    rows = [[c.text for c in r.cells] for r in d.tables[0].rows]
    assert rows[0][0] == rows[0][1] == "Head" and rows[1][0] == rows[2][0] == "L" and rows[2][1:] == ["2", "3"]
    (tmp_path / "w.csv").write_text("\n".join(",".join(f"r{y}c{x}" for x in range(12)) for y in range(1500)))
    d, _ = turn(tmp_path / "w.csv", tmp_path / "w")
    assert d.sections[0].page_width > d.sections[0].page_height and len(d.tables[0]._tbl.tr_lst) == 1500


@pytest.mark.parametrize("name,words", [("dok.pdf", "Judul Dokumen"), ("scan.pdf", "Halaman hasil scan"), ("slide.pptx", "Judul Slide"),
                                        ("buku.epub", ""), ("web.html", ""), ("excel.xlsx", "Penjualan")])
def test_types(made, tmp_path, name, words):
    d, notes = turn(made / name, tmp_path)
    text = " ".join(t for _, t in lines(d))
    assert words in text and text and "files/" not in text
    if name in ("scan.pdf", "slide.pptx"):
        assert d.inline_shapes and all(s.width <= d.sections[0].page_width for s in d.inline_shapes)
    assert any("layout is simpler" in n for n in notes) == name.endswith((".pdf", ".pptx"))


def test_word_opens_it(made, tmp_path):
    """Word itself reads the result without repairing it, and turns an old type into a new one."""
    turn(made / "dok.pdf", tmp_path)
    (tmp_path / "result.docx").replace(tmp_path / "made.docx")
    if targets.make(tmp_path / "made.docx", "pdf", tmp_path / "p"):
        pytest.skip("Microsoft Office is not installed")
    import pymupdf
    with pymupdf.open(tmp_path / "p/result.pdf") as d:
        assert "Judul Dokumen" in d[0].get_text()
    (tmp_path / "old.rtf").write_text(r"{\rtf1\ansi Dari \b RTF\b0 .}")
    d, notes = turn(tmp_path / "old.rtf", tmp_path / "o")
    assert "Dari RTF." in d.paragraphs[0].text and not notes


def test_refused(made, tmp_path):
    for name in ("word.docx", "kunci.pdf"):
        with pytest.raises(ConvertError):
            targets.make(made / name, "word", tmp_path)


def test_photo_that_the_layout_engine_misses(tmp_path):
    from test_compress import scanned
    scanned(tmp_path / "a.pdf")
    d, _ = turn(tmp_path / "a.pdf", tmp_path / "o")
    assert len(d.inline_shapes) == 1
