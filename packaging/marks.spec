# PyInstaller: one folder with Marks.exe
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files, copy_metadata

root = Path(SPECPATH).parent
sys.path.insert(0, SPECPATH)
import licenses
datas = [(str(root / "marks/ui"), "marks/ui"), (str(root / "marks/marks.ico"), "marks"),
         (str(root / "packaging/THIRD-PARTY.md"), "."), (str(root / "LICENSE"), ".")]
binaries, hidden = [], ["clr", "win32timezone"]
for package in ("rapidocr", "pymupdf4llm", "pymupdf"):
    d, b, h = collect_all(package)
    datas += d; binaries += b; hidden += h
datas += collect_data_files("mammoth") + collect_data_files("docx") + collect_data_files("pptx")
a = Analysis([str(root / "packaging/start.py")], pathex=[str(root)], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "IPython", "pytest", "pandas", "torch"])
modules = {entry[0].replace("\\", "/").split("/")[0].split(".")[0] for group in (a.pure, a.binaries, a.datas) for entry in group}
licenses.collect(modules, Path(workpath) / "licenses.json")
a.datas += [("marks/licenses.json", str(Path(workpath) / "licenses.json"), "DATA")]
# Parts of the packages that Marks never uses: reading videos, and files for writing C++ programs.
unused = lambda name: name.startswith("cv2/opencv_videoio_ffmpeg") or name.startswith("pymupdf/mupdf-devel/")
for group in (a.binaries, a.datas):
    group[:] = [entry for entry in group if not unused(entry[0].replace("\\", "/"))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Marks", icon=str(root / "marks/marks.ico"), console=False, upx=False)
COLLECT(exe, a.binaries, a.datas, name="Marks", upx=False)
