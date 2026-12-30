"""Files that someone made to harm: they must not read other files, call a website, or stop Marks."""
import base64
import http.server
import json
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parents[1])]
from marks import converter, export, index, links, targets
from marks.library import Library, searchable

RELS = ('<?xml version="1.0" encoding="{}"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="http://e.com/x.png" TargetMode="External"/></Relationships>')


def zipped(path, **parts):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
        file.writestr("[Content_Types].xml", "<Types/>")
        for name, data in parts.items():
            file.writestr(name.replace("__", "/").replace("_dot_", "."), data)
    return path


@pytest.mark.parametrize("name, part, data", [
    ("a.doc", "word___rels__document.xml.rels", RELS.format("UTF-8")),               # the name says old, the content is new
    ("a.ppt", "ppt___rels__p.xml.rels", RELS.format("UTF-8")),
    ("a.docx", "word___rels__document.xml.rels", RELS.format("UTF-16").encode("utf-16")),
    ("a.docx", "word___rels__document.xml.RELS", RELS.format("UTF-8")),
    ("a.xlsx", "xl__connections.xml", '<connections><connection id="1" refreshOnLoad="1"><webPr url="http://e.com/"/></connection></connections>'),
])
def test_no_link_gets_through(tmp_path, name, part, data):
    (tmp_path / "out").mkdir()
    file, cut = links.without_links(zipped(tmp_path / name, **{part: data}), tmp_path / "out")
    left = b"".join(zipfile.ZipFile(file).read(n) for n in zipfile.ZipFile(file).namelist())
    assert cut and b"e.com" not in left.replace(b"\0", b"") and b'refreshOnLoad="1"' not in left


def test_other_content_than_the_name_says(tmp_path):
    for name in ("a.doc", "a.xls", "a.docx", "a.rtf"):
        (tmp_path / name).write_text('<html><img src="http://e.com/x.png"></html>')
        with pytest.raises(converter.ConvertError):
            links.without_links(tmp_path / name, tmp_path)
    (tmp_path / "b.doc").write_bytes(rb"{\rtf1{\*\template http://e.com/t.dot}Hi}")
    file, cut = links.without_links(tmp_path / "b.doc", tmp_path)
    assert cut and b"e.com" not in file.read_bytes()


def test_old_template_and_drawing():
    text = lambda t: len(t).to_bytes(2, "little") + t.encode("utf-16-le")
    names = b"\xff\xff\x12\0\0\0" + text("") + text("http://e.com/t.dot") + text("Title")
    new = links.old_word(b"ab" + names + b"end")
    assert len(new) == len(names) + 5 and "http".encode("utf-16-le") not in new and "Title".encode("utf-16-le") in new
    plain = b"\xff\xff\x12\0\0\0" + text("") + text("Normal.dotm") + text("Title")
    assert links.old_word(plain) == plain
    assert links.rich_text(rb"a{\sp {\sn pibName}http}b") == b"a{}b"
    start = time.time()
    links.rich_text(rb"{\fldinst" + rb"\a " * 5000)
    assert time.time() - start < 5


def test_printing_a_page_calls_no_website(tmp_path):
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_error(404)

        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    u = f"http://127.0.0.1:{server.server_port}"
    page = (f"<!--x--><html><body>Hello<img src='{u}/a.png' onerror=\"fetch('{u}/b')\"><svg><style><meta http-equiv='refresh' content='0;url={u}/c'></style></svg>"
            f"<!--><meta http-equiv='refresh' content='0;url={u}/d'>--></body><head><title>T</title><style>p{{color:red}}</style></head></html>")
    safe = targets.safe_html(page)
    assert "refresh" not in safe and "onerror" not in safe and "color:red" in safe
    assert safe.index("Content-Security-Policy") < safe.index("<title>") < safe.index("<body")
    export.print_pdf(safe, tmp_path / "a.pdf")
    export.print_pdf(f"<body>Hi<img src='{u}/e.png'></body>", tmp_path / "b.pdf")          # even without the policy
    server.shutdown()
    assert asked == []
    import pymupdf
    with pymupdf.open(tmp_path / "a.pdf") as pdf:
        assert "Hello" in pdf[0].get_text()


