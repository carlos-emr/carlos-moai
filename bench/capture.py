# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Run the bounded office decoder on an existing set of synthetic PDFs for replay."""

import argparse
import hashlib
import json
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .pipeline import prepare_worker


def capture(pair):
    from moai.workflow import decode

    source, dest = pair
    data = source.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        pages = decode(data, Path(tmp))
    record = {"sha256": digest, "pages": pages, "ms": round((time.perf_counter() - start) * 1000)}
    pending = dest.with_suffix(".tmp")
    pending.write_text(json.dumps(record, ensure_ascii=False))
    pending.replace(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", choices=range(1, 5), type=int, default=3)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    items = [(p, args.output / (p.stem + ".json")) for p in sorted(args.cases.glob("*.pdf"))]
    if not items:
        parser.error("No synthetic cases found")
    prepare_worker()
    with ProcessPoolExecutor(max_workers=args.jobs, initializer=prepare_worker) as pool:
        for index, _ in enumerate(pool.map(capture, items), 1):
            if index % 25 == 0 or index == len(items):
                print(f"Decoded {index}/{len(items)}", flush=True)


if __name__ == "__main__":
    main()
