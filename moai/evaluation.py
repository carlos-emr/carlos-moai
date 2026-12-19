# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Offline comparisons of evidence skills on synthetic documents. No office or EMR access."""

import json
from datetime import date

from jsonschema import Draft202012Validator

from .skills import ROOT, describe, unique

CONTRACT = Draft202012Validator(json.loads((ROOT / "contracts/suggestion.schema.json").read_text()))
CATEGORIES = {
    key: dict(spec, terms="", native=spec["type"])
    for key, spec in json.loads((ROOT / "defaults/carlos/document-types.json").read_text()).items()
}
CASES = json.loads((ROOT / "examples/classification-cases.json").read_text())


def validate(raw, pages, categories):
    """Validate references before scoring. A real quote alone cannot prove semantic correctness."""
    if len(raw) > 4096:
        raise ValueError()
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if not CONTRACT.is_valid(data):
        raise ValueError()
    result = {}
    for field, candidate in data.items():
        if candidate is None:
            result[field] = None
            continue
        number = candidate["page"]
        if type(number) is not int or number > len(pages):
            raise ValueError()
        quote = candidate["quote"]
        if quote not in pages[number - 1].split("MOAI/1", 1)[0]:
            raise ValueError()
        value = candidate["value"]
        if field == "category":
            if value not in categories:
                raise ValueError()
        elif date.fromisoformat(value).isoformat() != value or value not in quote:
            raise ValueError()
        result[field] = value
    return result


def baseline(pages):
    record = describe([dict(text=text, method="Text") for text in pages], CATEGORIES)
    return {k: record[k] or None for k in ("category", "date")}


def score(predict):
    totals = dict(
        cases=len(CASES),
        classified=0,
        correct=0,
        abstained=0,
        unknown=0,
        wrong=0,
        missed=0,
        dates_correct=0,
        invalid=0,
    )
    differences = []
    for case in CASES:
        expected = case["category"]
        totals["unknown"] += expected is None
        try:
            actual = predict(case["id"], case["pages"])
        except (ValueError, RecursionError):
            totals["invalid"] += 1
            differences.append(case["id"])
            continue
        category = actual["category"]
        totals["classified"] += category is not None
        if category == expected:
            totals["abstained" if category is None else "correct"] += 1
        else:
            totals["missed" if category is None else "wrong"] += 1
        totals["dates_correct"] += actual["date"] == case["date"]
        if category != expected or actual["date"] != case["date"]:
            differences.append(case["id"])
    return dict(totals, differences=differences)
