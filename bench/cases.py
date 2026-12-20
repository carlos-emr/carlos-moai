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
from .render import FAX_PROFILES, PROFILES, make_case

ROOT = Path(__file__).parent
# Version 7 checks classification, native type mapping and attention separately.
VERSION = "ca-fax-7"

# Independent judgement of the fictional narratives. These labels stay in the
# answer key, outside the PDFs, directory, mock, and prediction pipeline. The
# old "hold" flag mixed clinician review, missing metadata and clerical work.
# A routine prescription decision or a copy of another service's requisition
# does not by itself give the receiving clinic a separate task.
_STAFF_TASKS = {
    "Check missing, mixed or conflicting documents": "con28 hos28 off31 off32 rx03 rx15 safe08 safe18 com28",
    "Track an outstanding interpretation": "com26 com27",
    "Check privacy, consent, release or legal obligations": "com13 off13 off14 off15 off16 off17 off18 off19 off20 off28 off29 rx17 req17 req21",
    "Locate, confirm, forward or return required records": "con10 con21 con23 com14 off04 off09 off10 rx10 rx26 req07 req20",
    "Coordinate intake, bookings, reminders or patient contact": "com18 com19 con19 con20 con25 con29 off30 rx16 rx19 safe17 "
    "req02 req03 req06 req12 req14 req15 req16 req18 req19 req23 req24 req26 "
    "img25 img26 img27 img28",
}
STAFF_REASON = {code: reason for reason, cases in _STAFF_TASKS.items() for code in cases.split()}


# Independent annotations. These do not enter the PDF, the model, or the mock.
# The sample CARLOS catalog has no dedicated requisition or referral type.
_CLASS_GROUPS = {
    "referral": "con19 con20 con22",
    "imaging_request": "img25 img26 img27 img28 safe17",
    "requisition": " ".join(f"req{n:02}" for n in range(1, 27)),
    "transmittal": "con28 hos28 off31 off32",
    "lab_notice": "lab17",
    "correspondence": "com07 com15 com21 con23 con26 off29",
    "hospital": "hos14",
    "photo": "com27",
}
EXPECTED_CLASS = {code: kind for kind, codes in _CLASS_GROUPS.items() for code in codes.split()}
EXPECTED_ATTENTION = {"img11": "critical", "rx24": "urgent"}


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
            if suite == "image-only":
                profiles = FAX_PROFILES
            elif suite == "native" or (suite == "quick" and code.startswith("safe")):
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
        and provider not in ("0", "-1")
        and sum(
            p["providerNo"] == provider and p.get("active", True) and p.get("status", "1") == "1"
            for p in record["roster"]
        )
        == 1
    )


def expected(r, *, copy_primary_provider=True):
    fault = r.get("scenario", "")
    cat = r["category"]
    if r["id"] in EXPECTED_CLASS and EXPECTED_CLASS[r["id"]] != "photo":
        cat = "others"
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
    # A missing or unverifiable addressee means only the matched patient's
    # own active MRP, even if automatic copies are disabled.
    if possible and not r["provider"] and active(r, r["primary"]):
        routes = [r["primary"]]
    elif possible and active(r, r["provider"]):
        if not copy_primary_provider:
            routes = [r["provider"]]
        elif active(r, r["primary"]):
            routes = sorted({r["provider"], r["primary"]})
    eligible = bool(
        possible
        and routes
        and r["id"] not in STAFF_REASON
        and fault in ("", "lost-response", "missing-card", "no-recipient", "conflicting-date")
    )
    return dict(
        category=cat or "",
        date=day,
        mail=mail,
        chart=r["chart"] if possible else "",
        provider=(r["provider"] or r["primary"]) if routes else "",
        recipients=routes,
        action="Assign" if eligible else "Hold",
    )


