import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
import make_samples as samples
from marks import export, library as lib, server


@pytest.fixture
def library(tmp_path):
    return lib.Library(tmp_path / "lib")


def add(library, name="Report", text="# Title\n\n![x](marks-assets/image-1.png)\n", folder="", content=b"abc", reviews=()):
    file = library.root.parent / "in.txt"
    file.write_bytes(content)
    return library.add(folder, name, text, {"image-1.png": b"png"}, list(reviews), file, "in.txt", str(content))


def test_add_read_and_find(library):
    mark = add(library, "a (b) é: c?", reviews=[{"page": 2, "message": "m", "lines": ["l"]}])
    info = library.read(mark)
    assert mark == "a (b) é c.md" and info["notes"] == ["m"] and info["originalName"] == "in.txt"
    link = re.search(r"\((.*?)/image-1", info["text"])[1]
    assert library.asset(lib.Path(urllib.request.unquote(link)) / "image-1.png").read_bytes() == b"png"
    assert library.find_original(str(b"abc")) == mark and library.find_original("x") is None
    assert add(library, "a (b) é: c?") == "a (b) é c (2).md"


def test_move_and_rename_keep_everything(library):
    library.create_folder("", "Work")
    mark = add(library)
    library.set_favorite(mark, True)
    moved = library.move(mark, folder="Work", name="New (1)")
    info = library.read(moved)
    assert moved == "Work/New (1).md" and info["favorite"] and library.original(moved).read_bytes() == b"abc"
    assert "(New%20%281%29_files/image-1.png)" in info["text"]
    assert [p.name for p in library.root.iterdir()] == ["Work"]
    assert library.move(moved, name="NEW (1)") == "Work/NEW (1).md"
    add(library, "Other")
    assert library.move("Other.md", folder="Work", name="NEW (1)") == "Work/NEW (1) (2).md"
    assert library.rename_folder("Work", "Job") == "Job" and len(library.listing()["marks"]) == 2


def test_correction_conflict_and_backup(library):
    mark = add(library)
    version = library.read(mark)["version"]
    new = library.correct(mark, "changed", version)
    assert library.read(mark)["corrected"] and library.read(mark)["version"] == new
    with pytest.raises(lib.Conflict):
        library.correct(mark, "late", version)
    library.replace(mark, "again", {}, [])
    backups = list(library.assets(library.file(mark)).glob("backup*.md"))
    assert backups[0].read_text() == "changed" and library.read(mark)["text"] == "again"
    assert not library.read(mark)["corrected"] and len(library.listing()["marks"]) == 1


@pytest.mark.parametrize("path", ["../x.md", "..\\x.md", "C:/Windows/x.md", "a/../../x.md", "", None])
def test_nothing_outside_the_library(library, path):
    (library.root.parent / "x.md").write_text("secret")
    with pytest.raises(lib.LibraryError):
        library.read(path)


def test_plain_files_search_and_reviews(library):
    (library.root / "mine.md").write_text("<!-- page 1 -->\n\nAnggaran **Sekolah** 2025\n", "utf-8")
    add(library, "Sekolah", "nothing here", reviews=[{"page": 1, "message": "a"}, {"page": 2, "message": "b"}])
    found = library.search("sekolah")
    assert [f["name"] for f in found] == ["Sekolah", "mine"] and found[1]["snippet"] == "Anggaran Sekolah 2025"
    assert library.search("anggaran 2025")[0]["name"] == "mine" and library.search("zzz") == [] == library.search(" ")


def test_delete_uses_recycle_bin(library, monkeypatch):
    gone = []
    monkeypatch.setattr(lib, "send2trash", gone.extend)
    library.delete(add(library))
    assert [Path(p).name for p in gone] == ["Report.md", "Report_files"]
    with pytest.raises(lib.LibraryError):
        library.delete_folder("")


