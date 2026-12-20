# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Pure evidence skills. Each consumes bounded page data and returns facts, never EMR calls."""

import json
import re
from datetime import date
from pathlib import Path

import jsonschema

from . import dates, identity, mail

ROOT = Path(__file__).resolve().parent.parent
TAG_SCHEMA = json.loads((ROOT / "contracts/document-tag.schema.json").read_text())
# String literals only. Site terms cannot inject regexes or code.
TERMS = {
    "lab": (
        "laboratory report",
        "rapport de laboratoire",
        "bilan biologique",
        "résultats de laboratoire",
        "lab results",
        "laboratory results",
        "hematology panel",
        "clinical chemistry",
        "laboratory medicine",
        "biochemistry",
        "test result",
        "microbiologie",
        "lipid panel",
        "blood culture",
        "prenatal screening",
        "chemistry panel",
        "haematology",
        "hematology",
        "blood count",
        "laboratoire de biochimie",
        "biochimie",
        "urinalysis",
        "urine culture",
        "microbiology",
        "virology",
        "serology",
        "hématologie",
        "genotyping",
        "haematology panel",
        "complete blood count",
    ),
    "consult": (
        "consultation report",
        "rapport de consultation",
        "avis spécialisé",
        "consult report",
        "specialist assessment",
        "neurology consultation",
        "consultation note",
        "consultation letter",
        "consultation summary",
        "specialist opinion",
        "consultation",
        "consultant opinion",
        "avis de consultation",
    ),
    "insurance": (
        "deductible",
        "drug coverage",
        "benefit coverage",
        "special authority",
        "exception status drug",
        "invalidité",
        "régimes privés",
        "insurance",
        "assurance",
        "benefit plan",
        "disability",
        "workers compensation",
        "prior authorization",
        "benefits form",
        "long-term disability",
        "insurer",
        "claim number",
        "workers’ compensation",
        "worker compensation",
        "workplace injury",
        "functional abilities",
        "special authorization",
        "disability benefits",
        "coverage decision",
    ),
    "legal": (
        "subpoena",
        "summons",
        "tribunal",
        "assignation",
        "litigation",
        "counsel",
        "barristers",
        "avocats",
        "court order",
        "legal correspondence",
        "law office",
        "law firm",
    ),
    "oldchart": (
        "historical chart",
        "prior records",
        "chart summary",
        "transferred chart",
        "record transfer",
        "transfer summary",
        "previous records",
        "old chart",
        "transfer of records",
        "chart transfer",
        "chart extract",
        "prior chart",
        "transfer of care",
        "copie de dossier",
    ),
    "radiology": (
        "radiology report",
        "rapport de radiologie",
        "radiographie",
        "échographie",
        "radiograph",
        "mammogram",
        "tomodensitométrie",
        "tomographie",
        "computed tomography",
        "echocardiogram",
        "tdm",
        "irm",
        "radiographie",
        "mri",
        "ct scan",
        "ultrasonography",
        "fluoroscopy",
        "nuclear medicine",
        "diagnostic imaging",
        "medical imaging",
        "radiology",
        "imagerie médicale",
        "x-ray",
        "ultrasound",
        "magnetic resonance",
        "computed tomography",
        "mammography",
        "bone densitometry",
        "mammographie",
        "diagnostic imaging report",
        "imaging result",
        "ct report",
        "mri report",
        "ultrasound report",
    ),
    "pathology": (
        "pathology report",
        "rapport de pathologie",
        "anatomopathologie",
        "surgical pathology",
        "anatomic pathology",
        "anatomical pathology",
        "histology",
        "cytopathology",
        "microscopic diagnosis",
        "gross description",
        "histologie",
        "biopsy report",
        "cytology",
        "histopathology",
    ),
    "others": (
        "vaccine administration",
        "home support schedule",
        "nursing follow-up",
        "suivi infirmier",
        "nursing handover",
        "product dispensed",
        "prescription adaptation",
        "partial fill",
        "adherence review",
        "suivi de l'observance",
        "surgical discharge",
        "discharge from",
        "leaving hospital",
        "operative record",
        "visite à l’urgence",
        "emergency visit",
        "appointment confirmation",
        "booking confirmation",
        "appointment reminder",
        "appointment update",
        "appointment details",
        "admission notice",
        "progress note",
        "patient update",
        "procedure record",
        "operative note",
        "follow-up appointment",
        "care plan",
        "rehabilitation",
        "medication review",
        "discharge note",
        "triage update",
        "physiotherapy",
        "discharge summary",
        "emergency department",
        "operative report",
        "home care",
        "immunization record",
        "vaccine record",
        "carnet de vaccination",
        "pharmacy",
        "pharmacist",
        "pharmacie",
        "vaccination",
        "avis de rendez-vous",
        "sommaire de congé",
        "appointment notice",
        "patient correspondence",
    ),
    "photo": (
        "image transfer",
        "fundus photography",
        "transmission des clichés",
        "clinical photograph",
        "clinical photography",
        "photographs",
        "photos cliniques",
        "clinical images",
        "medical photography",
        "photograph",
        "photographie clinique",
        "wound photo",
        "digital photograph",
        "clinical photo",
        "patient photograph",
    ),
}
REPORT_TERMS = {
    "lab": (
        "laboratory report",
        "laboratory results",
        "lab results",
        "rapport de laboratoire",
        "résultats de laboratoire",
        "complete blood count",
        "hematology panel",
        "haematology panel",
    ),
    "consult": (
        "consultation report",
        "consultation note",
        "rapport de consultation",
        "consultation letter",
        "consult report",
        "specialist assessment",
        "specialist opinion",
    ),
    "radiology": (
        "radiology report",
        "rapport de radiologie",
        "imaging result",
        "ct report",
        "ultrasound report",
        "diagnostic imaging report",
        "mri report",
    ),
    "pathology": (
        "pathology report",
        "surgical pathology",
        "rapport de pathologie",
        "biopsy report",
        "diagnostic cytology",
    ),
}
REQUESTS = (
    "referral request",
    "demande de consultation",
    "requête d’imagerie",
    "referral to",
    "requisition form",
    "demande d’examen",
    "demande d’analyse",
    "requested tests",
    "tests requested",
    "referral form",
    "referral status",
    "request form",
    "imaging request",
    "test request",
    "request for testing",
    "order form",
    "referred for assessment",
    "request for consultation",
    "requisition",
    "order for",
    "request for imaging",
)


