"""Builds the sample documents used by the tests."""
import datetime
import io
import sys
import zipfile
from pathlib import Path


def png(color="red", size=(120, 80)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    buf.seek(0)
    return buf


def make_docx(path):
    import docx
    d = docx.Document()
    d.add_heading("Laporan Tahunan", 0)
    d.add_heading("Pendahuluan", 1)
    p = d.add_paragraph("Teks ")
    p.add_run("tebal").bold = True
    p.add_run(" dan ")
    p.add_run("miring").italic = True
    p.add_run(" café – “kutip” 日本語.")
    d.add_heading("Daftar", 2)
    for t in ("Satu", "Dua"):
        d.add_paragraph(t, style="List Bullet")
    for t in ("Pertama", "Kedua"):
        d.add_paragraph(t, style="List Number")
    t = d.add_table(rows=3, cols=2)
    for r, row in enumerate([("Nama", "Nilai"), ("A|B", "10"), ("Budi", "20")]):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    d.add_picture(png())
    d.add_paragraph("Penutup.")
    d.save(path)


def make_xlsx(path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Penjualan"
    ws.append(["Produk", "Jumlah", "Diskon", "Tanggal", "Catatan"])
    ws.append(["Kopi | Susu", 3, 0.125, datetime.date(2026, 1, 31), "baris1\nbaris2"])
    ws.append(["Teh", 0.1 + 0.2, None, datetime.datetime(2026, 2, 1, 13, 5), None])
    ws.append(["Total", "=SUM(B2:B3)", None, None, True])
    ws["C2"].number_format = "0.0%"
    ws2 = wb.create_sheet("Kosong")
    ws3 = wb.create_sheet("Kode")
    ws3.append(["Kode"])
    ws3.append(["007"])
    wb.save(path)


def make_pptx(path):
    from pptx import Presentation
    from pptx.util import Inches
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text = "Judul Slide"
    tf = s.placeholders[1].text_frame
    tf.text = "Poin utama"
    q = tf.add_paragraph()
    q.text = "Sub poin"
    q.level = 1
    s.notes_slide.notes_text_frame.text = "Catatan pembicara"
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Tabel"
    t = s.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    for r, row in enumerate([("Kota", "Suhu"), ("Jakarta | DKI", "32")]):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    s.shapes.add_picture(png("blue"), Inches(6), Inches(2))
    p.save(path)


def make_pdf(path, password=None):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import (Image, ListFlowable, PageBreak, Paragraph,
                                    SimpleDocTemplate, Table, TableStyle)
    st = getSampleStyleSheet()
    lorem = ("Ini adalah paragraf biasa yang cukup panjang supaya terpotong menjadi "
             "beberapa baris di dalam PDF dan harus digabung kembali. ") * 3
    t = Table([["Nama", "Nilai"], ["Andi", "90"], ["Budi", "85"]])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)]))
    body = [Paragraph("Judul Dokumen", st["Title"]), Paragraph("Bab Satu", st["Heading1"]),
            Paragraph(lorem, st["Normal"]), Paragraph("Sub Bab", st["Heading2"]),
            ListFlowable([Paragraph("Butir A", st["Normal"]), Paragraph("Butir B", st["Normal"])],
                         bulletType="bullet"),
            t, PageBreak(), Paragraph("Bab Dua", st["Heading1"]),
            Paragraph("Teks <b>tebal</b> di halaman dua. " + lorem, st["Normal"]),
            Image(png("green"), 120, 80)]
    SimpleDocTemplate(str(path), encrypt=password).build(body)


def make_letter(path):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    st = getSampleStyleSheet()
    t = Table([["Nama", "Jabatan", "Nilai"], ["Siti Rahmawati", "Ketua", "87,5"],
               ["Agus Prasetyo", "Sekretaris", "90"]], colWidths=[160, 120, 80])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)]))
    SimpleDocTemplate(str(path)).build([
        Paragraph("Surat Keputusan", st["Title"]),
        Paragraph("Menimbang bahwa perlu ditetapkan pengurus perpustakaan tahun ajaran 2025/2026 dengan "
                  "anggaran sebesar Rp 12.750.000,00 yang bersumber dari dana operasional.", st["Normal"]),
        Paragraph("Ketentuan Umum", st["Heading2"]), Spacer(1, 14), t])


def make_scan(path):
    """A PDF whose only page is a picture of text."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1240, 1754), "white")
    ImageDraw.Draw(im).text((100, 100), "Halaman hasil scan", fill="black",
                            font=ImageFont.load_default(60))
    im.save(path, "PDF", resolution=150)


def make_html(path):
    Path(path).write_bytes(
        '<html><head><meta charset="windows-1252"><title>T</title><style>x{}</style></head><body>'
        '<h1>Café</h1><p>Lihat <a href="https://example.com/a">tautan</a>.</p>'
        '<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>x|y</td></tr></table>'
        '<pre><code>a = 1\n  b = 2</code></pre><script>alert(1)</script></body></html>'.encode("cp1252"))


def make_epub(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/c.opf"/></rootfiles></container>')
        z.writestr("OEBPS/c.opf",
                   '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<metadata><dc:title>Buku</dc:title></metadata><manifest>'
                   '<item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="a"/></spine></package>')
        z.writestr("OEBPS/a.xhtml", "<html><body><h1>Bab é</h1><p>Isi buku.</p></body></html>")


def make_all(folder):
    f = Path(folder)
    f.mkdir(parents=True, exist_ok=True)
    make_docx(f / "word.docx")
    make_xlsx(f / "excel.xlsx")
    make_pptx(f / "slide.pptx")
    make_pdf(f / "dok.pdf")
    make_pdf(f / "kunci.pdf", password="rahasia")
    make_scan(f / "scan.pdf")
    make_letter(f / "surat.pdf")
    make_html(f / "web.html")
    make_epub(f / "buku.epub")
    return f


if __name__ == "__main__":
    make_all(sys.argv[1])
