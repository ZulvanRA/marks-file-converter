"""Office loads what a document links to, such as a picture on a website. The sender
could then see that the file was opened. So Office gets a copy without those addresses.
"""
import re
import shutil
import zipfile

from .converter import ConvertError, check_size

NOTE = "Pictures and data that are linked from elsewhere were not loaded."
NOWHERE = "none"
OPEN_XML = (".docx", ".docm", ".pptx", ".xlsx", ".xlsm", ".xlsb")
OPEN_DOCUMENT = (".odt", ".ods", ".odp")
# Links that Office does not follow by itself: the user clicks them, or updating is switched off (Excel).
HARMLESS = re.compile(r"/(hyperlink|externalLink(Path)?|xlPathMissing|xlExternalLinkPath/\w+)$")
LOADS = re.compile(rb"(?:INCLUDEPICTURE|INCLUDETEXT|INCLUDE|IMPORT|LINK|DDE|DDEAUTO|DATABASE)\b", re.I)
# In .doc: a field that loads something, and the start of its address.
FIELD = re.compile(r"((?:INCLUDEPICTURE|INCLUDETEXT|(?<!HYPER)LINK\s+\S+)\s+\"?)((?:https?|ftp|file)(?=:)|\\{2,})", re.I)
# In .rtf: the group with such a field, whose last result stays, or with a template.
# A drawing names its picture in a property.
GROUP = re.compile(rb"\{\s*(?:\\\*\s*)?\\(?:fldinst\b[^\w\\]*(?:\\[a-z]+-?\d*|[{\s])*(?:INCLUDEPICTURE|INCLUDETEXT|LINK|DDE|DDEAUTO)\b|template\b|sp\s*\{\s*\\sn\s+pibName\b)", re.I)
# In .doc: the property of a drawing that names its picture, with the length of the name, and an address.
PICTURE = re.compile(rb"\x05\xc1(..\0\0)", re.S)
TEXTS = b"\xff\xff\x12\0\0\0"          # how that list begins
ADDRESS = re.compile(rb"(?:h\0t\0t\0p\0(?:s\0)?|f\0t\0p\0|f\0i\0l\0e\0)(?=:\0)|(?:\\\0){2}", re.I)


def kind_of(path):
    """Office looks at the content of a file, not at its name, so this does too."""
    with open(path, "rb") as file:
        head = file.read(8)
    if head.startswith(b"PK"):
        with zipfile.ZipFile(path) as file:
            names = {n.lower() for n in file.namelist()}
        return "document" if "content.xml" in names and "[content_types].xml" not in names else "xml"
    if head.startswith(b"{\\rt"):
        return "rtf"
    if head == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" or head[:2] in (b"\xdb\xa5", b"\x31\xbe") or head[:1] == b"\x09" and head[1:2] in b"\0\2\4":
        return "old"


def without_links(path, folder):
    """(the file for Office, whether links were taken out). A copy is made in `folder`."""
    suffix, copy = path.suffix.lower(), folder / f"plain{path.suffix.lower()}"
    kind = kind_of(path)
    if not kind or suffix in OPEN_DOCUMENT and kind != "document":
        # A web page named .doc, for example. Office would open it and load what it links to.
        raise ConvertError(f"This is not a real {suffix} file. It may be damaged, or renamed from another type.")
    if kind in ("xml", "document"):
        check_size(path)
        changed = {}
        with zipfile.ZipFile(path) as file:
            for name in file.namelist():
                low = name.lower()
                if kind == "document":
                    steps = [open_document] if low.endswith(("content.xml", "styles.xml")) else []
                else:
                    steps = [relationships] if low.endswith(".rels") else [fields, connections] if low.endswith(".xml") else []
                data = new = file.read(name) if steps else None
                for clean in steps:
                    new = clean(new) or new
                if new is not data:
                    changed[name] = new
            if changed:
                with zipfile.ZipFile(copy, "w", zipfile.ZIP_DEFLATED) as out:
                    for item in file.infolist():
                        with file.open(item) as source, out.open(item.filename, "w", force_zip64=True) as target:
                            target.write(changed[item.filename]) if item.filename in changed else shutil.copyfileobj(source, target, 1 << 20)
    else:
        data = path.read_bytes()
        changed = rich_text(data) if kind == "rtf" else old_word(data)
        if changed != data:
            copy.write_bytes(changed)
    return (copy, True) if copy.is_file() else (path, False)


def parse(data):
    from lxml import etree
    try:
        return etree.fromstring(data, etree.XMLParser(resolve_entities=False, huge_tree=True, no_network=True))
    except etree.XMLSyntaxError as e:
        raise ConvertError("This file is damaged.") from e


def lacks(word, data):
    """Whether `word` is certainly not in an XML part. In other encodings than UTF-8 only parsing can tell."""
    head = data[:200].removeprefix(b"\xef\xbb\xbf")
    code = re.search(rb"""encoding\s*=\s*["']([^"']*)""", head)
    return word not in data and head.startswith(b"<") and b"\0" not in head and (not code or code[1].lower() in (b"utf-8", b"us-ascii", b"ascii"))


