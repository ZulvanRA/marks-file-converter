"""Write a converted document as a Word file that can be edited: real headings,
lists, tables, links and pictures instead of a copy of the page."""
import io
import re

from bs4 import Comment, NavigableString
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor
from docx.table import _Cell
from docx.text.run import Run

from .converter import MISSING, MOST_CELLS

BLOCKS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "pre", "blockquote", "table", "hr", "div", "section", "article",
          "header", "footer", "main", "figure", "figcaption", "dl", "dt", "dd", "details", "summary", "center", "address", "aside", "nav"}
SKIP = {"head", "style", "title", "script", "template"}
MARKS = {"strong": "bold", "b": "bold", "em": "italic", "i": "italic", "del": "strike", "s": "strike", "u": "underline",
         "sub": "subscript", "sup": "superscript", "code": "code", "kbd": "code"}
ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
WIDE = 8                                         # tables with this many columns need a page on its side


def write(soup, images, target, title):
    """`soup` is clean HTML; `images` holds the pictures by their src. Returns notes for the user."""
    return Writer(soup, images, title).save(target)


class Writer:
    def __init__(self, soup, images, title):
        self.doc, self.images, self.notes = Document(), images, []
        section = self.doc.sections[0]
        section.page_width, section.page_height = Cm(21), Cm(29.7)
        if any(sum(int_of(c.get("colspan")) for c in row.find_all(["th", "td"], recursive=False)) >= WIDE for row in soup.find_all("tr")):
            section.orientation = WD_ORIENT.LANDSCAPE
            section.page_width, section.page_height = section.page_height, section.page_width
        section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Cm(2.2)
        self.width = section.page_width - section.left_margin - section.right_margin
        self.height = section.page_height - section.top_margin - section.bottom_margin - Cm(1.5)
        self.doc.styles["Normal"].font.name = "Calibri"
        self.doc.styles["Normal"].font.size = Pt(11)
        about = self.doc.core_properties
        about.title, about.author, about.comments = ILLEGAL.sub("", title)[:255], "", ""
        self.blocks(soup.body or soup, self.doc)

    def save(self, target):
        self.doc.save(str(target))
        return self.notes

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)

    # ---- blocks

    def blocks(self, node, place, style=None, depth=0):
        """Everything in `node`. Text that has no block of its own gets a paragraph."""
        loose = []

        def flush():
            if any(not isinstance(n, NavigableString) or n.strip() for n in loose):
                self.paragraph(loose, place, style)
            loose.clear()

        for child in list(node.children):
            if isinstance(child, NavigableString):
                if type(child) is NavigableString:
                    loose.append(child)
            elif child.name in SKIP:
                continue
            elif child.name in BLOCKS or child.find(list(BLOCKS)):
                flush()
                self.block(child, place, style, depth)
            else:
                loose.append(child)
        flush()

    def block(self, node, place, style, depth):
        name = node.name
        if re.fullmatch("h[1-6]", name):
            self.paragraph(node.children, place, f"Heading {name[1]}")
        elif name == "p" and not node.find(list(BLOCKS)):
            self.paragraph(node.children, place, style)
        elif name in ("ul", "ol"):
            self.list(node, place, depth)
        elif name == "pre":
            paragraph = place.add_paragraph()
            paragraph.paragraph_format.left_indent = Cm(0.5)
            self.text(paragraph, node.get_text().rstrip("\n"), {"code"}, keep=True)
        elif name == "table":
            self.table(node, place)
        elif name == "hr":
            border(place.add_paragraph())
        else:
            self.blocks(node, place, "Quote" if name == "blockquote" else style, depth)

    def list(self, node, place, depth):
        kind = "List Number" if node.name == "ol" else "List Bullet"
        style = kind if depth == 0 else f"{kind} {min(depth, 2) + 1}"
        number = self.numbering(style, int_of(node.get("start"))) if node.name == "ol" else None
        for item in node.find_all("li", recursive=False):
            before = len(place.paragraphs) if number else 0
            inner = [c for c in item.children if getattr(c, "name", None) not in ("ul", "ol")]
            simple = not any(getattr(c, "name", None) in BLOCKS - {"p"} for c in inner)
            if simple:
                parts = []
                for c in inner:                  # the paragraphs of one item stay one item
                    if getattr(c, "name", None) == "p":
                        parts += [*(["\n"] if any(str(p).strip() for p in parts) else []), *c.children]
                    else:
                        parts.append(c)
                paragraph = self.paragraph(parts, place, style, empty=True)
                if number:
                    restart(paragraph, number)
                for c in item.find_all(["ul", "ol"], recursive=False):
                    self.list(c, place, depth + 1)
            else:
                self.blocks(item, place, style, depth + 1)
                if number:
                    for paragraph in place.paragraphs[before:]:
                        if paragraph.style.name == style:
                            restart(paragraph, number)
                            break

    def numbering(self, style, start):
        """A list of its own, so that every list begins at its own number."""
        numbering = self.doc.part.numbering_part.element
        own = self.doc.styles[style].element.pPr.numPr.numId.val
        abstract = next(n for n in numbering.num_lst if n.numId == own).abstractNumId.val
        num = numbering.add_num(abstract)
        num.add_lvlOverride(ilvl=0).add_startOverride(start)
        return num.numId

    def table(self, node, place):
        rows = [r for r in node.find_all("tr") if r.find_parent("table") is node]
        taken, cells, columns = set(), [], 0
        for y, row in enumerate(rows):           # where each cell is, with merged cells in mind
            x = 0
            for cell in row.find_all(["th", "td"], recursive=False):
                while (y, x) in taken:
                    x += 1
                wide = min(int_of(cell.get("colspan")), 60)
                tall = min(int_of(cell.get("rowspan")), len(rows) - y)
                if len(taken) + wide * tall > MOST_CELLS:
                    wide = tall = 1
                taken.update((y + b, x + a) for a in range(wide) for b in range(tall))
                cells.append((y, x, tall, wide, cell))
                x += wide
                columns = max(columns, x)
        if not cells:
            return
        if columns > 63:
            self.note("A table has more than 63 columns, which Word does not allow. The other columns were left out.")
            columns = 63
        table = place.add_table(len(rows), columns)
        table.style = "Table Grid"
        grid = [row.tc_lst for row in table._tbl.tr_lst]       # table.cell() is very slow in long tables
        for y, x, tall, wide, source in cells:
            if x >= columns:
                continue
            cell = _Cell(grid[y][x], table)
            if source.find(list(BLOCKS)):
                self.blocks(source, cell)
                if len(cell.paragraphs) > 1 and not cell.paragraphs[0].text and not cell.paragraphs[0]._p.findall(".//" + qn("w:drawing")):
                    cell._tc.remove(cell.paragraphs[0]._p)
                if cell._tc[-1].tag != qn("w:p"):
                    cell.add_paragraph()
            else:
                self.inline(cell.paragraphs[0], source.children, {"bold"} if source.name == "th" else set(), Cm(5))
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(2)
        for y, x, tall, wide, source in cells:
            if (tall > 1 or wide > 1) and x < columns:
                try:
                    table.cell(y, x).merge(table.cell(y + tall - 1, min(x + wide, columns) - 1))
                except Exception:                # cells that overlap stay apart
                    self.note("Some merged cells of a table were kept apart.")
        if rows[0].find("th"):                   # repeats at the top of every page
            header = OxmlElement("w:tblHeader")
            table._tbl.tr_lst[0].get_or_add_trPr().append(header)
        if place is self.doc:
            place.add_paragraph().paragraph_format.space_after = Pt(4)

    # ---- text

    def paragraph(self, nodes, place, style=None, empty=False):
        paragraph = place.add_paragraph(style=style)
        self.inline(paragraph, nodes, set(), self.width)
        texts = paragraph._p.findall(".//" + qn("w:t"))
        if texts and texts[-1].text:
            texts[-1].text = texts[-1].text.rstrip()
        if not empty and not len(paragraph._p.findall(".//" + qn("w:r"))):
            paragraph._p.getparent().remove(paragraph._p)
        return paragraph

    def inline(self, paragraph, nodes, marks, width, parent=None):
        for node in nodes:
            if isinstance(node, Comment):
                continue
            if isinstance(node, str):
                self.text(paragraph, "\n" if node == "\n" and not isinstance(node, NavigableString) else re.sub(r"\s+", " ", node),
                          marks, parent=parent)
            elif node.name in SKIP:
                continue
            elif node.name == "br":
                self.run(paragraph, parent).add_break()
            elif node.name == "img":
                self.picture(paragraph, node, width, parent)
            elif node.name == "a" and re.match(r"(https?://|mailto:)", node.get("href") or "", re.I) and parent is None:
                link = OxmlElement("w:hyperlink")
                link.set(qn("r:id"), self.doc.part.relate_to(ILLEGAL.sub("", node["href"]), RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
                paragraph._p.append(link)
                self.inline(paragraph, node.children, marks | {"link"}, width, link)
            else:
                self.inline(paragraph, node.children, marks | ({MARKS[node.name]} if node.name in MARKS else set()), width, parent)

    def run(self, paragraph, parent):
        if parent is None:
            return paragraph.add_run()
        element = OxmlElement("w:r")
        parent.append(element)
        return Run(element, paragraph)

    def text(self, paragraph, text, marks, keep=False, parent=None):
        text = ILLEGAL.sub("", text)
        if not keep and text.startswith(" "):    # one space between words, and none at the start of a line
            last = None
            for last in paragraph._p.iter(qn("w:t"), qn("w:br"), qn("w:drawing")):
                pass
            if last is None or last.tag == qn("w:br") or (last.text or "").endswith(" "):
                text = text.lstrip()
        if not text:
            return
        run = self.run(paragraph, parent)
        run.text = text
        for mark in marks:
            if mark == "code":
                run.font.name, run.font.size = "Consolas", Pt(9.5)
            elif mark == "link":
                run.font.color.rgb, run.font.underline = RGBColor(0x05, 0x63, 0xC1), True
            else:
                setattr(run.font, mark, True)

    def picture(self, paragraph, node, width, parent):
        from PIL import Image
        data = self.images.get(str(node.get("src", "")))
        if data is None:
            return self.note(MISSING)
        try:
            with Image.open(io.BytesIO(data)) as image:
                size, kind = image.size, image.format
                if kind not in ("PNG", "JPEG", "GIF", "BMP", "TIFF"):
                    buffer = io.BytesIO()
                    image.convert("RGBA").save(buffer, "PNG")
                    data = buffer.getvalue()
            natural = Emu(size[0] * 9525)        # 96 pixels to the inch
            shown = min(natural, width, int(self.height * size[0] / size[1]))
            self.run(paragraph, parent).add_picture(io.BytesIO(data), width=Emu(max(int(shown), 9525)))
        except Exception:
            self.note("Some pictures could not be placed in the Word file.")


def int_of(text):
    try:
        return max(int(text), 1)
    except (TypeError, ValueError):
        return 1


def restart(paragraph, number):
    properties = paragraph._p.get_or_add_pPr().get_or_add_numPr()
    properties.get_or_add_ilvl().val = 0
    properties.get_or_add_numId().val = number


def border(paragraph):
    line = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, value in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", "BFC5CE")):
        bottom.set(qn(f"w:{key}"), value)
    line.append(bottom)
    paragraph._p.get_or_add_pPr().append(line)
