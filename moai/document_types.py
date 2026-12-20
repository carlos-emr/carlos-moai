# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Identify patient document classes independently of the clinic's native type codes."""

import re

from . import inference, mail, purpose, skills

# An explicit clinic mapping takes precedence over a matching local key, then
# the shared fallback. Unrecognized and conflicting packets have no fallback.
CLASSES = {
    "referral": "Referral or intake request",
    "requisition": "Diagnostic requisition or order",
    "imaging_request": "Imaging requisition",
    "hospital": "Hospital or transfer summary",
    "pharmacy": "Pharmacy correspondence",
    "appointment": "Appointment correspondence",
    "correspondence": "Patient correspondence",
    "lab_notice": "Laboratory exception notice",
    "transmittal": "Document transmittal",
}
UNMAPPED = "No active document type mapping"
ORDER = re.compile(
    r"\b(?:requisition|standing order|order form|order (?:renewal|withdrawal|returned)|"
    r"(?:laboratory|test|level|blood|imaging|diagnostic) order|"
    r"(?:blood (?:bank|product)|cytology|screening kit|examination|tomography) (?:request|reservation)|"
    r"(?:request for|demande d[e'’]?) (?:tissue|pathology|lab|testing|bilan|depistage|serologie|prelevement)|"
    r"demande d['’](?:examen|echographie|imagerie)|request for (?:mri|ct|imaging|ultrasound)|"
    r"(?:screen|screening) requested|test authorization|reservation de greffon|collection booking)\b"
)
ORDER_FORM = re.compile(
    r"\b(?:tests? (?:selected|requested)|order type|requested work|selected studies|"
    r"request category|requested tests?|analyses demandees|examens demandes)\b"
)
IMAGING = re.compile(
    r"\b(?:imaging|imagerie|mri|irm|ct|ultrasound|tomography|echographie|radiology|x.ray)\b"
)
REFERRAL = re.compile(
    r"\b(?:referral (?:form|request)|specialist referral|intake application|demande de consultation|"
    r"request for (?:an? )?(?:[\w-]+ ){0,5}(?:assessment|consultation|opinion))\b"
)
NOTICE = re.compile(
    r"\b(?:specimen (?:exception|rejection|unsuitable)|accession .{0,30}without a reportable result|clotted sample)\b"
)
TRANSMITTAL = re.compile(
    r"\b(?:routing slip|partial submission|incomplete transmission|continuation sheet|transmittal|enclosure missing)\b"
)
CORRESPONDENCE = re.compile(
    r"\b(?:correspondence|receipt of documents|more information requested|rectification|"
    r"progress (?:and|note)|test reading|bilan fonctionnel|follow.up letter|patient letter)\b"
)


def recognize(pages, facts):
    """Use the actual heading and form sections before accepting a model suggestion."""
    choice = facts["category"]
    if choice and choice not in skills.TERMS:
        return choice
    body = next((p["text"] for p in pages if not inference.cover(p["text"])), "")
    head = mail.fold(purpose.head(body))
    text = mail.fold(body)
    if facts.get("mixedReports"):
        return ""
    if TRANSMITTAL.search(head) and purpose.CONTROL.search(text):
        return "transmittal"
    if "Conflicting reports or incomplete enclosures" in facts["holds"]:
        return ""
    continuous = " ".join(text.split())
    if NOTICE.search(continuous):
        return "lab_notice"
    if (
        ORDER.search(head)
        or (ORDER_FORM.search(text) and not purpose.structures(body))
        or re.search(
            r"\b(?:examination requested|requests? (?:cytologic|histologic) assessment|request category\b.{0,24}\[)",
            continuous,
        )
    ):
        return (
            "imaging_request"
            if IMAGING.search(head)
            or re.search(
                r"\bexamination requested\b.{0,40}\b(?:mri|ct|ultrasound|x.ray)\b", continuous
            )
            else "requisition"
        )
    if REFERRAL.search(head) or re.search(
        r"\bservice demande\b.{0,20}premiere visite\b", continuous
    ):
        return "referral"
    if choice not in ("", "others"):
        return choice
    if re.search(r"\b(?:fundus photography|clinical photograph|photograph transfer)\b", head):
        return "photo"
    if re.search(r"\b(?:prior authorization|exception status drug|insurance form)\b", head):
        return "insurance"
    if re.search(
        r"\b(?:transfer summary|discharge summary|hospital discharge|sommaire de conge)\b", head
    ):
        return "hospital"
    if CORRESPONDENCE.search(head):
        return "correspondence"
    kind = facts.get("subtype")
    if kind in ("hospital", "appointment", "pharmacy") and choice:
        return kind
    return choice


def apply(pages, facts, categories, mapping):
    kind = recognize(pages, facts)
    target = kind
    if kind in CLASSES:
        default = kind if kind in categories else mapping.get("fallback", "others")
        target = mapping.get(kind, default)
    if target not in categories:
        target = ""
    spec = categories.get(target, {})
    if kind and not target:
        facts["holds"].append(UNMAPPED)
    if not kind and "Unclassified document" not in facts["holds"]:
        facts["holds"].append("Unclassified document")
    if kind:
        facts["holds"] = [h for h in facts["holds"] if h != "Unclassified document"]
    if target != facts["category"]:
        facts["basis"] = "mapping"
    facts.update(
        documentClass=kind,
        classLabel=CLASSES.get(kind, spec.get("label", "")),
        category=target,
        type=spec.get("native", ""),
    )