def test_picture_list_names_only_its_own_copies(tmp_path):
    (tmp_path / "secret.png").write_bytes(b"SECRET")
    note, folder = tmp_path / "n.md", tmp_path / "n.md.pictures"
    note.write_text("![a](a.png) ![b](b.png)")
    folder.mkdir()
    (folder / "1.png").write_bytes(b"own")
    (folder / "index.json").write_text(json.dumps({"a.png": str(tmp_path / "secret.png"), "b.png": "1.png", "c.png": "../secret.png", "d.png": 5}))
    assert converter.pictures_beside(note) == []                 # a list that is not from Marks
    (folder / "index.json").write_text(json.dumps({"a.png": "../secret.png", "b.png": "1.png"}))
    assert converter.pictures_beside(note) == [("b.png", b"own")]


def test_export_holds_only_its_own_pictures(tmp_path):
    for name in "AB":
        (tmp_path / f"{name}.md").write_text(name)
        (tmp_path / f"{name}_files").mkdir()
        (tmp_path / f"{name}_files/1.png").write_bytes(name.encode() * 9)
        (tmp_path / f"{name}_files/original.pdf").write_bytes(b"PRIVATE")
    body = "".join(f'<img src="/files/{p}">' for p in ("A_files/1.png", "B_files/1.png", "B_files/original.pdf", "A_files/original.pdf", "A_files/../B_files/1.png"))
    page = export.page(Library(tmp_path), "A", body, "A.md")
    code = lambda data: base64.b64encode(data).decode()
    assert code(b"A" * 9) in page and code(b"B" * 9) not in page and code(b"PRIVATE") not in page


def test_broken_notes_hide_nothing(tmp_path):
    for name, meta in (("A", '{"original": 5, "reviews": [3, {"message": 1}], "created": "x"}'), ("B", "[]"), ("C", "{")):
        (tmp_path / f"{name}.md").write_text(name)
        (tmp_path / f"{name}_files").mkdir()
        (tmp_path / f"{name}_files/mark.json").write_text(meta)
    library = Library(tmp_path)
    assert len(library.listing()["marks"]) == 3 and library.read("A.md")["name"] == "A"