def written(root):
    from lxml import etree
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def relationships(data):
    """The list of what a part links to, or None if nothing changes."""
    root, changed = parse(data), False
    for link in root.iter("*"):
        if (link.get("TargetMode") or "").strip().lower() == "external" and not HARMLESS.search(link.get("Type", "")):
            link.set("Target", NOWHERE)
            changed = True
    return written(root) if changed else None


def fields(data):
    """Word asks whether it may update such a field, and waits. Its last result stays as plain content."""
    if lacks(b"instr", data):
        return None
    root, space = parse(data), "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    open_, gone = [], []                          # fields may stand inside each other
    for tag in list(root.iter(space + "fldChar", space + "instrText", space + "t", space + "fldSimple")):
        kind = tag.get(space + "fldCharType")
        if tag.tag == space + "fldSimple":
            if LOADS.match(tag.get(space + "instr", "").strip().encode()):
                gone.append(tag)
        elif kind == "begin":
            open_.append({"code": "", "tags": [tag], "coding": True})
        elif open_ and kind == "separate":
            open_[-1]["coding"] = False
            open_[-1]["tags"].append(tag)
        elif open_ and kind == "end":
            field = open_.pop()
            if LOADS.match(field["code"].strip().encode()):
                gone += [*field["tags"], tag]
        elif open_ and open_[-1]["coding"]:
            open_[-1]["code"] += tag.text or ""
            open_[-1]["tags"].append(tag)
    for tag in gone:
        parent, at = tag.getparent(), tag.getparent().index(tag)
        if tag.tag == space + "fldSimple":
            parent[at:at + 1] = list(tag)
        else:
            parent.remove(tag)
    return written(root) if gone else None


def connections(data):
    """Where a workbook gets its data from. The cells keep what was loaded last."""
    if lacks(b"connection", data):
        return None
    root, changed = parse(data), False
    if root.tag.rsplit("}", 1)[-1] != "connections":
        return None
    for tag in root.iter("*"):
        for key in ("url", "connection", "sourceFile", "odcFile", "refreshOnLoad", "interval", "background"):
            if tag.get(key):
                tag.set(key, "0" if key in ("refreshOnLoad", "interval", "background") else NOWHERE)
                changed = True
    return written(root) if changed else None


def open_document(data):
    root, changed, address = parse(data), False, "{http://www.w3.org/1999/xlink}href"
    for tag in root.iter("*"):
        link = tag.get(address)
        if link and not tag.tag.endswith("}a") and re.match(r"[a-z][a-z0-9+.-]*:|/|\\|\.\./", link, re.I):
            tag.set(address, NOWHERE)
            changed = True
    return written(root) if changed else None


def old_word(data):
    """The old types keep everything at fixed places, so an address is broken without changing its length."""
    text = FIELD.sub(broken, data.decode("latin-1")).encode("latin-1")
    for start in (0, 1):                          # the same in letters of two bytes
        end = start + (len(text) - start) // 2 * 2
        wide = text[start:end].decode("utf-16-le", "surrogatepass")
        text = text[:start] + FIELD.sub(broken, wide).encode("utf-16-le", "surrogatepass") + text[end:]
    text = without_template(text)
    for m in PICTURE.finditer(text):
        size = int.from_bytes(m[1], "little")
        for address in ADDRESS.finditer(text, m.end(), min(m.end() + 1000, len(text))):
            if text[address.start() + size - 2:address.start() + size] == b"\0\0":
                text = text[:address.start()] + b"x\0" * (len(address[0]) // 2) + text[address.end():]
                break
    return text


def without_template(text):
    """A .doc has a list of 18 names; the second one is the address of its template."""
    at = text.find(TEXTS)
    while at >= 0:
        first = at + len(TEXTS)
        start = first + 2 + 2 * int.from_bytes(text[first:first + 2], "little")
        size = 2 * int.from_bytes(text[start:start + 2], "little")
        name = text[start + 2:start + 2 + size]
        if len(name) == size and ADDRESS.match(name):
            text = text[:start + 2] + b"x\0" * (size // 2) + text[start + 2 + size:]
        at = text.find(TEXTS, first)
    return text


def rich_text(data):
    out, at = [], 0
    for m in GROUP.finditer(data):
        if m.start() < at:
            continue
        depth, end = 0, m.start()
        while end < len(data):                    # up to the brace that closes the group
            c = data[end:end + 1]
            depth += (c == b"{") - (c == b"}")
            end += 2 if c == b"\\" else 1
            if not depth:
                break
        out += [data[at:m.start()], b"{}"]          # keeps the words around it apart
        at = end
    return b"".join([*out, data[at:]])


def broken(m):
    return m[1] + "x" * len(m[2])
