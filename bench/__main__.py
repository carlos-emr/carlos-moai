# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Stream one portable archive to stdout. Progress and errors go to stderr."""

import argparse
import hashlib
import json
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from django.conf import settings

from moai import __version__
from moai.inference import excerpt_settings

from .cases import ROOT, VERSION, generate, patient_snapshot, result
from .pipeline import prepare_worker, run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--suite", choices=("quick", "standard", "full", "native", "image-only"), default="standard"
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--copies", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=3)
    parser.add_argument(
        "--compare", action="store_true", help="Read a prior results.json from stdin."
    )
    parser.add_argument("--cases", type=Path, help="Use existing synthetic PDFs")
    parser.add_argument("--decoded", type=Path, help="Replay previously decoded PDFs by digest")
    parser.add_argument(
        "--require-ai",
        action="store_true",
        help="Require successful inference on every patient fax",
    )
    args = parser.parse_args()
    if args.decoded and not args.cases:
        parser.error("--decoded requires --cases")
    previous = {}
    if args.compare:
        data = sys.stdin.buffer.read(32 * 1024 * 1024 + 1)
        if len(data) > 32 * 1024 * 1024:
            parser.error("Prior result too large")
        last = json.loads(data)
        if last["version"] != VERSION:
            parser.error("Different benchmark versions")
        previous = {row["id"]: row for row in last["rows"]}
    start = time.monotonic()
    items = list(generate(args.suite, args.seed, args.copies))
    results = []
    # Compute the revision on the actual Python code, including uncommitted edits.
    fingerprint = hashlib.sha256()
    for source in [
        "moai/skills.py",
        "moai/document_types.py",
        "moai/attention.py",
        "moai/mail.py",
        "moai/dates.py",
        "moai/region_ocr.py",
        "moai/fax_checks.py",
        "moai/inference.py",
        "moai/inbox.py",
        "moai/semantic.py",
        "moai/pipeline.py",
        "moai/purpose.py",
        "moai/recheck.py",
        "moai/identity.py",
        "moai/labels.py",
        "moai/patient_fields.py",
        "moai/statements.py",
        "bench/patients.py",
        "moai/providers.py",
        "requirements-ai.txt",
        "moai/extract.py",
        "moai/workflow.py",
        "bench/mock_carlos.py",
        "bench/pipeline.py",
        "bench/cases.py",
        "bench/render.py",
        "bench/rosters.py",
        "defaults/carlos/document-types.json",
    ]:
        fingerprint.update((ROOT.parent / source).read_bytes())
    revision = fingerprint.hexdigest()
    print(
        f"{len(items)} synthetic faxes, {args.jobs} workers, no EMR access",
        file=sys.stderr,
    )
    # Initialize Django before forking to avoid a first-use key race in the empty tmpfs.
    prepare_worker()
    runner = partial(
        run, cases=args.cases, decoded=args.decoded, copy_primary_provider=settings.COPY_MRP
    )
    with zipfile.ZipFile(sys.stdout.buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as bundle:
        for iteration, size in sorted({(r["iteration"], len(r["roster"])) for _, r, _ in items}):
            patients, _ = patient_snapshot(args.seed, iteration, size)
            bundle.writestr(f"patient-directories/{iteration}-{size}.json", patients)
        with ProcessPoolExecutor(max_workers=args.jobs, initializer=prepare_worker) as pool:
            for i, (item, output) in enumerate(zip(items, pool.map(runner, items), strict=True), 1):
                row = result(item, output, previous, copy_primary_provider=settings.COPY_MRP)
                if args.require_ai and (
                    not output[2]
                    or row["analysis"]["status"] in ("disabled", "empty", "failed")
                    or row["analysis"].get("recheck", {}).get("status") == "failed"
                ):
                    raise RuntimeError(f"Model or decoder unavailable for {row['id']}")
                results.append(row)
                bundle.writestr(f"cases/{row['id']}.pdf", output[1])
                bundle.writestr(f"text/{row['id']}.json", json.dumps(output[2], ensure_ascii=False))
                if i % 20 == 0 or i == len(items):
                    print(
                        f"{i}/{len(items)}  {int(time.monotonic() - start)}s",
                        file=sys.stderr,
                    )
        if previous and not any(row["change"] for row in results):
            parser.error("No identical PDFs with matching expected outcomes in the prior run")
        document = dict(
            appVersion=__version__,
            version=VERSION,
            revision=revision,
            replay=bool(args.decoded),
            copyMRP=settings.COPY_MRP,
            excerptMode=excerpt_settings()[0],
            excerptPages=excerpt_settings()[1],
            suite=args.suite,
            seed=args.seed,
            copies=args.copies,
            elapsed=round(time.monotonic() - start, 1),
            rows=results,
        )
        bundle.write(ROOT.parent / "LICENSE", "LICENSE")
        bundle.writestr("results.json", json.dumps(document, indent=2, ensure_ascii=False))
        bundle.writestr(
            "references.txt",
            "\n\n".join(f.read_text() for f in sorted((ROOT / "corpus").glob("*.sources.txt"))),
        )
        from .report import write

        write(bundle, document)


if __name__ == "__main__":
    main()