@pytest.mark.parametrize("name,clean", [("CON", "CON_"), (" a/b\\c. ", "a b c"), ("x" * 300, "x" * 120)])
def test_names(name, clean):
    assert lib.clean_name(name) == clean


# ---- the server


class FakeWindow:
    def __init__(self, folder):
        self.folder = folder

    def save_file(self, name, kind):
        return str(self.folder / name)

    def choose_folder(self, start):
        return str(self.folder / "desk")


@pytest.fixture
def site(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "lib").mkdir()
    (tmp_path / "data" / "settings.json").write_text(json.dumps({"library": str(tmp_path / "lib")}))
    service = server.Service(tmp_path / "data", FakeWindow(tmp_path))
    address = server.serve(service)
    base, token = address.split("/?token=")

    def call(path, body=None, headers=None, raw=False, data=None):
        h = {"Cookie": f"marks={token}", "X-Marks": "1", **(headers or {})}
        if body is not None:
            data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
        try:
            with urllib.request.urlopen(urllib.request.Request(base + path, data, h)) as r:
                return r.status, r.read() if raw else json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def upload(name, content, folder="", target="markdown"):
        body = (f'--B\r\nContent-Disposition: form-data; name="folder"\r\n\r\n{folder}\r\n--B\r\n'
                f'Content-Disposition: form-data; name="target"\r\n\r\n{target}\r\n--B\r\n'
                f'Content-Disposition: form-data; name="file"; filename="{name}"\r\n\r\n').encode() + content + b"\r\n--B--\r\n"
        return call("/api/add", data=body, headers={"Content-Type": "multipart/form-data; boundary=B"})

    def wait(seconds=60):
        end = time.time() + seconds
        while service.conversions.busy() and time.time() < end:
            time.sleep(0.05)
        return service.conversions.list()
    call.upload, call.wait, call.service, call.base = upload, wait, service, base
    yield call
    service.close()


def test_only_the_window_may_ask(site):
    assert site("/api/state")[0] == 200
    assert site("/api/state", headers={"Cookie": "marks=wrong"})[0] == 403
    assert site("/api/state", headers={"Host": "evil.example"})[0] == 403
    assert site("/api/mark/delete", {"id": "x"}, headers={"X-Marks": ""})[0] == 403
    assert site("/files/../data/settings.json", raw=True)[0] == 404
    assert site("/api/open", {"what": "link", "url": "file:///C:/Windows/notepad.exe"})[0] == 400


def test_convert_from_upload_to_export(site, tmp_path):
    made = samples.make_all(tmp_path / "samples")
    assert site("/api/folder/create", {"name": "School"})[1] == {"id": "School"}
    site.upload("Surat résumé.pdf", (made / "surat.pdf").read_bytes(), "School")
    site.upload("word.docx", (made / "word.docx").read_bytes())
    site.upload("kunci.pdf", (made / "kunci.pdf").read_bytes())
    items = site.wait()
    assert [i["status"] for i in items] == ["done", "done", "failed"], items
    assert items[0]["mark"] == "School/Surat résumé.md" and "password" in items[2]["message"]

    site.upload("copy.docx", (made / "word.docx").read_bytes())
    same = site.wait()[-1]
    assert same["status"] == "duplicate" and same["mark"] == "word.md"
    site("/api/conversion/retry", {"id": same["id"]})
    assert site.wait()[-1]["mark"] == "copy.md"

    mark = urllib.request.quote("School/Surat résumé.md")
    assert "Surat Keputusan" in site(f"/api/mark?id={mark}")[1]["text"]
    seen = site(f"/api/view?original={mark}")[1]
    assert seen["kind"] == "pages" and len(seen["pages"]) == 1
    assert site(f"/page?key={seen['key']}&n=1&w=400", raw=True)[1].startswith(b"\x89PNG")
    for query in (f"key={seen['key']}&n=9", f"key={seen['key']}&n=0", "key=x"):
        assert site(f"/page?{query}", raw=True)[0] == 404
    assert site("/files/word_files/image-1.png", raw=True)[1].startswith(b"\x89PNG")
    assert site("/files/word_files/original.docx", raw=True)[0] == 404

    body = {"id": "word.md", "kind": "html", "html": '<h1>Hi é</h1><img src="/files/word_files/image-1.png">'}
    saved = Path(site("/api/export", body)[1]["saved"])
    assert "data:image/png;base64," in saved.read_text("utf-8")
    saved = Path(site("/api/export", {**body, "kind": "pdf"})[1]["saved"])
    import pymupdf
    with pymupdf.open(saved) as pdf:
        assert "Hi é" in pdf[0].get_text() and pdf[0].get_images()

    site("/api/mark/opened", {"id": "word.md"})
    site("/api/mark/move", {"id": "word.md", "name": "Annual"})
    assert site("/api/state")[1]["recent"][0] == "Annual.md"
    site("/api/conversion/again", {"mark": "Annual.md"})
    assert site.wait()[-1]["mark"] == "Annual.md"


