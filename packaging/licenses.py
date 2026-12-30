"""Collects the license texts of everything that is built into Marks.

A build stops when a part has no text, so that none is ever left out unnoticed."""
import importlib.metadata as metadata
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXTRA = ROOT / "packaging/licenses"            # texts that the packages do not bring along
NAMES = {"pymupdf": "AGPL-3.0 or commercial", "bottle": "MIT", "clr_loader": "MIT", "cobble": "BSD-2-Clause", "colorama": "BSD-3-Clause",
         "markdown-it-py": "MIT", "markdownify": "MIT", "mdurl": "MIT", "omegaconf": "BSD-3-Clause", "pyinstaller": "GPL-2.0 with an exception", "pywebview": "BSD-3-Clause", "beautifulsoup4": "MIT", "colorlog": "MIT", "onnxruntime": "MIT",
         "pywin32": "PSF-2.0", "reportlab": "BSD-3-Clause", "opencv-python-headless": "Apache-2.0", "xlwt": "BSD"}
EMPTY = {"pymupdf4llm", "pymupdf_layout"}      # since version 2 their code is part of pymupdf


def is_license(name):
    return re.search(r"licen[sc]e|copying|notice|copyright|affero", name, re.I) and not name.lower().endswith((".py", ".pyc", ".pyi"))


def joined(files):
    """The texts one after another, each only once."""
    texts = dict.fromkeys(f.read_text("utf-8", "replace").replace("\r\n", "\n").strip("\n") for f in files)
    return ("\n\n" + "-" * 72 + "\n\n").join(t for t in texts if t.strip())


def python_parts(modules):
    """The packages that the top-level modules belong to."""
    owners = metadata.packages_distributions()
    for name in sorted({owner for module in modules for owner in owners.get(module, ())}, key=str.lower):
        if name in EMPTY:
            continue
        package = metadata.distribution(name)
        own = EXTRA / f"{name}.txt"
        files = [own] if own.exists() else [Path(package.locate_file(f)) for f in package.files or () if is_license(f.name)]
        said = package.metadata.get("License-Expression") or (package.metadata.get("License") or "").split("\n")[0]
        yield name, package.version, NAMES.get(name, said), joined(files)


def web_parts():
    found = subprocess.run("npm ls --omit=dev --all --parseable", cwd=ROOT / "ui", shell=True, capture_output=True, text=True, check=True).stdout
    for folder in sorted({Path(line) for line in found.splitlines()[1:]}):
        about = json.loads((folder / "package.json").read_text("utf-8"))
        if about["name"].startswith("@types/"):      # only for writing the code, not in the app
            continue
        yield about["name"], about["version"], about.get("license", ""), joined(f for f in folder.iterdir() if f.is_file() and is_license(f.name))


def collect(modules, target):
    extra = lambda name: joined([EXTRA / f"{name}.txt"])
    parts = {
        *python_parts(modules), *web_parts(),
        ("Python", sys.version.split()[0], "PSF-2.0", joined([Path(sys.base_prefix) / "LICENSE.txt"])),
        ("affectUI", "", "MIT", extra("affectUI")), ("Hugeicons", "", "MIT", extra("Hugeicons")),
        ("Microsoft WebView2 SDK", "", "BSD-3-Clause", extra("WebView2")),
        ("Plus Jakarta Sans", "", "OFL-1.1", joined([ROOT / "ui/src/fonts/OFL.txt"])),
        ("Satoshi (the word Marks in the logo)", "", "ITF Free Font License", extra("Satoshi")),
        *(p for p in python_parts(["PyInstaller"]) if p[0].lower() == "pyinstaller"),        # its starter is part of Marks.exe
    }
    missing = [p[0] for p in parts if not p[2] or len(p[3]) < 200]
    if missing:
        raise SystemExit(f"No license name or text for: {', '.join(sorted(missing))}")
    marks = ("Marks", "", "AGPL-3.0", joined([ROOT / "LICENSE"]))
    listing = [dict(zip(("name", "version", "license", "text"), p)) for p in [marks, *sorted(parts, key=lambda p: (p[0].lower(), p[1]))]]
    target.write_text(json.dumps(listing, ensure_ascii=False), "utf-8")
    print(f"{len(listing)} license texts, {target.stat().st_size // 1024} KB")