def unique(entries):
    result = {}
    for k, v in entries:
        if k in result:
            raise ValueError()
        result[k] = v
    return result


def extract_tag(text):
    if "MOAI/1" not in text:
        return {}
    lines = text.splitlines()
    if lines.count("MOAI/1") != 1 or text.count("MOAI/1") != 1:
        raise ValueError()
    raw = lines[lines.index("MOAI/1") + 1]
    if len(raw.encode()) > 8192:
        raise ValueError()
    tag = json.loads(raw, object_pairs_hook=unique)
    jsonschema.validate(tag, TAG_SCHEMA, format_checker=jsonschema.FormatChecker())
    date.fromisoformat(tag["subject"]["birthDate"])
    return tag


def mentions(text, term):
    return bool(re.search(r"(?<!\w)" + re.escape(term.casefold()) + r"(?!\w)", text.casefold()))


def describe(pages, categories, trusted=False, *, focus=None, mail_result=None):
    evidence = []
    hits = {}
    holds = []
    visible = []
    for number, page in enumerate(pages, 1):
        body = page["text"].split("MOAI/1", 1)[0].strip()
        visible.append(body)
        if not body:
            holds.append(f"Check unreadable or blank page {number}")
        if focus is not None and number not in focus:
            continue
        for key, spec in categories.items():
            terms = [*TERMS.get(key, ()), *spec["terms"].split(",")]
            for term in filter(None, (s.strip() for s in terms)):
                if mentions(body, term):
                    hits[key] = True
                    evidence.append(
                        {
                            "page": number,
                            "field": "Type",
                            "text": term,
                            "method": page["method"],
                        }
                    )
                    break
    text = "\n".join(visible)
    mail_kind, signal = mail_result or mail.classify(visible)
    if signal:
        number, phrase = signal
        evidence.append(
            {
                "page": number,
                "field": "Mail",
                "text": phrase,
                "method": pages[number - 1]["method"],
            }
        )
        holds.append(
            {
                "Junk": "Possible junk fax. Check every page before setting it aside.",
                "Office": "Office correspondence requires staff review",
                "Uncertain": "Conflicting mail signals. Review the whole packet.",
            }[mail_kind]
        )
        if mail_kind != "Uncertain":
            hits.clear()
    if any(mentions(text, t) for t in REQUESTS):
        for key in ["consult", "radiology", "lab", "pathology"]:
            hits.pop(key, None)
        holds.append("Review request separately from a completed report")
    if "pathology" in hits and "lab" in hits and not mentions(text, "complete blood count"):
        hits.pop("lab")
    # A completed procedure note may mention a pending test. Prefer the purpose
    # in the heading for display but keep conflicting evidence on hold.
    primary = set()
    headings = [
        re.split(r"(?i)\b(?:patient|dob|date of birth)\b", body, maxsplit=1)[0]
        for i, body in enumerate(visible, 1)
        if focus is None or i in focus
    ]
    for heading in headings:
        for key in hits:
            if any(mentions(heading, word) for word in TERMS.get(key, ())):
                primary.add(key)
    if (
        len(hits) > 1
        and len(primary) == 1
        and (len(visible) == 1 or focus is not None and len(focus) == 1)
    ):
        if focus is None:
            holds.append("Multiple possible types")
        hits = {next(iter(primary)): True}
    if focus is None and len(hits) != 1 and mail_kind not in ("Junk", "Office"):
        holds.append("Multiple possible types" if hits else "Unclassified document")
    category = next(iter(hits)) if len(hits) == 1 else ""
    if focus is None and category in ("lab", "consult", "radiology", "pathology") and not trusted:
        structured = {
            "lab": r"(?i)\b(?:reference|référence|intervalle|interval|range)\b[\s\S]*?\b(?:mmol/L|g/L|umol/L|µmol/L|U/L|mg/L|fL)\b",
            "radiology": r"(?im)^(?:findings|observations|résultats)\s*$[\s\S]*?^(?:impression|conclusion)\s*$",
            "pathology": r"(?im)^(?:microscopy|microscopic description|microscopie|gross description)\s*$[\s\S]*?^(?:final diagnosis|diagnosis|diagnostic)\s*$",
            "consult": r"(?im)^(?:reason for consultation|motif de consultation)\s*$[\s\S]*?^(?:opinion|recommendations|recommendations and plan|conclusion)\s*$",
        }
        if not any(
            mentions(heading, word) for heading in headings for word in REPORT_TERMS[category]
        ) and not (category in primary and re.search(structured[category], text)):
            holds.append("No confirmed report heading or result structure")
    spec = categories.get(category, {})
    title = {"Junk": "Possible junk fax", "Office": "Office correspondence"}.get(
        mail_kind, spec.get("label", "")
    )
    observed, date_page = dates.observation(visible)
    if not observed:
        if mail_kind not in ("Junk", "Office"):
            holds.append("Confirm the observation date")
    else:
        evidence.append(
            {
                "field": "Date",
                "page": date_page,
                "text": observed,
                "method": "Document",
            }
        )
    subject = {}
    if trusted:
        try:
            tag = extract_tag("\n".join(p["text"] for p in pages))
            if not tag or tag["category"] != category or tag.get("observationDate") != observed:
                raise ValueError()
            if tag.get("description") and tag["description"] in text:
                title = tag["description"]
            person = tag["subject"]
            health = person["healthId"]
            if not all(
                mentions(text, v)
                for v in [
                    person["given"],
                    person["family"],
                    person["birthDate"],
                    health["issuer"],
                    health["number"],
                    health.get("version", ""),
                ]
            ):
                raise ValueError()
            subject = person
        except (ValueError, KeyError, IndexError, jsonschema.ValidationError):
            holds.append("Structured data could not be confirmed")
    return {
        "mail": mail_kind or ("Patient" if category else "Uncertain"),
        "category": category,
        "type": spec.get("native", ""),
        "title": title,
        "date": observed,
        "holds": holds,
        "subject": subject,
        "evidence": evidence,
        "candidates": list(hits),
    }