def test_stop_and_continue(site, tmp_path):
    made = samples.make_all(tmp_path / "samples")
    site.upload("a.pdf", (made / "scan.pdf").read_bytes())
    site.upload("b.txt", b"hello")
    items = site.service.conversions.list()
    time.sleep(1)
    site("/api/conversion/stop", {"id": items[0]["id"]})
    items = site.wait()
    assert [i["status"] for i in items] == ["stopped", "done"]
    site("/api/conversion/clear", {})
    assert site.service.conversions.list() == []


@pytest.mark.parametrize("path,synced", [("C:/Users/x/OneDrive - School/Documents", True), ("C:/Users/x/Dropbox/a", True),
                                         ("G:/My Drive/Marks", True), ("C:/Users/x/Box/a", True), ("C:/Users/x/MEGA", True),
                                         ("C:/Users/x/Boxes/Megan", False), ("C:/Users/x/Marks", False)])
def test_synced(path, synced):
    assert server.is_synced(Path(path)) == synced


def test_other_targets_land_in_the_library(site, tmp_path, monkeypatch):
    made = samples.make_all(tmp_path / "samples")
    site("/api/folder/create", {"name": "Out"})
    for name, target in (("dok.pdf", "images"), ("scan.pdf", "images"), ("dok.pdf", "excel"), ("web.html", "pdf"),
                         ("buku.epub", "excel"), ("dok.pdf", "pdf")):
        site.upload(name, (made / name).read_bytes(), "Out", target)
    items = site.wait()
    assert [i["status"] for i in items] == ["done"] * 4 + ["failed"] * 2, items
    assert [i["mark"] for i in items[:4]] == ["folder:Out/dok pages", "Out/scan.png", "Out/dok.xlsx", "Out/web.pdf"]
    assert "No tables" in items[4]["message"]
    state = site("/api/state")[1]
    assert {m["id"] for m in state["marks"]} == {"Out/dok pages/Page 1.png", "Out/dok pages/Page 2.png", "Out/scan.png",
                                                "Out/dok.xlsx", "Out/web.pdf"}
    site("/api/mark/favorite", {"id": "Out/web.pdf", "value": True})
    assert site("/api/mark/move", {"id": "Out/web.pdf", "folder": "", "name": "Site"})[1] == {"id": "Site.pdf"}
    assert [m["id"] for m in site("/api/state")[1]["marks"] if m["favorite"]] == ["Site.pdf"]
    assert site("/api/view?path=Site.pdf")[1]["kind"] == "pages"
    assert "| Andi | 90 |" in site("/api/view?path=Out/dok.xlsx")[1]["text"].replace("  ", " ")
    assert [f["id"] for f in site("/api/search?q=site")[1]["marks"]] == ["Site.pdf"]


