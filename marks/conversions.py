"""The queue of Conversions."""
import hashlib
import shutil
import threading
import time
import uuid
from pathlib import Path

from .converter import store_pictures
from .engine import Engine, Stopped
from .library import LibraryError, clean_name
from .targets import TARGETS

ACTIVE = ("queued", "converting")


class Conversions:
    def __init__(self, library, incoming, done=lambda mark: None):
        self.library = library               # callable: the current Library
        self.done = done                     # hears what was added
        self.incoming = Path(incoming)
        shutil.rmtree(self.incoming, ignore_errors=True)
        self.items, self.lock, self.wake = {}, threading.RLock(), threading.Event()
        self.engine = Engine()
        threading.Thread(target=self._run, daemon=True).start()

    # ---- called by the window

    def add(self, name, stream, folder="", target="markdown", force=False, sub="", pictures=()):
        """`sub` is a folder inside `folder` that is made when it is needed.
        `pictures` holds (link, content) of the pictures next to a Markdown file."""
        if target not in TARGETS:
            raise LibraryError("Marks cannot make that type of file.")
        key = uuid.uuid4().hex
        name = Path(name.replace("\\", "/")).name or "document"
        place = self.incoming / key
        place.mkdir(parents=True)
        file, digest, size = place / f"file{Path(name).suffix.lower()}", hashlib.sha256(), 0
        with open(file, "wb") as out:
            while chunk := stream.read(1 << 20):
                out.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        store_pictures(file, pictures)
        parts = [clean_name(p) for p in sub.replace("\\", "/").split("/") if p.strip(" .")]
        self._put(key, name=name, folder="/".join([folder, *parts] if folder else parts), make=bool(parts), file=file,
                  digest=digest.hexdigest(), size=size, force=force, target=target)
        return key

    def combine(self, name, parts, folder=""):
        """Put several files into one PDF. `parts` is a list of
        (name, stream, pictures), in order."""
        if not parts:
            raise LibraryError("Add a file first.")
        key = uuid.uuid4().hex
        place = self.incoming / key
        place.mkdir(parents=True)
        files, size = [], 0
        for n, (part, stream, pictures) in enumerate(parts, 1):
            part = Path(part.replace("\\", "/")).name or "document"
            file = place / f"{n}{Path(part).suffix.lower()}"
            with open(file, "wb") as out:
                shutil.copyfileobj(stream, out, 1 << 20)
            store_pictures(file, pictures)
            files.append((str(file), part))
            size += file.stat().st_size
        self._put(key, name=f"{name.strip() or Path(files[0][1]).stem}.pdf", folder=folder, file=place / "parts", parts=files,
                  digest="", size=size, force=True, target="pdf")
        return key

    def again(self, mark):
        """Convert the Original of a Mark once more."""
        original = self.library().original(mark)
        info = self.library().read(mark)
        key = uuid.uuid4().hex
        place = self.incoming / key
        place.mkdir(parents=True)
        file = place / f"file{original.suffix.lower()}"
        shutil.copyfile(original, file)
        beside = original.with_name(original.name + ".pictures")
        if beside.is_dir():
            shutil.copytree(beside, file.with_name(file.name + ".pictures"))
        self._put(key, name=info["originalName"] or info["name"], folder=info["folder"], file=file, digest="",
                  size=file.stat().st_size, force=True, replaces=mark, target="markdown")
        return key

    def _put(self, key, **item):
        with self.lock:
            self.items[key] = {"id": key, "status": "queued", "message": "", "mark": None, "replaces": None, "parts": None, "make": False,
                               "added": time.time(), **item}
        self.wake.set()

    def list(self):
        with self.lock:
            shown = ("id", "name", "size", "folder", "status", "message", "mark", "target")
            return [{**{k: item[k] for k in shown}, "parts": len(item["parts"] or [])} for item in self.items.values()]

    def stop(self, key):
        with self.lock:
            item = self.items.get(key)
            if item and item["status"] in ACTIVE:
                if item["status"] == "converting":
                    item["stopping"] = True
                else:
                    self._finish(item, "stopped", "Stopped")

    def retry(self, key):
        """Convert a failed, stopped or duplicate item (again)."""
        with self.lock:
            item = self.items.get(key)
            if not item or item["status"] in (*ACTIVE, "done"):
                return
            if not item["file"].parent.exists():
                raise LibraryError("Add the file again to convert it.")
            item.update(status="queued", message="", stopping=False, force=True)
        self.wake.set()

    def clear(self):
        with self.lock:
            for key in [k for k, i in self.items.items() if i["status"] not in ACTIVE]:
                shutil.rmtree(self.items.pop(key)["file"].parent, ignore_errors=True)

    def renamed(self, change):
        """Follow a document or folder that got a new name. `change` gives the new id for an old one."""
        with self.lock:
            for item in self.items.values():
                item["folder"] = change(item["folder"])
                item["replaces"] = item["replaces"] and change(item["replaces"])
                if item["mark"]:
                    folder = item["mark"].startswith("folder:")
                    item["mark"] = "folder:" + change(item["mark"][7:]) if folder else change(item["mark"])

    def busy(self):
        with self.lock:
            return any(i["status"] in ACTIVE for i in self.items.values())

    def close(self):
        self.engine.close()
        shutil.rmtree(self.incoming, ignore_errors=True)

    # ---- the queue

    def _finish(self, item, status, message="", mark=None):
        with self.lock:
            item.update(status=status, message=message, mark=mark)
            if status == "done":
                shutil.rmtree(item["file"].parent, ignore_errors=True)

    def _run(self):
        while True:
            with self.lock:
                item = next((i for i in self.items.values() if i["status"] == "queued"), None)
                if item:
                    item.update(status="converting", message="Preparing")
                else:
                    self.wake.clear()
            if not item:
                self.wake.wait()
                continue
            try:
                self._convert(item)
            except Stopped:
                self._finish(item, "stopped", "Stopped")
            except LibraryError as e:
                self._finish(item, "failed", str(e))
            except Exception as e:
                self._finish(item, "failed", f"Something went wrong: {type(e).__name__}: {e}")

    def _convert(self, item):
        markdown = item["target"] == "markdown"
        if markdown and not item["force"]:
            existing = self.library().find_original(item["digest"])
            if existing:
                self._finish(item, "duplicate", "Already in your Library", existing)
                return
        out = item["file"].parent / "out"
        shutil.rmtree(out, ignore_errors=True)
        result = self.engine.run(item["parts"] or item["file"], "combine" if item["parts"] else item["target"], out, lambda text: item.update(message=text),
                                 lambda: item.get("stopping"))
        library, stem = self.library(), Path(item["name"]).stem
        with library.lock:                       # no folder may get another name in between
            folder, notes = item["folder"], [] if markdown else list(result)
            if item["make"]:
                folder = library.make_folder(folder)
            elif not item["replaces"] and library.present and not library._inside(folder).is_dir():
                folder = ""
                notes.append("Its folder was deleted, so it is at the top of your Library.")
            if not markdown:
                files = sorted(out.iterdir(), key=lambda f: (len(f.stem), f.stem))
                mark = library.add_files(folder, stem, files)
            elif item["replaces"]:
                mark = library.replace(item["replaces"], *result)
            else:
                mark = library.add(folder, stem, *result, item["file"], item["name"], item["digest"])
            self._finish(item, "done", " ".join(notes), mark)
        self.done(mark)
