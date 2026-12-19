"""Pure evidence skills. Each consumes bounded page data and returns facts, never EMR calls."""

import json
import re
from datetime import date
from pathlib import Path

import jsonschema

from . import mail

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


def describe(pages, categories, trusted=False):
    evidence = []
    hits = {}
    holds = []
    visible = []
    for number, page in enumerate(pages, 1):
        body = page["text"].split("MOAI/1", 1)[0].strip()
        visible.append(body)
        if not body:
            holds.append(f"Check unreadable or blank page {number}")
        for key, spec in categories.items():
            terms = [*TERMS.get(key, ()), *spec["terms"].split(",")]
            for term in filter(None, (s.strip() for s in terms)):
                if mentions(body, term):
                    hits[key] = True
                    evidence.append(
                        {"page": number, "field": "Type", "text": term, "method": page["method"]}
                    )
                    break
    text = "\n".join(visible)
    mail_kind, signal = mail.classify(visible)
    if signal:
        number, phrase = signal
        evidence.append(
            {"page": number, "field": "Mail", "text": phrase, "method": pages[number - 1]["method"]}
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
        re.split(r"(?i)\b(?:patient|dob|date of birth)\b", body, maxsplit=1)[0] for body in visible
    ]
    for heading in headings:
        for key in hits:
            if any(mentions(heading, word) for word in TERMS.get(key, ())):
                primary.add(key)
    if len(hits) > 1 and len(primary) == 1 and len(visible) == 1:
        holds.append("Multiple possible types")
        hits = {next(iter(primary)): True}
    if len(hits) != 1 and mail_kind not in ("Junk", "Office"):
        holds.append("Multiple possible types" if hits else "Unclassified document")
    category = next(iter(hits)) if len(hits) == 1 else ""
    if category in ("lab", "consult", "radiology", "pathology") and not trusted:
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
    date_pattern = r"(?i)\b(?:observation date|date of service|study date|date du service|date de l['’]examen)\s*:?\s*(\d{4}-\d\d-\d\d)\b"
    dates = {}
    for number, page in enumerate(visible, 1):
        for value in re.findall(date_pattern, page):
            dates.setdefault(value, number)
    observed = ""
    if len(dates) == 1:
        try:
            observed = date.fromisoformat(next(iter(dates))).isoformat()
        except ValueError:
            pass
    if not observed:
        if mail_kind not in ("Junk", "Office"):
            holds.append("Confirm the observation date")
    else:
        evidence.append(
            {
                "field": "Date",
                "page": dates[observed],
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
    if category in {"legal", "oldchart", "photo", "others"}:
        holds.append("This document type needs staff review")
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
    subject = facts.pop("subject")
    health = subject.get("healthId", {})
    required = (
        subject.get("given"),
        subject.get("family"),
        subject.get("birthDate"),
        health.get("issuer"),
        health.get("number"),
        health.get("version"),
    )
    if not all(required):
        return ""
    plausible = [
        p
        for p in candidates
        if p["hin"] == required[4]
        or (p["firstName"], p["lastName"], p["birthDate"]) == required[:3]
    ]
    if len(plausible) != 1:
        return ""
    p = plausible[0]
    actual = tuple(p[k] for k in ("firstName", "lastName", "birthDate", "hcType", "hin", "ver"))
    return str(p["demographicNo"]) if actual == required and p["patientStatus"] == "AC" else ""


def propose(pages, categories, *, trusted=False, candidates=(), recipients=()):
    return plan(describe(pages, categories, trusted), candidates, recipients)


def plan(facts, candidates, recipients):
    if facts["mail"] in ("Junk", "Office"):
        facts.pop("subject")
        facts.update(chart="", recipients=[], queue="Retained", action="Hold")
        return facts
    chart = match_patient(facts, candidates)
    if not chart:
        facts["holds"].append("No confirmed chart match")
    if not recipients:
        facts["holds"].append("No verified recipient list")
    facts.update(
        chart=chart,
        recipients=sorted(set(recipients)),
        queue="Completed",
        action="Hold" if facts["holds"] else "File",
    )
    if facts["holds"]:
        facts["queue"] = "Retained"
    return facts