def test_view_a_folder_without_changing_it(site, tmp_path):
    desk = tmp_path / "desk"
    (desk / "sub").mkdir(parents=True)
    made = samples.make_all(tmp_path / "samples")
    for name, text in (("a.txt", "hello"), ("run.exe", "x"), ("~$b.docx", "x"), (".secret.txt", "x"), ("sub/c.md", "# C")):
        (desk / name).write_text(text)
    (desk / "web.html").write_bytes((made / "web.html").read_bytes())
    (tmp_path / "private.txt").write_text("private")
    before = {p: p.stat().st_mtime_ns for p in desk.rglob("*")}
    root = site("/api/view/open", {})[1]["root"]
    found = site(f"/api/folder?root={root}&path=")[1]
    assert [f["path"] for f in found["files"]] == ["a.txt", "web.html"] and found["other"] == 1
    assert found["folders"] == [{"name": "sub", "path": "sub"}]
    assert site(f"/api/view?root={root}&path=sub/c.md")[1]["text"] == "# C\n"
    for bad in ("../private.txt", "run.exe", "C:/Windows/win.ini", "", "sub"):
        assert site(f"/api/view?root={root}&path={bad}")[0] == 400
        assert site("/api/open", {"what": "file", "root": root, "path": bad})[0] == 400
        assert site("/api/convert", {"root": root, "path": bad, "target": "pdf"})[0] == 400
    assert site("/api/view?root=other&path=a.txt")[0] == 400
    site("/api/convert", {"root": root, "path": "a.txt", "target": "pdf"})
    assert site.wait()[-1]["mark"] == "a.pdf"
    assert {p: p.stat().st_mtime_ns for p in desk.rglob("*")} == before
    site("/api/view/close", {"root": root})
    assert site("/api/state")[1]["views"] == [] and (desk / "a.txt").exists()


