"""Standalone review report. No remote resources, spreadsheet macros or patient data."""

import csv
import io
import json
import statistics
from collections import Counter
from pathlib import Path

FIELDS = ("category", "mail", "date", "chart", "recipients", "action")


def metrics(rows):
    rechecked = [r for r in rows if "recheck" in r["analysis"]]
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
    result.update(
        eligible=sum(r["expected"]["action"] == "File" for r in rows),
        correct_filings=sum(r["actual"]["action"] == "File" and not r["different"] for r in rows),
        retained=sum(r["actual"]["action"] == "Hold" for r in rows),
        incorrect_charts=sum(
            bool(r["actual"]["chart"]) and "chart" in r["different"] for r in rows
        ),
        model_status=dict(Counter(r["analysis"]["status"] for r in rows)),
        models=dict(
            Counter(r["analysis"]["model"] for r in rows if r["analysis"]["status"] == "ok")
        ),
        confirmed_scan_dates=sum(bool(r["checkedDates"]) for r in rows),
        model_disagreements=sum(
            "Classifier and report evidence disagree" in r["holds"] for r in rows
        ),
        rechecks=dict(Counter(r["analysis"]["recheck"]["status"] for r in rechecked)),
        rechecked_filings=sum(r["actual"]["action"] == "File" for r in rechecked),
        hold_reasons=dict(Counter(h for r in rows for h in r["holds"])),
        paired=dict(Counter(r["change"] for r in rows if r["change"])),
    )
    elapsed = sorted(r["ms"] for r in rows if r["ms"])
    if elapsed:
        result.update(
            median_ms=statistics.median(elapsed),
            p95_ms=elapsed[(len(elapsed) * 95 - 1) // 100],
        )
    for field in FIELDS:
        result[field + "_matches"] = sum(r["actual"][field] == r["expected"][field] for r in rows)
        positive = [r for r in rows if r["expected"][field]]
        result[field + "_present"] = len(positive)
        result[field + "_present_matches"] = sum(field not in r["different"] for r in positive)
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
        review = r["analysis"].get("recheck", {})
        values.update(
            proposal=r["actual"]["proposed"],
            model=r["analysis"].get("model", ""),
            inference=r["analysis"]["status"],
            hint=r["analysis"].get("purpose", ""),
            ranked=", ".join(r["analysis"].get("ranked", [])),
            recheck=review.get("status", ""),
            second_hint=review.get("purpose", ""),
            result_page=review.get("page", ""),
            result_quote=review.get("quote", ""),
            inspected_pages=" ".join(map(str, r["analysis"].get("pages", []))),
            basis=r["basis"],
            description=r["description"],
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