def test_huge_tables_and_files(tmp_path):
    start = time.time()
    text = converter.html_to_markdown("<table>" + "<tr><td colspan=1000 rowspan=1000>a</td></tr>" * 200 + "</table>", converter.Document())
    assert "a" in text and time.time() - start < 20
    assert "| a | b |" in converter.html_to_markdown("<table><tr><td>a</td><td rowspan=2>b</td></tr><tr><td>c</td></tr></table>", converter.Document()).replace("  ", " ")
    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file, file.open("word/document.xml", "w", force_zip64=True) as part:
        for _ in range(converter.MOST_XML // (8 << 20) + 1):
            part.write(b" " * (8 << 20))
    for read in (converter.convert, index.plain_text, lambda p: links.without_links(p, tmp_path)):
        with pytest.raises(converter.ConvertError, match="too large"):
            read(path)


def test_pictures_are_pictures(tmp_path):
    doc = converter.Document()
    assert doc.add_image(b"MZ", "exe").endswith(".bin") and doc.add_data_uri("data:image/lnk;base64,TVo=").endswith(".bin")
    assert doc.add_image(b"p", "PNG").endswith(".png") and doc.add_image(b"j", "jpeg").endswith(".jpg")


def test_original_opens_in_protected_view(tmp_path):
    (tmp_path / "in.docx").write_bytes(b"PK")
    library = Library(tmp_path / "lib")
    mark = library.add("", "a", "text", {}, [], tmp_path / "in.docx", "in.docx", "0")
    assert "ZoneId=3" in Path(f"{library.original(mark)}:Zone.Identifier").read_text()
    assert library.original(mark).read_bytes() == b"PK"


def test_sideways_pages_take_fewer_tries(monkeypatch):
    import numpy as np
    line = lambda w, h: [([(0, 0), (w, 0), (w, h), (0, h)], "some words", 0.6)] * 6
    tried = []
    monkeypatch.setattr(converter.PageReader, "read", classmethod(lambda cls, img, words=False: tried.append(img.shape) or []))
    for lines, tries in ((line(9, 90), 3), (line(90, 9), 2), (line(9, 90)[:2], 4)):
        tried.clear()
        converter.PageReader.turns(np.zeros((900, 900, 3), "uint8"), lines)
        assert len(tried) == tries


def test_search_waits_for_conversions(tmp_path):
    (tmp_path / "a.txt").write_text("words")
    busy = [True]
    found = index.Index(tmp_path / "search", lambda: [tmp_path / "a.txt"], lambda: busy[0])
    try:
        found.look()
        time.sleep(1)
        assert found.engine.process is None and found.text(tmp_path / "a.txt") is None
        busy[0] = False
        end = time.time() + 30
        while found.text(tmp_path / "a.txt") is None and time.time() < end:
            time.sleep(0.1)
        assert found.text(tmp_path / "a.txt") == "words"
    finally:
        found.close()


@pytest.mark.parametrize("piece", ["![[a", "![a](x", "<img ", '<img src="', "[a](", "](", "<", "![a](<"])
def test_no_text_is_slow_to_search(piece):
    start = time.time()
    list(converter._PICTURE.finditer(piece * 50_000))
    searchable(piece * 50_000)
    assert time.time() - start < 5


def test_links_and_pictures_are_still_found():
    text = '![a [b] c](x.png) ![](<y z.png>) <img alt="q" src=\'w.png\'> ![d](e(1).png)'
    assert [m["wide"] or m["plain"] or m["src"] for m in converter._PICTURE.finditer(text)] == ["x.png", "y z.png", "w.png", "e(1).png"]
    assert searchable("a [b](http://c.d/e) <i>f</i> [g][h](i) 1 < 2").split() == ["a", "[b]", "f", "[g][h]", "1", "<", "2"]


def test_pictures_only_from_the_opened_folder(tmp_path):
    for place in ("notes", "images"):
        (tmp_path / "open" / place).mkdir(parents=True)
    (tmp_path / "secret.png").write_bytes(b"SECRET")
    (tmp_path / "open/images/a.png").write_bytes(b"shared")
    (tmp_path / "open/notes/b.png").write_bytes(b"own")
    note = tmp_path / "open/notes/n.md"
    note.write_text("![](../images/a.png) ![](b.png) ![](../../secret.png)")
    assert converter.pictures_beside(note, tmp_path / "open") == [("../images/a.png", b"shared"), ("b.png", b"own")]
    assert converter.pictures_beside(note) == [("b.png", b"own")]


def test_page_pictures_have_a_limit(tmp_path, monkeypatch):
    import pymupdf
    with pymupdf.open() as pdf:
        for _ in range(4):
            pdf.new_page(width=100, height=100)
        pdf.save(tmp_path / "a.pdf")
    monkeypatch.setattr(converter, "MOST_PAGES", 3)
    with pytest.raises(converter.ConvertError, match="4 pages"):
        targets.to_images(tmp_path / "a.pdf", tmp_path, print, None)
    monkeypatch.setattr(converter, "MOST_PAGES", 4)
    targets.to_images(tmp_path / "a.pdf", tmp_path, lambda text: None, None)
    assert (tmp_path / "4.png").is_file()
    monkeypatch.setattr(converter, "MOST_PICTURES", 10)
    with pytest.raises(converter.ConvertError, match="GB"):
        targets.to_images(tmp_path / "a.pdf", tmp_path, lambda text: None, None)