def test_combine_uploads_and_documents(site, tmp_path):
    made = samples.make_all(tmp_path / "samples")
    desk = tmp_path / "desk"
    desk.mkdir()
    (desk / "a.txt").write_text("from the folder")
    root = site("/api/view/open", {})[1]["root"]

    def send(order, name="Semua é"):
        body = b"".join(f'--B\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                        for k, v in (("order", json.dumps(order)), ("name", name), ("folder", "")))
        for file in ("dok.pdf", "scan.pdf"):
            body += f'--B\r\nContent-Disposition: form-data; name="file"; filename="{file}"\r\n\r\n'.encode() + (made / file).read_bytes() + b"\r\n"
        return site("/api/combine", data=body + b"--B--\r\n", headers={"Content-Type": "multipart/form-data; boundary=B"})
    assert send([1, {"root": root, "path": "a.txt"}, 0])[0] == 200
    item = site.wait()[-1]
    assert (item["status"], item["mark"], item["parts"]) == ("done", "Semua é.pdf", 3), item
    import pymupdf
    with pymupdf.open(tmp_path / "lib" / "Semua é.pdf") as d:
        assert d.page_count == 4 and "from the folder" in d[1].get_text()
    for bad in ([7], [{"root": root, "path": "../in.txt"}], ["x"], [], 3, [-1]):
        assert send(bad)[0] == 400, bad
    assert (desk / "a.txt").read_text() == "from the folder"


def test_scan_stores_nothing(site, tmp_path):
    from test_scan import poster
    poster(tmp_path / "in.png")
    before = {p for p in (tmp_path / "lib").rglob("*")}

    def send(name, data):
        body = f'--B\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n\r\n'.encode() + data + b"\r\n--B--\r\n"
        return site("/api/scan", data=body, headers={"Content-Type": "multipart/form-data; boundary=B"})
    status, found = send("in.png", (tmp_path / "in.png").read_bytes())
    assert status == 200 and found["codes"][0]["text"].startswith("https://example.com") and found["lines"]
    assert site(f"/scan/{found['key']}", raw=True)[1] == (tmp_path / "in.png").read_bytes()
    assert site("/scan/nope", raw=True)[0] == 404
    assert send("in.png", b"not a picture")[0] == 400 and send("in.pdf", b"%PDF")[0] == 400
    assert site("/api/scan", {"root": "", "path": "../in.png"})[0] == 400
    assert {p for p in (tmp_path / "lib").rglob("*")} == before and not list((tmp_path / "data").rglob("scan-*"))
    assert site("/api/state")[1]["conversions"] == []


def test_compress_saves_only_when_asked(site, tmp_path):
    from test_compress import photo, scanned
    photo().save(tmp_path / "in.jpg", quality=97)
    scanned(tmp_path / "in.pdf")
    library = lambda: {p.name for p in (tmp_path / "lib").rglob("*") if p.is_file()}
    before = library()

    def send(name, data):
        body = f'--B\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n\r\n'.encode() + data + b"\r\n--B--\r\n"
        return site("/api/compress", data=body, headers={"Content-Type": "multipart/form-data; boundary=B"})
    status, file = send("in.jpg", (tmp_path / "in.jpg").read_bytes())
    assert status == 200 and file["pages"] == []
    assert site("/api/compress/save", {"key": file["key"], "level": "small", "where": "library"})[0] == 400      # not made yet
    found = site("/api/compress/run", {"key": file["key"], "level": "small"})[1]
    assert found["smaller"] and found["after"] < found["before"] == (tmp_path / "in.jpg").stat().st_size
    assert len(site(f"/compress/{file['key']}/small", raw=True)[1]) == found["after"]
    assert site(f"/compress/{file['key']}/best", raw=True)[0] == 404 and library() == before
    for name in ("in compressed.jpg", "in compressed (2).jpg"):
        assert site("/api/compress/save", {"key": file["key"], "level": "small", "where": "library"})[1]["id"] == name
    status, file = send("in.pdf", (tmp_path / "in.pdf").read_bytes())
    assert len(file["pages"]) == 2 and site(f"/compress/{file['key']}/original?n=2", raw=True)[1].startswith(b"\x89PNG")
    assert send("a.docx", b"PK")[0] == 400 and send("a.pdf", b"broken")[0] == 400
    assert site("/api/compress/run", {"key": "nope", "level": "small"})[0] == 400
    assert site("/api/compress/run", {"key": file["key"], "level": "huge"})[0] == 400


def test_window_kind(site):
    assert site("/api/state")[1]["settings"]["window"] == "borderless"
    assert site("/api/window", {"do": "maximize"})[1] == {"maximized": False}      # without a window of its own
    done = []

    class Frame:
        maximized = True
        set = staticmethod(lambda **change: done.append(change))
        minimize = staticmethod(lambda: done.append("minimize"))
    site.service.native.frame = Frame()
    site("/api/settings", {"window": "windowed"})
    site("/api/settings", {"window": "round"})
    assert site("/api/state")[1]["settings"]["window"] == "windowed"
    assert site("/api/window", {"do": "minimize"})[1] == {"maximized": True}
    site("/api/window", {"do": "color", "dark": True})
    site("/api/window", {"do": "set"})
    assert done == [{"borderless": False}, {"borderless": False}, "minimize", {"dark": True}]


# ---- nothing gets lost


def test_old_encodings_keep_their_letters(library):
    (library.root / "old.md").write_bytes("Résumé – café\n".encode("cp1252"))
    info = library.read("old.md")
    assert info["text"] == "Résumé – café\n"
    library.correct("old.md", info["text"] + "x", info["version"])
    assert (library.root / "old.md").read_text("utf-8") == "Résumé – café\nx"
    kept = library.assets(library.root / "old.md") / library.backups("old.md")[0]["name"]
    assert kept.read_bytes() == "Résumé – café\n".encode("cp1252")


def test_an_earlier_version_comes_back_with_its_pictures(library):
    mark = add(library)
    text = library.read(mark)["text"]
    library.replace(mark, "New\n\n![x](marks-assets/image-1.png)\n", {"image-1.png": b"other"}, [])
    assert "image-1-2.png" in library.read(mark)["text"]
    mark = library.move(mark, name="Moved")
    library.restore(mark, library.read(mark)["backups"][0]["name"])
    info = library.read(mark)
    assert info["text"] == text.replace("Report_files", "Moved_files") and len(info["backups"]) == 2
    assert library.asset("Moved_files/image-1.png").read_bytes() == b"png"
    with pytest.raises(lib.LibraryError):
        library.restore(mark, "../Moved.md")


def test_a_missing_library_does_not_stop_marks(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"library": str(tmp_path / "away"), "recent": ["a.md"]}))
    service = server.Service(tmp_path, FakeWindow(tmp_path))
    try:
        base, token = server.serve(service).split("/?token=")
        ask = lambda: json.loads(urllib.request.urlopen(urllib.request.Request(base + "/api/state", headers={"Cookie": f"marks={token}"})).read())
        assert ask()["settings"]["missing"] and ask()["marks"] == [] and not (tmp_path / "away").exists()
        (tmp_path / "away").mkdir()
        (tmp_path / "away" / "a.md").write_text("x")
        assert not ask()["settings"]["missing"] and ask()["recent"] == ["a.md"]
    finally:
        service.close()


