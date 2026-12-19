"""Exercise the shared decoder, classifier and matching logic with a fictional directory."""

import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from moai import skills
from moai.evaluation import CATEGORIES

from .mock_carlos import MockCarlos
from .render import make_pdf


def prepare_worker():
    os.environ["DJANGO_SETTINGS_MODULE"] = "moai.settings"
    import django

    django.setup()


def analyze(pages, client):
    """Parse only the generated identity panel. A miss stays unresolved. No label inputs."""
    categories = {key: CATEGORIES[key] for key in client.list_types()}
    facts = skills.describe(pages, categories)
    headers = []
    identities = set()
    routes = set()
    incomplete = False
    for page in pages:
        body = page["text"]
        head = re.search(r"PAGE\s+(\d+)\s*/\s*(\d+)", body, re.I)
        if head:
            headers.append((int(head[1]), int(head[2])))
        if "CONFIDENTIAL FAX" in body or "TÉLÉCOPIE CONFIDENTIELLE" in body:
            continue
        name = re.search(r"\bPatient\s+([A-Z]+),\s+([A-Za-z]+)", body)
        dob = re.search(r"(?:DOB|Naissance)\s+(\d{4}-\d{2}-\d{2})", body)
        health = re.search(r"\b([A-Z]{2})\s+(TEST\d{5})\s+(XT)\b", body)
        provider = re.search(r"(?:Copy\s*to|Copie\s*[àa])\s+(D\d\d)\b", body, re.I)
        if name and dob and health:
            identities.add((name[1], name[2], dob[1], *health.groups()))
        else:
            incomplete = True
        if provider:
            routes.add(provider[1])
    if len(identities) == 1 and not incomplete:
        family, given, birth, issuer, number, version = identities.pop()
        facts["subject"] = dict(
            given=given,
            family=family,
            birthDate=birth,
            healthId=dict(issuer=issuer, number=number, version=version),
        )
        if facts["mail"] == "Uncertain" and not any(
            e["field"] == "Mail" for e in facts["evidence"]
        ):
            facts["mail"] = "Patient"
    if headers != [(n, len(pages)) for n in range(1, len(pages) + 1)]:
        facts["holds"].append("Missing or unreadable page sequence")
    if any(page["method"] == "OCR" for page in pages) and facts["date"]:
        # The test adapter has no independent date readback before filing.
        facts["holds"].append("Confirm the date extracted by OCR")
    if client.received_before:
        facts["holds"].append("Previously received document")
    if facts["category"] not in ("lab", "radiology", "consult", "pathology"):
        facts["holds"].append("Outside routine report scope")
    text = "\n".join(p["text"] for p in pages)
    # Ignore empty priority checkboxes, but hold affirmative or ambiguous urgency.
    text = re.sub(r"\[\s*\]\s*urgent\b", "", text, flags=re.I)
    if re.search(
        r"\b(urgent|critical|recall|incomplete assessment|corrected|amended|cancelled|addendum|preliminary|préliminaire|corrigé|critique|annulé)\b",
        text,
        re.I,
    ):
        facts["holds"].append("Check priority or changed report")
    recipients = client.recipients(routes.pop()) if len(routes) == 1 else []
    return skills.plan(facts, client.patients, recipients)


def run(item):
    from moai.workflow import decode

    pk, record, profile = item
    data = make_pdf(record, profile)
    client = MockCarlos(record, data)
    version, original = client.stored()
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            pages = decode(original, Path(tmp))
        except (subprocess.SubprocessError, OSError, ValueError):
            return pk, data, [], {}, False, 0
    prediction = analyze(pages, client)
    receipt = None
    if prediction["action"] == "File":
        try:
            receipt = client.file(pk, version, prediction)
        except TimeoutError:
            receipt = client.filing_details(pk)
        if receipt is not None and (
            receipt != client.filing_details(pk) or len(client.owners) != 1
        ):
            raise RuntimeError("Mock receipt differs from the recorded effect")
    elapsed = round(1000 * (time.perf_counter() - start))
    return pk, data, pages, prediction, receipt is not None, elapsed