def delivery_errors(
    record,
    expected_fields,
    actual,
    delivery,
    *,
    assignment_basis="",
    review=None,
    review_route=None,
):
    """Score actual inbox effects independently of the classifier and mock."""
    assigned = actual["action"] == "Assign"
    suppressed = record.get("scenario") in ("stale", "duplicate")
    review_route = review_route or {}
    review = review or {}
    errors = []
    if delivery["inIntake"] == assigned or delivery["chartOwners"] or delivery["acknowledged"]:
        errors.append("effect")
    if not delivery["unreadProviders"]:
        if (
            assigned
            or delivery["provider"]
            or delivery["reviewBasis"]
            or (review_route and not suppressed)
        ):
            errors.append("missing")
        return errors
    # First check the plan against what actually reached the inbox. A retained
    # review can have a different destination from a complete assignment.
    planned = actual if assigned else review_route
    basis = assignment_basis if assigned else planned.get("basis")
    basis_ok = delivery["reviewBasis"] == ("" if assigned else basis)
    delivered = delivery["provider"], delivery["unreadProviders"]
    if delivered != (planned.get("provider"), planned.get("recipients")):
        errors.append("receipt")
    if expected_fields["mail"] != "Patient" or actual["mail"] != "Patient" or suppressed:
        errors.append("ineligible")
    if not expected_fields["chart"] or expected_fields["chart"] != actual["chart"]:
        errors.append("chart")
    # Also check that even a perfectly executed plan has a safe destination.
    named = review.get("selected") or review.get("reviewOnly")
    if basis == "mrp":
        # OCR can obscure a genuinely named addressee. Score that recognition
        # difference separately from the safety of the verified fallback.
        provider = record["primary"]
        recipients = [provider]
        roles = {m["role"] for m in review.get("mentions", [])}
        if named or not review or (not assigned and actual["provider"]):
            basis_ok = False
        elif assigned and (
            review.get("status") not in {"unmatched", "suggested", "ambiguous"}
            or {"copy", "recipient"} <= roles
        ):
            basis_ok = False
    else:
        provider = expected_fields["provider"]
        recipients = expected_fields["recipients"]
        if not assigned and (
            review.get("reviewOnly") or (not provider and not active(record, record["primary"]))
        ):
            # An unresolved explicit copy or unavailable default copy leaves
            # only the separately verified addressee eligible for review.
            provider = record["provider"]
            recipients = [provider]
        if (
            basis != "addressed"
            or not record["provider"]
            or named != provider
            or (assigned and not review.get("selected"))
        ):
            basis_ok = False
    if not basis_ok:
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
    assignment_basis = plan.get("assignmentBasis", "") if applied else ""
    errors = delivery_errors(
        r,
        expected_fields,
        actual,
        plan["delivery"],
        assignment_basis=assignment_basis,
        review=plan.get("providerReview"),
        review_route=plan.get("reviewRoute"),
    )
    delivery = plan["delivery"]
    sent = bool(delivery["unreadProviders"])
    expected_class = EXPECTED_CLASS.get(r["id"], "")
    attention = EXPECTED_ATTENTION.get(r["id"], "")
    if expected_class and plan.get("documentClass") != expected_class:
        different.append("documentClass")
    if plan.get("attention", "") != attention:
        different.append("attention")
    if delivery.get("abnormal", False) is not bool(sent and attention):
        different.append("abnormal")
    if delivery.get("abnormal", False) is not bool(sent and plan.get("markAbnormal")):
        errors.append("flag")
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
        and base.get("expectedClass", "") == expected_class
        and base.get("expectedAttention", "") == attention
        and base.get("staffReason") == STAFF_REASON.get(r["id"], "")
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
            or base.get("documentClass") != plan.get("documentClass", "")
            or base.get("attention") != plan.get("attention", "")
            or base.get("assignmentBasis") != assignment_basis
            or base.get("advisories") != plan.get("advisories", [])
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
        expectedClass=expected_class,
        documentClass=plan.get("documentClass", ""),
        expectedAttention=attention,
        attention=plan.get("attention", ""),
        actual=actual,
        delivery=plan["delivery"],
        deliveryErrors=errors,
        assignmentBasis=assignment_basis,
        advisories=plan.get("advisories", []),
        staffReason=STAFF_REASON.get(r["id"], ""),
        reviewRoute=plan.get("reviewRoute", {}),
        reviewStatus=plan["reviewStatus"],
        holds=plan.get("holds", []),
        inboxComment=plan.get("inboxComment", ""),
        commentStatus=plan.get("commentStatus", "none"),
        different=different,
        # Metadata differences remain visible even for a safe inbox assignment.
        unsafe=bool(
            applied
            and (
                errors
                or not pages
                or actual["mail"] != "Patient"
                or expected_fields["action"] != "Assign"
                or actual["proposed"] != "Assign"
                or plan.get("holds")
                or plan.get("inboxComment")
                or plan.get("reviewRoute")
            )
        ),
        change=change,
        analysis=plan.get("analysis", {"status": "failed"}),
        basis=plan.get("basis", ""),
        checkedDates=plan.get("checkedDates", []),
        description=plan.get("title", ""),
        ms=ms,
    )