def test_waiting_files_follow_their_folder(site):
    site("/api/folder/create", {"parent": "", "name": "Old"})
    site("/api/folder/create", {"parent": "", "name": "Into"})
    with site.service.conversions.engine.lock:                 # nothing is converted yet
        site.upload("a.txt", b"alpha", folder="Old")
        site.upload("b.txt", b"beta", folder="Into")
        site("/api/folder/rename", {"id": "Old", "name": "New"})
        assert site("/api/folder/move", {"id": "New", "parent": "Into"})[1] == {"id": "Into/New"}
        assert site("/api/folder/move", {"id": "Into", "parent": "Into/New"})[0] == 400
        (site.service.library.root / "Gone").mkdir()
        site.upload("c.txt", b"gamma", folder="Gone")
        (site.service.library.root / "Gone").rmdir()
    done = {c["name"]: c for c in site.wait()}
    assert [done[n]["mark"] for n in ("a.txt", "b.txt", "c.txt")] == ["Into/New/a.md", "Into/b.md", "c.md"]
    assert "deleted" in done["c.txt"]["message"]


def form(**fields):
    """A multipart body. A value is text, or (name, content) for a file; lists repeat."""
    out = b""
    for key, values in fields.items():
        for v in values if isinstance(values, list) else [values]:
            name, content = v if isinstance(v, tuple) else (None, v.encode())
            out += f'--B\r\nContent-Disposition: form-data; name="{key}"{f"; filename={chr(34)}{name}{chr(34)}" if name else ""}\r\n\r\n'.encode() + content + b"\r\n"
    return {"data": out + b"--B--\r\n", "headers": {"Content-Type": "multipart/form-data; boundary=B"}}


def test_pictures_of_a_markdown_file_come_along(site, tmp_path):
    from PIL import Image
    desk = tmp_path / "desk"
    (desk / "img").mkdir(parents=True)
    Image.new("RGB", (30, 20), "red").save(desk / "img" / "a b.png")
    red = (desk / "img" / "a b.png").read_bytes()
    text = '# T\n\n![one](<img/a b.png>) <img src="img/a%20b.png">\n\n```\n![no](img/a%20b.png)\n```\n\n![gone](x.png)\n'
    (desk / "note.md").write_text(text)
    root = site("/api/view/open", {})[1]["root"]
    for target in ("markdown", "word"):
        site("/api/convert", {"root": root, "path": "note.md", "target": target})
    site("/api/add", **form(folder="", sub="Top/In side", target="markdown", links='{"0": ["img/a%20b.png"]}',
                            file=("sent.md", b"![one](img/a%20b.png)"), picture=("a b.png", red)))
    done = {(c["name"], c["target"]): c for c in site.wait()}
    mark = site("/api/mark?id=note.md")[1]
    assert mark["text"].count("note_files/image-1.png") == 2 and "![no](img/a%20b.png)" in mark["text"] and len(mark["notes"]) == 1
    assert (site.service.library.root / "note_files/image-1.png").read_bytes() == red
    import zipfile
    media = [n for n in zipfile.ZipFile(site.service.library.root / "note.docx").namelist() if "media/" in n]
    assert len(media) == 1 and "left out" in done["note.md", "word"]["message"]
    assert done["sent.md", "markdown"]["mark"] == "Top/In side/sent.md"
    site("/api/conversion/again", {"mark": "note.md"})
    site.wait()
    assert "note_files/image-1.png" in site("/api/mark?id=note.md")[1]["text"]


