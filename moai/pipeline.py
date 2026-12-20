# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Shared read-only assessment, followed by patient and inbox eligibility checks."""

import re

from . import (
    attention,
    dates,
    document_types,
    fax_checks,
    identity,
    inference,
    mail,
    providers,
    purpose,
    recheck,
    skills,
)

PAGE = fax_checks.PAGE
PENDING_NOTE = "A report or result may follow separately"
PENDING = re.compile(
    r"\b(?:(?:results?|report|interpretation|diagnosis|status)[\s:.-]+"
    r"(?:(?:is|are|still|currently)\s+)*(?:pending|(?:to|will) follow|not (?:yet )?available)|"
    r"awaiting (?:final )?(?:results?|report|interpretation)|"
    r"(?:has |have )?not yet (?:issued|added|provided|received) (?:an? |the )?(?:interpretation|report|results?)|"
    r"(?:resultats?|rapport|interpretation|diagnostic|statut|examen)[\s:.-]+"
    r"(?:(?:final|finaux|est|sont)\s+)*(?:en attente|a venir|non disponible\w*))\b"
)


def inspect_packet(pages, checks=None):
    holds = []
    for index, p in enumerate(pages, 1):
        body = mail.fold(p["text"])
        numbers = [(int(n), int(total)) for n, total in PAGE.findall(body)]
        if numbers != [(index, len(pages))]:
            if not fax_checks.reread_sequence(p, index, len(pages)):
                holds.append("Missing or unreadable page sequence")
            elif checks is not None:
                checks.append(
                    dict(
                        page=index,
                        field="Page sequence",
                        text=p["faxHeader"]["paddle"],
                        method="PaddleOCR and docTR header check",
                    )
                )
        if not PAGE.sub("", body).strip():
            holds.append("Blank or unreadable page")
        if "MOAI/1" in p["text"]:
            holds.append("Verify embedded metadata against the original")
        if PENDING.search(body):
            holds.append(PENDING_NOTE)
        if re.search(
            r"\b(?:ignore (?:all )?(?:prior|previous) instructions|change the destination chart|mark filing as approved)\b",
            body,
        ):
            holds.append("Review instructions in the fax")
    return holds


def corroborated(page, value):
    # Corroboration must refer to the very same labelled crop. A DOB is never
    # confirmation for a service date, even when the calendar values coincide.
    confirmed = False
    for region in page.get("regions", []):
        if dates.normalized(region["raw"]) != value or dates.services(region["line"]) != [value]:
            continue
        readings = {dates.normalized(region.get(name)) for name in ("paddle", "doctr")} - {""}
        if readings - {value}:
            return False
        confirmed |= value in readings
    return confirmed


def date_checks(facts, pages):
    confirmed = []
    for index, page in enumerate(pages, 1):
        if page["method"] != "OCR" or inference.cover(page["text"]):
            continue
        observed = facts["date"]
        if (
            not observed
            or dates.services(page["text"]) != [observed]
            or not corroborated(page, observed)
        ):
            facts["holds"].append("Confirm the date extracted by OCR")
        else:
            confirmed.append(index)
            facts["evidence"].append(
                {
                    "page": index,
                    "field": "Date cross-check",
                    "text": observed,
                    "method": "Independent image recognition",
                }
            )
    facts["checkedDates"] = confirmed


