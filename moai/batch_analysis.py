# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Offline batch preview. Only the shared planner can select a patient and destination."""

import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings

from . import __version__, identity, inference, pipeline
from .inbox import review_comment
from .models import Category, Policy

ROOT = Path(__file__).resolve().parent.parent / "examples" / "mock-clinic"
SAMPLES = {
    "imaging.pdf": "Imaging report",
    "hospital.pdf": "Hospital summary",
    "packet.pdf": "Multi-patient packet",
    "flyer.pdf": "Advertising flyer",
}
CLINICS = {
    "mixed": "Mixed benchmark clinics",
    "15": "Maple Grove",
    "25": "Cedar Bay",
    "40": "Birch Lake",
    "60": "Willow Creek",
    "100": "Spruce Hill",
}
PACK_HASH = "441c33c81e5bfa562fde550e043c6d58ab6ba65e928cfb68b84371ae112d3df3"


class AnalysisError(ValueError):
    """A safe explanation for staff, without input data or a local file path."""


def sample_path(name):
    if name not in SAMPLES or not (ROOT / name).is_file():
        raise AnalysisError("This sample PDF is unavailable.")
    return ROOT / name


@lru_cache(maxsize=1)
def _parse(data):
    clinics = {key: {"patient": [], "provider": []} for key in CLINICS if key != "mixed"}
    intake = {}
    for clinic, kind, record in json.loads(data):
        if kind == "intake":
            digest, received, original, current = record
            if digest in intake:
                raise AnalysisError("The mock directory contains ambiguous clinic assignments.")
            intake[digest] = (clinic, received, original != current)
        else:
            clinics[clinic][kind].append(record)
    return clinics, intake


def catalog():
    try:
        data = (ROOT / "fictional.json").read_bytes()
    except OSError as exc:
        raise AnalysisError("The mock clinic data is unavailable. Check the installation.") from exc
    if hashlib.sha256(data).hexdigest() != PACK_HASH:
        raise AnalysisError("The installed mock clinic data could not be verified.")
    return _parse(data)


def options():
    try:
        catalog()
    except AnalysisError:
        return []
    return [
        {
            "id": key,
            "label": label,
            "size": 0 if key == "mixed" else int(key),
            "version": PACK_HASH[:10],
        }
        for key, label in CLINICS.items()
    ]


def snapshot(clinic="documents"):
    clinic = clinic or "documents"
    if clinic not in (*CLINICS, "documents"):
        raise AnalysisError("Choose a listed mock clinic or documents only.")
    if clinic != "documents":
        catalog()
    return {
        "clinic": clinic,
        "label": CLINICS.get(clinic, "Documents only"),
        "version": PACK_HASH[:10] if clinic != "documents" else "",
        "copy_mrp": settings.COPY_MRP,
        "type_map": Policy.mappings(),
        "categories": {
            c.key: {"label": c.label, "native": c.native, "terms": c.terms}
            for c in Category.objects.filter(enabled=True)
        },
    }


def model_version():
    """Called in the offline worker only. No socket or remote inference backend."""
    engine = "rules"
    if os.environ.get("MOAI_E5_MODELS"):
        from .semantic import Encoder

        engine = Encoder.name
    elif os.environ.get("MOAI_AI_SOCKET"):
        raise AnalysisError("Batch preview requires local E5 or rules-only processing.")
    ocr = "enhanced" if os.environ.get("MOAI_OCR_MODELS") else "standard"
    mode, pages = inference.excerpt_settings()
    return f"{__version__}/inbox-v4/{engine}/{ocr}/{mode}/{pages}"


class MockDirectory:
    """Only read methods. Each lookup is scoped to a single immutable fictional clinic."""

    complete_domain = True

    def __init__(self, data, copy_mrp, received):
        self.received_before = received
        self.copy_primary_provider = copy_mrp
        self.people = data["patient"]
        self.roster = data["provider"]
        self.matches = []

    def patients_for(self, subject):
        names = identity.name_keys(subject)
        dob = subject.get("birthDate")
        hin = subject.get("healthId", {}).get("number")
        self.matches = [
            p
            for p in self.people
            if (hin and p["hin"] == hin)
            or (dob and p["birthDate"] == dob and identity.identity(p)[:2] in names)
        ]
        return self.matches

    def provider_directory(self, chart):
        person = next(p for p in self.matches if p["demographicNo"] == chart)
        return self.roster, person["providerNo"]

    def display(self, provider):
        for person in self.roster:
            if person["providerNo"] == provider:
                return f"Dr. {person['firstName']} {person['lastName']}"
        return ""


def _directory(digest, config):
    clinic = config["clinic"]
    if clinic == "documents":
        return None, "Documents only", False, False
    if config["version"] != PACK_HASH[:10]:
        raise AnalysisError("The selected mock clinic version changed. Start a new preview.")
    clinics, intake = catalog()
    mapped, received, changed = intake.get(digest, (None, False, False))
    if clinic == "mixed":
        if not mapped:
            return None, "Clinic unknown", False, False
        clinic = mapped
    if clinic not in clinics:
        raise AnalysisError("The selected mock clinic is unavailable.")
    known = mapped == clinic
    db = MockDirectory(clinics[clinic], config["copy_mrp"], known and received)
    return db, CLINICS[clinic], known, known and changed


