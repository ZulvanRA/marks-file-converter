"""Make a picture or a PDF smaller. The type stays the same, and so does the text of a PDF."""
import io
from pathlib import Path

from . import converter
from .converter import ConvertError

KINDS = (".pdf", ".jpg", ".jpeg", ".png", ".webp", ".bmp")
LEVELS = {                       # longest side and quality of a photo, colours of a PNG, and dpi and quality inside a PDF
    "small": {"side": 1600, "quality": 55, "colors": 96, "dpi": 130, "inside": 45},
    "balanced": {"side": 2560, "quality": 74, "colors": 256, "dpi": 170, "inside": 62},
    "best": {"side": None, "quality": 86, "colors": None, "dpi": 240, "inside": 82},
}
WORTH = 0.97                     # a result that saves less than this is not worth a new file


def compress(path, level, out, progress=lambda text: None):
    """Returns the sizes, and the new file, or no file if it would not be smaller."""
    path, out = Path(path), Path(out)
    suffix = path.suffix.lower()
    if suffix not in KINDS:
        raise ConvertError("Marks compresses PDF, JPG, PNG, WebP and BMP files.")
    converter.check(path)
    out.mkdir(parents=True, exist_ok=True)
    progress("Making it smaller")
    try:
        data = pdf(path, LEVELS[level]) if suffix == ".pdf" else picture(path, LEVELS[level])
    except (ConvertError, MemoryError):
        raise
    except Exception as e:
        raise ConvertError("This file could not be read. It may be damaged.") from e
    before = path.stat().st_size
    if len(data) > before * WORTH:
        return {"before": before, "after": before, "file": None}
    target = out / f"{level}{'.png' if suffix == '.bmp' else suffix}"
    target.write_bytes(data)
    return {"before": before, "after": len(data), "file": str(target)}


def picture(path, how):
    from PIL import Image, ImageOps
    with Image.open(path) as image:
        kind = "JPEG" if image.format == "MPO" else image.format
        if kind not in ("JPEG", "PNG", "WEBP", "BMP"):
            raise ConvertError("This picture is of another type than its name says.")
        if kind != "JPEG" and getattr(image, "n_frames", 1) > 1:
            raise ConvertError("This picture moves. Marks can only compress still pictures.")
        profile = image.info.get("icc_profile")
        image.load()
        shown = ImageOps.exif_transpose(image)
        exif = shown.getexif()
    if how["side"] and max(shown.size) > how["side"] and not shown.mode.startswith(("I", "F")):
        if shown.mode in ("P", "1"):
            shown = shown.convert("RGBA" if "transparency" in shown.info else "RGB")
        shown.thumbnail((how["side"], how["side"]), Image.Resampling.LANCZOS)
    keep = {"exif": exif.tobytes()} if len(exif) else {}
    if profile:
        keep["icc_profile"] = profile
    if kind == "JPEG":
        return saved(shown, "JPEG", quality=how["quality"], optimize=True, progressive=True, **keep)
    if kind == "WEBP":
        return saved(shown, "WEBP", quality=how["quality"], method=5, **keep)
    results = [saved(shown, "PNG", optimize=True, **keep)]
    if how["colors"] and shown.mode in ("RGB", "RGBA", "LA"):
        few = shown.convert("RGBA").quantize(how["colors"], Image.Quantize.FASTOCTREE) if shown.has_transparency_data \
            else shown.convert("RGB").quantize(how["colors"], Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)
        results.append(saved(few, "PNG", optimize=True, **keep))
    return min(results, key=len)


def saved(image, kind, **options):
    buffer = io.BytesIO()
    image.save(buffer, kind, **options)
    return buffer.getvalue()


def pdf(path, how):
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    with pymupdf.open(path) as source:
        if source.needs_pass:
            raise ConvertError("This PDF is locked with a password. Remove the password, then add it again.")
        if not source.page_count:
            raise ConvertError("This PDF has no pages.")
        if signed(source):
            raise ConvertError("This PDF has a digital signature. A smaller copy would make the signature invalid, so Marks leaves it as it is.")
        wanted = content(source)
    for fonts in (True, False):                  # once more without touching the fonts if any text would change
        with pymupdf.open(path) as document:
            document.rewrite_images(dpi_threshold=how["dpi"] + 15, dpi_target=how["dpi"], quality=how["inside"], bitonal=False)
            if fonts:
                try:
                    document.subset_fonts()
                except Exception:
                    continue
            data = document.tobytes(garbage=4, deflate=True, use_objstms=1, encryption=pymupdf.PDF_ENCRYPT_KEEP)
        with pymupdf.open(stream=data, filetype="pdf") as result:
            if content(result) == wanted:
                return data
    raise ConvertError("This PDF cannot be made smaller without changing its text.")


def signed(document):
    if document.get_sigflags() in (2, 3):
        return True
    return any(w.field_type_string == "Signature" and w.is_signed for page in document for w in page.widgets() or ())


def content(document):
    """What must stay the same: the text, the links and the bookmarks."""
    return [(page.get_text(), [link.get("uri") for link in page.get_links()]) for page in document], document.get_toc()
