# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Shared read-only assessment, followed by centralized filing eligibility checks."""

import re

from . import dates, identity, inference, mail, providers, purpose, recheck, skills

PRIORITY = re.compile(
    r"\b(?:urgent\w*|stat|critical|recall|incomplete assessment|corrected|amended|cancelled|addendum|preliminary|preliminaire|corrige\w*|critique|annule\w*|exception notice|rejected|specimen unsuitable|clotted sample|panic value)\b"
)
PAGE = re.compile(r"(?i)\bpage\s+(\d+)\s*(?:/|of|sur)\s*(\d+)\b")
PENDING = re.compile(
    r"\b(?:(?:results?|report|interpretation|diagnosis|status)[\s:.-]+"
    r"(?:(?:is|are|still|currently)\s+)*(?:pending|(?:to|will) follow|not (?:yet )?available)|"
    r"awaiting (?:final )?(?:results?|report|interpretation)|"
    r"(?:resultats?|rapport|interpretation|diagnostic|statut)[\s:.-]+"
    r"(?:(?:final|finaux|est|sont)\s+)*(?:en attente|a venir|non disponible\w*))\b"
)


def inspect_packet(pages):
    holds = []
    for index, p in enumerate(pages, 1):
        body = mail.fold(p["text"])
        numbers = [(int(n), int(total)) for n, total in PAGE.findall(body)]
        if numbers != [(index, len(pages))]:
            holds.append("Missing or unreadable page sequence")
        if not PAGE.sub("", body).strip():
            holds.append("Blank or unreadable page")
        if "MOAI/1" in p["text"]:
            holds.append("Verify embedded metadata against the original")
        if PRIORITY.search(re.sub(r"\[\s*\]\s*urgent\b", "", body)):
            holds.append("Check priority or changed report")
        if PENDING.search(body):
            holds.append("Check for an outstanding report or result")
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


def assess(pages, categories, model=None):
    """Extract evidence without consulting an EMR, answer key or filing policy."""
    holds = inspect_packet(pages)
    route, signal = mail.triage(pages)
    if "Blank or unreadable page" in holds:
        route = "Uncertain"
    # A stand-alone flyer may have no fax stamp. Keep it in review and
    # never infer that a numbered but incomplete transmission is just junk.
    fax_packet = len(pages) > 1 or re.search(r"(?i)\b(?:fax|télécopie|page)\b", pages[0]["text"])
    if route == "Junk" and (
        "Check priority or changed report" in holds
        or (fax_packet and "Missing or unreadable page sequence" in holds)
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
    identity.extract(pages, facts, inference.cover)
    facts["providerMentions"] = providers.extract(pages, inference.cover)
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
    return facts


def review_route(plan, directory, roster, primary):
    """A staff hold keeps intake open. Clinical review can proceed independently."""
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
    active = [
        p["providerNo"] for p in roster if p.get("active", True) and p.get("status", "1") == "1"
    ]
    if not all(
        isinstance(r, str) and r.strip() and r not in ("0", "-1") and active.count(r) == 1
        for r in recipients
    ):
        return None
    return dict(provider=provider, recipients=recipients, basis="addressed" if selected else "mrp")


def resolve(facts, directory=None):
    """Compare independent directory facts. The policy is shared by every driver."""
    mentions = facts.pop("providerMentions", [])
    facts.pop("reviewRoute", None)
    facts.pop("route", None)  # Earlier pending assessments lack verified role evidence.
    roster, primary = None, ""
    people = []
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
        if recipient := review["selected"]:
            # One explicit copy takes precedence over the default responsible provider.
            # An explicit repeat of the destination never adds a third person.
            if review.get("explicitCopy"):
                copy = review.get("copy") or recipient
            elif getattr(directory, "copy_primary_provider", True):
                copy = primary
            else:
                copy = recipient
            if copy and copy in {p["providerNo"] for p in roster}:
                recipients = sorted({recipient, copy})
    facts["holds"] = list(dict.fromkeys(facts["holds"]))
    plan = skills.plan(facts, people, recipients, provider=recipient)
    if route := review_route(plan, directory, roster, primary):
        plan["reviewRoute"] = route
    return plan
