"""Office loads what a document links to, such as a picture on a website. The sender
could then see that the file was opened. So Office gets a copy without those addresses.
"""
import re
import shutil
import zipfile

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
GROUP = re.compile(rb"\{\s*(?:\\\*\s*)?\\(?:fldinst\b[^\w\\]*(?:\\[a-z]+-?\d* ?|[{\s])*(?:INCLUDEPICTURE|INCLUDETEXT|LINK|DDE|DDEAUTO)\b|template\b)", re.I)
# In .doc: the property of a drawing that names its picture, with the length of the name, and an address.
PICTURE = re.compile(rb"\x05\xc1(..\0\0)", re.S)
ADDRESS = re.compile(rb"(?:h\0t\0t\0p\0(?:s\0)?|f\0t\0p\0|f\0i\0l\0e\0)(?=:\0)|(?:\\\0){2}", re.I)


def without_links(path, folder):
    """(the file for Office, whether links were taken out). A copy is made in `folder`."""
    suffix, copy = path.suffix.lower(), folder / f"plain{path.suffix.lower()}"
    if suffix in (*OPEN_XML, *OPEN_DOCUMENT):
        changed = {}
        with zipfile.ZipFile(path) as file:
            for name in file.namelist():
                if suffix in OPEN_DOCUMENT:
                    clean = open_document if name.endswith(("content.xml", "styles.xml")) else None
                else:
                    clean = relationships if name.endswith(".rels") else fields if re.fullmatch(r"word/[^/]+\.xml", name) else None
                new = clean and clean(file.read(name))
                if new:
                    changed[name] = new
            if changed:
                with zipfile.ZipFile(copy, "w", zipfile.ZIP_DEFLATED) as out:
                    for item in file.infolist():
                        with file.open(item) as source, out.open(item.filename, "w", force_zip64=True) as target:
                            target.write(changed[item.filename]) if item.filename in changed else shutil.copyfileobj(source, target, 1 << 20)
    elif suffix in (".doc", ".rtf"):
        data = path.read_bytes()
        changed = rich_text(data) if suffix == ".rtf" else old_word(data)
        if changed != data:
            copy.write_bytes(changed)
    return (copy, True) if copy.is_file() else (path, False)


def parse(data):
    from lxml import etree
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, huge_tree=True, no_network=True))


def written(root):
    from lxml import etree
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def relationships(data):
    """The list of what a part links to, or None if nothing changes."""
    if b"External" not in data:
        return None
    root, changed = parse(data), False
    for link in root:
        if link.get("TargetMode") == "External" and not HARMLESS.search(link.get("Type", "")):
            link.set("Target", NOWHERE)
            changed = True
    return written(root) if changed else None


def fields(data):
    """Word asks whether it may update such a field, and waits. Its last result stays as plain content."""
    if b"instr" not in data:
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
    for m in PICTURE.finditer(text):
        size = int.from_bytes(m[1], "little")
        for address in ADDRESS.finditer(text, m.end(), min(m.end() + 1000, len(text))):
            if text[address.start() + size - 2:address.start() + size] == b"\0\0":
                text = text[:address.start()] + b"x\0" * (len(address[0]) // 2) + text[address.end():]
                break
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
