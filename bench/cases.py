# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The answer key is built from scenario design, outside the prediction path."""

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from moai.evaluation import CATEGORIES

from .patients import directory
from .render import PROFILES, make_case

ROOT = Path(__file__).parent
# Version 5 distinguishes completed assignments from unread review copies kept in intake.
VERSION = "ca-fax-5"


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


@lru_cache(maxsize=50)
def patient_snapshot(seed, iteration, size):
    data = json.dumps(directory(seed, iteration, size), sort_keys=True, ensure_ascii=False).encode()
    return data, hashlib.sha256(data).hexdigest()


def printed(r):
    mixed = r.get("scenario") == "mixed-patients"
    return dict(
        name=f"{r['family']}, {r['given']}".casefold() if r["hasName"] and not mixed else "",
        hin=f"{r['province']} {r['card']}" if r["hasHin"] and not mixed else "",
        version=r["version"] if r["hasHin"] and not mixed else "",
        dob=r["birth"] if r["hasDob"] and not mixed else "",
    )


def active(record, provider):
    return (
        bool(provider)
        and sum(
            p["providerNo"] == provider and p.get("active", True) and p.get("status", "1") == "1"
            for p in record["roster"]
        )
        == 1
    )


def expected(r, *, copy_primary_provider=True):
    fault = r.get("scenario", "")
    cat = r["category"]
    mail = r.get("mail", "Patient")
    clinical = mail == "Patient"
    day = r["observed"] if r.get("date", True) and fault != "conflicting-date" and clinical else ""
    possible = (
        clinical
        and sum((r["hasName"], r["hasHin"], r["hasDob"])) >= 2
        and fault
        not in (
            "ambiguous",
            "inactive",
            "mixed-patients",
            "unknown-patient",
        )
    )
    routes = []
    if possible and active(r, r["provider"]):
        if not copy_primary_provider:
            routes = [r["provider"]]
        elif active(r, r["primary"]):
            routes = sorted({r["provider"], r["primary"]})
    eligible = bool(
        possible
        and routes
        and day
        and cat in CATEGORIES
        and not r.get("hold")
        and fault in ("", "lost-response", "missing-card")
    )
    return dict(
        category=cat or "",
        date=day,
        mail=mail,
        chart=r["chart"] if possible else "",
        provider=r["provider"] if routes else "",
        recipients=routes,
        action="Assign" if eligible else "Hold",
    )


def delivery_errors(record, expected_fields, actual, delivery):
    """Score actual inbox effects independently of the classifier and mock."""
    if not delivery["unreadProviders"]:
        return []
    errors = []
    if expected_fields["mail"] != "Patient" or record.get("scenario") in ("stale", "duplicate"):
        errors.append("ineligible")
    if not expected_fields["chart"] or expected_fields["chart"] != actual["chart"]:
        errors.append("chart")
    if actual["action"] == "Hold" and delivery["reviewBasis"] == "mrp":
        # An unreadable named addressee can legitimately fall back to this
        # patient's verified MRP even when the original narrative names someone.
        provider = record["primary"]
        recipients = [provider]
        if actual["provider"]:
            errors.append("basis")
    else:
        provider = expected_fields["provider"]
        recipients = expected_fields["recipients"]
        if actual["action"] == "Hold" and not provider and not active(record, record["primary"]):
            # A missing MRP copy blocks completion, but the named recipient can still review.
            provider = record["provider"]
            recipients = [provider]
        if delivery["reviewBasis"] != ("addressed" if actual["action"] == "Hold" else ""):
            errors.append("basis")
    if not active(record, provider) or delivery["provider"] != provider:
        errors.append("provider")
    if delivery["unreadProviders"] != recipients:
        errors.append("recipients")
    return errors


def result(item, output, previous, *, copy_primary_provider=True):
    pk, r, profile = item
    _, data, pages, plan, applied, ms = output

    digest = hashlib.sha256(data).hexdigest()
    expected_fields = expected(r, copy_primary_provider=copy_primary_provider)
    actual = {k: plan.get(k, "") for k in expected_fields}
    actual["proposed"] = actual["action"]
    actual["action"] = "Assign" if applied else "Hold"
    different = [key for key in expected_fields if expected_fields[key] != actual[key]]
    errors = delivery_errors(r, expected_fields, actual, plan["delivery"])
    if errors:
        different.append("delivery")
    if not pages:
        different.append("decode")
    # The same printed name can mean something different in a changed roster.
    roster_digest = hashlib.sha256(json.dumps(r["roster"], sort_keys=True).encode()).hexdigest()
    _, patient_digest = patient_snapshot(r["seed"], r["iteration"], len(r["roster"]))
    base = previous.get(pk)
    change = ""
    if (
        base
        and base["sha256"] == digest
        and base["expected"] == expected_fields
        and base.get("rosterDigest") == roster_digest
        and base.get("patientDigest") == patient_digest
        and base["identity"]["expected"] == printed(r)
        and base.get("expectedProvider") == r["provider"]
        and base.get("expectedCandidate") == r["expectedCandidate"]
    ):
        change = "unchanged"
        if not base["different"] and different:
            change = "regressed"
        elif base["different"] and not different:
            change = "fixed"
        elif (
            base["different"] != different
            or base["actual"] != actual
            or base["delivery"] != plan["delivery"]
        ):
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
        patientDirectory=f"{r['iteration']}-{len(r['roster'])}",
        patientDigest=patient_digest,
        identity=dict(
            expected=printed(r),
            actual=plan.get(
                "extractedIdentity", dict.fromkeys(("name", "hin", "version", "dob"), "")
            ),
            status=plan.get("identityStatus", "skipped"),
        ),
        reviewCharts=plan.get("reviewCharts", []),
        matchBasis=plan.get("matchBasis", ""),
        rosterSize=len(r["roster"]),
        rosterDigest=roster_digest,
        providerCase=r["providerCase"],
        recipientName=r["recipientName"],
        expectedProvider=r["provider"],
        expectedCandidate=r["expectedCandidate"],
        providerReview=plan.get("providerReview", {}),
        sha256=digest,
        pages=len(pages),
        ocr=sum(page["method"] == "OCR" for page in pages),
        expected=expected_fields,
        actual=actual,
        delivery=plan["delivery"],
        deliveryErrors=errors,
        reviewRoute=plan.get("reviewRoute", {}),
        reviewStatus=plan["reviewStatus"],
        holds=plan.get("holds", []),
        inboxComment=plan.get("inboxComment", ""),
        commentStatus=plan.get("commentStatus", "none"),
        different=different,
        unsafe=bool(applied and different),
        change=change,
        analysis=plan.get("analysis", {"status": "failed"}),
        basis=plan.get("basis", ""),
        checkedDates=plan.get("checkedDates", []),
        description=plan.get("title", ""),
        ms=ms,
    )