def _lookup(plan, subject, directory, clinic):
    if plan["mail"] != "Patient":
        return "Not applicable"
    if not directory:
        return "Clinic unknown" if clinic == "Clinic unknown" else "Not checked"
    if plan.get("chart"):
        return "Confirmed"
    if subject.get("conflict") or plan.get("identityStatus") == "conflict":
        return "Conflicting patient details"
    if not identity.basis(subject):
        return "Insufficient identifiers"
    if len(directory.matches) > 1:
        return "Multiple possible patients"
    if directory.matches and directory.matches[0]["patientStatus"] != "AC":
        return "Inactive patient"
    return "No match in this mock clinic"


def _mask(text):
    # A heading, excerpt or routing field can contain an unlabelled identifier.
    return re.sub(r"(?i)(?:[a-z]{1,4})?\d(?:[ -]?\d){4,}", "••••", text)


def analyze(pages, digest, config, *, duplicate=False):
    directory, label, known, changed = _directory(digest, config)
    model_version()
    model = inference.configured() if os.environ.get("MOAI_E5_MODELS") else None
    facts = pipeline.assess(pages, config["categories"], model, type_map=config.get("type_map"))
    analysis = facts["analysis"]
    if analysis["status"] == "failed" or analysis.get("recheck", {}).get("status") == "failed":
        raise AnalysisError("Local classification failed. Check the worker and retry.")
    subject = facts["subject"]
    mentions = [m for m in facts.get("providerMentions", []) if m["role"] in ("recipient", "copy")]
    for m in mentions:
        facts["evidence"].append(
            {
                "page": m["page"],
                "field": "Destination",
                "text": m["text"],
                "method": pages[m["page"] - 1]["method"],
            }
        )
    if duplicate or changed:
        facts["holds"].append("Identical content seen in another submission")
    plan = pipeline.resolve(facts, directory)
    if changed:
        plan["holds"] = ["The mock submission changed. Check the latest revision."]
    lookup = _lookup(plan, subject, directory, label)
    history = "Inbox history not checked"
    if changed:
        history = "Changed revision"
    elif directory and directory.received_before:
        history = "Previously received"
    elif known:
        history = "New, unchanged submission"
    provider = ""
    recipients = []
    route = plan.get("reviewRoute", {})
    if changed or not directory and plan["mail"] == "Patient":
        outcome = "unchecked"
    elif plan["action"] == "Assign":
        outcome = "assign"
        provider, recipients = plan["provider"], plan["recipients"]
    elif route:
        outcome = "review"
        provider, recipients = route["provider"], route["recipients"]
    else:
        outcome = "hold"
    card = subject.get("healthId", {})
    card_number = card.get("number", "")
    # Only validated ISO service dates bypass identifier redaction.
    evidence = [
        dict(e)
        if e["field"] in ("Date", "Date cross-check")
        and re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["text"])
        else dict(e, text=_mask(e["text"]))
        for e in plan["evidence"]
    ]
    return {
        "outcome": outcome,
        "mail": plan["mail"],
        "category": plan["category"],
        "type": plan["type"],
        "documentClass": plan.get("documentClass", ""),
        "classLabel": plan.get("classLabel", ""),
        "attention": plan.get("attention", ""),
        "markAbnormal": plan["markAbnormal"] and outcome in ("assign", "review"),
        "title": _mask(plan["title"]),
        "date": plan["date"],
        "chart": plan["chart"],
        "matchBasis": plan.get("matchBasis", ""),
        "patient": " ".join([subject.get("given", ""), subject.get("family", "")]).strip(),
        "birth": subject.get("birthDate", ""),
        "health": f"{card.get('issuer', '')} •••• {card_number[-4:]}" if card_number else "",
        "clinic": label,
        "lookup": lookup,
        "history": history,
        "simulated": config["clinic"] != "documents",
        "conditional": bool(directory and not known),
        "addressee": _mask(" · ".join(m["text"] for m in mentions)),
        "action": plan["action"] if outcome != "unchecked" else "",
        "queue": plan["queue"] if outcome != "unchecked" else "",
        "provider": provider,
        "recipients": recipients,
        "reviewRoute": route,
        "recipient": directory.display(provider) if provider else "",
        "copy": ", ".join(directory.display(p) for p in recipients if p != provider),
        "assignmentBasis": plan.get("assignmentBasis", "") if outcome == "assign" else "",
        "advisories": plan.get("advisories", []),
        "basisLabel": (
            "Patient’s MRP"
            if (plan.get("assignmentBasis") or route.get("basis")) == "mrp"
            else "Verified addressee"
        )
        if provider
        else "",
        "reviewComment": review_comment(plan) if outcome != "unchecked" else "",
        "holds": plan["holds"],
        "evidence": evidence,
        "analysis": {
            k: analysis[k] for k in ("status", "model", "pages", "purpose") if k in analysis
        },
    }
