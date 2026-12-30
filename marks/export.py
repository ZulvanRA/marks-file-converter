"""Save a Mark as one HTML file or as a PDF."""
import base64
import html as html_lib
import mimetypes
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote

from .converter import KNOWN_PICTURES
from .library import LibraryError

STYLE = """
:root{color-scheme:light}
body{font:16px/1.65 system-ui,"Segoe UI",sans-serif;color:#17202b;max-width:760px;margin:48px auto;padding:0 24px}
h1,h2,h3,h4,h5,h6{line-height:1.25;margin:1.6em 0 .5em;break-after:avoid}h1{font-size:1.9em}h2{font-size:1.45em}h3{font-size:1.2em}
a{color:#0067c2}img{max-width:100%;height:auto}blockquote{margin:1em 0;padding-left:1em;border-left:3px solid #cfd8e3;color:#4b5868}
table{border-collapse:collapse;margin:1.2em 0;font-size:.92em}th,td{border:1px solid #d5dde6;padding:6px 10px;text-align:left;vertical-align:top}
th{background:#f3f6f9}tr,img{break-inside:avoid}thead{display:table-header-group}
pre{background:#f3f6f9;padding:14px;border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere}code{font:.9em ui-monospace,Consolas,monospace}
@page{margin:18mm 16mm}@media print{body{margin:0;padding:0;max-width:none;font-size:11pt}}
"""


def page(library, title, body, mark):
    """A complete page. `body` is what the viewer shows, already cleaned there. Only pictures of the document itself go in."""
    own = library.assets(library.file(mark))

    def inline(m):
        try:
            file = library.asset(unquote(html_lib.unescape(m[1])))
            if file.parent != own or file.suffix.lower()[1:] not in KNOWN_PICTURES:
                return 'src=""'
            mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            return f'src="data:{mime};base64,{base64.b64encode(file.read_bytes()).decode()}"'
        except (LibraryError, OSError):
            return 'src=""'
    return wrap(title, re.sub(r'src="/files/([^"]*)"', inline, body))


def wrap(title, body):
    return ('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src data:; "
            "style-src 'unsafe-inline'\">"
            f"<title>{html_lib.escape(title)}</title><style>{STYLE}</style></head><body>{body}</body></html>")


def edge():
    for base in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        file = Path(os.environ.get(base, "")) / "Microsoft/Edge/Application/msedge.exe"
        if file.is_file():
            return file
    raise LibraryError("Saving as PDF needs Microsoft Edge, which was not found. Save as HTML instead.")


def export(library, mark, title, body, target, kind):
    text = page(library, title, body, mark)
    if kind == "html":
        try:
            target.write_text(text, "utf-8")
        except OSError as e:
            raise LibraryError(f"The file could not be saved: {e.strerror or e}") from e
        return
    print_pdf(text, target)


def print_pdf(text, target):
    browser = edge()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        source, result = Path(folder) / "page.html", Path(folder) / "page.pdf"
        source.write_text(text, "utf-8")
        try:
            subprocess.run([str(browser), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
                            # Nothing may be loaded: every address goes to a place that does not answer.
                            "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>",
                            f"--user-data-dir={Path(folder) / 'profile'}", "--no-pdf-header-footer",
                            f"--print-to-pdf={result}", source.as_uri()],
                           timeout=120, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise LibraryError("Microsoft Edge could not make the PDF. Save as HTML instead.") from e
        if not result.is_file():
            raise LibraryError("Microsoft Edge could not make the PDF. Save as HTML instead.")
        try:
            target.write_bytes(result.read_bytes())
        except OSError as e:
            raise LibraryError(f"The file could not be saved: {e.strerror or e}") from e
