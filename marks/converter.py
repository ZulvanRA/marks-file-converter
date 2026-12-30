"""Convert documents to Markdown. Everything runs locally; Originals are only read."""
import base64
import binascii
import copy
import csv
import datetime
import hashlib
import html as html_lib
import io
import json
import mimetypes
import posixpath
import re
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, unquote

from . import gentle


class ConvertError(Exception):
    """A problem to show to the user as it is."""


KNOWN_PICTURES = {"png", "jpg", "jpeg", "jpe", "jfif", "gif", "webp", "bmp", "svg", "tif", "tiff", "emf", "wmf", "ico", "avif", "heic", "jp2", "jxr", "wdp"}
MOST_XML = 600 << 20               # bytes of XML in an Office file or book, unpacked
MOST_PAGES = 2000                  # pictures that one document may become
MOST_PICTURES = 4 << 30            # and their bytes
MOST_CELLS = 300_000               # places that merged cells may take in one table


@dataclass
class Document:
    """What one conversion collects: text, pictures and things the user must know."""
    folder: str = "files"                         # picture folder, used in links
    markdown: str = ""
    images: dict = field(default_factory=dict)    # file name -> bytes
    reviews: list = field(default_factory=list)   # Review Items: {page, message, lines}
    progress: object = None                       # called with a short status text
    _hashes: dict = field(default_factory=dict)

    def report(self, message):
        if self.progress:
            self.progress(message)

    def warn(self, message, page=None, lines=()):
        item = {"page": page, "message": message, "lines": list(lines)}
        if item not in self.reviews:
            self.reviews.append(item)

    @property
    def warnings(self):
        return [item["message"] for item in self.reviews]

    def add_image(self, data, ext):
        """Keep a picture (once) and return the link to it."""
        key = hashlib.sha256(data).hexdigest()
        if key not in self._hashes:
            ext = re.sub(r"[^a-z0-9]", "", ext.lower())
            ext = ext if ext in KNOWN_PICTURES else "bin"       # a document may call a program a picture
            name = f"image-{len(self.images) + 1}.{ {'jpeg': 'jpg', 'jpe': 'jpg'}.get(ext, ext)}"
            self.images[name] = data
            self._hashes[key] = name
        return quote(f"{self.folder}/{self._hashes[key]}")

    def add_data_uri(self, uri):
        """Turn a data: URI into a picture file. Returns None if it is not a valid one."""
        m = re.match(r"data:(image/[\w.+-]+)?[^,]*?(;base64)?,(.*)", uri, re.S | re.I)
        if not m or not m[1]:
            return None
        try:
            data = (base64.b64decode(re.sub(r"\s", "", unquote(m[3]))) if m[2]
                    else unquote(m[3]).encode("utf-8"))
        except (binascii.Error, ValueError):
            return None
        mime = m[1].lower()
        ext = {"image/x-emf": "emf", "image/x-wmf": "wmf"}.get(mime) or \
            (mimetypes.guess_extension(mime) or "." + mime.split("/")[1]).lstrip(".")
        return self.add_image(data, ext)


# ---------------------------------------------------------------- Markdown helpers

_INLINE = re.compile(r"\\(?=[!-/:-@\[-`{-~])|[*`]|(?<![^\W_])_|_(?![^\W_])"
                     r"|<(?=[A-Za-z/!?])|&(?=#?\w+;)|~(?=~)|(?<=~)~|(?<=\])\(")
_LINE_START = re.compile(r"^([ \t]*)(#{1,6}(?=\s|$)|>|[-+](?=\s|$)|-{2,}(?=\s*$)|=+(?=\s*$)|~{3,})", re.M)
_NUMBER_START = re.compile(r"^([ \t]*\d{1,9})([.)])(?=\s|$)", re.M)


def escape(text, block=True):
    """Stop ordinary text from being read as Markdown syntax."""
    text = _INLINE.sub(lambda m: "\\" + m[0], text)
    if block:
        text = _LINE_START.sub(r"\1\\\2", text)
        text = _NUMBER_START.sub(r"\1\\\2", text)
    return text


def link(url):
    """A URL that cannot break out of [text](url)."""
    return re.sub(r"[\s()<>]", lambda m: quote(m[0], safe=""), url.strip())


def table(rows):
    """Rows of ready-made Markdown cells -> table. The first row is the header."""
    rows = [list(r) for r in rows]
    width = max((len(r) for r in rows), default=0)
    if not width:
        return ""

    def cell(value):
        value = re.sub(r"(?<!\\)((?:\\\\)*)\|", r"\1\\|", value.strip())
        return re.sub(r"[ \t]*(?:\r\n|\r|\n|\v)[\s\v]*", "<br>", value)

    lines = ["| " + " | ".join(cell(c) for c in r + [""] * (width - len(r))) + " |" for r in rows]
    lines.insert(1, "|" + " --- |" * width)
    return "\n".join(lines)


def fence(code, language=""):
    longest = max((len(m) for m in re.findall(r"`{3,}", code)), default=2)
    ticks = "`" * (longest + 1)
    return f"{ticks}{language}\n{code.strip(chr(10))}\n{ticks}"


