# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Classify decoded synthetic cases without access to the benchmark answer key."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from moai import inference


def classify(pair):
    src, dest = pair
    model = inference.configured()
    record = json.loads(src.read_text())
    key = model.fingerprint(inference.excerpt(record["pages"]))
    if dest.exists() and json.loads(dest.read_text())["input"] == key:
        return
    start = time.perf_counter()
    result = inference.predict(record["pages"], model)
    if result["status"] != "ok":
        raise RuntimeError(f"No complete model result for {src.name}")
    output = {
        "input": key,
        "analysis": result,
        "ms": round(1000 * (time.perf_counter() - start)),
    }
    temp = dest.with_suffix(".tmp")
    temp.write_text(json.dumps(output))
    temp.replace(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("decoded", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=4)
    args = parser.parse_args()
    if not inference.configured():
        parser.error("Configure a local model first")
    args.output.mkdir(exist_ok=True, parents=True)
    items = [(src, args.output / src.name) for src in sorted(args.decoded.glob("*.json"))]
    if not items:
        parser.error("No decoded synthetic documents found")
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for i, _ in enumerate(pool.map(classify, items), 1):
            if i % 25 == 0 or i == len(items):
                print(f"Classified {i}/{len(items)}", flush=True)


if __name__ == "__main__":
    main()
