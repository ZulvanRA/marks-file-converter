"""The queue of Conversions. They run in a second process, so that a slow or
crashing document never blocks the window and can be stopped at any time."""
import hashlib
import multiprocessing
import shutil
import threading
import time
import uuid
from pathlib import Path

from .library import ASSETS, LibraryError

IDLE_SECONDS = 120                 # then the process, and the memory of the OCR models, is released
ACTIVE = ("queued", "converting")


def worker(connection):
    """Runs in the second process."""
    from . import converter
    while True:
        try:
            path = connection.recv()
        except (EOFError, OSError):
            return
        try:
            doc = converter.convert(path, ASSETS, lambda text: connection.send(("progress", text)))
            connection.send(("done", doc.markdown, doc.images, doc.reviews))
        except converter.ConvertError as e:
            connection.send(("failed", str(e)))
        except MemoryError:
            connection.send(("failed", "There is not enough memory to read this file."))


class Conversions:
    def __init__(self, library, incoming):
        self.library = library               # callable: the current Library
        self.incoming = Path(incoming)
        shutil.rmtree(self.incoming, ignore_errors=True)
        self.items, self.lock, self.wake = {}, threading.RLock(), threading.Event()
        self.process = self.pipe = None
        threading.Thread(target=self._run, daemon=True).start()

    # ---- called by the window

    def add(self, name, stream, folder="", force=False):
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
        self._put(key, name=name, folder=folder, file=file, digest=digest.hexdigest(), size=size, force=force)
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
        self._put(key, name=info["originalName"] or info["name"], folder=info["folder"], file=file, digest="",
                  size=file.stat().st_size, force=True, replaces=mark)
        return key

    def _put(self, key, **item):
        with self.lock:
            self.items[key] = {"id": key, "status": "queued", "message": "", "mark": None, "replaces": None,
                               "added": time.time(), **item}
        self.wake.set()

    def list(self):
        with self.lock:
            shown = ("id", "name", "size", "folder", "status", "message", "mark")
            return [{k: item[k] for k in shown} for item in self.items.values()]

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
            if not item["file"].exists():
                raise LibraryError("Add the file again to convert it.")
            item.update(status="queued", message="", stopping=False, force=True)
        self.wake.set()

    def clear(self):
        with self.lock:
            for key in [k for k, i in self.items.items() if i["status"] not in ACTIVE]:
                shutil.rmtree(self.items.pop(key)["file"].parent, ignore_errors=True)

    def busy(self):
        with self.lock:
            return any(i["status"] in ACTIVE for i in self.items.values())

    def close(self):
        self._stop_process()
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
                if not self.wake.wait(IDLE_SECONDS):
                    self._stop_process()
                    self.wake.wait()
                continue
            try:
                self._convert(item)
            except LibraryError as e:
                self._finish(item, "failed", str(e))
            except Exception as e:
                self._stop_process()
                self._finish(item, "failed", f"Something went wrong: {type(e).__name__}: {e}")

    def _convert(self, item):
        if not item["force"]:
            existing = self.library().find_original(item["digest"])
            if existing:
                self._finish(item, "duplicate", "Already in your Library", existing)
                return
        self._start_process()
        self.pipe.send(str(item["file"]))
        while True:
            if item.get("stopping"):
                self._stop_process()
                self._finish(item, "stopped", "Stopped")
                return
            if not self.pipe.poll(0.1):
                if not self.process.is_alive():
                    self._stop_process()
                    self._finish(item, "failed", "The converter closed unexpectedly on this file.")
                    return
                continue
            try:
                kind, *data = self.pipe.recv()
            except (EOFError, OSError):
                self._stop_process()
                self._finish(item, "failed", "The converter closed unexpectedly on this file.")
                return
            if kind == "progress":
                item["message"] = data[0]
            elif kind == "failed":
                self._finish(item, "failed", data[0])
                return
            else:
                self._save(item, *data)
                return

    def _save(self, item, markdown, images, reviews):
        library = self.library()
        if item["replaces"]:
            mark = library.replace(item["replaces"], markdown, images, reviews)
        else:
            mark = library.add(item["folder"], Path(item["name"]).stem, markdown, images, reviews,
                               item["file"], item["name"], item["digest"])
        n = len(reviews)
        self._finish(item, "done", f"{n} {'item' if n == 1 else 'items'} to review" if n else "", mark)

    def _start_process(self):
        if self.process and self.process.is_alive():
            return
        context = multiprocessing.get_context("spawn")
        self.pipe, other = context.Pipe()
        self.process = context.Process(target=worker, args=(other,), daemon=True)
        self.process.start()
        other.close()

    def _stop_process(self):
        if self.process:
            self.process.terminate()
            self.process.join(5)
            self.pipe.close()
        self.process = self.pipe = None
