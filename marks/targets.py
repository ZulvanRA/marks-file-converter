"""Turn a file into something other than Markdown: a PDF, a Word file, an Excel workbook, or pictures.

Word, Excel and PowerPoint files are printed by the Office apps of this computer,
which keeps their layout. Without Office they are printed from their Markdown.
"""
import base64
import html as html_lib
import io
import re
import shutil
import tempfile
import threading
import uuid
from pathlib import Path

from . import converter, links
from .converter import CONVERTERS, MISSING, OLD_FORMATS, PICTURES, ConvertError
from .export import print_pdf, wrap
from .library import plain_markdown

WORD = (".docx", ".docm", ".doc", ".rtf", ".odt")
EXCEL = (".xlsx", ".xlsm", ".xls", ".xlsb", ".ods")
POWERPOINT = (".pptx", ".ppt", ".odp")
READABLE = {*CONVERTERS, *OLD_FORMATS}
CODE = (".json", ".xml", ".yaml", ".yml")
TARGETS = {
    "markdown": sorted(CONVERTERS),
    "pdf": sorted(READABLE - {".pdf"}),
    "word": sorted({*CONVERTERS, *WORD} - {".docx"}),
    "excel": sorted({*CONVERTERS, ".xlsb", ".ods"} - {".xlsx", ".xlsm", ".txt", ".log", *CODE}),
    "images": sorted(READABLE - {".png"}),
}
NAMES = {"pdf": "a PDF", "word": "a Word file", "excel": "an Excel file"}


def make(path, target, out, progress=lambda text: None, helper=lambda pid: None):
    """Write the result into the folder `out`; returns notes for the user."""
    path, out = Path(path), Path(out)
    suffix = path.suffix.lower()
    if suffix not in TARGETS[target]:
        raise ConvertError(f"Marks cannot turn {suffix or 'this'} files into {NAMES.get(target, target)}.")
    converter.check(path)
    out.mkdir(parents=True, exist_ok=True)
    try:
        if target == "excel":
            return to_excel(path, out / "result.xlsx", progress, helper)
        if target == "word":
            return to_word(path, out / "result.docx", progress, helper)
        if target == "pdf":
            return to_pdf(path, out / "result.pdf", progress, helper)
        return to_images(path, out, progress, helper)
    except (ConvertError, MemoryError):
        raise
    except PermissionError:
        raise ConvertError("The file could not be opened. Another program may be using it.")
    except Exception as e:
        raise ConvertError(f"The file could not be converted. ({type(e).__name__}: {e})") from e


def combine(parts, out, progress=lambda text: None, helper=lambda pid: None):
    """Put several files, in this order, into one PDF with a bookmark for each.

    `parts` is a list of (path, name for the user). Returns notes for the user.
    """
    import pymupdf
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    notes, marks, part = [], [], out / "part.pdf"
    with pymupdf.open() as whole:
        for n, (path, name) in enumerate(parts, 1):
            step = f"File {n} of {len(parts)}: " if len(parts) > 1 else ""
            progress(step + name)
            path = Path(path)
            try:
                if path.suffix.lower() == ".pdf":
                    converter.check(path)
                    source = path
                else:
                    part.unlink(missing_ok=True)
                    found = make(path, "pdf", out / "one", lambda text, step=step: progress(step + text), helper)
                    notes += [f"{name}: {note}" if len(parts) > 1 else note for note in found]
                    source = (out / "one" / "result.pdf").replace(part)
                with pymupdf.open(source) as pdf:
                    if pdf.needs_pass:
                        raise ConvertError(converter.LOCKED)
                    if not pdf.page_count:
                        raise ConvertError("This PDF has no pages.")
                    first, deep, last = whole.page_count + 1, int(len(parts) > 1), int(len(parts) > 1)
                    if deep:
                        marks.append([1, Path(name).stem, first])
                    for level, title, page in pdf.get_toc():      # its own bookmarks, below its name
                        if page > 0:
                            last = min(level + deep, last + 1)
                            marks.append([last, title, page + first - 1])
                    whole.insert_pdf(pdf)
            except (ConvertError, MemoryError) as e:
                if isinstance(e, MemoryError) or len(parts) == 1:
                    raise
                raise ConvertError(f"{name}: {e}") from e
            except Exception as e:
                raise ConvertError(f"{name}: This file could not be read. It may be damaged.") from e
        if marks:
            whole.set_toc(marks)
        progress("Saving the PDF")
        whole.save(out / "result.pdf", garbage=3, deflate=True)
    part.unlink(missing_ok=True)
    shutil.rmtree(out / "one", ignore_errors=True)
    return notes


