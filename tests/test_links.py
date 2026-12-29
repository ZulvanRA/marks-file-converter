"""Office must not load what a document links to."""
import http.server
import io
import re
import sys
import threading
import zipfile
from pathlib import Path

import docx
import openpyxl
import pytest
from PIL import Image

sys.path[:0] = [str(Path(__file__).parents[1])]
from marks import links, targets


@pytest.fixture
def site():
    """A website on this computer that remembers what was asked for."""
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_error(404)
        do_HEAD = do_OPTIONS = do_GET

        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", asked
    server.shutdown()


def linked_word(path, address):
    """A Word file with a picture from a website and a link to click."""
    picture = io.BytesIO()
    Image.new("RGB", (60, 40), "red").save(picture, "PNG")
    document = docx.Document()
    document.add_paragraph("Before")
    document.add_picture(picture)
    document.part.relate_to("https://example.com/click", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    document.save(path.with_suffix(".tmp"))
    with zipfile.ZipFile(path.with_suffix(".tmp")) as old, zipfile.ZipFile(path, "w") as new:
        for name in old.namelist():
            data = old.read(name)
            if name == "word/document.xml":
                data = data.replace(b"r:embed=", b"r:link=")
            if name == "word/_rels/document.xml.rels":
                data = re.sub(rb'Target="media/[^"]*"', f'Target="{address}/p.png" TargetMode="External"'.encode(), data)
            new.writestr(name, data)
    return path


def test_open_xml_loses_only_what_loads(tmp_path):
    path = linked_word(tmp_path / "a.docx", "http://example.com")
    before = path.read_bytes()
    file, cut = links.without_links(path, tmp_path)
    data = zipfile.ZipFile(file).read("word/_rels/document.xml.rels")
    assert cut and path.read_bytes() == before and b"p.png" not in data and b"https://example.com/click" in data
    assert [p.text for p in docx.Document(file).paragraphs][0] == "Before"
    book = tmp_path / "b.xlsx"
    openpyxl.Workbook().save(book)
    assert links.without_links(book, tmp_path) == (book, False)


def test_open_document(tmp_path):
    space = 'xmlns:draw="urn:d" xmlns:text="urn:t" xmlns:xlink="http://www.w3.org/1999/xlink"'
    with zipfile.ZipFile(tmp_path / "a.odt", "w") as file:
        file.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        file.writestr("content.xml", f'<x {space}><draw:image xlink:href="http://e.com/p.png"/><draw:image xlink:href="Pictures/1.png"/><text:a xlink:href="http://e.com/"/></x>')
    file, cut = links.without_links(tmp_path / "a.odt", tmp_path)
    data = zipfile.ZipFile(file).read("content.xml")
    assert cut and b"e.com/p.png" not in data and b"Pictures/1.png" in data and b'"http://e.com/"' in data


def test_rich_text():
    data = (rb'{\rtf1\ansi{\*\template http://e.com/t.dot}Hi {\field{\*\fldinst {\rtlch INCLUDEPICTURE "http://e.com/{a}" \\d}}{\fldrslt kept}} '
            rb'{\field{\*\fldinst{HYPERLINK "http://e.com/click"}}{\fldrslt here}} LINK \{x\}}')
    assert links.rich_text(data) == rb'{\rtf1\ansi{}Hi {\field{}{\fldrslt kept}} {\field{\*\fldinst{HYPERLINK "http://e.com/click"}}{\fldrslt here}} LINK \{x\}}'
    assert links.rich_text(rb'{\rtf1 plain}') == rb'{\rtf1 plain}'


def test_old_word_keeps_every_place():
    name = "http://e.com/p\0".encode("utf-16-le")
    data = (b'\x13 INCLUDEPICTURE "http://e.com/p" \x14 HYPERLINK "http://e.com/click" INCLUDEPICTURES http '
            + ' INCLUDETEXT "\\\\server\\x"'.encode("utf-16-le") + b"\x05\xc1" + len(name).to_bytes(4, "little") + b"abcd" + name)
    new = links.old_word(data)
    assert len(new) == len(data) and new.count(b"http://e.com") == 1 and b'"http://e.com/click"' in new
    assert name not in new and "\\\\server".encode("utf-16-le") not in new
    assert links.old_word(b"\0\1plain http://e.com") == b"\0\1plain http://e.com"


def test_word_asks_no_website(site, tmp_path):
    address, asked = site
    notes = targets.make(linked_word(tmp_path / "a.docx", address), "pdf", tmp_path / "out")
    if any("without Microsoft" in note for note in notes):
        pytest.skip("Microsoft Word is not installed")
    assert notes == [links.NOTE] and asked == [] and [p.name for p in (tmp_path / "out").iterdir()] == ["result.pdf"]


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def with_fields(path, *codes):
    """A Word file with fields that want to be updated as soon as it opens."""
    from docx.oxml import parse_xml
    document = docx.Document()
    for code in codes:
        for part in ('<w:fldChar w:fldCharType="begin" w:dirty="true"/>', f'<w:instrText xml:space="preserve"> {code} </w:instrText>',
                     '<w:fldChar w:fldCharType="separate"/>', "<w:t>kept</w:t>", '<w:fldChar w:fldCharType="end"/>'):
            document.add_paragraph()._p.append(parse_xml(f"<w:r {W}>{part}</w:r>"))
    document.save(path)
    return path


def test_loading_fields_become_their_result(tmp_path):
    path = with_fields(tmp_path / "a.docx", r'INCLUDETEXT "http://e.com/{x}"', "PAGE", 'DDEAUTO c "x"')
    file, cut = links.without_links(path, tmp_path)
    xml = zipfile.ZipFile(file).read("word/document.xml")
    assert cut and xml.count(b"<w:t>kept</w:t>") == 3 and xml.count(b"fldChar ") == 3 and b"PAGE" in xml and b"e.com" not in xml and b"DDE" not in xml
    simple = f'<w:p {W}><w:fldSimple w:instr=" LINK x "><w:r><w:t>a</w:t></w:r></w:fldSimple><w:fldSimple w:instr="PAGE"/></w:p>'.encode()
    assert links.fields(simple).count(b"fldSimple") == 1 and b"<w:t>a</w:t>" in links.fields(simple)
    assert links.fields(f'<w:p {W}><w:instrText>PAGE</w:instrText>{" " * 300_000}</w:p>'.encode()) is None


def test_word_never_waits_for_an_answer(site, tmp_path, monkeypatch):
    address, asked = site
    path = with_fields(tmp_path / "a.docx", f'INCLUDEPICTURE "{address}/p.png" \\d')
    notes = targets.make(path, "pdf", tmp_path / "out")
    if any("without Microsoft" in note for note in notes):
        pytest.skip("Microsoft Word is not installed")
    assert notes == [links.NOTE] and asked == []
    monkeypatch.setattr(links, "without_links", lambda path, folder: (path, False))      # Word asks now; Marks says no
    targets.make(path, "pdf", tmp_path / "out")
    assert asked == []