def decode(data, doc, declared=None):
    """Bytes -> text, without silently guessing."""
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe\0\0", "utf-32"),
                     (b"\0\0\xfe\xff", "utf-32"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if data.startswith(bom):
            text = data.decode(enc, "replace")
            break
    else:
        sample = data[:4000]
        guesses = []
        if sample.count(0) > len(sample) // 5:
            guesses.append("utf-16-le" if sample[1::2].count(0) >= sample[::2].count(0) else "utf-16-be")
        elif 0 in sample:
            raise ConvertError("This file does not contain text. It may be damaged.")
        guesses.append("utf-8")
        if declared:
            guesses.append(declared)
        for enc in guesses:
            try:
                text = data.decode(enc)
                break
            except (UnicodeDecodeError, LookupError):
                pass
        else:
            text = data.decode("cp1252", "replace")
            doc.warn("The text encoding is not UTF-8, so it was read as Windows-1252. Check accented letters.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


# ---------------------------------------------------------------- HTML (also Word and EPUB)

def html_to_markdown(html, doc, load_image=None):
    from bs4 import BeautifulSoup
    from markdownify import MarkdownConverter

    def span(el, name):
        value = str(el.get(name, "1")).strip()
        return max(1, min(int(value), 1000)) if value.isdigit() else 1

    class Converter(MarkdownConverter):
        def __init__(self, **options):
            super().__init__(**options)
            self.cells = {}

        def escape(self, text, parent_tags):
            heading = any(re.fullmatch(r"h[1-6]", t) for t in parent_tags)
            return escape(text, block=not heading)

        def in_cell(self, parent_tags):
            return "td" in parent_tags or "th" in parent_tags

        def convert_img(self, el, text, parent_tags):
            src = (el.get("src") or "").strip()
            alt = escape(re.sub(r"\s+", " ", el.get("alt") or ""), False).replace("]", "\\]")
            if src.lower().startswith("data:"):
                src = doc.add_data_uri(src)
            elif src and load_image:
                src = load_image(src) or src
            return f"![{alt}]({link(src)})" if src else alt

        def convert_p(self, el, text, parent_tags):
            if self.in_cell(parent_tags):
                return "\n" + text.strip() + "\n"
            return super().convert_p(el, text, parent_tags)

        convert_div = convert_p

        def convert_br(self, el, text, parent_tags):
            if self.in_cell(parent_tags):
                return "<br>"
            return super().convert_br(el, text, parent_tags)

        def convert_pre(self, el, text, parent_tags):
            if not text.strip():
                return ""
            if self.in_cell(parent_tags):
                return "\n" + "\n".join(f"`` {t} ``" for t in text.split("\n") if t.strip()) + "\n"
            code = el.find("code")
            classes = " ".join((el.get("class") or []) + ((code.get("class") or []) if code else []))
            m = re.search(r"lang(?:uage)?-([\w+#-]+)", classes)
            return "\n\n" + fence(text, m[1] if m else "") + "\n\n"

        # Cells are remembered and the whole table is drawn at once, so that
        # merged cells keep every value under its own column.
        def convert_td(self, el, text, parent_tags):
            self.cells[id(el)] = text.strip()
            return ""

        convert_th = convert_td

        def convert_tr(self, el, text, parent_tags):
            return text

        def convert_table(self, el, text, parent_tags):
            grid, taken, width = [], {}, 0
            trs = [tr for tr in el.find_all("tr") if tr.find_parent("table") is el]
            for r, tr in enumerate(trs):
                row, c = {}, 0
                for td in tr.find_all(["td", "th"], recursive=False):
                    while (r, c) in taken:
                        c += 1
                    row[c] = self.cells.get(id(td), "")
                    cols, down = span(td, "colspan"), min(span(td, "rowspan"), len(trs) - r)
                    if len(taken) + cols * down > MOST_CELLS or (c + cols) * len(trs) > 4 * MOST_CELLS:
                        cols = down = 1          # nobody can read such a table, and it would take minutes
                    for rr in range(r, r + down):
                        for cc in range(c, c + cols):
                            taken[rr, cc] = True
                    c += cols
                    width = max(width, c)
                grid.append(row)
            rows = [[row.get(c, "") for c in range(width)] for row in grid]
            rows = [r for r in rows if any(r)]
            caption = text.strip()
            if self.in_cell(parent_tags):        # Markdown has no table inside a table
                return "\n" + "\n".join([caption] * bool(caption)
                                        + [", ".join(c for c in r if c) for r in rows]) + "\n"
            return "\n\n" + (caption + "\n\n" if caption else "") + table(rows) + "\n\n"

    soup = BeautifulSoup(re.sub(r"^\s*<\?xml[^>]*\?>", "", html), "lxml")
    for tag in soup(["script", "style", "head", "noscript", "template", "svg"]):
        tag.decompose()
    for a in soup("a", href=True):
        a["href"] = link(a["href"])
    return Converter(heading_style="ATX", bullets="-", sup_symbol="<sup>",
                     sub_symbol="<sub>").convert_soup(soup)


def convert_html(path, doc):
    from bs4.dammit import EncodingDetector
    data = path.read_bytes()
    declared = EncodingDetector.find_declared_encoding(data, is_html=True)
    return html_to_markdown(decode(data, doc, declared), doc)


def convert_docx(path, doc):
    import mammoth
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml") if "word/document.xml" in z.namelist() else b""
    if b"<m:oMath" in xml:
        doc.warn("The document has equations that were left out.")
    if b"<c:chart " in xml or b"<dgm:relIds" in xml:
        doc.warn("The document has charts or SmartArt that were left out.")
    styles = "p[style-name='Title'] => h1:fresh\np[style-name='Subtitle'] => p:fresh > em"
    with docx_with_text_boxes(path, xml) as f:
        return html_to_markdown(mammoth.convert_to_html(f, style_map=styles).value, doc)


def docx_with_text_boxes(path, xml):
    """Open a Word file so that mammoth sees every text box.

    Mammoth reads only the old-style copy (Fallback) of a text box, and some
    programs do not write that copy. Then add it, in memory.
    """
    from lxml import etree
    if b"txbxContent" not in xml:
        return open(path, "rb")
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    v = "{urn:schemas-microsoft-com:vml}"
    mc = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
    root, changed = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)), False
    for alt in root.iter(mc + "AlternateContent"):
        boxes = alt.findall(f"{mc}Choice//{w}txbxContent")
        fallback = alt.find(mc + "Fallback")
        if not boxes or fallback is not None and fallback.find(f".//{w}txbxContent") is not None:
            continue
        if fallback is None:
            fallback = etree.SubElement(alt, mc + "Fallback")
        for box in boxes:
            if any(a.tag == w + "txbxContent" for a in box.iterancestors()):
                continue
            shape = etree.SubElement(etree.SubElement(fallback, w + "pict"), v + "shape")
            etree.SubElement(shape, v + "textbox").append(copy.deepcopy(box))
        changed = True
    if not changed:
        return open(path, "rb")
    out = io.BytesIO()
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item.filename, etree.tostring(root) if item.filename == "word/document.xml"
                         else src.read(item))
    out.seek(0)
    return out