# ---- PDF

def to_pdf(path, target, progress, helper):
    suffix = path.suffix.lower()
    if suffix in PICTURES:
        target.write_bytes(pictures_to_pdf(path))
        return []
    if suffix == ".epub":
        import pymupdf
        with pymupdf.open(path) as book:
            book.layout(width=595, height=842, fontsize=12)
            target.write_bytes(book.convert_to_pdf())
        return []
    notes = []
    for types, name, run in ((WORD, "Word", word), (EXCEL, "Excel", excel_pdf), (POWERPOINT, "PowerPoint", powerpoint)):
        if suffix in types:
            progress(f"Opening in Microsoft {name}")
            problem, notes = with_office(name, run, path, target, helper)
            if not problem:
                return notes
            if suffix in OLD_FORMATS:
                raise ConvertError(f"Microsoft {name} could not open this file. {problem}")
            notes = [f"Made without Microsoft {name}, so the layout is simpler than in the original."]
    progress("Making the PDF")
    if suffix in (".html", ".htm", ".xhtml"):
        print_pdf(safe_html(converter.decode(path.read_bytes(), converter.Document("files"))), target)
        return notes
    if suffix in (".txt", ".log"):
        text = converter.decode(path.read_bytes(), converter.Document("files"))
        print_pdf(wrap(path.stem, f"<pre>{html_lib.escape(text)}</pre>"), target)
        return notes
    doc = converter.convert(path, "files", progress)
    print_pdf(wrap(path.stem, markdown_to_html(doc)), target)
    return notes + doc.warnings


def html_of(doc):
    """The Markdown of a converted document as a page to go through."""
    from markdown_it import MarkdownIt
    return clean(MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"]).render(doc.markdown))


def markdown_to_html(doc):
    body = html_of(doc)
    for picture in body.find_all("img"):
        data = doc.images.get(str(picture.get("src", "")).removeprefix("files/"))
        if data is None:
            doc.warn(MISSING)
            picture.decompose()
        else:
            kind = {"jpg": "jpeg", "svg": "svg+xml"}.get(picture["src"].rsplit(".", 1)[-1].lower(), picture["src"].rsplit(".", 1)[-1].lower())
            picture["src"] = f"data:image/{kind};base64,{base64.b64encode(data).decode()}"
    return str(body)


def clean(html):
    """Without anything that runs, loads or redirects."""
    from bs4 import BeautifulSoup
    from bs4.element import PreformattedString
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "iframe", "frame", "object", "embed", "meta", "base", "link", "form", "noscript", "template"]):
        tag.unwrap() if tag.name == "form" else tag.decompose()
    for text in soup.find_all(string=lambda t: isinstance(t, PreformattedString)):       # comments and the like
        text.extract()
    for style in soup("style"):                   # a browser reads tags in it when it stands in a drawing
        if style.find_parent(["svg", "math"]):
            style.decompose()
        elif "<" in style.get_text():
            style.string = re.sub(r"<(?=[a-z/!?])", "", style.get_text(), flags=re.I)
    for tag in soup.find_all(True):
        for name in [n for n in tag.attrs if n.lower().startswith("on")]:
            del tag[name]
    return soup


