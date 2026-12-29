# PyInstaller: one folder with Marks.exe
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files, copy_metadata

root = Path(SPECPATH).parent
datas = [(str(root / "marks/ui"), "marks/ui"), (str(root / "marks/marks.ico"), "marks"),
         (str(root / "packaging/THIRD-PARTY.md"), ".")]
binaries, hidden = [], ["clr", "win32timezone"]
for package in ("rapidocr", "pymupdf4llm", "pymupdf"):
    d, b, h = collect_all(package)
    datas += d; binaries += b; hidden += h
datas += collect_data_files("mammoth") + collect_data_files("docx") + collect_data_files("pptx")
a = Analysis([str(root / "packaging/start.py")], pathex=[str(root)], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "IPython", "pytest", "pandas", "torch"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Marks", icon=str(root / "marks/marks.ico"), console=False, upx=False)
COLLECT(exe, a.binaries, a.datas, name="Marks", upx=False)