def convert_epub(path, doc):
    from lxml import etree
    parts = []
    with zipfile.ZipFile(path) as z:
        def xml(name):
            return etree.fromstring(z.read(name), etree.XMLParser(resolve_entities=False, no_network=True))

        opf_name = xml("META-INF/container.xml").find(".//{*}rootfile").get("full-path")
        opf = xml(opf_name)
        manifest = {i.get("id"): i.get("href") for i in opf.iterfind(".//{*}manifest/{*}item")}
        title = opf.findtext(".//{*}title")
        if title:
            parts.append("# " + escape(title.strip(), False))
        authors = [a.text.strip() for a in opf.iterfind(".//{*}creator") if a.text]
        if authors:
            parts.append("*" + escape(", ".join(authors), False) + "*")
        for ref in opf.iterfind(".//{*}spine/{*}itemref"):
            href = manifest.get(ref.get("idref"))
            if not href:
                continue
            name = posixpath.normpath(posixpath.join(posixpath.dirname(opf_name), unquote(href)))
            if name not in z.namelist():
                doc.warn(f"A chapter is missing inside the EPUB: {name}")
                continue

            def load_image(src, base=posixpath.dirname(name)):
                target = posixpath.normpath(posixpath.join(base, unquote(src)))
                if target in z.namelist():
                    return doc.add_image(z.read(target), posixpath.splitext(target)[1])

            html = decode(z.read(name), doc)
            # XHTML allows <title/>, which an HTML parser reads as "never closed".
            html = re.sub(r"<(?!(?:br|hr|img|input|meta|link|col|area|base|embed|source|track|wbr)\b)"
                          r"([a-zA-Z][\w:]*)((?:\s[^<>]*)?)/>", r"<\1\2></\1>", html)
            parts.append(html_to_markdown(html, doc, load_image))
    return "\n\n".join(p for p in parts if p.strip())


# ---------------------------------------------------------------- PDF

_KEEP_HYPHEN = "\ue0ff"      # private character: "this hyphen at a line end is real"


class PageReader:
    """Reads scanned PDF pages with OCR. The models are part of the rapidocr package."""
    engine = None

    def __init__(self, doc, page_count):
        self.doc, self.page_count = doc, page_count
        self.pages = {}                           # page number -> (rotation, lines read)
        self.strips = {}                          # page number -> Markdown of a very long page

    @staticmethod
    def needed(page):
        """No text, mostly unreadable text, or a full-page picture with only a few words on it."""
        import pymupdf
        text = page.get_text().strip()
        if not text:
            return bool(page.get_images() or page.get_drawings())
        if text.count("\ufffd") > 0.02 * len(text):
            return True
        area = max((abs(pymupdf.Rect(i["bbox"]) & page.rect) for i in page.get_image_info()), default=0)
        return len(text) < 100 and area > 0.5 * abs(page.rect)

    @classmethod
    def read(cls, img, words=False):
        """Image array -> [(box, text, score)], with `words` also [(word, score, box)] of each line"""
        if cls.engine is None:
            gentle.limit_models()
            from rapidocr import RapidOCR
            # Without the direction classifier, upside-down text scores low and is noticed.
            cls.engine = RapidOCR(params={"Global.use_cls": False, "Global.log_level": "critical"})
        import numpy as np
        height, width = img.shape[:2]
        tile, top, lines = max(width, 1000), 0, []
        while top < height:
            end = height
            if height > 2.2 * width and height - top > 1.3 * tile:
                # The engine shrinks long pictures, so read a strip in parts; cut in an empty gap.
                first = top + tile * 2 // 3
                end = first + int(np.argmin(img[first:top + tile].std(axis=(1, 2))))
            result = cls.engine(np.ascontiguousarray(img[top:end]), return_word_box=words)
            if result.boxes is not None and result.txts is not None:
                found = [([(x, y + top) for x, y in box], text, score)
                         for box, text, score in zip(result.boxes, result.txts, result.scores)]
                if words:
                    # Without words for every line, nobody knows which words belong where.
                    split = result.word_results if len(result.word_results or ()) == len(found) else [()] * len(found)
                    found = [(*line, [(w, s, b and [(x, y + top) for x, y in b]) for w, s, b in parts if w])
                             for line, parts in zip(found, split)]
                lines += found
            top = end
        return lines

    @staticmethod
    def quality(lines):
        """(amount of text read well in horizontal lines, average score)"""
        good = total = 0
        for box, text, score in lines:
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            total += len(text)
            if len(text) < 3 or max(xs) - min(xs) >= max(ys) - min(ys):
                good += score * len(text)
        return good, good / total if total else 0

    @classmethod
    def turns(cls, img, lines):
        """How many quarter turns make the picture upright, judged by what was read in it."""
        import numpy as np
        if cls.quality(lines)[1] >= 0.85:
            return 0
        step = max(1, round(min(img.shape[:2]) / 900))           # a small copy is enough to compare
        small = img[::step, ::step]
        # Text that stands sideways has tall lines. Without enough lines, every direction is tried.
        tall = [max(p[1] for p in box) - min(p[1] for p in box) > max(p[0] for p in box) - min(p[0] for p in box)
                for box, text, _ in lines if len(text) > 2]
        share = sum(tall) / len(tall) if len(tall) >= 5 else 0.5
        best, turns = cls.quality(cls.read(np.ascontiguousarray(small)))[0], 0
        for k in (1, 3) if share > 0.8 else (2,) if share < 0.2 else (1, 2, 3):
            good = cls.quality(cls.read(np.ascontiguousarray(np.rot90(small, k))))[0]
            if good > best * 1.1:
                best, turns = good, k
        return turns

    def __call__(self, page, dpi=200, **_):
        """Called by the PDF library for each page; adds the text that was read to the page."""
        import numpy as np
        from pymupdf4llm.ocr.exec_ocr_interface import exec_ocr_full
        if not self.needed(page):
            return
        number = page.number + 1
        self.doc.report(f"Reading page {number} of {self.page_count}")
        dpi = fit_dpi(page, dpi, 3000)
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        lines = self.read(img)
        if pix.height > 2.2 * pix.width and not page.get_text().strip():
            # The layout model is made for normal pages and drops parts of a long strip.
            self.strips[number] = self.lines_to_markdown(lines)
            self.pages[number] = (0, lines)
            return
        turns = self.turns(img, lines)
        if turns:                                 # turn the page only if that really reads better
            turned = self.read(np.ascontiguousarray(np.rot90(img, turns)))
            if self.quality(turned)[0] > self.quality(lines)[0]:
                lines = turned
            else:
                turns = 0
        rotation = -90 * turns % 360
        blank = not page.get_text().strip()
        if rotation:
            page.set_rotation(rotation)
            page.remove_rotation()
        used = []

        def lines_for(image):
            used.extend(lines if blank else self.read(image))
            return used

        exec_ocr_full(page, lines_for, dpi=dpi)
        self.pages[number] = (rotation, used)

    @staticmethod
    def lines_to_markdown(lines):
        """Text lines from top to bottom, with a new paragraph at every larger gap."""
        items = sorted((min(p[1] for p in box), max(p[1] for p in box), min(p[0] for p in box), text)
                       for box, text, _ in lines)
        rows = []                                 # [top, bottom, [(x, text)]]
        for top, bottom, x, text in items:
            if rows and (top + bottom) / 2 < rows[-1][1]:
                rows[-1][1] = max(rows[-1][1], bottom)
                rows[-1][2].append((x, text))
            else:
                rows.append([top, bottom, [(x, text)]])
        out = ""
        for i, (top, bottom, words) in enumerate(rows):
            if i:
                out += "\n\n" if top - rows[i - 1][1] > 0.8 * (bottom - top) else "  \n"
            out += escape(" ".join(t for _, t in sorted(words)))
        return out


