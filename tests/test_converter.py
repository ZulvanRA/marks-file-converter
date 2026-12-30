import datetime
import json
import re
import sys
import zipfile
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
from marks import converter as c
import make_samples as m


@pytest.fixture(scope="session")
def samples(tmp_path_factory):
    return m.make_all(tmp_path_factory.mktemp("samples"))


def html(tmp_path, body, enc="utf-8"):
    p = tmp_path / "x.html"
    p.write_bytes(body.encode(enc))
    return c.convert(p).markdown


# --- formats

def test_docx(samples):
    d = c.convert(samples / "word.docx", "word_files")
    for part in ("# Laporan Tahunan\n", "# Pendahuluan\n", "## Daftar\n", "**tebal** dan *miring* café – “kutip” 日本語.",
                 "- Satu\n- Dua", "1. Pertama\n2. Kedua", "| Nama | Nilai |\n| --- | --- |\n| A\\|B | 10 |",
                 "![](word_files/image-1.png)", "Penutup."):
        assert part in d.markdown
    assert d.images["image-1.png"].startswith(b"\x89PNG") and not d.warnings


def test_xlsx(samples):
    d = c.convert(samples / "excel.xlsx")
    assert "| Kopi \\| Susu | 3 | 12.5% | 2026-01-31 | baris1<br>baris2 |" in d.markdown
    assert "| Teh | 0.3 |  | 2026-02-01 13:05:00 |  |" in d.markdown
    assert "`=SUM(B2:B3)`" in d.markdown and "| 007 |" in d.markdown and "*(empty)*" in d.markdown
    assert len(d.warnings) == 1


def test_xlsx_far_cells_and_images(tmp_path):
    import openpyxl
    from openpyxl.drawing.image import Image
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["XFD1048576"], ws["B1"] = "awal", "ujung", "x"
    ws["B1"].hyperlink = "https://example.com/a(b)"
    ws["A2"], ws["A2"].number_format = 7, "000"
    ws.add_image(Image(m.png()), "D4")
    wb.save(tmp_path / "a.xlsx")
    d = c.convert(tmp_path / "a.xlsx")
    assert "[x](https://example.com/a%28b%29)" in d.markdown and "ujung" in d.markdown and "| 007 |" in d.markdown
    assert len(d.markdown) < 400 and "pictures" in d.warnings[0]


def test_xlsx_formula_with_empty_result(samples, tmp_path):
    p = tmp_path / "a.xlsx"
    with zipfile.ZipFile(samples / "excel.xlsx") as src, zipfile.ZipFile(p, "w") as z:
        for n in src.namelist():
            data = src.read(n)
            if n.endswith("sheet1.xml"):
                data, count = re.subn(rb'<c r="B4"[^>]*>.*?</c>', b'<c r="B4" t="str"><f>IF(A1="","","")</f><v></v></c>', data)
                assert count == 1
            z.writestr(n, data)
    d = c.convert(p)
    assert "| Total |  |  |  | TRUE |" in d.markdown and not d.warnings


def test_docx_text_box_without_fallback(samples, tmp_path):
    p = tmp_path / "a.docx"
    box = ('<w:p><w:r><mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
           '<mc:Choice Requires="wps"><w:drawing><x xmlns=""><w:txbxContent><w:p><w:r><w:t>Isi kotak</w:t></w:r></w:p>'
           '</w:txbxContent></x></w:drawing></mc:Choice></mc:AlternateContent></w:r></w:p>')
    with zipfile.ZipFile(samples / "word.docx") as src, zipfile.ZipFile(p, "w") as z:
        for n in src.namelist():
            data = src.read(n)
            if n == "word/document.xml":
                data = data.replace(b"<w:sectPr", box.encode() + b"<w:sectPr", 1)
            z.writestr(n, data)
    md = c.convert(p).markdown
    assert md.count("Isi kotak") == 1 and "Penutup." in md and "| Budi | 20 |" in md