def safe_html(html):
    """The policy counts only in a head that comes before everything else."""
    soup = clean(html)
    head, page = soup.new_tag("head"), soup.html or soup.new_tag("html")
    for old in soup("head"):
        head.extend([part.extract() for part in list(old.children)])
        old.extract()
    page.insert(0, head)
    head.insert(0, soup.new_tag("meta", attrs={
        "http-equiv": "Content-Security-Policy", "content": "default-src 'none'; img-src data:; style-src 'unsafe-inline'"}))
    head.insert(0, soup.new_tag("meta", attrs={"charset": "utf-8"}))
    return "<!doctype html>" + str(page)


def pictures_to_pdf(path):
    """One page per picture, not larger than A4."""
    import pymupdf
    from PIL import Image, ImageOps, ImageSequence
    with Image.open(path) as image, pymupdf.open() as pdf:
        plain = image.format == "JPEG" and image.mode in ("RGB", "L") and image.getexif().get(274, 1) == 1
        for frame in [image] if plain else ImageSequence.Iterator(image):
            if plain:
                size, data = image.size, Path(path).read_bytes()        # the photo itself, without loss
            else:
                frame = ImageOps.exif_transpose(frame).convert("RGBA")
                flat = Image.new("RGB", frame.size, "white")
                flat.paste(frame, mask=frame.getchannel("A"))
                buffer = io.BytesIO()
                flat.save(buffer, "PNG")
                size, data = flat.size, buffer.getvalue()
            scale = min(0.75, 842 / max(size), 595 / min(size))
            page = pdf.new_page(width=max(size[0] * scale, 8), height=max(size[1] * scale, 8))
            page.insert_image(page.rect, stream=data)
        return pdf.tobytes(deflate=True)


# ---- Microsoft Office

def with_office(name, run, path, target, helper):
    """Returns what went wrong, or None, and notes for the user."""
    import pythoncom
    pythoncom.CoInitialize()
    try:
        with tempfile.TemporaryDirectory(dir=target.parent, ignore_cleanup_errors=True) as folder:
            file, cut = links.without_links(path, Path(folder))
            run(str(file), str(target), helper)
        return (None if target.is_file() and target.stat().st_size else "It made no file."), [links.NOTE] * cut
    except pythoncom.com_error as e:
        target.unlink(missing_ok=True)
        return (e.excepinfo and e.excepinfo[2]) or "It may not be installed.", []
    finally:
        pythoncom.CoUninitialize()


def start(name):
    from win32com.client import DispatchEx
    app = DispatchEx(f"{name}.Application")
    app.AutomationSecurity = 3                   # never run macros
    return app


def process_of(window):
    import win32process
    return win32process.GetWindowThreadProcessId(window)[1]


def word(path, target, helper, save=lambda doc, target: doc.ExportAsFixedFormat(target, 17)):
    import win32gui
    done = threading.Event()
    app = start("Word")
    try:
        app.DisplayAlerts = 0
        # Word does not tell its window, so give it a title to look for. The
        # process is needed to end this Word, and no other, when the user stops.
        app.Caption = title = uuid.uuid4().hex
        found = []
        win32gui.EnumWindows(lambda h, _: found.append(h) if title in win32gui.GetWindowText(h) else None, None)
        if found:
            helper(process_of(found[0]))
            threading.Thread(target=answer_no, args=(process_of(found[0]), done), daemon=True).start()
        # A wrong password makes a locked file fail instead of asking for one.
        doc = app.Documents.Open(path, False, True, False, "-", "-", False, "-", "-", 0, 0, False)
        save(doc, target)
        doc.Close(0)
    finally:
        done.set()
        app.Quit(0)
        helper(None)


def answer_no(process, done):
    """Word may ask whether to load what a file links to, although it was told not to
    ask anything, and it waits for that. Closing the question means no."""
    import win32con
    import win32gui

    def close(window, _):
        if win32gui.IsWindowVisible(window) and win32gui.GetClassName(window) in ("NUIDialog", "#32770") and process_of(window) == process:
            win32gui.PostMessage(window, win32con.WM_CLOSE, 0, 0)
    while not done.wait(0.3):
        try:
            win32gui.EnumWindows(close, None)
        except Exception:                        # a window that went away meanwhile
            continue


