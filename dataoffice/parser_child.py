"""Runs under python -I in a resource-limited subprocess. No application imports or credentials."""

import csv
import io
import json
import resource
import subprocess
import sys
import warnings
from pathlib import Path

resource.setrlimit(resource.RLIMIT_AS, (768 * 2**20,) * 2)
resource.setrlimit(resource.RLIMIT_CPU, (32, 35))
resource.setrlimit(resource.RLIMIT_FSIZE, (14 * 2**20,) * 2)
resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))

import pypdfium2 as pdfium  # noqa: E402
from PIL import Image, ImageOps  # noqa: E402
from pypdf import PdfReader  # noqa: E402

Image.MAX_IMAGE_PIXELS = 12_000_000
warnings.simplefilter("error", Image.DecompressionBombWarning)


def ocr(image):
    buf = io.BytesIO()
    image.save(buf, "PNG")
    langs = subprocess.check_output(["tesseract", "--list-langs"], timeout=3).splitlines()
    language = "eng+rus" if b"rus" in langs else "eng"
    out = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", language, "--psm", "6", "tsv"],
        input=buf.getvalue(),
        capture_output=True,
        check=True,
        timeout=14,
    )
    groups = {}
    for word in csv.DictReader(io.StringIO(out.stdout.decode()), delimiter="\t", quoting=csv.QUOTE_NONE):
        if word["level"] != "5" or not word["text"]:
            continue
        idx = tuple(word[k] for k in ["block_num", "par_num", "line_num"])
        groups.setdefault(idx, []).append(word)
    result = []
    for group in groups.values():
        xs = [int(w["left"]) for w in group]
        ys = [int(w["top"]) for w in group]
        xe = [x + int(w["width"]) for x, w in zip(xs, group, strict=True)]
        ye = [y + int(w["height"]) for y, w in zip(ys, group, strict=True)]
        result.append(
            dict(
                text=" ".join(w["text"] for w in group),
                confidence=round(min(float(w["conf"]) for w in group) / 100, 3),
                bbox=[
                    min(xs) / image.width,
                    min(ys) / image.height,
                    max(xe) / image.width,
                    max(ye) / image.height,
                ],
            )
        )
    return result, "tesseract:" + language


def pages(path, ext):
    if ext != "pdf":
        with Image.open(path, formats=["JPEG", "PNG"]) as original:
            if getattr(original, "n_frames", 1) != 1:
                raise ValueError("Animated image not supported")
            image = ImageOps.exif_transpose(original).convert("RGB")
            image.thumbnail((2400, 2800))
            yield image, ""
        return
    reader = PdfReader(path, strict=True)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 5:
        raise ValueError("Page limit")
    root = reader.root_object
    if any(k in root for k in ("/OpenAction", "/AA", "/AF", "/AcroForm")):
        raise ValueError("Interactive PDF not supported")
    if "/Names" in root and any(k in root["/Names"] for k in ("/EmbeddedFiles", "/JavaScript")):
        raise ValueError("Embedded content not supported")
    for p in reader.pages:
        if any(k in p for k in ("/AA", "/Annots", "/AF")):
            raise ValueError("Active page content not supported")
    with pdfium.PdfDocument(str(path)) as doc:
        if len(doc) != len(reader.pages):
            raise ValueError("Inconsistent PDF structure")
        for i, page in enumerate(reader.pages):
            layer = page.extract_text() or ""
            view = doc[i]
            w, h = view.get_size()
            if not 16 <= min(w, h) or max(w, h) > 4000:
                raise ValueError("Invalid page dimensions")
            bitmap = view.render(scale=min(2.6, 2300 / max(w, h)), draw_annots=False)
            yield bitmap.to_pil().convert("RGB"), layer
            bitmap.close()
            view.close()


def main():
    result = []
    for i, (image, text) in enumerate(pages(Path(sys.argv[1]), sys.argv[2]), 1):
        if len(text.strip()) > 20:
            lines = [
                dict(text=line, confidence=1, bbox=None) for line in text.splitlines() if line.strip()
            ]
            mode = "text"
        else:
            lines, mode = ocr(image)
        if sum(len(x["text"]) for x in lines) > 40_000 or len(lines) > 800:
            raise ValueError("Content limit")
        image.thumbnail((1200, 1600))
        image.save(f"{i}.png", format="PNG")
        result.append(dict(lines=lines, mode=mode))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
