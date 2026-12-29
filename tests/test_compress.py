import io
import sys
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from PIL import Image

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
import make_samples as samples
from marks.compress import compress
from marks.converter import ConvertError


def photo(size=(2400, 1800)):
    """Soft shapes with some noise, like a photo."""
    x, y = np.meshgrid(np.linspace(0, 9, size[0]), np.linspace(0, 7, size[1]))
    base = np.stack([np.sin(x + i) * np.cos(y * (i + 1) / 2) for i in range(3)], -1) * 90 + 128
    return Image.fromarray(np.clip(base + np.random.default_rng(1).normal(0, 6, base.shape), 0, 255).astype("uint8"))


@pytest.fixture(scope="module")
def shots(tmp_path_factory):
    out, image = tmp_path_factory.mktemp("c"), photo()
    exif = Image.Exif(); exif[274] = 6; exif[306] = "2026:01:02 03:04:05"
    image.save(out / "a.jpg", quality=97, exif=exif)
    image.resize((1200, 900)).save(out / "a.png")
    image.save(out / "a.webp", quality=97)
    image.resize((600, 450)).save(out / "a.bmp")
    return out


@pytest.mark.parametrize("name", ["a.jpg", "a.png", "a.webp", "a.bmp"])
def test_pictures(shots, tmp_path, name):
    sizes = []
    for level in ("small", "balanced", "best"):
        found = compress(shots / name, level, tmp_path)
        sizes.append(found["after"])
        if found["file"]:
            assert Path(found["file"]).stat().st_size == found["after"] < found["before"]
            with Image.open(found["file"]) as image:
                image.load()
                if name == "a.jpg":              # upright, and still with its date
                    assert image.height > image.width and image.getexif().get(274, 1) == 1 and image.getexif()[306].startswith("2026")
    assert sizes == sorted(sizes) and sizes[0] < (shots / name).stat().st_size * .6


def test_see_through_png(tmp_path):
    image = photo((800, 600)).convert("RGBA")
    image.putalpha(Image.linear_gradient("L").resize((800, 600)))
    image.save(tmp_path / "a.png")
    found = compress(tmp_path / "a.png", "balanced", tmp_path / "o")
    with Image.open(found["file"]) as small:
        alpha = np.asarray(small.convert("RGBA"))[:, :, 3]
    assert alpha.min() < 20 and alpha.max() > 235


def test_nothing_to_gain(shots, tmp_path):
    first = compress(shots / "a.jpg", "small", tmp_path / "1")
    again = compress(first["file"], "small", tmp_path / "2")
    assert again["file"] is None and again["after"] == again["before"] and not list((tmp_path / "2").iterdir())


def scanned(path, signed=False):
    with pymupdf.open() as d:
        buffer = io.BytesIO(); photo().save(buffer, "JPEG", quality=95)
        page = d.new_page()
        page.insert_image((50, 100, 550, 475), stream=buffer.getvalue())
        page.insert_text((50, 60), "Kontrak nomor 12/III/2026", render_mode=3)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(50, 40, 200, 70), "uri": "https://example.com/"})
        d.new_page().insert_text((50, 60), "Second page")
        d.set_toc([[1, "One", 1], [1, "Two", 2]])
        if signed:
            form = d.get_new_xref()
            d.update_object(form, "<</Fields[]/SigFlags 3>>")
            d.xref_set_key(d.pdf_catalog(), "AcroForm", f"{form} 0 R")
        d.save(path)


def test_pdf(tmp_path):
    scanned(tmp_path / "a.pdf")
    sizes = []
    for level in ("small", "balanced", "best"):
        found = compress(tmp_path / "a.pdf", level, tmp_path / "o")
        sizes.append(found["after"])
        with pymupdf.open(found["file"]) as d:
            assert "Kontrak nomor 12/III/2026" in d[0].get_text() and d[0].get_links()[0]["uri"] == "https://example.com/"
            assert len(d.get_toc()) == 2 and d.page_count == 2
    assert sizes == sorted(sizes) and sizes[0] < found["before"] * .25


def test_refused(tmp_path):
    made = samples.make_all(tmp_path / "s") if (tmp_path / "s").mkdir() is None else None
    scanned(tmp_path / "signed.pdf", signed=True)
    (tmp_path / "bad.jpg").write_bytes(b"not a picture")
    frames = [Image.new("RGB", (20, 20), c) for c in ("red", "blue")]
    frames[0].save(tmp_path / "moves.webp", save_all=True, append_images=frames[1:])
    for file, words in ((tmp_path / "signed.pdf", "signature"), (made / "kunci.pdf", "password"), (tmp_path / "bad.jpg", "damaged"),
                        (tmp_path / "moves.webp", "moves"), (made / "word.docx", "compresses")):
        with pytest.raises(ConvertError, match=words):
            compress(file, "small", tmp_path / "o")
