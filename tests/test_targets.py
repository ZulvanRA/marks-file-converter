import sys
from pathlib import Path

import openpyxl
import pymupdf
import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
import make_samples as samples
from marks import targets
from marks.converter import ConvertError


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return samples.make_all(tmp_path_factory.mktemp("samples"))


def text_of(pdf):
    with pymupdf.open(pdf) as d:
        return " ".join(p.get_text() for p in d)


@pytest.mark.parametrize("text,found", [("12", 12), ("-3.5", -3.5), ("007", "007"), ("12.750", "12.750"), ("0.25", 0.25),
                                       ("1,5", "1,5"), ("1234567890123456", "1234567890123456"), ("=1+1", "=1+1"), ("1e5", "1e5")])
def test_numbers_are_only_changed_when_certain(text, found):
    assert targets.value(text) == found and type(targets.value(text)) is type(found)


@pytest.mark.parametrize("text,found", [
    ("1.250.000", 1250000), ("Rp 1.250.000", 1250000), ("Rp12.750", 12750), ("Rp 1.250.000,50", 1250000.5), ("Rp 5.000,-", 5000), ("-Rp 2.000", -2000),
    ("1,250.75", 1250.75), ("1.250,75", 1250.75), ("$1,250", 1250), ("1,250,000", 1250000), ("Rp 12,750", "Rp 12,750"), ("$12.750", "$12.750"),
    ("192.168.100.200", "192.168.100.200"), ("0.250.000", "0.250.000"), ("1.25.000", "1.25.000"), ("Rp -", "Rp -"), ("RP", "RP"), ("1.234.567.890.123.456", "1.234.567.890.123.456")])
def test_amounts(text, found):
    assert targets.value(text) == found and type(targets.value(text)) is type(found)


def test_a_column_settles_what_a_number_means(tmp_path):
    (tmp_path / "x.md").write_text("|A|B|C|\n|-|-|-|\n|12.750|12.750|12.750|\n|1.250.000|12.5|12|\n", "utf-8")
    targets.make(tmp_path / "x.md", "excel", tmp_path / "o")
    sheet = openpyxl.load_workbook(tmp_path / "o/result.xlsx").active
    assert [c.value for c in sheet[2]] == [12750, 12.75, "12.750"] and sheet["A3"].number_format == "#,##0"


def test_excel(tmp_path):
    (tmp_path / "x.csv").write_text("Code,Sum\n007,=1+1\n5,2.5\n", "utf-8")
    targets.make(tmp_path / "x.csv", "excel", tmp_path / "o")
    sheet = openpyxl.load_workbook(tmp_path / "o/result.xlsx").active
    assert [[c.value for c in r] for r in sheet] == [["Code", "Sum"], ["007", "=1+1"], [5, 2.5]]
    assert sheet["B2"].data_type == "s"


def test_web_page_cannot_load_or_run(tmp_path):
    (tmp_path / "x.html").write_text('<meta http-equiv="refresh" content="0;url=http://127.0.0.1:9/"><body>Hello <script>document.body.textContent="ran"</script>'
                                     '<img src="http://127.0.0.1:9/a.png"><svg onload="document.body.textContent=1"></svg></body>')
    targets.make(tmp_path / "x.html", "pdf", tmp_path / "o")
    assert "Hello" in text_of(tmp_path / "o/result.pdf")


def test_photo(tmp_path):
    from PIL import Image
    image = Image.new("RGB", (4000, 3000), "purple")
    exif = Image.Exif(); exif[274] = 6
    image.save(tmp_path / "a.jpg"); image.save(tmp_path / "b.jpg", exif=exif)
    for name, wide in (("a", True), ("b", False)):
        targets.make(tmp_path / f"{name}.jpg", "pdf", tmp_path / name)
        with pymupdf.open(tmp_path / name / "result.pdf") as d:
            assert (d[0].rect.width > d[0].rect.height) == wide and max(d[0].rect[2:]) <= 843


@pytest.mark.parametrize("name,words", [("word.docx", "Laporan Tahunan"), ("excel.xlsx", "Kopi | Susu"), ("slide.pptx", "Judul Slide")])
def test_office_files_without_office(made, tmp_path, monkeypatch, name, words):
    monkeypatch.setattr(targets, "with_office", lambda *a: ("It may not be installed.", []))
    notes = targets.make(made / name, "pdf", tmp_path)
    assert words in text_of(tmp_path / "result.pdf") and "layout is simpler" in notes[0]


@pytest.mark.parametrize("name,words", [("word.docx", "Laporan Tahunan"), ("excel.xlsx", "Kopi | Susu"), ("slide.pptx", "Judul Slide")])
def test_office_files_with_office(made, tmp_path, name, words):
    if targets.make(made / name, "pdf", tmp_path):
        pytest.skip("Microsoft Office is not installed")
    assert words in text_of(tmp_path / "result.pdf")


def test_refused(made, tmp_path):
    for name, target in (("dok.pdf", "pdf"), ("excel.xlsx", "excel"), ("kunci.pdf", "images"), ("buku.epub", "excel")):
        with pytest.raises(ConvertError):
            targets.make(made / name, target, tmp_path / name)


def test_combine_keeps_the_order(made, tmp_path):
    from PIL import Image
    Image.new("RGB", (300, 200), "purple").save(tmp_path / "p.png")
    (tmp_path / "t.txt").write_text("Second file")
    parts = [(made / "dok.pdf", "Bab.pdf"), (tmp_path / "t.txt", "t.txt"), (tmp_path / "p.png", "Foto.png"), (made / "dok.pdf", "Lagi.pdf")]
    assert targets.combine(parts, tmp_path / "o") == [] and [f.name for f in (tmp_path / "o").iterdir()] == ["result.pdf"]
    with pymupdf.open(tmp_path / "o/result.pdf") as d:
        assert d.page_count == 6 and "Second file" in d[2].get_text() and len(d[3].get_images()) == 1
        assert [t[1:] for t in d.get_toc()] == [["Bab", 1], ["t", 3], ["Foto", 4], ["Lagi", 5]]


def test_combine_names_the_file_that_fails(made, tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf at all")
    for bad in (made / "kunci.pdf", tmp_path / "bad.pdf"):
        with pytest.raises(ConvertError, match=f"^{bad.name}: "):
            targets.combine([(made / "dok.pdf", "dok.pdf"), (bad, bad.name)], tmp_path / "o")


def test_combine_keeps_the_bookmarks(tmp_path):
    with pymupdf.open() as d:
        for _ in range(3):
            d.new_page()
        d.set_toc([[1, "Bab 1", 1], [2, "Bagian", 2], [1, "Bab 2", 3]])
        d.save(tmp_path / "a.pdf")
    targets.combine([(tmp_path / "a.pdf", "A.pdf"), (tmp_path / "a.pdf", "B.pdf")], tmp_path / "o")
    with pymupdf.open(tmp_path / "o/result.pdf") as d:
        assert d.get_toc() == [[1, "A", 1], [2, "Bab 1", 1], [3, "Bagian", 2], [2, "Bab 2", 3],
                               [1, "B", 4], [2, "Bab 1", 4], [3, "Bagian", 5], [2, "Bab 2", 6]]
