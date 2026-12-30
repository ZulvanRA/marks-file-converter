"""The text of PDF, Word, Excel and other documents in the Library, so that the search finds it.

The text is kept as a cache in the settings folder of Marks. It can always be made again.
"""
import hashlib
import re
import threading
import time
import zipfile
from pathlib import Path

from .engine import Engine, Stopped
from .library import LibraryError

LIMIT = 4_000_000                  # letters of one document
SECONDS = 180                      # then a document counts as unreadable


def plain_text(path):
    """The words in a file, without reading scans. Runs in the second process."""
    from . import converter
    path = Path(path)
    suffix = path.suffix.lower()
    converter.check_size(path)
    if suffix in (".pdf", ".epub"):
        import pymupdf
        pymupdf.TOOLS.mupdf_display_errors(False)
        with pymupdf.open(path) as pdf:
            text = "" if pdf.needs_pass else "\n".join(page.get_text() for page in pdf)
    elif suffix in (".docx", ".docm", ".pptx"):
        text = office_text(path)
    elif suffix in (".xlsx", ".xlsm"):
        text = workbook_text(path)
    elif suffix in (".html", ".htm", ".xhtml"):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(converter.decode(path.read_bytes(), converter.Document()), "lxml")
        for tag in soup(["script", "style"]):
            tag.decompose()
        text = soup.get_text(" ")
    elif suffix in (".csv", ".tsv", ".txt", ".log", ".markdown", ".json", ".xml", ".yaml", ".yml"):
        text = converter.decode(path.read_bytes(), converter.Document())
    elif suffix in (".xls", ".ipynb"):
        text = converter.convert(path).markdown
    else:                                         # pictures and old types: only their name is found
        text = ""
    return text[:LIMIT]


def office_text(path):
    from lxml import etree
    out = []
    with zipfile.ZipFile(path) as file:
        parts = [n for n in file.namelist() if re.fullmatch(r"word/(document|header\d*|footer\d*|footnotes|comments)\.xml|ppt/(slides|notesSlides)/\w+\.xml", n)]
        for name in sorted(parts, key=lambda n: (len(n), n)):
            for _, tag in etree.iterparse(file.open(name), events=("end",), resolve_entities=False, huge_tree=True):
                kind = etree.QName(tag).localname
                if kind == "t" and tag.text:
                    out.append(tag.text)
                elif kind in ("tab", "br", "tc"):
                    out.append(" ")
                elif kind == "p":
                    out.append("\n")
    return "".join(out)


def workbook_text(path):
    from openpyxl import load_workbook
    book, out, size = load_workbook(path, read_only=True, data_only=True), [], 0
    try:
        for sheet in book.worksheets:
            out.append(sheet.title)
            for row in sheet.iter_rows(values_only=True):
                line = " ".join(str(c) for c in row if c is not None)
                if line:
                    out.append(line)
                    size += len(line)
                if size > LIMIT:
                    return "\n".join(out)
    finally:
        book.close()
    return "\n".join(out)


class Index:
    def __init__(self, folder, documents, busy=lambda: False):
        self.folder = Path(folder)
        self.documents = documents                # callable: the files to read, or None if the Library is away
        self.busy = busy                          # whether documents are converted, which goes first
        self.engine, self.wake, self.closed = Engine(), threading.Event(), False
        self.texts, self.failed = {}, set()
        threading.Thread(target=self._run, daemon=True).start()

    @staticmethod
    def _name(path):
        stat = path.stat()
        return hashlib.sha1(f"{path}|{stat.st_mtime_ns}|{stat.st_size}".encode()).hexdigest() + ".txt"

    def look(self):
        """Read what is new, in the background."""
        self.wake.set()

    def text(self, path):
        """The text of a document, or None while it is not read yet."""
        name = self._name(path)
        if name not in self.texts:
            if name in self.failed:
                return ""
            try:
                self.texts[name] = (self.folder / name).read_text("utf-8")
            except OSError:
                return None
        return self.texts[name]

    def close(self):
        self.closed = True
        self.wake.set()
        self.engine.close()

    def _run(self):
        while True:
            self.wake.wait()
            if self.closed:
                return
            self.wake.clear()
            try:
                self._read()
            except Exception:                     # the search must not end because of one odd file
                time.sleep(1)

    def _read(self):
        paths = self.documents()
        if paths is None:
            return
        wanted = {}
        for path in paths:
            try:
                wanted[self._name(path)] = path
            except OSError:
                continue
        self.folder.mkdir(parents=True, exist_ok=True)
        for old in self.folder.glob("*.txt"):
            if old.name not in wanted:
                old.unlink(missing_ok=True)
                self.texts.pop(old.name, None)
        for name, path in wanted.items():
            if self.closed:
                return
            if name in self.failed or (self.folder / name).is_file():
                continue
            while self.busy() and not self.closed:
                time.sleep(0.3)
            end = time.time() + SECONDS
            try:
                text = self.engine.run(path, "text", stopping=lambda: self.closed or time.time() > end)
            except (LibraryError, Stopped):
                if self.closed:
                    return
                self.failed.add(name)             # tried again when Marks starts the next time
                continue
            temp = self.folder / f"{name}.tmp"
            temp.write_text(text, "utf-8", errors="replace", newline="\n")
            temp.replace(self.folder / name)
