"""The local web server behind the window. It answers only this computer, and
only the window that was opened with the secret token."""
import hashlib
import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import threading
import time
import webbrowser
from collections import OrderedDict
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

import bottle

from . import __source__, __version__, links
from .compress import KINDS, LEVELS
from .conversions import Conversions
from .converter import pictures_beside, store_pictures
from .engine import Engine, Stopped
from .export import export
from .folders import DOCUMENTS, Folder
from .index import Index
from .library import Conflict, Library, LibraryError
from .targets import POWERPOINT, TARGETS, WORD

UI = Path(__file__).parent / "ui"
LICENSES = Path(__file__).parent / "licenses.json"            # made by a build
PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".svg"}
CLOUD = ("onedrive", "dropbox", "google drive", "googledrive", "icloud", "box sync", "nextcloud", "owncloud", "pcloud", "proton drive")
CLOUD_NAMES = {"my drive", "drive saya", "shared drives", "drive bersama", "box", "mega", "megasync", "sync", "syncthing"}    # the whole name
PICTURE_POLICY = "default-src 'none'; style-src 'unsafe-inline'; sandbox"            # a picture may never run scripts
DEFAULTS = {"library": "", "theme": "system", "textSize": "medium", "recent": [], "favorites": [],
            "folders": [], "sidebar": True, "target": "markdown", "scanFields": "separate", "window": "borderless", "places": {}}


class Settings:
    def __init__(self, folder):
        self.file = Path(folder) / "settings.json"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        try:
            stored = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            stored = {}
        self.values = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}} \
            if isinstance(stored, dict) else dict(DEFAULTS)

    def update(self, **values):
        with self.lock:
            self.values.update(values)
            temp = self.file.with_suffix(".tmp")
            temp.write_text(json.dumps(self.values, ensure_ascii=False, indent=2), "utf-8")
            os.replace(temp, self.file)