def prepare_pdf_box(box, page, doc, scanned=False):
    """Make one block of the page layout safe to print as Markdown."""
    import pymupdf
    if scanned:                                   # the picture of the whole page is kept instead
        box.image = None
    if isinstance(box.image, bytes):
        box.image = doc.add_image(box.image, "png")
    if box.boxclass in ("picture", "formula"):     # labels in a diagram: keep them as text as well
        area = pymupdf.Rect(box.x0, box.y0, box.x1, box.y1)
        rows = {}
        for x0, y0, x1, y1, word, block, line, _ in page.get_text("words"):
            if pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2) in area:
                rows.setdefault((block, line), []).append(word)
        labels = "<br>".join(escape(" ".join(words), block=False) for words in rows.values())
        link_ = f"![]({box.image})\n\n" if box.image else ""
        box.boxclass, box.image, box.textlines, box.table = "table", None, None, {"markdown": link_ + labels}
        return
    if box.table:
        rows = box.table.get("extract") or []
        area = pymupdf.Rect(box.x0, box.y0, box.x1, box.y1)

        def letters(table_rows):
            return sum(ch.isalnum() for row in table_rows for c in row for ch in c or "")

        # Drawn grid lines are better evidence for columns than the layout guess.
        for ruled in page.find_tables().tables:
            inside = abs(pymupdf.Rect(ruled.bbox) & area)
            if inside < 0.7 * abs(area) or inside < 0.5 * abs(pymupdf.Rect(ruled.bbox)):
                continue
            found = ruled.extract()
            columns = list(zip(*found))
            if (len(columns) > max((len(row) for row in rows), default=0) and letters(found) >= letters(rows)
                    and all(any(c and c.strip() for c in col) for col in columns)):
                rows = found
        if rows:
            box.table["markdown"] = table([[escape(c or "", block=False) for c in row] for row in rows])
        return
    lines = box.textlines or []
    for i, line in enumerate(lines):
        for j, span in enumerate(line["spans"]):
            text = span["text"]
            if j == len(line["spans"]) - 1 and i + 1 < len(lines) and lines[i + 1]["spans"]:
                before = re.search(r"([^\W_]+)-\s*$", text)
                after = re.match(r"\s*([^\W_]+)", lines[i + 1]["spans"][0]["text"])
                if before and after:
                    a, b = before[1].lower(), after[1].lower()
                    if (after[1][0].isupper() or a[-1].isdigit() or b[0].isdigit()
                            or b.startswith(a) or len(b) > 2 and a.endswith(b[:4])):
                        text = text.rstrip() + _KEEP_HYPHEN
            if not span["flags"] & pymupdf.TEXT_FONT_MONOSPACED:
                body = text.lstrip()
                # In a list the first character may be the bullet itself.
                skip = 1 if box.boxclass == "list-item" and j == 0 and body[:1] in ("*", "-", "+") else 0
                text = text[:len(text) - len(body)] + body[:skip] + escape(body[skip:], block=False)
                if i == j == 0 and box.boxclass != "list-item":
                    text = re.sub(r"^(\s*)(#{1,6}\s|>)", r"\1\\\2", text)
            span["text"] = text


def missed_pictures(page, seen):
    """Pictures on the page that the layout engine passed over. `seen` holds the areas
    of everything it did find: a picture behind text is only a background."""
    import pymupdf
    found, whole = [], abs(page.rect)
    for info in page.get_image_info():
        area = pymupdf.Rect(info["bbox"]) & page.rect
        if area.is_empty or not 0.02 * whole < abs(area) < 0.9 * whole:
            continue
        if any(abs(area & box) > 0.3 * abs(area) for box in [*seen, *found]):
            continue
        found.append(area)
    return found


def convert_pdf(path, doc, data=None):
    import pymupdf
    gentle.limit_models()
    from pymupdf4llm.helpers.document_layout import parse_document
    from pymupdf4llm.ocr import OCRMode
    pymupdf.TOOLS.mupdf_display_errors(False)
    pymupdf.set_messages(stream=io.StringIO())    # the library's own notes are not for the user
    parts = []
    # OCR writes into its copy of the pages, so checks and pictures use a second one.
    with pymupdf.open(path, stream=data) as pdf, pymupdf.open(path, stream=data) as original:
        if pdf.needs_pass:
            raise ConvertError(LOCKED)
        if not pdf.page_count:
            raise ConvertError("This PDF has no pages.")
        reader = PageReader(doc, pdf.page_count)
        layout = parse_document(pdf, embed_images=True, use_ocr=OCRMode.FORCE_KEEP_OLD,
                                ocr_function=reader, ocr_dpi=200)
        seen = {}
        for page_layout in layout.pages:
            page = pdf[page_layout.page_number - 1]
            seen[page_layout.page_number] = [pymupdf.Rect(b.x0, b.y0, b.x1, b.y1) for b in page_layout.boxes]
            for box in page_layout.boxes:
                prepare_pdf_box(box, page, doc, page_layout.page_number in reader.pages)
        chunks = layout.to_markdown(embed_images=True, page_chunks=True)
        if len(chunks) != pdf.page_count:
            raise ConvertError("Some pages of this PDF could not be read.")
        for number, (page, chunk) in enumerate(zip(original, chunks), 1):
            plain = page.get_text()
            text = chunk["text"].replace(_KEEP_HYPHEN + " ", "").replace(_KEEP_HYPHEN, "")
            text = re.sub(r"^(#{1,6}) \*\*((?:(?!\*\*).)+)\*\*[ \t]*$", r"\1 \2", text, flags=re.M)
            want = letter_count(plain)
            if number in reader.pages:
                rotation, lines = reader.pages[number]
                want = letter_count(" ".join(t for _, t, _ in lines))
                text = reader.strips.get(number, text)
                if lines:
                    doc.warn(f"Page {number} was read from a scan. Letters and numbers may be wrong.", number,
                             [t for _, t, score in lines if score < 0.85])
                else:
                    doc.warn(f"No text was found on page {number}. It is kept as a picture.", number)
                page.set_rotation((page.rotation + rotation) % 360)
                url = doc.add_image(page.get_pixmap(dpi=fit_dpi(page, 150, 2000), alpha=False)
                                    .tobytes("jpg", jpg_quality=80), "jpg")
                text = f"{text.strip()}\n\n![Page {number} (scan)]({url})"
            else:
                for area in missed_pictures(page, seen.get(number, [])):
                    pixels = page.get_pixmap(clip=area, dpi=fit_dpi(page, 150, 2000), alpha=False)
                    if not pixels.is_unicolor:
                        text = f"{text.strip()}\n\n![]({doc.add_image(pixels.tobytes('png'), 'png')})"
            if sum((want - letter_count(text)).values()) > max(5, 0.03 * sum(want.values())):
                doc.warn(f"Some text on page {number} may be missing.", number)
            if pdf.page_count > 1:
                text = f"<!-- page {number} -->\n\n{text.strip()}"
            parts.append(text.strip())
    if not doc.images and not any(re.sub(r"<!-- page \d+ -->", "", p).strip() for p in parts):
        return ""
    return "\n\n".join(p for p in parts if p)


