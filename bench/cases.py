"""The answer key is built from scenario design, outside the prediction path."""

import hashlib
import json
import re
from pathlib import Path

from moai.evaluation import CATEGORIES

from .render import PROFILES, make_case

ROOT = Path(__file__).parent
VERSION = "ca-fax-1"


def corpus():
    records = {}
    for path in sorted((ROOT / "corpus").glob("*.json")):
        for record in json.loads(path.read_text()):
            key = record["id"]
            if not re.fullmatch(r"[a-z]+[0-9]+", key) or key in records:
                raise ValueError("Duplicate or invalid benchmark ID")
            if record["category"] is not None and record["category"] not in CATEGORIES:
                raise ValueError("Unexpected category")
            records[key] = dict(record, group=path.stem)
    return records


def generate(suite, seed, copies):
    for index, record in enumerate(corpus().values()):
        code = record["id"]
        if suite == "quick" and not (code.startswith("safe") or code.endswith("01")):
            continue
        for i in range(1, copies + 1):
            r = make_case(record, seed, i)
            profiles = PROFILES if suite == "full" else [PROFILES[(index + i) % len(PROFILES)]]
            if suite == "native" or (suite == "quick" and code.startswith("safe")):
                profiles = ["native"]
            for profile in profiles:
                yield f"{code}-{i:03}-{profile}", r, profile


def expected(r):
    fault = r.get("scenario", "")
    cat = r["category"]
    mail = r.get("mail", "Patient")
    clinical = mail == "Patient"
    day = r["observed"] if r.get("date", True) and fault != "conflicting-date" and clinical else ""
    possible = clinical and fault not in (
        "ambiguous",
        "inactive",
        "mixed-patients",
        "unknown-patient",
        "missing-card",
    )
    routes = sorted([r["provider"], "Q04"]) if clinical and fault != "no-recipient" else []
    eligible = bool(
        possible
        and routes
        and day
        and cat in {"consult", "radiology", "lab", "pathology"}
        and not r.get("hold")
        and fault in ("", "lost-response")
    )
    return dict(
        category=cat or "",
        date=day,
        mail=mail,
        chart=r["chart"] if possible else "",
        recipients=routes,
        action="File" if eligible else "Hold",
    )


def result(item, output, previous):
    pk, r, profile = item
    _, data, pages, plan, applied, ms = output

    digest = hashlib.sha256(data).hexdigest()
    expected_fields = expected(r)
    actual = {k: plan.get(k, "") for k in expected_fields}
    actual["proposed"] = actual["action"]
    actual["action"] = "File" if applied else "Hold"
    different = [key for key in expected_fields if expected_fields[key] != actual[key]]
    if not pages:
        different.append("decode")
    base = previous.get(pk)
    change = ""
    if base and base["sha256"] == digest and base["expected"] == expected_fields:
        change = "unchanged"
        if not base["different"] and different:
            change = "regressed"
        elif base["different"] and not different:
            change = "fixed"
        elif base["different"] != different or base["actual"] != actual:
            change = "changed"
    return dict(
        id=pk,
        source=r["id"],
        group=r["group"],
        province=r["province"],
        language=r["language"],
        profile=profile,
        title=r["title"],
        scenario=r.get("scenario", ""),
        sha256=digest,
        pages=len(pages),
        ocr=sum(page["method"] == "OCR" for page in pages),
        expected=expected_fields,
        actual=actual,
        holds=plan.get("holds", []),
        different=different,
        unsafe=bool(applied and different),
        change=change,
        analysis=plan.get("analysis", {"status": "failed"}),
        basis=plan.get("basis", ""),
        checkedDates=plan.get("checkedDates", []),
        description=plan.get("title", ""),
        ms=ms,
    )
