import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
from marks.converter import ConvertError
from marks.scan import scan


def poster(path, turn=0, **save):
    """Two columns of text and a QR code."""
    import numpy as np
    import zxingcpp
    image = Image.new("RGB", (1000, 560), "white")
    draw, font = ImageDraw.Draw(image), ImageFont.truetype("arial.ttf", 28)
    for x, lines in ((30, ("Weekly and Planning", "every Tuesday at noon")), (520, ("Bring your laptop", "and a sharp pencil"))):
        for i, line in enumerate(lines):
            draw.text((x, 30 + i * 38), line, font=font, fill="black")
    code = zxingcpp.create_barcode("https://example.com/halo?x=1", zxingcpp.BarcodeFormat.QRCode)
    image.paste(Image.fromarray(np.array(code.to_image(scale=7))), (600, 220))
    image = image.rotate(turn, expand=True)
    image.save(path, **save)
    return image


def middle(shape):
    return sum(p[0] for p in shape) / 4, sum(p[1] for p in shape) / 4


def test_text_stays_in_its_column_and_words_have_places(tmp_path):
    poster(tmp_path / "a.png")
    found = scan(tmp_path / "a.png")
    assert [l["text"] for l in found["lines"]] == ["Weekly and Planning", "every Tuesday at noon", "Bring your laptop", "and a sharp pencil"]
    line = found["lines"][0]
    assert [line["text"][w["start"]:w["end"]] for w in line["words"]] == ["Weekly", "and", "Planning"]
    xs = [middle(w["shape"])[0] for w in line["words"]]
    assert xs == sorted(xs) and 30 < xs[0] < 140
    assert [(c["text"], c["kind"]) for c in found["codes"]] == [("https://example.com/halo?x=1", "QR Code")]
    x, y = middle(found["codes"][0]["shape"])
    assert x > 600 and y > 220 and (found["width"], found["height"], found["type"]) == (1000, 560, "image/png")


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_turned_pictures_have_the_right_places(tmp_path, turn):
    image = poster(tmp_path / "a.png", turn)
    found = scan(tmp_path / "a.png")
    assert "Weekly and Planning" in [l["text"] for l in found["lines"]] and found["codes"]
    word = next(l for l in found["lines"] if l["text"].startswith("Weekly"))["words"][0]
    x, y = {90: (80, 1000 - 0), 180: (1000 - 80, 560 - 48), 270: (560 - 48, 80)}[turn]
    if turn == 90:
        x, y = 48, 1000 - 80
    mx, my = middle(word["shape"])
    assert abs(mx - x) < 30 and abs(my - y) < 40 and image.size == (found["width"], found["height"])


def test_photo_turned_by_the_camera(tmp_path):
    exif = Image.Exif()
    exif[274] = 6
    poster(tmp_path / "a.jpg", 90, exif=exif)
    found = scan(tmp_path / "a.jpg")
    assert (found["width"], found["height"], found["type"]) == (1000, 560, "image/png")
    assert found["lines"][0]["text"] == "Weekly and Planning"


def test_empty_and_broken(tmp_path):
    Image.new("RGB", (300, 200), "white").save(tmp_path / "a.png")
    found = scan(tmp_path / "a.png")
    assert found["lines"] == [] and found["codes"] == []
    (tmp_path / "b.png").write_bytes(b"nope")
    for name in ("b.png", "none.png", "a.txt"):
        with pytest.raises((ConvertError, FileNotFoundError)):
            scan(tmp_path / name)