def convert_image(path, doc):
    """A photo or screenshot: put it on PDF pages and read those."""
    import pymupdf
    from PIL import Image, ImageOps, ImageSequence
    with Image.open(path) as image, pymupdf.open() as pdf:
        for frame in ImageSequence.Iterator(image):
            frame = ImageOps.exif_transpose(frame).convert("RGBA")
            flat = Image.new("RGB", frame.size, "white")
            flat.paste(frame, mask=frame.getchannel("A"))
            buffer = io.BytesIO()
            flat.save(buffer, "PNG")
            page = pdf.new_page(width=max(flat.width * 0.75, 8), height=max(flat.height * 0.75, 8))
            page.insert_image(page.rect, stream=buffer.getvalue())
        data = pdf.tobytes()
    return convert_pdf(None, doc, data)


def fit_dpi(page, dpi, pixels):
    """Lower the resolution for very large pages (photos saved as PDF).

    A long strip, such as a screenshot of a whole web page, is measured by its
    short side, or its text would become too small to read.
    """
    short, long = sorted((page.rect.width, page.rect.height))
    size = max(long / 2, short) if long <= 2 * short else short
    return max(10, min(dpi, int(pixels / 2 * 72 / size)))


def letter_count(text):
    return Counter(ch for ch in unicodedata.normalize("NFKC", text) if ch.isalnum())


def ranges(numbers):
    """[1, 2, 3, 7] -> '1-3, 7'"""
    out = []
    for n in numbers:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


# ---------------------------------------------------------------- PowerPoint