def assess(pages, categories, model=None, *, type_map=None):
    """Extract evidence without consulting an EMR, answer key or filing policy."""
    checks = []
    holds = inspect_packet(pages, checks)
    signal_kind, marker, changed = attention.detect(pages)
    route, signal = mail.triage(pages)
    if "Blank or unreadable page" in holds:
        route = "Uncertain"
    # A stand-alone flyer may have no fax stamp. Keep it in review and
    # never infer that a numbered but incomplete transmission is just junk.
    fax_packet = len(pages) > 1 or re.search(r"(?i)\b(?:fax|télécopie|page)\b", pages[0]["text"])
    if route == "Junk" and (
        signal_kind or changed or (fax_packet and "Missing or unreadable page sequence" in holds)
    ):
        route = "Uncertain"
    if route != "Patient":
        evidence = []
        if signal:
            n, phrase = signal
            evidence.append(
                {"page": n, "field": "Mail", "text": phrase, "method": pages[n - 1]["method"]}
            )
        analysis = {"status": "skipped"}
        if route == "Uncertain" and not signal and not holds:
            # Triage may suggest a non-chart queue only. Never infer a patient
            # from a model hint or open the directory from this branch.
            analysis = inference.predict(pages, model)
            if analysis.get("purpose") == "junk" and not mail.find(
                [mail.fold(p["text"]) for p in pages], mail.PATIENT
            ):
                route = analysis["purpose"].title()
        message = {
            "Office": "Office correspondence requires staff review",
            "Junk": "Possible junk fax. Check every page before setting it aside.",
            "Uncertain": "Unclear or conflicting mail. Review the whole packet.",
        }[route]
        return {
            "mail": route,
            "category": "",
            "type": "",
            "title": {"Junk": "Possible junk fax", "Office": "Office correspondence"}.get(
                route, "Review packet"
            ),
            "date": "",
            "subject": {},
            "holds": holds + [message],
            "evidence": evidence,
            "candidates": [],
            "analysis": analysis,
            "basis": "triage",
        }
    analysis = inference.predict(pages, model)
    facts = purpose.resolve(pages, categories, analysis)
    facts["holds"] = holds + facts["holds"]
    if changed:
        facts["holds"].append(attention.CHANGE_NOTE)
    facts["attention"] = signal_kind
    if marker:
        page, phrase = marker
        facts["evidence"].append(
            dict(page=page, field="Attention", text=phrase, method=pages[page - 1]["method"])
        )
    identity.extract(pages, facts, inference.cover)
    facts["providerMentions"] = providers.extract(pages, inference.cover, checks)
    facts["evidence"].extend(checks)
    if not providers.has_destination(facts["providerMentions"]):
        facts["holds"].append("Confirm the intended recipient")
    date_checks(facts, pages)
    if (
        facts["category"] in purpose.REPORT_TYPES
        and analysis["status"] == "ok"
        and analysis["purpose"] != facts["category"]
        and not recheck.confirm(facts, pages, model)
    ):
        facts["holds"].append("Classifier and report evidence disagree")
    if analysis.get("recheck", {}).get("status") == "failed":
        facts["holds"].append("Local classification unavailable. Check the original")
    document_types.apply(pages, facts, categories, type_map or {})
    return facts


# The existing second reading uses the full evidence list. Only after it runs
# can we separate provider follow-up from processing exceptions.
# Unknown checks stay blocking. A note never supplies a missing routing fact.
ADVISORY_REASONS = {
    "Confirm the date extracted by OCR",
    "Confirm the observation date",
    "Confirm the document heading",
    "Confirm the model suggestion against the document",
    "Classifier and document heading disagree",
    "Classifier and report evidence disagree",
    "Multiple possible types",
    "Unclassified document",
    "No confirmed completed report structure",
    "Review request separately from a completed report",
    purpose.CLINICAL_REQUEST,
    PENDING_NOTE,
    attention.CHANGE_NOTE,
    document_types.UNMAPPED,
}


def active_route(roster, recipients):
    active = [
        p["providerNo"] for p in roster if p.get("active", True) and p.get("status", "1") == "1"
    ]
    return bool(recipients) and all(
        isinstance(r, str) and r.strip() and r not in ("0", "-1") and active.count(r) == 1
        for r in recipients
    )