def word_resave(path, target, helper):
    word(path, target, helper, lambda doc, target: doc.SaveAs2(target, 16))


def open_workbook(app, path):
    app.DisplayAlerts = False
    app.AskToUpdateLinks = False
    app.EnableEvents = False
    return app.Workbooks.Open(path, 0, True, 5, "-", "-", True)


def excel_pdf(path, target, helper):
    app = start("Excel")
    try:
        helper(process_of(app.Hwnd))
        book = open_workbook(app, path)
        for sheet in book.Worksheets:
            try:                                 # wide sheets: all columns on one page
                sheet.PageSetup.Zoom = False
                sheet.PageSetup.FitToPagesWide = 1
                sheet.PageSetup.FitToPagesTall = False
                if sheet.UsedRange.Width > 520:
                    sheet.PageSetup.Orientation = 2
            except Exception:                    # needs a printer; the sheet prints as it is
                break
        book.ExportAsFixedFormat(0, target)
        book.Close(False)
    finally:
        app.Quit()
        helper(None)


def excel_resave(path, target, helper):
    app = start("Excel")
    try:
        helper(process_of(app.Hwnd))
        book = open_workbook(app, path)
        book.SaveAs(target, 51)
        book.Close(False)
    finally:
        app.Quit()
        helper(None)


def powerpoint(path, target, helper):
    """PowerPoint has one process, which may be the one the user works in. So it is
    never ended by force: it closes by itself when Marks lets go of it."""
    import pythoncom
    import win32com.client
    import win32event
    turn = win32event.CreateMutex(None, False, "Local\\MarksPowerPoint")     # a preview may use it as well
    win32event.WaitForSingleObject(turn, 120_000)
    try:
        _powerpoint(path, target, helper, pythoncom, win32com.client)
    finally:
        win32event.ReleaseMutex(turn)


def _powerpoint(path, target, helper, pythoncom, client):
    try:
        client.GetActiveObject("PowerPoint.Application")
        mine = False
    except pythoncom.com_error:
        mine = True
    app = client.DispatchEx("PowerPoint.Application")
    security = app.AutomationSecurity
    try:
        app.AutomationSecurity = 3
        show = app.Presentations.Open(path, True, False, False)
        show.SaveAs(target, 32)
        show.Close()
    finally:
        app.AutomationSecurity = security
        if mine and not app.Presentations.Count:
            app.Quit()


# ---- Word

def to_word(path, target, progress, helper):
    """An editable document. Word opens its own old types; everything else is
    written from its Markdown, which also holds the text of scans."""
    suffix = path.suffix.lower()
    if suffix in WORD:
        progress("Opening in Microsoft Word")
        problem, notes = with_office("Word", word_resave, path, target, helper)
        if not problem:
            return notes
        if suffix in OLD_FORMATS:
            raise ConvertError(f"Microsoft Word could not open this file. {problem}")
    from . import docx_writer
    doc = converter.convert(path, "files", progress)
    progress("Making the Word file")
    if suffix in (".txt", ".log"):               # plain text keeps its lines
        soup = clean("".join(f"<p>{html_lib.escape(line)}</p>" for line in converter.decode(path.read_bytes(), converter.Document("files")).splitlines()))
    else:
        soup = html_of(doc)
    notes = docx_writer.write(soup, {f"files/{name}": data for name, data in doc.images.items()}, target, path.stem)
    simple = ["The text can be edited, but the layout is simpler than in the original."] if suffix in (".pdf", ".pptx") else []
    return list(dict.fromkeys(simple + doc.warnings + notes))


# ---- Excel