def convert_pptx(path, doc):
    from lxml import etree
    from pptx import Presentation
    from pptx.oxml.ns import qn

    def paragraph(p, part):
        """Text of one paragraph with bold, italic, links and line breaks."""
        runs = []
        for el in p:
            if el.tag == qn("a:br"):
                runs.append(["\n", None])
            elif el.tag in (qn("a:r"), qn("a:fld")):
                text = el.findtext(qn("a:t")) or ""
                pr, url, mark = el.find(qn("a:rPr")), None, ""
                if pr is not None:
                    mark = "**" * (pr.get("b") in ("1", "true")) + "*" * (pr.get("i") in ("1", "true"))
                    click = pr.find(qn("a:hlinkClick"))
                    rid = click.get(qn("r:id")) if click is not None else None
                    if rid and rid in part.rels and part.rels[rid].is_external:
                        url = part.rels[rid].target_ref
                if runs and runs[-1][1] == (mark, url):
                    runs[-1][0] += text
                else:
                    runs.append([text, (mark, url)])
        out = ""
        for text, style in runs:
            if style is None:
                out += "<br>"
                continue
            body = text.strip()
            if not body:
                out += text
                continue
            lead, tail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
            mark, url = style
            body = mark + escape(body, block=False) + mark[::-1]
            if url:
                body = f"[{body}]({link(url)})"
            out += lead + body + tail
        return out.strip()

    def frame(tf, part, bullets):
        lines = []
        for p in tf.paragraphs:
            text = paragraph(p._p, part)
            if not text:
                continue
            if bullets or p.level:
                lines.append("  " * p.level + "- " + text)
            else:
                text = _NUMBER_START.sub(r"\1\\\2", _LINE_START.sub(r"\1\\\2", text))
                lines.append(("\n" if lines else "") + text)
        return "\n".join(lines)

    def shapes(items, slide):
        blocks = []
        for shape in sorted(items, key=lambda s: (s.top or 0, s.left or 0)):
            if shape._element is title_el:
                continue
            if hasattr(shape, "shapes"):
                blocks += shapes(shape.shapes, slide)
                continue
            if getattr(shape, "has_table", False) and shape.has_table:
                blocks.append(table([["" if c.is_spanned else
                                      "\n".join(paragraph(p._p, slide.part) for p in c.text_frame.paragraphs)
                                      for c in row.cells] for row in shape.table.rows]))
                continue
            if getattr(shape, "has_chart", False) and shape.has_chart:
                blocks.append(chart(shape.chart))
                continue
            if shape._element.find(".//" + qn("a:blip")) is not None and hasattr(type(shape), "image"):
                try:
                    image = shape.image
                    try:
                        ext = image.ext
                    except Exception:              # a picture type the library does not know
                        rid = shape._element.find(".//" + qn("a:blip")).get(qn("r:embed"))
                        ext = slide.part.related_part(rid).partname.ext
                    url = doc.add_image(image.blob, ext)
                    alt = shape._element.xpath(".//p:cNvPr/@descr")
                    alt = re.sub(r"\s+", " ", alt[0] if alt else "")
                    blocks.append(f"![{escape(alt, False).replace(']', chr(92) + ']')}]({url})")
                except (ValueError, KeyError, AttributeError):
                    doc.warn(f"Slide {number}: a picture could not be read.")
                continue
            if shape.has_text_frame:
                kind = shape.placeholder_format.type if shape.is_placeholder else None
                if kind in (13, 15, 16):          # slide number, footer, date
                    continue
                blocks.append(frame(shape.text_frame, slide.part, kind in (2, 7)))   # body, object
            elif shape._element.tag == qn("p:graphicFrame"):
                text = smartart(shape._element, slide.part)
                if text:
                    blocks.append(text)
                else:
                    doc.warn(f"Slide {number}: an embedded object, such as an Excel sheet, was left out.")
        return blocks

    def smartart(element, part):
        """The text of a SmartArt drawing as a nested list."""
        ids = element.find(".//{http://schemas.openxmlformats.org/drawingml/2006/diagram}relIds")
        if ids is None:
            return ""
        data = etree.fromstring(part.related_part(ids.get(qn("r:dm"))).blob,
                                etree.XMLParser(resolve_entities=False, no_network=True))
        points = {p.get("modelId"): p for p in data.iterfind("{*}ptLst/{*}pt")}
        children = {}
        for link_ in data.iterfind("{*}cxnLst/{*}cxn"):
            if link_.get("type", "parOf") == "parOf":
                children.setdefault(link_.get("srcId"), []).append((int(link_.get("srcOrd", 0)), link_.get("destId")))
        lines, seen = [], set()

        def walk(key, level):
            if key in seen or key not in points:
                return
            seen.add(key)
            words = [paragraph(p, part) for p in points[key].iterfind("{*}t/{*}p")]
            words = "<br>".join(w for w in words if w)
            if words:
                lines.append("  " * level + "- " + words)
            for _, child in sorted(children.get(key, [])):
                walk(child, level + bool(words))

        for key, point in points.items():
            if point.get("type") == "doc":
                walk(key, 0)
        for key, point in points.items():         # anything not connected to the tree
            if point.get("type", "node") in ("node", "asst"):
                walk(key, 0)
        return "\n".join(lines)

    def chart(ch):
        heading = ch.chart_title.text_frame.text if ch.has_title and ch.chart_title.has_text_frame else ""
        rows = []
        try:
            plot = ch.plots[0]
            series = [s for p in ch.plots for s in p.series]
            values = [list(s.values) for s in series]
            cats = [" / ".join(map(str, c)) for c in plot.categories.flattened_labels] \
                if plot.categories.depth > 1 else [str(c) for c in plot.categories]
            rows = [[""] + [escape(s.name or "", False) for s in series]]
            for i in range(max([len(cats)] + [len(v) for v in values])):
                rows.append([escape(cats[i], False) if i < len(cats) else ""] +
                            [number_text(v[i]) if i < len(v) else "" for v in values])
        except (AttributeError, IndexError, ValueError, NotImplementedError):
            doc.warn(f"Slide {number}: the data of a chart could not be read.")
        return "\n\n".join(filter(None, [f"**{escape(heading, False)}**" if heading else "", table(rows)]))

    out = []
    for number, slide in enumerate(Presentation(path).slides, 1):
        title = slide.shapes.title
        title_el = title._element if title is not None else None
        name = " ".join(filter(None, (paragraph(p._p, slide.part) for p in title.text_frame.paragraphs))) \
            if title is not None else ""
        out.append("## " + (re.sub(r"\s*<br>\s*", " ", name) or f"Slide {number}"))
        if slide._element.find(".//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath") is not None:
            doc.warn(f"Slide {number}: an equation was left out.")
        out += shapes(slide.shapes, slide)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = frame(slide.notes_slide.notes_text_frame, slide.notes_slide.part, False)
            if notes:
                out.append("**Notes:**\n\n" + notes)
    return "\n\n".join(b for b in out if b.strip())


# ---------------------------------------------------------------- Excel and CSV

