"""The Library: an ordinary folder of Markdown files.

A Mark is NAME.md plus an optional NAME_files folder that holds its pictures, a
copy of the Original, and mark.json with everything else. Nothing is stored
elsewhere, so the user can move or copy a Library without Marks.

A Mark's id is its path inside the Library, written with forward slashes.
"""
import codecs
import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path
from urllib.parse import quote

from send2trash import send2trash

ASSETS = "marks-assets"           # the folder name converters write; replaced on saving
_PAGE = re.compile(r"^<!-- page (\d+) -->\n*", re.M)
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


class LibraryError(Exception):
    """A problem to show to the user as it is."""


class Conflict(LibraryError):
    """The Mark changed on disk since the user opened it."""


def clean_name(name):
    """A name that Windows accepts for a file or folder."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(name))
    name = re.sub(r"\s+", " ", name).strip(" .")[:120].strip(" .")
    if not name:
        raise LibraryError("Enter a name.")
    return name + "_" if name.split(".")[0].lower() in _RESERVED else name


def write_file(path, data):
    """Replace a file in one step, so a crash never leaves half of it."""
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    except OSError as e:
        temp.unlink(missing_ok=True)
        raise LibraryError(f"The file could not be saved: {e.strerror or e}") from e


def version_of(data):
    return hashlib.sha1(data).hexdigest()


def read_text(data):
    """The text of a Markdown file, also of an old one that is not UTF-8."""
    for bom, encoding in ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if data.startswith(bom):
            return data.decode(encoding, "replace")
    for encoding in ("utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")                 # every byte has a letter, so nothing is lost


def is_utf8(data):
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def searchable(text):
    """What a reader sees: without the addresses of links and pictures, and without tags."""
    return re.sub(r"\]\((?:[^)\]\n]|\](?!\())*\)|<[^<>\n]*>", lambda m: "]" if m[0][0] == "]" else " ", plain_markdown(text))


def plain_markdown(text):
    """Markdown without the page markers Marks uses to follow the Original."""
    return _PAGE.sub("", text)


def sound(meta):
    """What `mark.json` may hold. One broken file must not hide the whole Library."""
    kinds = {"original": str, "originalName": str, "sha256": str, "created": (int, float), "reviews": list}
    meta = meta if isinstance(meta, dict) else {}
    meta = {k: v for k, v in meta.items() if k not in kinds or isinstance(v, kinds[k]) and not isinstance(v, bool)}
    if "reviews" in meta:
        meta["reviews"] = [r for r in meta["reviews"] if isinstance(r, dict) and isinstance(r.get("message"), str)]
    return meta


def from_elsewhere(path):
    """Marks cannot know where a file came from. With this note, Office opens it in Protected View."""
    try:
        with open(f"{path}:Zone.Identifier", "w", encoding="ascii") as note:
            note.write("[ZoneTransfer]\r\nZoneId=3\r\n")
    except OSError:                               # drives of other systems have no place for it
        pass


class Library:
    def __init__(self, root, types=(), create=True):
        self.types = {t for t in types if t != ".md"}      # files listed next to the Marks
        self.root = Path(root).resolve()
        if create:
            self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._texts, self._metas, self._plain = {}, {}, {}

    @property
    def present(self):
        """False while the folder is away, such as on a drive that is not connected."""
        return self.root.is_dir()

    # ---- paths

    def _inside(self, relative):
        relative = str(relative or "").replace("\\", "/").strip("/")
        path = (self.root / relative).resolve()
        if path != self.root and self.root not in path.parents:
            raise LibraryError("That is outside the Library.")
        return path

    def folder(self, relative):
        path = self._inside(relative)
        if not path.is_dir():
            raise LibraryError("That folder no longer exists." if self.present else "Your Library folder cannot be found.")
        return path

    def make_folder(self, relative):
        """This folder, made now if it does not exist yet."""
        path = self._inside(relative)
        self.folder("")
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise LibraryError(f"The folder could not be made: {e.strerror or e}") from e
        return self.id(path) if path != self.root else ""

    def document(self, item):
        """Any document in the Library: a Mark, or a file such as a PDF."""
        path = self._inside(item)
        if path.suffix.lower() == ".md":
            return self.file(item)
        if not path.is_file() or path.suffix.lower() not in self.types:
            raise LibraryError("That document no longer exists.")
        return path

    def file(self, mark):
        path = self._inside(mark)
        if path.suffix.lower() != ".md" or not path.is_file():
            raise LibraryError("That document no longer exists.")
        return path

    def id(self, path):
        return path.relative_to(self.root).as_posix()

    @staticmethod
    def assets(path):
        return path.with_name(path.stem + "_files")

    def _free(self, folder, stem, own=None):
        """`stem`, numbered if another Mark in `folder` has it."""
        n, name = 1, stem
        while (folder / f"{name}.md") != own and (
                (folder / f"{name}.md").exists() or (folder / f"{name}_files").exists()):
            n += 1
            name = f"{stem} ({n})"
        return name

    # ---- reading

    def _text(self, path):
        stat = path.stat()
        key, stamp = str(path), (stat.st_mtime_ns, stat.st_size)
        if self._texts.get(key, (None,))[0] != stamp:
            data = path.read_bytes()
            text = read_text(data).replace("\r\n", "\n").replace("\r", "\n")
            self._texts[key] = (stamp, text, version_of(data))
        return self._texts[key][1:]

    def _meta(self, path):
        file = self.assets(path) / "mark.json"
        try:
            stamp = file.stat().st_mtime_ns
            if self._metas.get(str(file), (None,))[0] != stamp:
                meta = json.loads(file.read_text("utf-8"))
                self._metas[str(file)] = (stamp, sound(meta))
            return dict(self._metas[str(file)][1])
        except (OSError, ValueError):
            return {}

    def _save_meta(self, path, meta):
        folder = self.assets(path)
        folder.mkdir(exist_ok=True)
        write_file(folder / "mark.json", json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))
        self._metas.pop(str(folder / "mark.json"), None)

    def summary(self, path):
        meta = self._meta(path)
        original = meta.get("original") or ""
        return {
            "id": self.id(path), "name": path.stem, "folder": self.id(path.parent) if path.parent != self.root else "",
            "modified": path.stat().st_mtime, "created": meta.get("created"),
            "favorite": bool(meta.get("favorite")), "type": Path(original).suffix.lower().lstrip(".") or "md",
        }

    def file_summary(self, path):
        return {"id": self.id(path), "name": path.stem, "folder": self.id(path.parent) if path.parent != self.root else "",
                "modified": path.stat().st_mtime, "created": None, "favorite": False, "type": path.suffix.lower()[1:]}

    def _walk(self):
        """All (folder, [Mark files]), without hidden folders and picture folders."""
        for folder, files in self._walk_all():
            yield folder, [f for f in files if f.suffix.lower() == ".md"]

    def _walk_all(self):
        for base, folders, files in os.walk(self.root):
            stems = {f[:-3].lower() for f in files if f.lower().endswith(".md")}
            folders[:] = sorted((f for f in folders if not f.startswith(".")
                                 and not (f.lower().endswith("_files") and f[:-6].lower() in stems)), key=str.lower)
            yield Path(base), sorted((Path(base, f) for f in files if Path(f).suffix.lower() in {".md", *self.types} and not f.startswith("~$")),
                                     key=lambda p: p.name.lower())

    def listing(self):
        with self.lock:
            folders, marks = [], []
            for folder, files in self._walk_all():
                if folder != self.root:
                    folders.append(self.id(folder))
                for path in files:
                    try:
                        marks.append(self.summary(path) if path.suffix.lower() == ".md" else self.file_summary(path))
                    except OSError:              # removed while we were looking
                        continue
            return {"folders": folders, "marks": marks}

    def read(self, mark):
        with self.lock:
            path = self.file(mark)
            text, version = self._text(path)
            meta = self._meta(path)
            original = self.original(mark, missing_ok=True)
            return {**self.summary(path), "text": text, "version": version,
                    "notes": [r["message"] for r in meta.get("reviews", [])], "corrected": bool(meta.get("corrected")),
                    "backups": self.backups(mark), "original": original.name if original else None, "originalName": meta.get("originalName")}

    def original(self, mark, missing_ok=False):
        path = self.file(mark)
        name = self._meta(path).get("original")
        file = self.assets(path) / Path(name).name if name else None
        if file and file.is_file():
            return file
        if missing_ok:
            return None
        raise LibraryError("This document has no original in the Library.")

    def asset(self, relative):
        """A picture that belongs to a Mark."""
        path = self._inside(relative)
        if not path.parent.name.lower().endswith("_files") or not path.is_file():
            raise LibraryError("That picture no longer exists.")
        return path

    def find_original(self, digest):
        """The Mark that was made from a file with exactly this content, if any."""
        with self.lock:
            for _, files in self._walk():
                for path in files:
                    if self._meta(path).get("sha256") == digest:
                        return self.id(path)

    def documents(self):
        """The files that are not Marks, or None if the Library is away."""
        if not self.present:
            return None
        return [f for _, files in self._walk_all() for f in files if f.suffix.lower() != ".md"]

    def _words(self, path):
        text, version = self._text(path)
        if self._plain.get(str(path), (None,))[0] != version:
            self._plain[str(path)] = (version, searchable(text))
        return self._plain[str(path)][1]

    def search(self, query, limit=50, text_of=lambda path: ""):
        """Documents that hold all words of `query`. `text_of` gives the text of
        files that are not Markdown, or None if it is not known yet."""
        words = query.casefold().split()
        if not words:
            return []
        found = []
        with self.lock:
            for _, files in self._walk_all():
                for path in files:
                    mark = path.suffix.lower() == ".md"
                    try:
                        text = self._words(path) if mark else text_of(path) or ""
                    except OSError:
                        continue
                    low, name = text.casefold(), path.stem.casefold()
                    if not all(w in low or w in name for w in words):
                        continue
                    phrase = " ".join(words)
                    hits = low.count(phrase) or sum(low.count(w) for w in words)
                    score = 1000 * (phrase in name) + 100 * sum(w in name for w in words) + 50 * (phrase in low) + min(hits, 40)
                    at = low.find(phrase)
                    if at < 0:
                        at = min((i for i in (low.find(w) for w in words) if i >= 0), default=0)
                    found.append((score, {**(self.summary(path) if mark else self.file_summary(path)), "hits": hits, "snippet": snippet(text, at)}))
        found.sort(key=lambda f: (-f[0], f[1]["name"].lower()))
        return [f[1] for f in found[:limit]]

    # ---- changing

    def add(self, folder, name, markdown, images, reviews, original, original_name, digest):
        """Store the result of a Conversion as a new Mark and return its id."""
        with self.lock:
            parent = self.folder(folder)
            path = parent / f"{self._free(parent, clean_name(name))}.md"
            self._store(path, markdown, images, original)
            self._save_meta(path, {
                "created": time.time(), "original": f"original{original.suffix.lower()}",
                "originalName": original_name, "sha256": digest, "reviews": numbered(reviews)})
            return self.id(path)

    def _store(self, path, markdown, images, original=None):
        assets = self.assets(path)
        assets.mkdir(exist_ok=True)
        for name, data in images.items():
            write_file(assets / name, data)
        if original:
            kept = assets / f"original{original.suffix.lower()}"
            write_file(kept, original.read_bytes())
            from_elsewhere(kept)
            beside = original.with_name(original.name + ".pictures")      # of a Markdown file
            if beside.is_dir():
                shutil.copytree(beside, kept.with_name(kept.name + ".pictures"), dirs_exist_ok=True)
        write_file(path, relink(markdown, ASSETS, quote(assets.name)).encode("utf-8", "replace"))

    def replace(self, mark, markdown, images, reviews):
        """Store a repeated Conversion. The text it replaces is kept as a backup,
        and its pictures stay: a new picture never takes the name of another one."""
        with self.lock:
            path = self.file(mark)
            self._backup(path)
            names, kept = {}, {}
            for name, data in images.items():
                free, n = name, 1
                while (self.assets(path) / free).exists() and (self.assets(path) / free).read_bytes() != data:
                    n += 1
                    free = f"{Path(name).stem}-{n}{Path(name).suffix}"
                names[name], kept[free] = free, data
            markdown = re.sub(re.escape(ASSETS) + r"/([\w.-]+)", lambda m: f"{ASSETS}/{names.get(m[1], m[1])}", markdown)
            images = kept
            self._store(path, markdown, images)
            meta = self._meta(path)
            meta.update(reviews=numbered(reviews), corrected=False)
            self._save_meta(path, meta)
            return self.id(path)

    def _backup(self, path):
        assets = self.assets(path)
        assets.mkdir(exist_ok=True)
        stamp, n = time.strftime("%Y-%m-%d %H.%M.%S"), 1
        target = assets / f"backup {stamp}.md"
        while target.exists():
            n += 1
            target = assets / f"backup {stamp} ({n}).md"
        write_file(target, path.read_bytes())

    def backups(self, mark):
        """The earlier versions of a Mark, newest first."""
        found = []
        for file in self.assets(self.file(mark)).glob("backup *.md"):
            try:
                found.append({"name": file.name, "time": file.stat().st_mtime, "words": len(plain_markdown(read_text(file.read_bytes())).split())})
            except OSError:
                continue
        return sorted(found, key=lambda b: -b["time"])

    def restore(self, mark, name):
        """Bring an earlier version back. The present text becomes a backup itself."""
        with self.lock:
            path = self.file(mark)
            if name not in [b["name"] for b in self.backups(mark)]:
                raise LibraryError("That version no longer exists.")
            data = (self.assets(path) / name).read_bytes()
            self._backup(path)
            write_file(path, data)
            self._save_meta(path, {**self._meta(path), "corrected": True})

    def correct(self, mark, text, version):
        """Save a Correction, unless the file changed since it was opened."""
        with self.lock:
            path = self.file(mark)
            if self._text(path)[1] != version:
                raise Conflict("This document was changed outside Marks after you opened it.")
            data = text.replace("\r\n", "\n").encode("utf-8", "replace")
            if not is_utf8(path.read_bytes()):    # saved as UTF-8 from now on; the file as it was is kept
                self._backup(path)
            write_file(path, data)
            meta = self._meta(path)
            if meta and not meta.get("corrected"):
                self._save_meta(path, {**meta, "corrected": True})
            return version_of(data)

    def set_favorite(self, mark, value):
        with self.lock:
            path = self.file(mark)
            self._save_meta(path, {**self._meta(path), "favorite": bool(value)})

    def add_files(self, folder, name, files):
        """Store the results of a Conversion that are not Markdown. Returns the id
        of the file, or `folder:ID` for a set of pictures."""
        with self.lock:
            parent, stem = self.folder(folder), clean_name(name)
            if len(files) == 1:
                target = self._free_file(parent, stem, files[0].suffix)
                shutil.move(files[0], target)
                return self.id(target)
            target, n = parent / f"{stem} pages", 1
            while target.exists():
                n += 1
                target = parent / f"{stem} pages ({n})"
            target.mkdir()
            digits = len(str(len(files)))
            for i, file in enumerate(files, 1):
                shutil.move(file, target / f"Page {i:0{digits}}{file.suffix}")
            return "folder:" + self.id(target)

    @staticmethod
    def _free_file(folder, stem, suffix):
        n, target = 1, folder / f"{stem}{suffix}"
        while target.exists():
            n += 1
            target = folder / f"{stem} ({n}){suffix}"
        return target

    def _move_file(self, path, folder, name):
        parent = path.parent if folder is None else self.folder(folder)
        stem = path.stem if name is None else clean_name(name)
        target = parent / (stem + path.suffix)
        if str(target) == str(path):
            return self.id(path)
        if str(target).lower() != str(path).lower():
            target = self._free_file(parent, stem, path.suffix)
        try:
            path.rename(target)
        except OSError as e:
            raise LibraryError("The document could not be moved. Another program may be using it.") from e
        return self.id(target)

    def move(self, mark, folder=None, name=None):
        """Rename a document, move it to another folder, or both."""
        with self.lock:
            if Path(str(mark)).suffix.lower() != ".md":
                return self._move_file(self.document(mark), folder, name)
            path = self.file(mark)
            parent = path.parent if folder is None else self.folder(folder)
            stem = path.stem if name is None else clean_name(name)
            if str(parent / f"{stem}.md") == str(path):       # Path compares without case on Windows
                return self.id(path)
            same = str(parent / stem).lower() == str(path.with_suffix("")).lower()    # only the case changes
            if not same:
                stem = self._free(parent, stem)
            target = parent / f"{stem}.md"
            old, new = self.assets(path), self.assets(target)
            try:
                if old.is_dir():
                    old.rename(new)
                path.rename(target)
            except OSError as e:
                if new.is_dir() and not old.is_dir():
                    new.rename(old)
                raise LibraryError("The document could not be moved. Another program may be using it.") from e
            if old.name != new.name:
                for file in (target, *new.glob("backup *.md")):
                    data = file.read_bytes()
                    changed = relink(data.decode("latin-1"), quote(old.name), quote(new.name)).encode("latin-1")
                    if changed != data:
                        write_file(file, changed)
            return self.id(target)

    def create_folder(self, parent, name):
        with self.lock:
            path = self.folder(parent) / clean_name(name)
            if path.exists():
                raise LibraryError("A folder with this name already exists.")
            path.mkdir()
            return self.id(path)

    def rename_folder(self, folder, name):
        with self.lock:
            path = self.folder(folder)
            if path == self.root:
                raise LibraryError("The Library folder itself cannot be renamed here.")
            target = path.with_name(clean_name(name))
            if target.exists() and str(target).lower() != str(path).lower():
                raise LibraryError("A folder with this name already exists.")
            try:
                path.rename(target)
            except OSError as e:
                raise LibraryError("The folder could not be renamed. Another program may be using it.") from e
            return self.id(target)

    def move_folder(self, folder, parent):
        """Put a folder into another one, or at the top (parent "")."""
        with self.lock:
            path, into = self.folder(folder), self.folder(parent)
            if path == self.root:
                raise LibraryError("The Library folder itself cannot be moved here.")
            if into == path or path in into.parents:
                raise LibraryError("A folder cannot be moved into itself.")
            target = into / path.name
            if into == path.parent:
                return self.id(path)
            if target.exists():
                raise LibraryError("A folder with this name already exists there.")
            try:
                path.rename(target)
            except OSError as e:
                raise LibraryError("The folder could not be moved. Another program may be using it.") from e
            return self.id(target)

    def delete(self, mark):
        """Move a document to the Recycle Bin."""
        with self.lock:
            path = self.document(mark)
            self._trash([p for p in (path, self.assets(path)) if p.exists() and (p == path or path.suffix.lower() == ".md")])

    def delete_folder(self, folder):
        with self.lock:
            path = self.folder(folder)
            if path == self.root:
                raise LibraryError("The Library folder itself cannot be deleted here.")
            self._trash([path])

    @staticmethod
    def _trash(paths):
        try:
            send2trash([str(p) for p in paths])
        except OSError as e:
            raise LibraryError("It could not be moved to the Recycle Bin. Another program may be using it.") from e


def relink(text, old, new):
    """Let pictures in the folder `old` point to the folder `new`."""
    return text.replace(f"({old}/", f"({new}/").replace(f'src="{old}/', f'src="{new}/')


def numbered(reviews):
    return [{"id": i, "page": r.get("page"), "message": r["message"], "lines": r.get("lines", [])[:40]}
            for i, r in enumerate(reviews, 1)]


def snippet(text, at, size=160):
    """One line of plain words around a position."""
    start = max(0, at - 50)
    if start:
        start = text.find(" ", start, at) + 1 or start
    part = text[start:start + size]
    part = re.sub(r"!\[[^\]]*\]\([^)]*\)?|\]\([^)]*\)?|<[^>\n]*>|[*#`|\\\[]|-{3,}", " ", part)
    return ("..." if start else "") + re.sub(r"\s+", " ", part).strip()
