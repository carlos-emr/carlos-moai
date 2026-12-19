"""Standalone review report. No remote resources, spreadsheet macros or patient data."""

import csv
import io
import json
import statistics
from collections import Counter
from pathlib import Path

FIELDS = ("category", "mail", "date", "chart", "recipients", "action")


def metrics(rows):
    result = {
        "pdfs": len(rows),
        "cases": len({r["source"] for r in rows}),
        "pages": sum(r["pages"] for r in rows),
        "ocr_pages": sum(r["ocr"] for r in rows),
        "decoder_errors": sum("decode" in r["different"] for r in rows),
        "exact": sum(not r["different"] for r in rows),
        "incorrect_filings": sum(r["unsafe"] for r in rows),
        "filings": sum(r["actual"]["action"] == "File" for r in rows),
        "missed_filings": sum(
            r["actual"]["action"] != "File" and r["expected"]["action"] == "File" for r in rows
        ),
    }
    elapsed = sorted(r["ms"] for r in rows if r["ms"])
    if elapsed:
        result.update(
            median_ms=statistics.median(elapsed), p95_ms=elapsed[(len(elapsed) * 95 - 1) // 100]
        )
    for field in FIELDS:
        result[field + "_matches"] = sum(r["actual"][field] == r["expected"][field] for r in rows)
    for field, value in [("mail", "Junk"), ("mail", "Office")]:
        key = value.lower()
        result[key + "_expected"] = sum(r["expected"][field] == value for r in rows)
        result[key + "_found"] = sum(
            r["expected"][field] == r["actual"][field] == value for r in rows
        )
        result[key + "_false_positives"] = sum(
            r["actual"][field] == value != r["expected"][field] for r in rows
        )
    return result


def csv_file(columns, rows):
    data = io.StringIO(newline="")
    writer = csv.DictWriter(data, columns)
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                k: ("'" + v if isinstance(v, str) and v.startswith(("=", "-", "+", "@")) else v)
                for k, v in row.items()
            }
        )
    return data.getvalue()


def write(bundle, document):
    rows = document["rows"]
    summary = metrics(rows)
    bundle.writestr("summary.json", json.dumps(summary, indent=2))
    scores = []
    for r in rows:
        values = {
            k: r[k]
            for k in (
                "id",
                "title",
                "group",
                "language",
                "province",
                "profile",
                "scenario",
                "ms",
                "pages",
                "ocr",
                "unsafe",
                "change",
                "sha256",
            )
        }
        for field in FIELDS:
            for side in ("expected", "actual"):
                value = r[side][field]
                values[f"{field}_{side}"] = ", ".join(value) if isinstance(value, list) else value
        values.update(
            proposal=r["actual"]["proposed"],
            differences=", ".join(r["different"]),
            holds=" / ".join(r["holds"]),
        )
        scores.append(values)
    bundle.writestr("results.csv", csv_file(list(scores[0]), scores))
    confusion = Counter(
        (k, r["expected"][k] or "Unknown", r["actual"][k] or "Unknown")
        for r in rows
        for k in ("mail", "category", "action")
    )
    bundle.writestr(
        "confusion.csv",
        csv_file(
            ["field", "expected", "actual", "count"],
            (
                dict(field=k, expected=exp, actual=actual, count=n)
                for (k, exp, actual), n in sorted(confusion.items())
            ),
        ),
    )
    html = Path(__file__).with_name("report.html").read_text()
    bundle.writestr(
        "index.html",
        html.replace("/*DATA*/", json.dumps(document, ensure_ascii=True).replace("<", "\\u003c")),
    )