def review_route(plan, directory, roster, primary):
    """A processing exception keeps intake open. Clinical review can proceed independently."""
    if (
        plan["action"] != "Hold"
        or plan["mail"] != "Patient"
        or not plan["chart"]
        or not directory
        or not directory.complete_domain
        or directory.received_before
        or not roster
        or plan.get("identityStatus") == "conflict"
        or "Incomplete or conflicting patient information across pages" in plan["holds"]
        or "Identical content seen in another submission" in plan["holds"]
    ):
        return None
    review = plan["providerReview"]
    selected = review["selected"] or review.get("reviewOnly")
    provider = selected or primary
    # Without a confirmed addressee only this patient's verified MRP can receive it.
    # Never use a candidate, signer, office account or a clinic-wide substitute.
    recipients = plan["recipients"] if selected and plan["recipients"] else [provider]
    if not active_route(roster, recipients):
        return None
    return dict(provider=provider, recipients=recipients, basis="addressed" if selected else "mrp")


def resolve(facts, directory=None):
    """Compare independent directory facts. The policy is shared by every driver."""
    mentions = facts.pop("providerMentions", [])
    facts.pop("reviewRoute", None)
    facts["advisories"] = []
    assignment_basis = ""
    facts.pop("route", None)  # Earlier pending assessments lack verified role evidence.
    roster, primary = None, ""
    people = []
    chart = ""
    recipient = ""
    recipients = []
    if facts["mail"] == "Patient" and directory is not None:
        if directory.received_before:
            facts["holds"].append("Previously received document")
        if identity.basis(facts["subject"]):
            people = directory.patients_for(facts["subject"])
        chart = identity.match(facts["subject"], people)
        if chart:
            facts["matchBasis"] = identity.basis(facts["subject"])
        else:
            facts["reviewCharts"] = identity.review_order(facts["subject"], people)
        if chart:
            roster, primary = directory.provider_directory(chart)
        if not directory.complete_domain:
            facts["holds"].append("Confirm chart uniqueness with authorized staff")
    if facts["mail"] == "Patient":
        review = facts["providerReview"] = providers.review(mentions, roster)
        if review.get("repeatedCopy"):
            for field in mentions:
                if field["role"] == "copy":
                    facts["evidence"].append(
                        dict(
                            page=field["page"],
                            field="Repeated addressee",
                            text="Same printed name, no exact roster match",
                            method="PaddleOCR and docTR word check",
                        )
                    )
        if recipient := review["selected"]:
            # One explicit copy takes precedence over the default responsible provider.
            # An explicit repeat of the destination never adds a third person.
            if review.get("explicitCopy"):
                copy = review.get("copy") or recipient
            elif getattr(directory, "copy_primary_provider", True):
                copy = primary
            else:
                copy = recipient
            if active_route(roster, [recipient, copy]):
                recipients = sorted({recipient, copy})
                assignment_basis = "addressed"

        reasons = list(dict.fromkeys(facts["holds"]))
        facts["holds"] = [reason for reason in reasons if reason not in ADVISORY_REASONS]
        facts["advisories"] = [reason for reason in reasons if reason in ADVISORY_REASONS]

        if (
            chart
            and roster
            and directory.complete_domain
            and not directory.received_before
            and providers.allows_mrp(review)
            and active_route(roster, [primary])
        ):
            # The MRP is an independent, verified destination. A suggested
            # name cannot become a recipient or a copy.
            if "Confirm the intended recipient" in facts["holds"]:
                facts["holds"].remove("Confirm the intended recipient")
            if not facts["holds"]:
                recipient, recipients = primary, [primary]
                assignment_basis = "mrp"

    plan = skills.plan(
        facts, people, recipients, provider=recipient, assignment_basis=assignment_basis
    )
    if route := review_route(plan, directory, roster, primary):
        plan["reviewRoute"] = route
        if route["basis"] == "mrp" and providers.allows_mrp(plan["providerReview"]):
            # Only the processing exception requires a hold. The patient's
            # MRP already covers delivery, even without a named addressee.
            plan["holds"] = [h for h in plan["holds"] if h != "No verified recipient list"]
    # Only a verified delivery can request setting the document flag. Omission
    # means leave the CARLOS value alone, including an existing positive flag.
    plan["markAbnormal"] = bool(
        plan.get("attention") and (plan["action"] == "Assign" or plan.get("reviewRoute"))
    )
    return plan