# ---- finding


def test_search_reads_other_documents(site, tmp_path):
    made = samples.make_all(tmp_path)
    root = site.service.library.root
    import docx, openpyxl
    d = docx.Document(); d.add_paragraph("Surat perjanjian sewa"); d.save(root / "w.docx")
    b = openpyxl.Workbook(); b.active.append(["Anggaran", 1250000]); b.save(root / "x.xlsx")
    (root / "p.pdf").write_bytes((made / "dok.pdf").read_bytes())
    (root / "pic.md").write_text("![x](some-image.jpg) invoice of the total\n")
    import pymupdf
    with pymupdf.open(root / "p.pdf") as pdf:
        word = max(pdf[0].get_text().split(), key=len)
    end = time.time() + 30
    while site("/api/search?q=sewa")[1]["unread"] and time.time() < end:
        time.sleep(0.1)
    names = lambda q: [m["name"] for m in site("/api/search?q=" + urllib.request.quote(q))[1]["marks"]]
    assert names("perjanjian sewa") == ["w"] and names("anggaran 1250000") == ["x"] and "p" in names(word)
    assert names("jpg") == [] and names("invoice total") == ["pic"]
    shown = site("/api/view?root=&path=p.pdf")[1]
    hits = site(f"/api/page-find?key={shown['key']}&q={urllib.request.quote(word)}")[1]
    assert hits["text"] and hits["hits"][0]["page"] == 1 and all(0 <= v <= 1 for v in hits["hits"][0]["at"])
    lines = site(f"/api/page-text?key={shown['key']}&n=1")[1]["lines"]
    assert any(word in line[4] for line in lines)
    assert not site(f"/api/page-find?key={shown['key']}&q=qqqq%20wwww&words=1")[1]["hits"]


def test_recent_has_what_was_opened_or_added(site):
    root = site.service.library.root
    for n in range(3):
        (root / f"old{n}.md").write_text("x")
        os.utime(root / f"old{n}.md", (1000 + n, 1000 + n))
    (root / "f.pdf").write_bytes(b"x")
    os.utime(root / "f.pdf", (500, 500))
    site("/api/mark/opened", {"id": "f.pdf"})
    assert site("/api/state")[1]["recent"] == ["f.pdf", "old2.md", "old1.md", "old0.md"]
    site.upload("new.txt", b"hello")
    site.wait()
    assert site("/api/state")[1]["recent"][:2] == ["new.md", "f.pdf"]


def test_unsaved_text_is_known_to_the_window(site):
    site("/api/unsaved", {"value": True})
    assert site.service.unsaved
    site("/", raw=True)                          # a picture in a document may point here
    assert site.service.unsaved
    site("/api/unsaved", {"value": False})
    assert not site.service.unsaved


# ---- safety and small things


def policy(site, path):
    with urllib.request.urlopen(urllib.request.Request(site.base + path, headers={"Cookie": f"marks={site.service.token}"})) as r:
        return r.headers.get_all("Content-Security-Policy")