def match_patient(facts, candidates):
    return identity.match(facts.pop("subject"), candidates)


def propose(pages, categories, *, trusted=False, candidates=(), recipients=(), provider=""):
    return plan(describe(pages, categories, trusted), candidates, recipients, provider=provider)


def ready_to_assign(plan, *, inbox_only=False):
    """Only an unread inbox operation can opt out of requiring chart metadata.

    The trusted training document and ledger retain their full payload checks.
    The mock additionally rechecks the patient, role and roster at delivery.
    """
    if not isinstance(plan, dict):
        return False
    recipients = plan.get("recipients")
    required = ("chart", "provider")
    if not all(isinstance(plan.get(k), str) for k in ("category", "type", "title", "date")):
        return False
    if inbox_only:
        basis = plan.get("assignmentBasis")
        if basis not in ("addressed", "mrp") or not plan.get("matchBasis"):
            return False
        if basis == "mrp" and recipients != [plan.get("provider")]:
            return False
        if bool(plan["category"].strip()) != bool(plan["type"].strip()):
            return False
    else:
        required += ("category", "type", "title", "date")
    return bool(
        plan.get("mail") == "Patient"
        and plan.get("action") == "Assign"
        and plan.get("queue") == "Provider inbox"
        and plan.get("holds") == []
        and not plan.get("reviewRoute")
        and not plan.get("reviewComment")
        and not plan.get("inboxComment")
        and all(isinstance(plan.get(k), str) and plan[k].strip() for k in required)
        and plan["category"].strip().casefold() not in ("office", "junk", "uncertain", "unknown")
        and (not plan["date"] or dates.normalized(plan["date"]) == plan["date"])
        and isinstance(recipients, list)
        and 1 <= len(recipients) <= 2
        and all(isinstance(r, str) and r.strip() and r not in ("0", "-1") for r in recipients)
        and len(set(recipients)) == len(recipients)
        and plan["provider"] in recipients
    )


def plan(facts, candidates, recipients, *, provider, assignment_basis=""):
    facts.pop("assignmentBasis", None)
    if facts.get("basis") == "triage" or facts["mail"] != "Patient":
        facts.pop("subject")
        facts.update(chart="", provider="", recipients=[], queue="Retained", action="Hold")
        return facts
    chart = match_patient(facts, candidates)
    if not chart:
        facts["holds"].append("No confirmed chart match")
    if not recipients or provider not in recipients:
        facts["holds"].append("No verified recipient list")
    facts.update(
        chart=chart,
        provider=provider if recipients else "",
        recipients=sorted(set(recipients)),
        queue="Provider inbox",
        action="Hold" if facts["holds"] else "Assign",
    )
    if assignment_basis and facts["action"] == "Assign":
        facts["assignmentBasis"] = assignment_basis
    if not ready_to_assign(facts, inbox_only=bool(assignment_basis)):
        facts.pop("assignmentBasis", None)
        if not facts["holds"]:
            facts["holds"].append("Check the inbox assignment details")
        facts.update(action="Hold", queue="Retained")
    return facts
