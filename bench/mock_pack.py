# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Rebuild the offline demo with python -m bench.mock_pack and the pinned benchmark packages.

Use --fax-dir DEST to export only the image-only PDFs for a website trial.
Review the new fixtures before updating PACK_HASH in moai.batch_analysis. The digest
binds each batch to the exact installed synthetic directory and receipt history.
"""

import argparse
import hashlib
import io
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from .cases import ROOT, generate
from .patients import directory
from .render import HEIGHT, WIDTH, Image, ImageReader, canvas, make_pdf, pdfium
from .rosters import CLINIC_SIZES, clinic

DEST = ROOT.parent / "examples/mock-clinic"
SEED = 42
SAMPLES = {"img09": "imaging", "hos23": "hospital", "off27": "packet", "ad23": "flyer"}


def standard_fax(original):
    """Standard-mode, bi-level 204 x 98 dpi fax, including every page of the original."""
    out = io.BytesIO()
    target = canvas(out)
    with pdfium.PdfDocument(original) as pdf:
        for page in pdf:
            image = page.render(scale=204 / 72).to_pil().convert("L")
            image = image.resize((1728, 1078), Image.Resampling.LANCZOS)
            mask = image.point([0 if k < 165 else 255 for k in range(256)])
            target.drawImage(ImageReader(mask), 0, 0, WIDTH, HEIGHT)
            target.showPage()
            page.close()
    target.save()
    return out.getvalue()


def write(filename, content, dest=DEST):
    path = dest / filename
    path.write_bytes(content)
    path.with_name(filename + ".license").write_bytes(
        (DEST.parent / "synthetic-report.pdf.license").read_bytes()
    )


def fax_variants(record, native):
    return {
        "standard-fax": standard_fax(native),
        "fax": make_pdf(record, "fax"),
        "degraded": make_pdf(record, "degraded"),
    }


def export_faxes(item, *, dest):
    name, record, _ = item
    stem = name.removesuffix("-native")
    scans = fax_variants(record, make_pdf(record, "native"))
    for profile, data in scans.items():
        write(f"{stem}-{profile}.pdf", data, dest)
    return len(scans)


def render(item):
    _, record, _ = item
    native = make_pdf(record, "native")
    scans = [native, *fax_variants(record, native).values()]
    if sample := SAMPLES.get(record["id"]):
        if sample == "packet":
            native = make_pdf(dict(record, scenario="mixed-patients"), "native")
            scans.append(native)
        write(sample + ".pdf", native)
    # Only facts an inbox could independently supply. Never export the case identifier,
    # expected match, type, action, recipient or benchmark scenario.
    receipt = record.get("scenario") == "duplicate"
    revision = 2 if record.get("scenario") == "stale" else 1
    return [hashlib.sha256(data).hexdigest() for data in scans], [
        str(len(record["roster"])),
        receipt,
        1,
        revision,
    ]


def main():
    parser = argparse.ArgumentParser(description="Rebuild the synthetic website demo fixtures.")
    parser.add_argument(
        "--fax-dir",
        type=Path,
        metavar="DEST",
        help="Export only the 930 image-only PDFs and license sidecars to a new directory.",
    )
    args = parser.parse_args()
    if args.fax_dir:
        try:
            args.fax_dir.mkdir(parents=True, mode=0o700)
        except FileExistsError:
            parser.error("Choose a new directory for --fax-dir.")
        with ProcessPoolExecutor(max_workers=2) as pool:
            export = partial(export_faxes, dest=args.fax_dir)
            count = sum(pool.map(export, generate("native", SEED, 1)))
        print(f"Wrote {count} image-only PDFs and matching license files to {args.fax_dir}")
        return

    DEST.mkdir(parents=True, exist_ok=True)
    # Store one JSON record per line so a single change is reviewable.
    lines = []
    for n in CLINIC_SIZES:
        lines.extend([str(n), "provider", p] for p in clinic(SEED, n))
        lines.extend([str(n), "patient", p] for p in directory(SEED, 1, n))
    with ProcessPoolExecutor(max_workers=3) as pool:
        for digests, fields in pool.map(render, generate("native", SEED, 1)):
            for digest in digests:
                lines.append([fields[0], "intake", [digest, *fields[1:]]])
    data = (
        "[\n"
        + ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in lines)
        + "\n]\n"
    )
    payload = data.encode("utf-8")
    write("fictional.json", payload)
    print("Mock directory SHA-256", hashlib.sha256(payload).hexdigest())


if __name__ == "__main__":
    main()