NUMBER = re.compile(r"-?(0|[1-9]\d{0,14})(\.\d+)?")
RUPIAH = re.compile(r"(-?)\s*(?:rp|idr)\.?\s*(-?)(.+?)(?:,-+)?", re.I)
DOLLAR = re.compile(r"(-?)\s*(?:us)?\$\s*(-?)(.+)", re.I)
GROUPS = {".": re.compile(r"[1-9]\d{0,2}((?:\.\d{3})+)(,\d+)?"), ",": re.compile(r"[1-9]\d{0,2}((?:,\d{3})+)(\.\d+)?")}


def grouped(text):
    """What separates the thousands in a number like 1.250.000 or 1,250.75, if that is certain."""
    for mark, form in GROUPS.items():
        m = form.fullmatch(text.lstrip("-"))
        if m and (m[2] or len(m[1]) > 4):
            parts = text.lstrip("-").split(mark)
            address = mark == "." and len(parts) == 4 and not m[2] and all(int(p) < 256 for p in parts)
            return None if address else mark     # 192.168.100.200 is not a number
    return None


def value(text, thousands=None):
    """A number only where nobody can read it differently.

    007 and long card numbers stay text. So does 12.750: that is twelve and a
    bit in English and twelve thousand in Indonesian. `thousands` settles it: the
    separator that the rest of the column uses.
    """
    return number(text, thousands)[0]


def number(text, thousands=None):
    """(value, format for Excel). The format is None for plain numbers and text."""
    plain, sign, money = text, "", ""
    for form, mark, name in ((RUPIAH, ".", '"Rp"\\ '), (DOLLAR, ",", '"$"')):
        m = form.fullmatch(text)
        if m and re.fullmatch(r"\d[\d.,]*", m[3]) and not (m[1] and m[2]):
            plain, sign, money = m[3], m[1] or m[2], name
            thousands = grouped(plain) or mark
            if re.fullmatch(r"\d{1,3}[.,]\d{3}", plain) and mark not in plain:
                return text, None                # Rp 12,750 may be twelve or twelve thousand
    if not money:
        thousands = grouped(text) or thousands
        plain, sign = text.lstrip("-"), "-" if re.match(r"-[^-]", text) else ""
        if text.startswith("--"):
            return text, None
    decimal = {".": ",", ",": "."}.get(thousands)
    if thousands:
        m = GROUPS[thousands].fullmatch(plain)
        simple = re.fullmatch(rf"(0|[1-9]\d{{0,14}})(?:{re.escape(decimal)}\d+)?", plain)
        if (m or simple) and sum(c.isdigit() for c in plain) <= 15:
            digits = sign + plain.replace(thousands, "").replace(decimal, ".")
            places = len(digits.partition(".")[2])
            shape = (f"{money}#,##0" if m or money else "0") + ("." + "0" * places if places else "")
            return (float(digits) if places else int(digits)), shape if m or money else None
        return text, None
    if NUMBER.fullmatch(text) and not re.search(r"\.\d{3}$", text) and len(text) <= 16:
        return (float(text) if "." in text else int(text)), None
    return text, None


def separator(column):
    """The thousands separator of a column, if its clear numbers agree on one."""
    found = set()
    for text in column:
        rupiah = RUPIAH.fullmatch(text)
        amount = rupiah[3] if rupiah else text
        mark = grouped(amount) or ("." if rupiah and re.fullmatch(r"\d{1,3}\.\d{3}", amount) else None)
        if mark:
            found.add(mark)
        elif re.fullmatch(r"-?\d+\.(\d{1,2}|\d{4,})", text):       # 12.5: the dot is the decimal sign
            found.add(",")
    return found.pop() if len(found) == 1 else None


