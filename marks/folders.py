"""Folders of the computer that the user looks into. Marks only reads them."""
import hashlib
import os
import stat
from pathlib import Path

from .converter import CONVERTERS, OLD_FORMATS
from .library import LibraryError

DOCUMENTS = {*CONVERTERS, *OLD_FORMATS}


def is_document(path):
    return Path(path).suffix.lower() in DOCUMENTS


class Folder:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.key = hashlib.sha1(str(self.root).lower().encode()).hexdigest()[:12]
        self.name = self.root.name or str(self.root)

    def _inside(self, relative):
        path = (self.root / str(relative or "").replace("\\", "/").strip("/")).resolve()
        if path != self.root and self.root not in path.parents:
            raise LibraryError("That is outside the folder you opened.")
        return path

    def file(self, relative):
        path = self._inside(relative)
        if not path.is_file() or not is_document(path):
            raise LibraryError("That document no longer exists.")
        return path

    def list(self, relative=""):
        path, folders, files, other = self._inside(relative), [], [], 0
        try:
            entries = list(os.scandir(path))
        except OSError as e:
            raise LibraryError("This folder cannot be opened. It may have been moved or deleted.") from e
        for entry in entries:
            try:
                info = entry.stat(follow_symlinks=False)
                hidden = info.st_file_attributes & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM)
                if hidden or entry.name.startswith((".", "~$")):
                    continue
                inside = Path(entry.path).relative_to(self.root).as_posix()
                if entry.is_dir():
                    folders.append({"name": entry.name, "path": inside})
                elif is_document(entry.name):
                    files.append({"name": Path(entry.name).stem, "path": inside, "size": info.st_size,
                                  "type": Path(entry.name).suffix.lower()[1:], "modified": info.st_mtime})
                else:
                    other += 1
            except OSError:
                continue
        for found in (folders, files):
            found.sort(key=lambda f: f["name"].lower())
        here = path.relative_to(self.root).as_posix()
        return {"root": self.key, "name": self.name, "path": "" if here == "." else here,
                "folders": folders, "files": files, "other": other}