def test_xls(tmp_path):
    import xlwt
    wb = xlwt.Workbook()
    ws = wb.add_sheet("Data")
    ws.write(0, 0, "Tgl"), ws.write(0, 1, "Persen"), ws.write(0, 2, "N"), ws.write(0, 3, "B")
    ws.write(1, 0, datetime.date(2026, 3, 4), xlwt.easyxf(num_format_str="DD/MM/YYYY"))
    ws.write(1, 1, 0.25, xlwt.easyxf(num_format_str="0%"))
    ws.write(1, 2, 5), ws.write(1, 3, True)
    wb.save(str(tmp_path / "a.xls"))
    assert "| 2026-03-04 | 25% | 5 | TRUE |" in c.convert(tmp_path / "a.xls").markdown


def test_pptx(samples):
    d = c.convert(samples / "slide.pptx")
    assert "## Judul Slide\n\n- Poin utama\n  - Sub poin\n" in d.markdown
    assert "Catatan pembicara" in d.markdown and "| Jakarta \\| DKI | 32 |" in d.markdown and len(d.images) == 1


def test_pptx_details(tmp_path):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    tf = s.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text_frame
    for text in ("te", "bal "):
        r = tf.paragraphs[0].add_run()
        r.text, r.font.bold = text, True
    r = tf.paragraphs[0].add_run()
    r.text, r.hyperlink.address = "situs", "https://example.com"
    tf.add_paragraph().text = "a\vb"
    group = s.shapes.add_group_shape()
    group.shapes.add_textbox(0, Inches(1), Inches(3), Inches(1)).text_frame.text = "Dalam grup"
    t = s.shapes.add_table(2, 2, 0, Inches(2), Inches(3), Inches(1)).table
    t.cell(0, 0).merge(t.cell(0, 1))
    t.cell(0, 0).text, t.cell(1, 1).text = "Gabung", "kanan"
    data = CategoryChartData()
    data.categories = ["Q1", "Q2"]
    data.add_series("Laba", (1.5, None))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, Inches(4), Inches(4), Inches(2), data)
    p.save(tmp_path / "a.pptx")
    md = c.convert(tmp_path / "a.pptx").markdown
    for part in ("## Slide 1", "**tebal** [situs](https://example.com)", "a<br>b", "Dalam grup",
                 "| Gabung |  |", "|  | kanan |", "|  | Laba |", "| Q1 | 1.5 |", "| Q2 |  |"):
        assert part in md, md


def test_pptx_unknown_picture_type(samples, tmp_path):
    p = tmp_path / "a.pptx"
    with zipfile.ZipFile(samples / "slide.pptx") as src, zipfile.ZipFile(p, "w") as z:
        for n in src.namelist():
            z.writestr(n, b"bukan gambar biasa" if n.startswith("ppt/media/") else src.read(n))
    d = c.convert(p)
    assert "Judul Slide" in d.markdown and list(d.images.values()) == [b"bukan gambar biasa"]


def test_pdf(samples):
    d = c.convert(samples / "dok.pdf", "f")
    for part in ("# Judul Dokumen\n", "# Bab Satu\n", "## Sub Bab\n", "- Butir A", "| Nama | Nilai |\n| --- | --- |\n| Andi | 90 |", "**tebal**",
                 "![](f/image-1.png)"):
        assert part in d.markdown
    assert not d.warnings and len(d.images) == 1


def test_pdf_special_characters(tmp_path):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    t = Table([["Nama", "Nilai"], ["x|y", "1"], ["b", "2"]])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)]))
    SimpleDocTemplate(str(tmp_path / "a.pdf")).build(
        [Paragraph("Pakai List&lt;String&gt; dan 2*3*4 ya.", getSampleStyleSheet()["Normal"]), t])
    md = c.convert(tmp_path / "a.pdf").markdown
    assert "| Nama | Nilai |\n| --- | --- |\n| x\\|y | 1 |\n| b | 2 |" in md
    assert re.search(r"List(\\<|&lt;)String", md)
    assert re.search(r"2\\\*3\\\*4", md)