class Service:
    """Everything the window can ask for."""

    def __init__(self, data, native=None, token=None):
        self.settings = Settings(data)
        self.native = native                      # file dialogs; None when there is no window
        self.token = token or secrets.token_urlsafe(32)
        chosen = self.settings.values["library"]
        # A folder the user chose may be on a drive that is not connected. Then it is not made anew.
        self.library = Library(chosen or Path.home() / "Marks", DOCUMENTS, create=not chosen)
        self.unsaved = False                      # whether the window holds text that is not saved
        self.settings.update(recent=recents(self.settings.values["recent"]))
        self.previews, self.preview_turn = Previews(Path(data) / "previews"), 0
        # Image to text and Compress each have their own process, so that none waits for another.
        self.scans, self.scan_turn, self.scan_engine = OrderedDict(), 0, Engine()             # pictures on show
        self.shrinks, self.shrink_turn, self.shrink_engine = OrderedDict(), 0, Engine()       # files on show
        self.conversions = Conversions(lambda: self.library, Path(data) / "incoming", self._remember)
        self.index = Index(Path(data) / "search", lambda: self.library.documents(), self.conversions.busy)
        self.pages, self.page_lock = OrderedDict(), threading.Lock()
        self.app = self._routes()

    def close(self):
        self.conversions.close()
        self.scan_engine.close()
        self.shrink_engine.close()
        self.previews.close()
        self.index.close()

    # ---- requests

    def _allowed(self):
        request = bottle.request
        host = request.get_header("Host", "").rsplit(":", 1)[0]
        if host != "127.0.0.1":                   # a website that points its own name here
            return False
        given = request.query.get("token") or request.get_cookie("marks") or ""
        if not secrets.compare_digest(given.encode(), self.token.encode()):
            return False
        # Another site cannot add this header, so it cannot change anything.
        return request.method == "GET" or request.get_header("X-Marks") == "1"

    def _routes(self):
        app = bottle.Bottle()
        bottle.BaseRequest.MEMFILE_MAX = 64 << 20
        request, response = bottle.request, bottle.response

        @app.hook("before_request")
        def check():
            if not self._allowed():
                raise bottle.HTTPResponse("Not allowed", 403)

        @app.hook("after_request")
        def headers():
            response.set_header("X-Content-Type-Options", "nosniff")
            response.set_header("Referrer-Policy", "no-referrer")
            if "Content-Security-Policy" not in response.headers:       # a picture has a stricter one
                response.set_header("Content-Security-Policy", (
                    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
                    "img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                    "frame-ancestors 'none'"))

        def api(method, path):
            def wrap(function):
                def call(**kwargs):
                    response.content_type = "application/json; charset=utf-8"
                    response.set_header("Cache-Control", "no-store")
                    try:
                        body = request.json or {} if method == "POST" and request.content_type.startswith(
                            "application/json") else {}
                        return json.dumps(function(body, **kwargs), ensure_ascii=False)
                    except Conflict as e:
                        response.status = 409
                        return json.dumps({"error": str(e)})
                    except LibraryError as e:
                        response.status = 400
                        return json.dumps({"error": str(e)})
                    except (KeyError, ValueError, TypeError) as e:
                        response.status = 400
                        return json.dumps({"error": f"Marks did not understand the request ({type(e).__name__})."})
                    except OSError as e:
                        response.status = 500
                        return json.dumps({"error": f"Windows reported a problem: {e.strerror or e}"})
                app.route(path, method, call)
                return function
            return wrap

        def served(file, **kwargs):
            """A file from the Library; a picture may never run scripts."""
            answer = bottle.static_file(file.name, root=str(file.parent), **kwargs)
            answer.set_header("Content-Security-Policy", PICTURE_POLICY)
            answer.set_header("X-Content-Type-Options", "nosniff")
            answer.set_header("Cache-Control", "no-cache")
            return answer

        # ---- pages and pictures

        @app.get("/")
        def index():
            answer = bottle.static_file("index.html", root=str(UI))
            if request.query.get("token"):
                answer.set_cookie("marks", self.token, httponly=True, samesite="strict", path="/")
            answer.set_header("Cache-Control", "no-store")
            return answer

        @app.get("/assets/<name:path>")
        def asset(name):
            return bottle.static_file(name, root=str(UI / "assets"), mimetype=mimetypes.guess_type(name)[0] or True)

        @app.get("/files/<name:path>")
        def picture(name):
            try:
                file = self.library.asset(name)
            except LibraryError:
                raise bottle.HTTPResponse("Not found", 404)
            if file.suffix.lower() not in PICTURES:
                raise bottle.HTTPResponse("Not found", 404)
            return served(file)

        @app.get("/preview/<key>/<folder>/<name>")
        def preview_picture(key, folder, name):
            data = self.previews.picture(key, name)
            if data is None:
                raise bottle.HTTPResponse("Not found", 404)
            response.content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
            response.set_header("Content-Security-Policy", PICTURE_POLICY)
            return data

        @app.get("/scan/<key>")
        def scanned(key):
            kind, data = self.scans.get(key, (None, None))
            if not data:
                raise bottle.HTTPResponse("Not found", 404)
            response.content_type = kind
            response.set_header("Cache-Control", "private, max-age=600")
            return data

        @app.get("/page")
        def page():
            try:
                file = self.previews.pages.get(request.query.key)
                number, width = int(request.query.n or 1), min(max(int(request.query.w or 1000), 100), 2400)
                if not file or number < 1:
                    raise ValueError
                data = self._page(file, number, width)
            except (ValueError, IndexError, OSError):
                raise bottle.HTTPResponse("Not found", 404)
            response.content_type = "image/png"
            response.set_header("Cache-Control", "private, max-age=600")
            return data

        # ---- reading

        @api("GET", "/api/state")
        def state(body):
            values = self.settings.values
            listing = self.library.listing()
            for m in listing["marks"]:
                m["favorite"] = m["favorite"] or m["id"] in values["favorites"]
            self.index.look()
            return {**listing, "recent": latest(listing["marks"], dict(values["recent"])),
                    "conversions": self.conversions.list(), "version": __version__, "native": bool(self.native),
                    "targets": TARGETS, "views": [{"root": f.key, "name": f.name, "path": str(f.root)} for f in self.folders()],
                    "settings": {"theme": values["theme"], "textSize": values["textSize"],
                                 "sidebar": bool(values["sidebar"]),
                                 "scanFields": "joined" if values["scanFields"] == "joined" else "separate",
                                 "window": "windowed" if values["window"] == "windowed" else "borderless",
                                 "target": values["target"] if values["target"] in TARGETS else "markdown",
                                 "library": str(self.library.root), "missing": not self.library.present, "synced": is_synced(self.library.root)}}

        @api("GET", "/api/conversions")
        def conversions(body):
            return self.conversions.list()

        @api("GET", "/api/licenses")
        def licenses(body):
            """The parts of Marks, or the license text of one of them. A build collects them."""
            if not LICENSES.exists():
                raise LibraryError("The license texts are added when Marks is built. See LICENSE and packaging/THIRD-PARTY.md.")
            parts = json.loads(LICENSES.read_text("utf-8"))
            if request.query.part:
                return {"text": parts[int(request.query.part)]["text"]}
            return {"source": __source__, "parts": [{k: p[k] for k in ("name", "version", "license")} for p in parts]}

        @api("GET", "/api/mark")
        def mark(body):
            return self.library.read(request.query.getunicode("id"))

        @api("GET", "/api/view")
        def view(body):
            """What the window can show of a document: pages, Markdown, or nothing."""
            if request.query.original:
                return self._view(self.library.original(request.query.getunicode("original")), True)
            file = self._file(request.query.root, request.query.getunicode("path"))
            return self._view(file, pictures=self._beside(request.query.root, file))

        @api("GET", "/api/folder")
        def folder(body):
            return self._folder(request.query.root).list(request.query.getunicode("path"))

        @api("GET", "/api/search")
        def search(body):
            unread = []

            def text_of(path):
                text = self.index.text(path)
                if text is None:
                    unread.append(path)
                return text
            marks = self.library.search(request.query.getunicode("q") or "", text_of=text_of)
            if unread:
                self.index.look()
            return {"marks": marks, "unread": len(unread)}

        @api("GET", "/api/page-text")
        def page_text(body):
            """The lines of one page, to select and copy."""
            return self._page_text(self._shown(request.query.key), int(request.query.n or 1))

        @api("GET", "/api/page-find")
        def page_find(body):
            """Where words occur in the pages on show."""
            return self._page_find(self._shown(request.query.key), request.query.getunicode("q") or "", bool(request.query.words))

        @api("POST", "/api/scan")
        def scan(body):
            """The text and codes in a picture that is sent, or that Marks can already see."""
            upload = request.files.get("file")
            if upload:
                return self._scan(upload.raw_filename, upload.file)
            path = self._file(body["root"], body["path"])
            with open(path, "rb") as stream:
                return self._scan(path.name, stream)

        # ---- changing

        def sent_pictures():
            """The pictures next to uploaded Markdown files: {number of the file: [(link, content)]}."""
            files, found = iter(request.files.getall("picture")), {}
            for number, links in json.loads(request.forms.getunicode("links") or "{}").items():
                found[int(number)] = [(link, next(files).file.read()) for link in links]
            return found

        @api("POST", "/api/add")
        def add(body):
            file = request.files.get("file")
            return self.conversions.add(file.raw_filename, file.file, request.forms.getunicode("folder") or "",
                                        request.forms.target or "markdown", sub=request.forms.getunicode("sub") or "",
                                        pictures=sent_pictures().get(0, ()))

        @api("POST", "/api/compress")
        def compress(body):
            """Take in a file for Compress: one that is sent, or that Marks can already see."""
            upload = request.files.get("file")
            if upload:
                return self._shrink(upload.raw_filename, upload.file, "")
            path = self._file(body["root"], body["path"])
            folder = self.library.id(path.parent) if not body["root"] and path.parent != self.library.root else ""
            with open(path, "rb") as stream:
                return self._shrink(path.name, stream, folder)

        @api("POST", "/api/compress/run")
        def compress_run(body):
            """How small the file gets at this level."""
            return self._shrunk(body["key"], body["level"])

        @api("POST", "/api/compress/save")
        def compress_save(body):
            """Keep the smaller file: in the Library, or where the user says."""
            item = self._shrink_item(body["key"])
            done = item["done"].get(body["level"])
            if not done or not done["file"]:
                raise LibraryError("There is no smaller file to save.")
            made = Path(done["file"])
            name = f"{Path(item['name']).stem} compressed"
            if body["where"] == "library":
                copy = made.with_name(f"copy-{secrets.token_hex(4)}{made.suffix}")
                shutil.copyfile(made, copy)
                return {"id": self.library.add_files(item["folder"], name, [copy])}
            target = self.native.save_file(name + made.suffix, made.suffix[1:]) if self.native else None
            if not target:
                return {"saved": None}
            try:
                shutil.copyfile(made, target)
            except OSError as e:
                raise LibraryError(f"The file could not be saved: {e.strerror or e}") from e
            return {"saved": str(target)}

        @api("POST", "/api/compress/close")
        def compress_close(body):
            """The user is done with this file, so nothing more is worked out for it."""
            item = self.shrinks.pop(body["key"], None)
            if item:
                self.shrink_turn += 1
                with self.shrink_engine.lock, self.page_lock:             # until it has stopped
                    shutil.rmtree(item["file"].parent, ignore_errors=True)

        @app.get("/compress/<key>/<which>")
        def compressed(key, which):
            """A picture before or after, or one page of a PDF."""
            try:
                item = self.shrinks[key]
                file = item["file"] if which == "original" else Path(item["done"][which]["file"])
                if file.suffix == ".pdf":
                    data, kind = self._page(file, max(int(request.query.n or 1), 1), 1500), "image/png"
                else:
                    data, kind = file.read_bytes(), mimetypes.guess_type(file.name)[0]
            except (KeyError, TypeError, ValueError, IndexError, OSError):
                raise bottle.HTTPResponse("Not found", 404)
            response.content_type = kind
            response.set_header("Cache-Control", "private, max-age=600")
            return data

        @api("POST", "/api/combine")
        def combine(body):
            """Several files in one PDF. `order` says what comes when: the number of an
            uploaded file, or the place of a document that Marks can already see."""
            uploads, parts = request.files.getall("file"), []
            try:
                pictures = sent_pictures()
                for entry in json.loads(request.forms.getunicode("order")):
                    if isinstance(entry, int) and 0 <= entry < len(uploads):
                        parts.append((uploads[entry].raw_filename, uploads[entry].file, pictures.get(entry, ())))
                    else:
                        path = self._file(entry["root"], entry["path"])
                        parts.append((path.name, open(path, "rb"), self._beside(entry["root"], path)))
                return self.conversions.combine(request.forms.getunicode("name") or "", parts,
                                                request.forms.getunicode("folder") or "")
            except (TypeError, KeyError, ValueError, StopIteration) as e:
                raise LibraryError("Those files could not be read. Add them again.") from e
            finally:
                for _, stream, _ in parts:
                    stream.close()

        @api("POST", "/api/convert")
        def convert(body):
            """Convert a document that Marks can already see."""
            path = self._file(body["root"], body["path"])
            folder = self.library.id(path.parent) if not body["root"] and path.parent != self.library.root else ""
            with open(path, "rb") as file:
                return self.conversions.add(path.name, file, folder, body["target"], pictures=self._beside(body["root"], path))

        @api("POST", "/api/conversion/<action>")
        def conversion(body, action):
            if action == "clear":
                self.conversions.clear()
            elif action == "stop":
                self.conversions.stop(body["id"])
            elif action == "retry":
                self.conversions.retry(body["id"])
            elif action == "again":
                self.conversions.again(body["mark"])
            return self.conversions.list()

        @api("POST", "/api/mark/save")
        def save(body):
            return {"version": self.library.correct(body["id"], body["text"], body["version"])}

        @api("POST", "/api/mark/restore")
        def restore(body):
            self.library.restore(body["id"], body["name"])

        @api("POST", "/api/unsaved")
        def unsaved(body):
            """The window tells whether closing it would lose text."""
            self.unsaved = bool(body["value"])

        @api("POST", "/api/mark/favorite")
        def favorite(body):
            if body["id"].lower().endswith(".md"):
                self.library.set_favorite(body["id"], body["value"])
            else:
                self.library.document(body["id"])
                others = [f for f in self.settings.values["favorites"] if f != body["id"]]
                self.settings.update(favorites=[*others, body["id"]] if body["value"] else others)

        @api("POST", "/api/mark/move")
        def move(body):
            with self.library.lock:
                new = self.library.move(body["id"], body.get("folder"), body.get("name"))
                self._renamed(lambda r: new if r == body["id"] else r)
            return {"id": new}

        @api("POST", "/api/mark/delete")
        def delete(body):
            self.library.delete(body["id"])

        @api("POST", "/api/mark/opened")
        def opened(body):
            self._remember(body["id"])

        @api("POST", "/api/folder/create")
        def create_folder(body):
            return {"id": self.library.create_folder(body.get("parent"), body["name"])}

        @api("POST", "/api/folder/rename")
        def rename_folder(body):
            with self.library.lock:
                return moved_folder(body["id"], self.library.rename_folder(body["id"], body["name"]))

        @api("POST", "/api/folder/move")
        def move_folder(body):
            with self.library.lock:
                return moved_folder(body["id"], self.library.move_folder(body["id"], body["parent"]))

        def moved_folder(old, new):
            self._renamed(lambda r: new + r[len(old):] if r == old or r.startswith(old + "/") else r)
            return {"id": new}

        @api("POST", "/api/folder/delete")
        def delete_folder(body):
            self.library.delete_folder(body["id"])

        # ---- the computer

        @api("POST", "/api/view/open")
        def open_folder(body):
            found = self.native.choose_folder(str(Path.home())) if self.native else None
            if not found:
                return {"root": None}
            folder = Folder(found)
            others = [f for f in self.settings.values["folders"] if Folder(f).key != folder.key]
            self.settings.update(folders=[*others, str(folder.root)][-12:])
            return {"root": folder.key}

        @api("POST", "/api/view/close")
        def close_folder(body):
            self.settings.update(folders=[f for f in self.settings.values["folders"] if Folder(f).key != body["root"]])

        @api("POST", "/api/settings")
        def settings(body):
            allowed = {"theme": ("system", "light", "dark"), "textSize": ("small", "medium", "large"),
                       "sidebar": (True, False), "target": tuple(TARGETS), "scanFields": ("separate", "joined"), "window": ("windowed", "borderless")}
            self.settings.update(**{k: v for k, v in body.items() if v in allowed.get(k, ())})
            if "window" in body and frame():
                frame().set(borderless=self.settings.values["window"] == "borderless")

        def frame():
            return getattr(self.native, "frame", None)

        @api("POST", "/api/window")
        def window(body):
            """The buttons of a borderless window, and its colour."""
            if not frame():
                return {"maximized": False}
            if body["do"] == "color":
                frame().set(dark=bool(body["dark"]))
            elif body["do"] in ("minimize", "maximize", "close"):
                getattr(frame(), body["do"])()
            return {"maximized": frame().maximized}

        @api("POST", "/api/library/choose")
        def choose(body):
            if self.conversions.busy():
                raise LibraryError("Wait until all files are converted, then change the folder.")
            start = self.library.root if self.library.present else Path.home()
            folder = self.native.choose_folder(str(start)) if self.native else None
            if not folder or Path(folder).resolve() == self.library.root:
                return {"changed": False}
            values, old = self.settings.values, str(self.library.root)
            here = {k: values[k] for k in ("recent", "favorites")}
            kept = {**values["places"], old: here}
            # A Library that was moved keeps its lists. Another one gets those it had before.
            moved = not self.library.present
            self.library = Library(folder, DOCUMENTS)
            new = str(self.library.root)
            self.settings.update(library=new, places={k: v for k, v in kept.items() if k != new},
                                 **(kept.get(new) or (here if moved else {"recent": [], "favorites": []})))
            return {"changed": True}

        @api("POST", "/api/open")
        def open_(body):
            """Show something outside Marks."""
            if body["what"] == "link":
                if not str(body["url"]).lower().startswith(("https://", "http://", "mailto:")):
                    raise LibraryError("Marks opens only web and email links.")
                webbrowser.open(body["url"])
            elif body["what"] == "library":
                os.startfile(self.library.root)
            elif body["what"] == "original":
                file = self.library.original(body["id"])
                if file.suffix.lower() not in DOCUMENTS:      # a Library from someone else may hold a program
                    raise LibraryError("Marks opens only documents and pictures. This original is another type of file.")
                os.startfile(file)
            elif body["what"] == "file":
                os.startfile(self._file(body["root"], body["path"]))
            elif body["what"] == "folder":
                subprocess.Popen(f'explorer /select,"{self._file(body.get("root"), body["path"])}"')

        @api("POST", "/api/export")
        def export_(body):
            info = self.library.read(body["id"])
            kind = body["kind"]
            if kind not in ("html", "pdf"):
                raise ValueError(kind)
            target = self.native.save_file(f"{info['name']}.{kind}", kind) if self.native else None
            if not target:
                return {"saved": None}
            export(self.library, body["id"], info["name"], body["html"], Path(target), kind)
            return {"saved": str(target)}

        return app

    def _renamed(self, change):
        with self.settings.lock:
            values = self.settings.values
            self.settings.update(recent=[[change(r), t] for r, t in values["recent"]], favorites=[change(f) for f in values["favorites"]])
        self.conversions.renamed(change)

    def _remember(self, item):
        """Something was opened or added now."""
        if not item.startswith("folder:"):
            with self.settings.lock:
                self.settings.update(recent=[[item, time.time()], *(r for r in self.settings.values["recent"] if r[0] != item)][:40])

    # ---- documents

    def folders(self):
        return [Folder(f) for f in self.settings.values["folders"]]

    def _folder(self, root):
        for folder in self.folders():
            if folder.key == root:
                return folder
        raise LibraryError("Open this folder again to see it.")

    def _file(self, root, path):
        """A document in the Library (no root) or in a folder the user opened."""
        return self._folder(root).file(path) if root else self.library.document(path)

    def _beside(self, root, path):
        """The pictures of a Markdown file, from inside the folder that the user opened."""
        if path.suffix.lower() not in (".md", ".markdown"):
            return ()
        return pictures_beside(path, self._folder(root).root if root else self.library.root)

    def _scan(self, name, stream):
        self.scan_turn += 1                        # a newer picture replaces one that is still being read
        turn, key = self.scan_turn, secrets.token_hex(8)
        file = self.previews.folder / f"scan-{key}{Path(name).suffix.lower()}"
        file.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(file, "wb") as out:
                shutil.copyfileobj(stream, out, 1 << 20)
            found = self.scan_engine.run(file, "scan", stopping=lambda: turn != self.scan_turn)
        except Stopped:
            raise LibraryError("Another picture was opened.")
        finally:
            file.unlink(missing_ok=True)
        self.scans[key] = (found.pop("type"), found.pop("data"))
        while len(self.scans) > 3:
            self.scans.popitem(last=False)
        return {"key": key, "name": Path(name).name, **found}

    def _shrink_item(self, key):
        if key not in self.shrinks:
            raise LibraryError("Add the file again to compress it.")
        return self.shrinks[key]

    def _shrink(self, name, stream, folder):
        name, key = Path(name.replace("\\", "/")).name, secrets.token_hex(8)
        kind = Path(name).suffix.lower()
        if kind not in KINDS:
            raise LibraryError("Marks compresses PDF, JPG, PNG, WebP and BMP files.")
        place = self.previews.folder / f"compress-{key}"
        place.mkdir(parents=True)
        file = place / f"original{kind}"
        with open(file, "wb") as out:
            shutil.copyfileobj(stream, out, 1 << 20)
        pages = []
        if kind == ".pdf":
            shown = self._pages(key, file)
            if shown["kind"] != "pages":
                shutil.rmtree(place, ignore_errors=True)
                raise LibraryError(shown["message"])
            pages = shown["pages"]
        self.shrinks[key] = {"name": name, "file": file, "folder": folder, "done": {}}
        while len(self.shrinks) > 2:
            shutil.rmtree(self.shrinks.popitem(last=False)[1]["file"].parent, ignore_errors=True)
        return {"key": key, "name": name, "size": file.stat().st_size, "pages": pages}

    def _shrunk(self, key, level):
        if level not in LEVELS:
            raise ValueError(level)
        item = self._shrink_item(key)
        self.shrink_turn += 1                      # a newer choice replaces one that is still running
        turn = self.shrink_turn
        if level not in item["done"]:
            try:
                item["done"][level] = self.shrink_engine.run((str(item["file"]), level), "compress", item["file"].parent,
                                                             stopping=lambda: turn != self.shrink_turn)
            except Stopped:
                raise LibraryError("Another choice was made.")
        found = item["done"][level]
        return {"before": found["before"], "after": found["after"], "smaller": bool(found["file"])}

    def _view(self, file, original=False, pictures=()):
        kind = file.suffix.lower()
        key = hashlib.sha1(f"{file}|{file.stat().st_mtime_ns}|{file.stat().st_size}".encode()).hexdigest()
        if kind in (".pdf", *PICTURES, ".tif", ".tiff"):
            return self._pages(key, file)
        self.preview_turn += 1                     # a newer request replaces one that is still running
        turn = self.preview_turn
        try:
            if kind in (*WORD, *POWERPOINT):
                pdf = self.previews.pdf(key, file, lambda: turn != self.preview_turn)
                if pdf:
                    return self._pages(key, pdf)
            if original or kind not in TARGETS["markdown"]:
                return {"kind": "none"}
            return {"kind": "markdown", "base": f"/preview/{key}/",
                    "text": self.previews.markdown(key, file, lambda: turn != self.preview_turn, pictures)}
        except Stopped:
            return {"kind": "none"}

    # PyMuPDF must not be used by two threads at once.

    def _pages(self, key, file):
        import pymupdf
        with self.page_lock:
            pymupdf.TOOLS.mupdf_display_errors(False)
            try:
                with pymupdf.open(file) as pdf:
                    if pdf.needs_pass:
                        return {"kind": "none", "message": "This PDF is locked with a password."}
                    self.previews.pages[key] = file
                    return {"kind": "pages", "key": key, "pages": [[p.rect.width, p.rect.height] for p in pdf]}
            except Exception:
                return {"kind": "none", "message": "This file could not be read. It may be damaged."}

    def _shown(self, key):
        if key not in self.previews.pages or not self.previews.pages[key].is_file():
            raise LibraryError("Open the document again.")
        return self.previews.pages[key]

    def _page_text(self, file, number):
        """Lines as [left, top, width, height, text], as parts of the page."""
        import pymupdf
        with self.page_lock, pymupdf.open(file) as pdf:
            if not 1 <= number <= pdf.page_count:
                raise ValueError(number)
            page, lines = pdf[number - 1], []
            turn = page.rotation_matrix          # positions are those of the page before it was turned
            for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
                for line in block.get("lines", ()):
                    text, (x, y) = "".join(s["text"] for s in line["spans"]), line["dir"]
                    if not text.strip() or x * turn.a + y * turn.c < .9:      # not from left to right
                        continue
                    lines.append([*share(pymupdf.Rect(line["bbox"]) * turn, page.rect), text])
            return {"lines": lines}

    def _page_find(self, file, query, words):
        """All places of `query`, or of its single words if `words` and it occurs nowhere."""
        import pymupdf
        wanted, hits, letters = query.strip(), [], False
        if not wanted:
            return {"hits": [], "text": True}
        with self.page_lock:
            pdf = pymupdf.open(file)
        try:
            for terms in [[wanted]] + ([wanted.split()] if words and " " in wanted else []):
                for number in range(pdf.page_count):
                    with self.page_lock:         # page by page, so that the pages can still be drawn
                        page = pdf[number]
                        letters = letters or bool(page.get_text().strip())
                        found = [r * page.rotation_matrix for term in terms for r in page.search_for(term)]
                        hits += [{"page": number + 1, "at": share(r, page.rect)} for r in sorted(found, key=lambda r: (round(r.y0), r.x0))]
                    if len(hits) > 2000:
                        return {"hits": hits, "text": True}
                if hits:
                    break
            return {"hits": hits, "text": letters}
        finally:
            with self.page_lock:
                pdf.close()

    def _page(self, file, number, width):
        import pymupdf
        key = (str(file), file.stat().st_mtime_ns, number, width)
        with self.page_lock:
            if key not in self.pages:
                pymupdf.TOOLS.mupdf_display_errors(False)
                with pymupdf.open(file) as pdf:
                    page = pdf[number - 1]
                    # A page like a thread would need more memory than there is.
                    zoom = min(width / page.rect.width, (40e6 / abs(page.rect)) ** .5)
                    self.pages[key] = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")
                while len(self.pages) > 40:
                    self.pages.popitem(last=False)
            self.pages.move_to_end(key)
            return self.pages[key]


class Previews:
    """Documents of other types, prepared for the viewer. Nothing is kept after closing."""

    def __init__(self, folder):
        self.folder, self.engine = folder, Engine()
        shutil.rmtree(folder, ignore_errors=True)
        self.pages, self.failed, self.documents = {}, set(), OrderedDict()

    def pdf(self, key, file, stopping):
        """Word and PowerPoint files as Office prints them; None if that is not possible."""
        out = self.folder / key
        target = out / "result.pdf"
        if key in self.failed or target.is_file():
            return None if key in self.failed else target
        try:
            notes = self.engine.run(file, "pdf", out, stopping=stopping)
        except LibraryError:
            notes = ["failed"]
        if [n for n in notes if n != links.NOTE]:  # made without Office: Markdown shows the same
            self.failed.add(key)
            return None
        return target

    def markdown(self, key, file, stopping, pictures=()):
        if key not in self.documents:
            if pictures:                           # the worker looks only beside the file itself
                place = self.folder / key
                place.mkdir(parents=True, exist_ok=True)
                file = Path(shutil.copyfile(file, place / f"text{file.suffix.lower()}"))
                store_pictures(file, pictures)
            text, images, _ = self.engine.run(file, "markdown", stopping=stopping)
            self.documents[key] = (text, images)
            while len(self.documents) > 12:
                self.documents.popitem(last=False)
        return self.documents[key][0]

    def picture(self, key, name):
        return self.documents.get(key, ("", {}))[1].get(name)

    def close(self):
        self.engine.close()
        shutil.rmtree(self.folder, ignore_errors=True)


def share(rect, page):
    """A rectangle in parts of the page, so that it fits at every size."""
    return [round((rect.x0 - page.x0) / page.width, 5), round((rect.y0 - page.y0) / page.height, 5),
            round(rect.width / page.width, 5), round(rect.height / page.height, 5)]


def recents(stored):
    """[id, time] pairs. Older versions of Marks kept only the ids, newest first."""
    now = time.time()
    return [[r, now - n] if isinstance(r, str) else r for n, r in enumerate(stored or [])]


def latest(marks, opened, limit=20):
    """The ids of what was opened, added or changed last. Of a set of new pictures only the first counts."""
    out, folders = [], set()
    for m in sorted(marks, key=lambda m: -max(opened.get(m["id"], 0), m["created"] or 0, m["modified"])):
        if m["id"] not in opened and "." + m["type"] in PICTURES:
            if m["folder"] in folders and m["folder"]:
                continue
            folders.add(m["folder"])
        out.append(m["id"])
        if len(out) == limit:
            break
    return out


def cloud_roots():
    """Folders that cloud services registered with Windows."""
    import winreg
    out = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\SyncRootManager") as roots:
            for n in range(winreg.QueryInfoKey(roots)[0]):
                try:
                    with winreg.OpenKey(roots, winreg.EnumKey(roots, n) + r"\UserSyncRoots") as users:
                        out += [str(winreg.EnumValue(users, i)[1]).lower().rstrip("\\") for i in range(winreg.QueryInfoKey(users)[1])]
                except OSError:
                    continue
    except OSError:
        pass
    return out


def is_synced(folder):
    """Whether a cloud service probably uploads this folder."""
    folder = str(folder).lower()
    known = [*(os.environ.get(k, "").lower() for k in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")), *cloud_roots()]
    return any(k and (folder == k or folder.startswith(k + os.sep)) for k in known) or \
        any(part.startswith(CLOUD) or part in CLOUD_NAMES for part in Path(folder).parts)


class _Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class _Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


def serve(service, port=0):
    """Start in the background; returns the address to open."""
    server = make_server("127.0.0.1", port, service.app, _Server, _Quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/?token={service.token}"
