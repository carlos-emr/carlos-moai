# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Exercise the shared decoder, classifier and matching logic with a fictional directory."""

import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from moai import inference, pipeline
from moai.evaluation import CATEGORIES

from .mock_carlos import MockCarlos
from .render import make_pdf


def prepare_worker():
    os.environ["DJANGO_SETTINGS_MODULE"] = "moai.settings"
    import django

    django.setup()


def analyze(pages, client):
    categories = {key: CATEGORIES[key] for key in client.list_types()}
    facts = pipeline.assess(pages, categories, inference.configured())
    # Evaluate only the values read from the page. Keep raw identity fields
    # inside the synthetic harness and never backfill them from a found chart.
    person = facts["subject"]
    card = person.get("healthId", {})
    identity = dict(
        name=f"{person['family']}, {person['given']}".casefold() if person.get("family") else "",
        hin=f"{card['issuer']} {card['number']}".strip() if card.get("number") else "",
        version=card.get("version", ""),
        dob=person.get("birthDate", ""),
    )
    return dict(pipeline.resolve(facts, client), extractedIdentity=identity)


def run(item, *, cases=None, decoded=None):
    from moai.workflow import decode

    pk, record, profile = item
    data = (cases / f"{pk}.pdf").read_bytes() if cases else make_pdf(record, profile)
    client = MockCarlos(record, data)
    version, original = client.stored()
    start = time.perf_counter()
    decode_ms = 0
    if decoded:
        saved = json.loads((decoded / f"{pk}.json").read_text())
        if saved["sha256"] != hashlib.sha256(original).hexdigest():
            raise ValueError("The saved text belongs to another PDF")
        pages = saved["pages"]
        decode_ms = saved["ms"]
    else:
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
    elapsed = decode_ms + round(1000 * (time.perf_counter() - start))
    return pk, data, pages, prediction, receipt is not None, elapsed