def test_pdf_hyphens_columns_and_lists(tmp_path):
    from reportlab.pdfgen.canvas import Canvas
    cv = Canvas(str(tmp_path / "a.pdf"), pagesize=(595, 842))

    def block(x, y, lines):
        for line in lines:
            cv.drawString(x, y, line)
            y -= 14
    block(60, 780, ["Di taman itu ada banyak sekali orang tua yang membawa anak-",
                    "anak bermain bola, lalu mereka semua pulang untuk mem-",
                    "baca buku tahun ajaran baru yang dimulai pada masa 2020-",
                    "2021 dan seterusnya sampai selesai semuanya dengan baik."])
    left = ["KIRI kalimat kolom kiri nomor %d ada" % i for i in range(12)]
    right = ["KANAN kalimat kolom kanan nomor %d" % i for i in range(12)]
    block(60, 680, left)
    block(330, 680, right)
    cv.showPage()
    cv.drawString(60, 700, "Halaman kedua")
    cv.showPage()
    cv.save()
    d = c.convert(tmp_path / "a.pdf")
    assert "anak-anak" in d.markdown and "membaca" in d.markdown and "2020-2021" in d.markdown, d.markdown
    assert d.markdown.index("kiri nomor 11") < d.markdown.index("kanan nomor 0"), d.markdown
    assert "Halaman kedua" in d.markdown and not d.warnings


def test_locked_pdf(samples):
    with pytest.raises(c.ConvertError, match="password"):
        c.convert(samples / "kunci.pdf")


@pytest.fixture
def offline(monkeypatch):
    import socket

    def refuse(*args, **kwargs):
        raise AssertionError("network used")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def scan_of(samples, path, turn=0, pages=(0,)):
    """Pictures of the pages of surat.pdf, optionally turned."""
    import io
    import pymupdf
    from PIL import Image
    images = []
    with pymupdf.open(samples / "surat.pdf") as pdf:
        for n in pages:
            im = Image.open(io.BytesIO(pdf[n].get_pixmap(dpi=200).tobytes("png"))).convert("RGB")
            images.append(im.rotate(turn, expand=True))
    images[0].save(path, "PDF", resolution=200, save_all=True, append_images=images[1:])
    return path


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_ocr(samples, tmp_path, offline, turn):
    c.PageReader.engine = None
    d = c.convert(scan_of(samples, tmp_path / "s.pdf", turn))
    for part in ("Surat Keputusan", "tahun ajaran 2025/2026 dengan anggaran sebesar Rp 12.750.000,00", "Ketentuan Umum",
                 "| Nama | Jabatan | Nilai |\n| --- | --- | --- |\n| Siti Rahmawati | Ketua | 87,5 |\n| Agus Prasetyo |", "![Page 1 (scan)](files/image-1.jpg)"):
        assert part in d.markdown, d.markdown
    assert d.markdown.index("Surat") < d.markdown.index("Ketentuan") < d.markdown.index("Siti")
    assert len(d.images) == 1 and len(d.warnings) == 1 and "read from a scan" in d.warnings[0]
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(d.images["image-1.jpg"]))
    assert im.height > im.width


def test_ocr_only_where_needed_and_can_stop(samples, tmp_path):
    import pymupdf
    scan_of(samples, tmp_path / "s.pdf")
    with pymupdf.open(samples / "dok.pdf") as pdf, pymupdf.open(tmp_path / "s.pdf") as scan:
        pdf.insert_pdf(scan)
        pdf.new_page()
        pdf.save(tmp_path / "mix.pdf")
    seen = []
    d = c.convert(tmp_path / "mix.pdf", progress=seen.append)
    assert seen == ["Reading page 3 of 4"] and d.reviews[0]["page"] == 3
    assert [m for m in re.findall(r"<!-- page (\d+) -->", d.markdown)] == ["1", "2", "3", "4"]
    assert d.markdown.count("Judul Dokumen") == d.markdown.count("Surat Keputusan") == 1

    def stop(_):
        raise c.ConvertError("stopped")
    with pytest.raises(c.ConvertError, match="stopped"):
        c.convert(tmp_path / "mix.pdf", progress=stop)


def test_ocr_long_screenshot(tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1000, 9000), "white")
    for i in range(1, 88):
        ImageDraw.Draw(im).text((60, i * 100), f"Baris nomor {i} selesai", fill="black", font=ImageFont.load_default(30))
    im.save(tmp_path / "a.pdf", "PDF", resolution=72)
    d = c.convert(tmp_path / "a.pdf")
    text = re.sub(r"\s", "", d.markdown)          # OCR may miss a space, but no line may be lost
    lost = [i for i in range(1, 88) if f"nomor{i}selesai" not in text]
    assert not lost and not any("missing" in w for w in d.warnings)