def to_excel(path, target, progress, helper):
    if path.suffix.lower() in (".xls", ".xlsb", ".ods"):
        progress("Opening in Microsoft Excel")
        problem, notes = with_office("Excel", excel_resave, path, target, helper)
        if not problem:
            return notes
        if path.suffix.lower() in OLD_FORMATS:
            raise ConvertError(f"Microsoft Excel could not open this file. {problem}")
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    doc = converter.convert(path, "files", progress)
    progress("Collecting the tables")
    book, notes, names, title = Workbook(), doc.warnings, set(), ""
    book.remove(book.active)
    soup = html_of(doc)
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "table"]):
        if tag.name != "table":
            title = tag.get_text(" ", strip=True)
            continue
        for br in tag.find_all("br"):
            br.replace_with("\n")
        rows = [[ILLEGAL_CHARACTERS_RE.sub("", c.get_text()).strip() for c in row.find_all(["th", "td"])] for row in tag.find_all("tr")]
        if not any(any(r) for r in rows):
            continue
        base = re.sub(r"[\[\]:*?/\\]", " ", title).strip(" '")[:27] or f"Table {len(names) + 1}"
        name, n = base, 1
        while name.lower() in names or name.lower() == "history":
            n += 1
            name = f"{base} {n}"
        names.add(name.lower())
        sheet = book.create_sheet(name)
        widths = {}
        marks = [separator([row[x] for row in rows if x < len(row)]) for x in range(max(map(len, rows)))]
        for y, row in enumerate(rows, 1):
            for x, text in enumerate(row, 1):
                if len(text) > 32767:
                    text, note = text[:32767], "Very long cells were cut, because Excel allows 32,767 characters."
                    notes.append(note) if note not in notes else None
                cell = sheet.cell(y, x)
                found, shape = number(text, marks[x - 1]) if text else (None, None)
                cell.value = found
                if shape:
                    cell.number_format = shape
                if isinstance(found, str):
                    cell.data_type = "s"         # text that starts with = is not a formula
                if y == 1:
                    cell.font = Font(bold=True)
                if "\n" in text:
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
                widths[x] = max(widths.get(x, 0), *(len(line) for line in text.split("\n")))
        for x, width in widths.items():
            sheet.column_dimensions[get_column_letter(x)].width = min(max(width + 2, 8), 60)
        sheet.freeze_panes = "A2"
    if not names:
        raise ConvertError("No tables were found in this file, so there is nothing to put in Excel.")
    book.save(target)
    return notes


# ---- pictures

def to_images(path, out, progress, helper):
    import pymupdf
    size = 0

    def check_count(count):
        if count > converter.MOST_PAGES:
            raise ConvertError(f"This file has {count:,} pages. Marks makes pictures of up to {converter.MOST_PAGES:,} pages.")

    def save(picture, n):
        nonlocal size
        picture.save(out / f"{n}.png")
        size += (out / f"{n}.png").stat().st_size
        if size > converter.MOST_PICTURES:
            raise ConvertError(f"The pictures of this file would need more than {converter.MOST_PICTURES >> 30} GB.")

    if path.suffix.lower() in PICTURES:
        from PIL import Image, ImageOps, ImageSequence
        with Image.open(path) as image:
            for n, frame in enumerate(ImageSequence.Iterator(image), 1):
                check_count(n)
                frame = ImageOps.exif_transpose(frame)
                save(frame if frame.mode in ("RGB", "RGBA", "L", "LA", "P") else frame.convert("RGB"), n)
        return []
    source, notes = path, []
    if path.suffix.lower() != ".pdf":
        source = out / "pages.pdf"
        notes = to_pdf(path, source, progress, helper)
    try:
        with pymupdf.open(source) as pdf:
            if pdf.needs_pass:
                raise ConvertError(converter.LOCKED)
            if not pdf.page_count:
                raise ConvertError("This PDF has no pages.")
            check_count(pdf.page_count)
            for n, page in enumerate(pdf, 1):
                progress(f"Drawing page {n} of {pdf.page_count}")
                save(page.get_pixmap(dpi=converter.fit_dpi(page, 200, 4000), alpha=False), n)
    finally:
        if source != path:
            source.unlink(missing_ok=True)
    return notes
