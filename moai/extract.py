# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Bounded document decoder. Invoked in a child process, with no Django or adapter imports."""

import io
import json
import os
import resource
import sys
import warnings
from pathlib import Path

MAX_PAGES = 100
MAX_PIXELS = 40_000_000
MAX_TEXT = 80_000


def read_pages(data):
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    if data.startswith(b"%PDF-"):
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(data)
        if not 0 < len(pdf) <= MAX_PAGES:
            raise ValueError("pages")
        for page in pdf:
            w, h = page.get_size()
            if min(w, h) <= 0 or w * h > MAX_PIXELS:
                raise ValueError("size")
            scale = min(2.5, 2400 / max(w, h))
            bitmap = page.render(scale=scale)
            image = bitmap.to_pil().copy()
            text = page.get_textpage().get_text_bounded()
            yield image, text
            page.close()
        pdf.close()
    else:
        image = Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "TIFF"])
        if not 0 < image.n_frames <= MAX_PAGES:
            raise ValueError("pages")
        for n in range(image.n_frames):
            image.seek(n)
            if image.width * image.height > MAX_PIXELS:
                raise ValueError("size")
            yield ImageOps.exif_transpose(image).convert("RGB"), ""


def main():
    resource.setrlimit(resource.RLIMIT_CPU, (90, 100))
    resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (20_000_000, 20_000_000))
    models = os.getenv("MOAI_OCR_MODELS")
    result = []
    api = None
    remaining = int(os.environ.get("MOAI_RENDER_LIMIT", "0"))
    total = 0
    for index, (image, text) in enumerate(read_pages(sys.stdin.buffer.read()), 1):
        source = "Text"
        checks = []
        panel = {}
        fax = {}
        if sum(c.isalpha() for c in text) < 30:
            from tesserocr import PyTessBaseAPI

            if api is None:
                directory = os.environ["MOAI_TESSDATA"]
                languages = "eng+fra" if Path(directory, "fra.traineddata").exists() else "eng"
                api = PyTessBaseAPI(path=directory, lang=languages)
            scan = image
            if models:
                # -I removes the script directory. Only allow the packaged sibling module.
                if str(Path(__file__).resolve().parent) not in sys.path:
                    sys.path.insert(0, str(Path(__file__).resolve().parent))
                import fax_checks
                import region_ocr

                scan = region_ocr.straighten(image)
            api.SetImage(scan)
            text = api.GetUTF8Text()
            if models:
                checks = region_ocr.corroborate(api, scan, models)
                panel = region_ocr.patient_readings(api, scan, directory, models)
            source = "OCR"
        text = "\n".join(row.strip() for row in text.splitlines() if row.strip())
        if models and source == "OCR":
            fax = region_ocr.fax_evidence(api, scan, models, fax_checks.requested(text, index))
        total += len(text) + sum(map(len, panel.get("readings", ())))
        if total > 500000 or len(text) > MAX_TEXT:
            raise ValueError("length")
        image.thumbnail((1400, 1850))
        output = Path(f"{index}.jpg")
        if "MOAI_RENDER_LIMIT" in os.environ:
            with io.BytesIO() as encoded:
                image.convert("RGB").save(encoded, format="JPEG", quality=88)
                remaining -= encoded.tell()
                if remaining < 0:
                    raise ValueError("render budget")
                output.write_bytes(encoded.getbuffer())
        else:
            image.convert("RGB").save(output, quality=88)
        result.append(dict(text=text, method=source, regions=checks, **fax))
        if panel:
            result[-1]["patientPanel"] = panel
    if not result:
        raise ValueError("empty")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
