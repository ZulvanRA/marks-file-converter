"""Draw marks/marks.ico from the mascot in ui/src/Mascot.tsx."""
import io
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

root = Path(__file__).parents[1]
sys.path.insert(0, str(root))
from marks.export import edge

svg = subprocess.run(["node", "icon.mjs"], cwd=root / "ui", capture_output=True, text=True, encoding="utf-8", check=True).stdout
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    page, shot = Path(folder, "icon.html"), Path(folder, "icon.png")
    page.write_text("<style>body{margin:0;height:1024px;display:grid;place-items:center;overflow:hidden}</style>" + svg, "utf-8")
    subprocess.run([str(edge()), "--headless=new", "--disable-gpu", f"--user-data-dir={folder}/profile", "--window-size=1024,1024",
                    "--hide-scrollbars", "--default-background-color=00000000", f"--screenshot={shot}", page.as_uri()],
                   check=True, capture_output=True, timeout=60)
    image = Image.open(io.BytesIO(shot.read_bytes())).convert("RGBA")
assert image.getpixel((2, 2))[3] == 0, "the background must be transparent"
sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
image.save(root / "marks" / "marks.ico", sizes=[(s, s) for s in sizes])
image.resize((512, 512), Image.LANCZOS).save(root / "packaging" / "marks.png")