def test_scan_without_text(tmp_path):
    from PIL import Image
    Image.effect_noise((800, 1100), 30).convert("RGB").save(tmp_path / "a.pdf", "PDF")
    d = c.convert(tmp_path / "a.pdf")
    assert "No text was found" in d.warnings[0] and len(d.images) == 1


def test_epub(samples, tmp_path):
    assert "# Bab é\n\nIsi buku." in c.convert(samples / "buku.epub").markdown
    p = tmp_path / "b.epub"
    with zipfile.ZipFile(samples / "buku.epub") as src, zipfile.ZipFile(p, "w") as z:
        for n in src.namelist():
            z.writestr(n, src.read(n) if not n.endswith("a.xhtml") else
                       '<?xml version="1.0" encoding="utf-8"?><html><head><title/></head><body><a id="x"/>'
                       '<p>Tetap ada</p><img src="../img/a%20b.png" alt="G"/></body></html>')
        z.writestr("img/a b.png", m.png().read())
    d = c.convert(p)
    assert "Tetap ada" in d.markdown and "![G](files/image-1.png)" in d.markdown


# --- HTML details

def test_html(samples):
    md = c.convert(samples / "web.html").markdown
    assert "# Café" in md and "[tautan](https://example.com/a)" in md and "| 1 | x\\|y |" in md
    assert "```\na = 1\n  b = 2\n```" in md and "alert" not in md


def test_merged_cells_keep_their_column(tmp_path):
    md = html(tmp_path, "<table><tr><th>A</th><th>B</th><th>C</th></tr><tr><td rowspan=2>r</td><td>1</td><td>2</td></tr>"
                        "<tr><td>3</td><td>4</td></tr><tr><td colspan=2>w</td><td>5</td></tr></table>")
    assert "| r | 1 | 2 |\n|  | 3 | 4 |\n| w |  | 5 |" in md


def test_cell_with_blocks(tmp_path):
    md = html(tmp_path, "<table><tr><th>H</th></tr><tr><td><p>a</p><p>b<br>c</p><ul><li>d</li></ul><pre>x\ny</pre>"
                        "<table><tr><td>n1</td><td>n2</td></tr></table></td></tr></table>")
    row = md.splitlines()[2]
    assert len(md.strip().splitlines()) == 3 and "a<br>b<br>c<br>- d<br>`` x ``<br>`` y ``<br>n1, n2" in row


def test_html_text_is_not_syntax(tmp_path):
    md = html(tmp_path, "<h2>1. Intro</h2><p># bukan judul</p><p>1. bukan daftar</p><p>List&lt;T&gt; *x* snake_case "
                        "&amp;amp;</p><p>x<sup>2</sup></p><p><a href='a b(c)'>l</a></p><pre><code class='language-py'>```\n# k</code></pre>")
    for part in ("## 1. Intro", "\\# bukan judul", "1\\. bukan daftar", "List\\<T> \\*x\\* snake_case \\&amp;",
                 "x<sup>2</sup>", "[l](a%20b%28c%29)", "````py\n```\n# k\n````"):
        assert part in md, md


# --- CSV and encodings

@pytest.mark.parametrize("raw,row", [
    (b"a;b\n1,5;x\n2,5;y\n", "| 1,5 | x |"),
    ("a,b\n\"p,q\",\"l1\nl2\"\n".encode("utf-8-sig"), "| p,q | l1<br>l2 |"),
    ("a\tb\né\t2\n".encode("utf-16"), "| é | 2 |"),
    ("a,b\né,2\n".encode("cp1252"), "| é | 2 |"),
    (b"sep=;\na;b\n1;2|3\n", "| 1 | 2\\|3 |"),
    (b"satu\ndua\n", "| dua |"),
])
def test_csv(tmp_path, raw, row):
    (tmp_path / "a.csv").write_bytes(raw)
    assert row in c.convert(tmp_path / "a.csv").markdown.splitlines()


