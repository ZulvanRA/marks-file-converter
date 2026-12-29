"""Find the text and the codes in a picture, and where they are. Nothing is stored."""
import io
from pathlib import Path

from . import converter
from .converter import ConvertError, PageReader

PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
SHOWN = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}        # a browser shows these as they are


def scan(path, progress=lambda text: None):
    """Returns the picture for the window, and its lines and codes in reading order.

    Every position is a polygon of [x, y] points in the pixels of the picture.
    """
    import numpy as np
    from PIL import Image, ImageOps, UnidentifiedImageError
    path = Path(path)
    if path.suffix.lower() not in PICTURES:
        raise ConvertError("Marks reads text from PNG, JPG, WebP, BMP and TIFF pictures.")
    converter.check(path)
    try:
        with Image.open(path) as image:
            kind = SHOWN.get(image.format)
            turned = image.getexif().get(274, 1) != 1
            more = getattr(image, "n_frames", 1) > 1
            flat = ImageOps.exif_transpose(image).convert("RGBA")
        picture = Image.new("RGB", flat.size, "white")
        picture.paste(flat, mask=flat.getchannel("A"))
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as e:
        raise ConvertError("This picture could not be read. It may be damaged or too large.") from e
    if kind and not turned:
        data = path.read_bytes()
    else:
        buffer, kind = io.BytesIO(), "image/png"
        picture.save(buffer, "PNG", compress_level=1)
        data = buffer.getvalue()
    pixels = np.asarray(picture)
    progress("Looking for codes")
    codes = find_codes(pixels)
    progress("Reading the text")
    lines = [line for line in find_lines(pixels) if not any(holds(c["shape"], line["shape"]) for c in codes)]
    return {"type": kind, "data": data, "width": picture.width, "height": picture.height,
            "lines": in_reading_order(lines), "codes": codes, "more": more}


def find_codes(pixels):
    import zxingcpp
    found = []
    for code in zxingcpp.read_barcodes(pixels[:, :, ::-1].copy()):        # it expects BGR
        if code.valid and code.text:
            p = code.position
            found.append({"text": code.text, "kind": str(code.format),
                          "shape": [[c.x, c.y] for c in (p.top_left, p.top_right, p.bottom_right, p.bottom_left)]})
    return found


def find_lines(pixels):
    import numpy as np
    height, width = pixels.shape[:2]
    lines, turns = PageReader.read(pixels, words=True), 0
    if lines and PageReader.quality([line[:3] for line in lines])[1] < 0.85:       # maybe sideways or upside down
        step = max(1, round(min(height, width) / 900))
        best = PageReader.quality(PageReader.read(np.ascontiguousarray(pixels[::step, ::step])))[0]
        for k in (1, 2, 3):
            good = PageReader.quality(PageReader.read(np.ascontiguousarray(np.rot90(pixels[::step, ::step], k))))[0]
            if good > best * 1.1:
                best, turns = good, k
        if turns:
            lines = PageReader.read(np.ascontiguousarray(np.rot90(pixels, turns)), words=True)

    def back(points):
        """From the turned picture to the picture as it is shown."""
        change = {0: lambda x, y: (x, y), 1: lambda x, y: (width - y, x), 2: lambda x, y: (width - x, height - y),
                  3: lambda x, y: (y, height - x)}[turns]
        return [[round(float(v), 1) for v in change(x, y)] for x, y in points]

    found = []
    for box, text, _, words in lines:
        if not text.strip():
            continue
        parts, at = [], 0
        for word, _, shape in words or ():
            start = text.find(word, at)
            if shape is None or start < 0 or not word.strip():
                parts = []                       # not certain where the words are: use the line as a whole
                break
            at = start + len(word)
            parts.append({"start": start, "end": at, "shape": back(shape)})
        shape = back(box)
        # `order` is where the line is when the text stands upright.
        found.append({"text": text, "shape": shape, "words": parts or [{"start": 0, "end": len(text), "shape": shape}],
                      "order": (min(p[0] for p in box), min(p[1] for p in box), max(p[0] for p in box), max(p[1] for p in box))})
    return found


def holds(outer, inner):
    x, y = (sum(p[i] for p in inner) / len(inner) for i in (0, 1))
    return min(p[0] for p in outer) <= x <= max(p[0] for p in outer) and min(p[1] for p in outer) <= y <= max(p[1] for p in outer)


def in_reading_order(lines):
    """Lines that belong together stay together, so that a selection over several
    lines does not jump to the next column."""
    blocks = []                                  # [left, top, right, bottom, lines]
    for line in sorted(lines, key=lambda l: (l["order"][1], l["order"][0])):
        left, top, right, bottom = line.pop("order")
        tall = bottom - top
        for block in reversed(blocks):
            last = block[5]
            if (min(right, last[2]) > max(left, last[0]) and -0.5 * tall < top - last[3] < 0.9 * tall
                    and 0.6 < tall / max(last[3] - last[1], 1) < 1.7):
                block[:4] = min(left, block[0]), block[1], max(right, block[2]), max(bottom, block[3])
                block[4].append(line)
                block[5] = (left, top, right, bottom)
                break
        else:
            blocks.append([left, top, right, bottom, [line], (left, top, right, bottom)])
    rows = []                                    # blocks that start at about the same height
    for block in sorted(blocks, key=lambda b: b[1]):
        first = block[1] + (block[5][3] - block[5][1]) / 2
        if rows and block[1] < rows[-1][0]:
            rows[-1][1].append(block)
        else:
            rows.append([first, [block]])
    return [line for _, row in rows for block in sorted(row, key=lambda b: b[0]) for line in block[4]]