def number_text(value, fmt=""):
    """A number the way the sheet shows it where that matters (percent, leading zeros)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    fmt = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", (fmt or "").split(";")[0])
    if "%" in fmt:
        decimals = re.search(r"\.([0#]+)", fmt)
        return f"{value * 100:.{len(decimals[1]) if decimals else 0}f}%"
    if re.fullmatch(r"0{2,}", fmt) and float(value).is_integer():
        return f"{int(value):0{len(fmt)}d}"
    return str(value) if isinstance(value, int) else format(value, ".15g")


def cell_text(value, fmt=""):
    if value is None:
        return ""
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d") if value.time() == datetime.time() \
            else value.isoformat(" ", "seconds")
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, datetime.timedelta):
        return str(value)
    if isinstance(value, (bool, int, float)):
        return number_text(value, fmt)
    return escape(str(value), block=False)


def grid(cells):
    """{(row, col): text} -> rows, without the empty margin around and between the data."""
    cells = {k: v for k, v in cells.items() if v.strip()}
    cols = sorted({c for _, c in cells})
    rows, previous = [], None
    by_row = {}
    for (r, c), v in cells.items():
        by_row.setdefault(r, {})[c] = v
    for r in sorted(by_row):
        if previous is not None and r > previous + 1:
            rows.append([""] * len(cols))         # keep one blank row as a separator
        rows.append([by_row[r].get(c, "") for c in cols])
        previous = r
    return rows


def sheets_to_markdown(sheets):
    return "\n\n".join(f"## {escape(name, False)}\n\n{table(rows) if rows else '*(empty)*'}"
                       for name, rows in sheets)


def formulas_without_result(path):
    """{sheet name: {cell: formula}} for formulas that were never calculated."""
    from lxml import etree
    found = {}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if not {"xl/workbook.xml", "xl/_rels/workbook.xml.rels"} <= names:
            return found
        rels = {r.get("Id"): r.get("Target") for r in etree.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        for sheet in etree.fromstring(z.read("xl/workbook.xml")).iterfind("{*}sheets/{*}sheet"):
            rid = next((v for k, v in sheet.attrib.items() if k.endswith("}id")), None)
            target = posixpath.normpath(posixpath.join("/xl", rels.get(rid, ""))).lstrip("/")
            if target not in names:
                continue
            cells = found.setdefault(sheet.get("name"), {})
            for m in re.finditer(rb"<c\s([^>]*[^>/])>\s*<f(?:\s[^>]*[^>/])?(?:/>|>([^<]*)</f>)\s*"
                                 rb"(?:<v\s*/>|<v>\s*</v>)?\s*</c>", z.read(target)):
                # t="str" is a calculated empty text, for example =IF(A1="","",...)
                if b't="str"' not in m[1]:
                    ref = re.search(rb'\br="([A-Z]+[0-9]+)"', m[1])
                    if ref:
                        cells[ref[1].decode()] = html_lib.unescape((m[2] or b"").decode("utf-8", "replace"))
    return found


def convert_xlsx(path, doc):
    import warnings
    import openpyxl
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        book = openpyxl.load_workbook(path, data_only=True)
    pending = formulas_without_result(path)
    sheets = []
    for ws in book.worksheets:
        cells = {}
        for key, cell in ws._cells.items():
            if cell.value is None:
                continue
            text = cell_text(cell.value, cell.number_format)
            url = cell.hyperlink.target if cell.hyperlink else None
            cells[key] = f"[{text}]({link(url)})" if url and text else text
        for ref, formula in pending.get(ws.title, {}).items():
            row, col = openpyxl.utils.cell.coordinate_to_tuple(ref)
            cells[row, col] = f"`={formula}`" if formula else "`(formula)`"
            doc.warn("Some formulas have no saved result, so the formula is shown. "
                     "Open and save the file in Excel, then add it again.")
        if ws._charts or ws._images:
            doc.warn(f'Sheet "{ws.title}": charts and pictures were left out.')
        sheets.append((ws.title, grid(cells)))
    if book.chartsheets:
        doc.warn("Sheets that contain only a chart were left out.")
    return sheets_to_markdown(sheets)


def convert_xls(path, doc):
    import xlrd
    book = xlrd.open_workbook(path, formatting_info=True, logfile=io.StringIO())
    sheets = []
    for sheet in book.sheets():
        cells = {}
        for r in range(sheet.nrows):
            for c in range(sheet.row_len(r)):
                cell = sheet.cell(r, c)
                value = cell.value
                fmt = book.format_map[book.xf_list[cell.xf_index].format_key].format_str
                if cell.ctype == xlrd.XL_CELL_DATE:
                    if value < 1:
                        value = (datetime.datetime.min + datetime.timedelta(seconds=round(value * 86400))).time()
                    else:
                        value = xlrd.xldate_as_datetime(value, book.datemode)
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    value = bool(value)
                elif cell.ctype == xlrd.XL_CELL_ERROR:
                    value = xlrd.error_text_from_code.get(value, "#ERR")
                elif cell.ctype == xlrd.XL_CELL_NUMBER and value.is_integer():
                    value = int(value)
                cells[r, c] = cell_text(value, fmt)
        sheets.append((sheet.name, grid(cells)))
    return sheets_to_markdown(sheets)


def convert_csv(path, doc):
    text = decode(path.read_bytes(), doc)
    declared = re.match(r"sep=(.)\n", text, re.I)
    if declared:                                   # Excel's own "sep=;" first line
        text = text[declared.end():]

    def parse(delimiter):
        return [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if any(c.strip() for c in r)]

    csv.field_size_limit(2 ** 31 - 1)
    if declared:
        rows = parse(declared[1])
    elif path.suffix.lower() == ".tsv":
        rows = parse("\t")
    else:                                          # the delimiter that gives the most even rows
        def score(rows):
            width, count = Counter(map(len, rows)).most_common(1)[0] if rows else (1, 0)
            return (width > 1, count / max(len(rows), 1), width)
        rows = max((parse(d) for d in ",;\t|"), key=score)
    if len({len(r) for r in rows}) > 1:
        doc.warn("Rows have different numbers of columns. Short rows were filled with empty cells.")
    return table([[escape(c, block=False) for c in r] for r in rows])


# ---------------------------------------------------------------- Text and notebooks

def convert_text(path, doc):
    return decode(path.read_bytes(), doc)


LOCKED = "This PDF is locked with a password. Remove the password, then add it again."
MISSING = "Some pictures are not stored with this document, so they are left out."
# A fenced code block, a Markdown picture, or an <img> tag.
_PICTURE = re.compile(r"""^(?P<fence>`{3,}|~{3,}).*?(?:^(?P=fence)[^\n]*$|\Z)
    |(?P<md>!\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*)(?:<(?P<wide>[^<>\n]+)>|(?P<plain>(?:[^\s()<>]|\([^\s()]*\))+))
    |(?P<img><img\b[^<>]*?\bsrc\s*=\s*)(?P<quote>["'])(?P<src>.*?)(?P=quote)""", re.M | re.S | re.I | re.X)
_LOCAL = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".tif", ".tiff")


def local_picture(link):
    """The path in a link to a picture next to the document, or None."""
    name = unquote(html_lib.unescape(link).split("#")[0].split("?")[0])
    if re.match(r"[a-z][a-z0-9+.-]*:|[/\\]", name, re.I) or not name.lower().endswith(_LOCAL):
        return None                                # from the web, or an absolute path
    return name


def pictures_beside(path, root=None):
    """(link, content) of the pictures that a Markdown file shows from its own folder, or from
    another folder inside `root`, the folder that the user opened."""
    path, found = Path(path), {}
    root = Path(root or path.parent).resolve()
    stored = path.with_name(path.name + ".pictures")
    if (stored / "index.json").is_file():
        # Only copies that `store_pictures` made: a folder from someone else must not name other files.
        try:
            index = json.loads((stored / "index.json").read_text("utf-8"))
            return [(link, (stored / name).read_bytes()) for link, name in index.items()
                    if local_picture(link) and re.fullmatch(r"\d+\.[a-z]{3,4}", name) and (stored / name).is_file()]
        except (OSError, ValueError, TypeError, AttributeError):
            return []
    for m in _PICTURE.finditer(decode(path.read_bytes(), Document())):
        link = m["wide"] or m["plain"] or m["src"]
        name = link and local_picture(link)
        if name and link not in found:
            try:
                picture = (path.parent / name).resolve()
                if root in picture.parents:
                    found[link] = picture.read_bytes()
            except (OSError, ValueError):
                continue
    return list(found.items())


def store_pictures(path, pictures):
    """Keep pictures with a copy of a Markdown file, where `pictures_beside` finds them."""
    if not pictures:
        return
    folder, index = Path(path).with_name(Path(path).name + ".pictures"), {}
    folder.mkdir(exist_ok=True)
    for n, (link, data) in enumerate(pictures, 1):
        name = local_picture(link)
        if name:
            index[link] = f"{n}{Path(name).suffix.lower()}"
            (folder / index[link]).write_bytes(data)
    (folder / "index.json").write_text(json.dumps(index, ensure_ascii=False), "utf-8")


def convert_markdown(path, doc):
    beside = dict(pictures_beside(path))

    def place(m):
        link = m["wide"] or m["plain"] or m["src"]
        if not link:
            return m[0]
        if link.lower().startswith("data:"):
            new = doc.add_data_uri(link)
        elif link in beside:
            new = doc.add_image(beside[link], Path(local_picture(link)).suffix[1:])
        else:
            new = None
            if local_picture(link):
                doc.warn(MISSING)
        if not new:
            return m[0]
        return m["md"] + new if m["md"] else f'{m["img"]}"{new}"'
    return _PICTURE.sub(place, decode(path.read_bytes(), doc))


def convert_code(path, doc):
    language = {".yml": "yaml"}.get(path.suffix.lower(), path.suffix.lower()[1:])
    return fence(decode(path.read_bytes(), doc), language)


def convert_ipynb(path, doc):
    try:
        nb = json.loads(decode(path.read_bytes(), doc))
        cells = nb["cells"]
    except (ValueError, KeyError, TypeError):
        raise ConvertError("This notebook is damaged or its version is too old.")
    language = nb.get("metadata", {}).get("kernelspec", {}).get("language") or "python"

    def join(value):
        return "".join(value) if isinstance(value, list) else str(value or "")

    out = []
    for cell in cells:
        source = join(cell.get("source"))
        if cell.get("cell_type") != "code":
            for name, data in (cell.get("attachments") or {}).items():
                for mime, body in data.items():
                    url = doc.add_data_uri(f"data:{mime};base64,{join(body)}")
                    if url:
                        source = source.replace(f"attachment:{name}", url)
            out.append(source)
            continue
        if source.strip():
            out.append(fence(source, language))
        for output in cell.get("outputs", []):
            data = output.get("data", {})
            image = next((m for m in data if m.startswith("image/")), None)
            if image:
                body = join(data[image])
                url = (doc.add_image(body.encode("utf-8"), "svg") if image == "image/svg+xml"
                       else doc.add_data_uri(f"data:{image};base64,{body}"))
                if url:
                    out.append(f"![output]({url})")
                    continue
            text = join(output.get("text") or data.get("text/plain") or output.get("traceback") and
                        "\n".join(output["traceback"]))
            text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)
            if text.strip():
                out.append(fence(text, "text"))
    return "\n\n".join(p for p in out if p.strip())


# ---------------------------------------------------------------- Files in, files out

PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
CONVERTERS = {
    ".pdf": convert_pdf, ".docx": convert_docx, ".docm": convert_docx, ".pptx": convert_pptx,
    ".xlsx": convert_xlsx, ".xlsm": convert_xlsx, ".xls": convert_xls,
    ".csv": convert_csv, ".tsv": convert_csv,
    ".html": convert_html, ".htm": convert_html, ".xhtml": convert_html, ".epub": convert_epub,
    ".ipynb": convert_ipynb, ".txt": convert_text, ".log": convert_text, ".md": convert_markdown,
    ".markdown": convert_markdown,
    **dict.fromkeys(PICTURES, convert_image),
    ".json": convert_code, ".xml": convert_code, ".yaml": convert_code, ".yml": convert_code,
}
OLD_FORMATS = {".doc": ".docx", ".rtf": ".docx", ".odt": ".docx", ".ppt": ".pptx", ".odp": ".pptx",
               ".ods": ".xlsx", ".xlsb": ".xlsx"}


def check_size(path):
    """A small file may unpack to more than the memory holds."""
    if not zipfile.is_zipfile(path):
        return
    with zipfile.ZipFile(path) as file:
        size = sum(i.file_size for i in file.infolist() if i.filename.lower().endswith((".xml", ".rels", ".xhtml", ".html", ".htm")))
    if size > MOST_XML:
        raise ConvertError("This file is too large when it is unpacked, so Marks does not open it.")


def check(path):
    """Refuse files that are empty, locked, or not what their name says."""
    suffix = path.suffix.lower()
    with open(path, "rb") as f:
        head = f.read(8)
    if not head:
        raise ConvertError("This file is empty.")
    if suffix in (".docx", ".docm", ".pptx", ".xlsx", ".xlsm") and head == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ConvertError("This file is locked with a password, or it is an old Office file with a new file extension.")
    if suffix in (".docx", ".docm", ".pptx", ".xlsx", ".xlsm", ".epub") and not head.startswith(b"PK"):
        raise ConvertError(f"This is not a real {suffix} file. It may be damaged, or renamed from another type.")
    if suffix in (".docx", ".docm", ".pptx", ".xlsx", ".xlsm", ".epub"):
        check_size(path)


def convert(path, folder="files", progress=None):
    """Convert one file in memory and return a Document. Raises ConvertError."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in OLD_FORMATS:
        raise ConvertError(f"Marks cannot read {suffix} files. Save it as {OLD_FORMATS[suffix]} first, then add it again.")
    if suffix not in CONVERTERS:
        raise ConvertError(f"Marks cannot read {suffix} files." if suffix else "This file has no file type.")
    doc = Document(folder, progress=progress)
    try:
        check(path)
        text = CONVERTERS[suffix](path, doc)
    except ConvertError:
        raise
    except FileNotFoundError:
        raise ConvertError("The file was not found.")
    except PermissionError:
        raise ConvertError("The file could not be opened. Another program may be using it.")
    except Exception as e:
        raise ConvertError(f"The file could not be read. It may be damaged. ({type(e).__name__}: {e})") from e
    if suffix not in (".txt", ".log", ".md", ".markdown"):
        text = tidy(text)
    if not text.strip():
        raise ConvertError("No content was found in this file.")
    doc.markdown = text.strip("\n") + "\n"
    return doc


def tidy(text):
    """Trim blank lines and stray spaces, but leave code blocks exactly as they are."""
    out, ticks = [], None
    for line in text.split("\n"):
        m = re.match(r"\s*(`{3,})(.*)$", line)
        if ticks:
            if m and len(m[1]) >= len(ticks) and not m[2].strip():
                ticks = None
        elif m and "`" not in m[2]:
            ticks = m[1]
        else:
            line = line.rstrip() + ("  " if re.search(r"\S {2,}$", line) else "")
            if not line and out:
                if not out[-1]:
                    continue
                out[-1] = out[-1].rstrip()       # a hard break before a blank line does nothing
        out.append(line)
    return "\n".join(out)