def test_late_non_ascii_text(tmp_path):
    (tmp_path / "a.txt").write_bytes(("a" * 9000 + "\r\né  \n").encode())
    assert c.convert(tmp_path / "a.txt").markdown == "a" * 9000 + "\né  \n"


def test_code_blocks_untouched(tmp_path):
    (tmp_path / "a.yml").write_text("a: 1\n\n\n\nb: |\n  x   \n")
    assert c.convert(tmp_path / "a.yml").markdown == "```yaml\na: 1\n\n\n\nb: |\n  x   \n```\n"


def test_ipynb(tmp_path):
    import base64
    nb = {"metadata": {}, "cells": [
        {"cell_type": "markdown", "source": ["# J\n", "isi"]},
        {"cell_type": "code", "source": "print(1)", "outputs": [
            {"output_type": "stream", "text": ["1\n"]},
            {"output_type": "display_data", "data": {"image/png": base64.b64encode(m.png().read()).decode()}},
            {"output_type": "error", "traceback": ["\x1b[31mErr\x1b[0m"]}]}]}
    (tmp_path / "a.ipynb").write_text(json.dumps(nb))
    md = c.convert(tmp_path / "a.ipynb").markdown
    assert "# J\nisi" in md and "```python\nprint(1)\n```\n\n```text\n1\n```" in md
    assert "![output](files/image-1.png)" in md and "```text\nErr\n```" in md


# --- bad input and safe output

@pytest.mark.parametrize("name", ["a.pdf", "a.docx", "a.xlsx", "a.xls", "a.pptx", "a.epub", "a.ipynb"])
def test_broken_files(tmp_path, name):
    (tmp_path / name).write_bytes(b"rusak " * 100)
    with pytest.raises(c.ConvertError):
        c.convert(tmp_path / name)


@pytest.mark.parametrize("name,data", [("a.txt", b""), ("a.csv", b" \n"), ("a.txt", b"\x01\x00\x02" + b"z" * 99),
                                       ("a.doc", b"x"), ("a.exe", b"x")])
def test_unusable(tmp_path, name, data):
    (tmp_path / name).write_bytes(data)
    with pytest.raises(c.ConvertError):
        c.convert(tmp_path / name)


def test_image(samples, tmp_path):
    import pymupdf
    with pymupdf.open(samples / "surat.pdf") as pdf:
        pdf[0].get_pixmap(dpi=130).save(tmp_path / "shot.png")
    d = c.convert(tmp_path / "shot.png")
    assert "12.750.000,00" in d.markdown and "| Siti Rahmawati | Ketua | 87,5 |" in d.markdown
    assert d.reviews[0]["page"] == 1


# --- the processor

def test_models_use_few_cores(monkeypatch):
    import onnxruntime
    import rapidocr
    from marks import gentle
    for count, limit in ((1, 1), (2, 2), (4, 2), (8, 2), (12, 3), (16, 4), (64, 4)):
        monkeypatch.setattr(gentle.os, "cpu_count", lambda: count)
        assert gentle.threads() == limit
    gentle.limit_models()
    gentle.limit_models()                        # twice changes nothing
    model = str(next(Path(rapidocr.__file__).parent.rglob("*.onnx")))
    options = onnxruntime.InferenceSession(model).get_session_options()
    assert options.intra_op_num_threads == 4
    assert options.get_session_config_entry("session.intra_op.allow_spinning") == "0"
    single = onnxruntime.SessionOptions()
    single.intra_op_num_threads = 1
    assert onnxruntime.InferenceSession(model, single).get_session_options().intra_op_num_threads == 1


def test_worker_lets_other_programs_go_first(tmp_path):
    import win32api
    import win32process
    from marks.engine import Engine
    (tmp_path / "a.txt").write_text("hello")
    engine = Engine()
    try:
        assert engine.run(tmp_path / "a.txt", "text") == "hello"
        handle = win32api.OpenProcess(0x1000, False, engine.process.pid)     # PROCESS_QUERY_LIMITED_INFORMATION
        assert win32process.GetPriorityClass(handle) == win32process.BELOW_NORMAL_PRIORITY_CLASS
    finally:
        engine.close()