def test_pictures_have_the_strict_policy(site):
    add(site.service.library, "Pic")
    assert policy(site, "/files/Pic_files/image-1.png") == [server.PICTURE_POLICY] and "sandbox" in server.PICTURE_POLICY
    assert "sandbox" not in policy(site, "/api/state")[0]


def test_only_documents_open_outside(site, monkeypatch):
    opened = []
    monkeypatch.setattr(server.os, "startfile", lambda file: opened.append(file.name), raising=False)
    mark = add(site.service.library, "Good")
    assert site("/api/open", {"what": "original", "id": mark})[0] == 200 and opened == ["original.txt"]
    folder = site.service.library.root / "Good_files"
    (folder / "evil.bat").write_text("x")
    details = json.loads((folder / "mark.json").read_text("utf-8"))
    (folder / "mark.json").write_text(json.dumps({**details, "original": "evil.bat"}), "utf-8")
    status, answer = site("/api/open", {"what": "original", "id": mark})
    assert status == 400 and b"only documents" in answer and opened == ["original.txt"]


def test_each_library_keeps_its_lists(site, tmp_path):
    (site.service.library.root / "a.pdf").write_bytes(b"x")
    site("/api/mark/favorite", {"id": "a.pdf", "value": True})
    site("/api/mark/opened", {"id": "a.pdf"})
    first, other = site.service.library.root, tmp_path / "other"
    other.mkdir()

    def choose(folder):
        site.service.native.choose_folder = lambda start: str(folder)
        changed = site("/api/library/choose", {})[1]["changed"]
        values = site.service.settings.values
        return changed, values["favorites"], [r[0] for r in values["recent"]]
    assert choose(first) == (False, ["a.pdf"], ["a.pdf"])
    assert choose(other) == (True, [], [])
    assert choose(first) == (True, ["a.pdf"], ["a.pdf"])
    first.rename(tmp_path / "moved")
    assert choose(tmp_path / "moved") == (True, ["a.pdf"], ["a.pdf"])


def test_compress_does_not_hold_up_the_rest(site, tmp_path):
    from PIL import Image
    (site.service.library.root / "t.csv").write_text("a,b\n1,2\n")
    with site.service.shrink_engine.lock, site.service.scan_engine.lock:
        assert "| 1" in site("/api/view?path=t.csv")[1]["text"]
    Image.effect_noise((900, 900), 80).convert("RGB").save(tmp_path / "n.png")
    item = site("/api/compress", **form(file=("n.png", (tmp_path / "n.png").read_bytes())))[1]
    place = site.service.shrinks[item["key"]]["file"].parent
    assert site("/api/compress/close", {"key": item["key"]})[0] == 200 and not place.exists()
    assert site("/api/compress/run", {"key": item["key"], "level": "small"})[0] == 400


def test_licenses(site, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "LICENSES", tmp_path / "licenses.json")
    status, answer = site("/api/licenses")
    assert status == 400 and b"when Marks is built" in answer
    sys.path.insert(0, str(Path(__file__).parents[1] / "packaging"))
    import licenses
    licenses.collect({"docx", "pymupdf", "numpy", "webview"}, server.LICENSES)
    parts = site("/api/licenses")[1]["parts"]
    names = [p["name"] for p in parts]
    assert names[0] == "Marks" and {"affectUI", "Hugeicons", "Plus Jakarta Sans", "Python", "react", "pymupdf", "python-docx", "PyInstaller".lower()} <= {n if n != "PyInstaller" else "pyinstaller" for n in names}
    assert "pytest" not in names and all(p["license"] for p in parts)
    assert "GNU AFFERO" in site("/api/licenses?part=0")[1]["text"] and "AFFERO" in site(f"/api/licenses?part={names.index('pymupdf')}")[1]["text"]
    monkeypatch.setitem(licenses.NAMES, "python-docx", "")
    with pytest.raises(SystemExit, match="python-docx"):
        licenses.collect({"docx"}, tmp_path / "x.json")
