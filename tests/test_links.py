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
