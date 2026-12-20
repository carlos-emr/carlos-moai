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
from moai.inbox import review_comment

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


def run(item, *, cases=None, decoded=None, copy_primary_provider=True):
    from moai.workflow import decode

    pk, record, profile = item
    data = (cases / f"{pk}.pdf").read_bytes() if cases else make_pdf(record, profile)
    client = MockCarlos(record, data, copy_primary_provider=copy_primary_provider)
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
                pages = []
    prediction = (
        analyze(pages, client)
        if pages
        else {"action": "Hold", "queue": "Retained", "holds": ["Blank or unreadable page"]}
    )
    receipt = None
    comment_status = "none"
    existing = client.comments.copy()
    if prediction["action"] == "Assign":
        try:
            receipt = client.assign(pk, version, prediction)
        except TimeoutError:
            receipt = client.assignment_details(pk)
        if receipt is not None and (
            receipt != client.assignment_details(pk) or receipt != client.delivery()
        ):
            raise RuntimeError("Mock receipt differs from the recorded effect")
        if receipt is None:
            if client.stored()[0] == version:
                raise RuntimeError("Unresolved mock assignment. Reconcile before adding a comment.")
            comment_status = "stale"
    else:
        note = review_comment(prediction)
        if not note:
            raise RuntimeError("Missing inbox review comment")
        if client.add_review_comment(version, note, plan=prediction):
            if client.review_note != note or client.comments != [*existing, note]:
                raise RuntimeError("Mock inbox comment could not be verified")
            comment_status = "added"
        elif client.stored()[0] != version and client.comments == existing:
            comment_status = "stale"
        else:
            raise RuntimeError("Unexpected mock inbox comment failure")
    assigned = receipt is not None
    delivery = client.delivery()
    review_status = "none"
    review_route = prediction.get("reviewRoute", {})
    if comment_status == "stale":
        review_status = "stale"
    elif client.received_before:
        review_status = "duplicate"
    elif delivery["reviewBasis"]:
        review_status = "delivered"
    elif not assigned and prediction.get("mail") == "Patient":
        review_status = "unavailable"
    expected_route = prediction if assigned else review_route if comment_status == "added" else {}
    if (
        client.stored()[1] != original
        or bool(client.receipts) != assigned
        or (comment_status != "added" and (client.comments != existing or client.review_note))
        or delivery
        != dict(
            provider=expected_route.get("provider", ""),
            reviewBasis=review_route.get("basis", "") if comment_status == "added" else "",
            unreadProviders=expected_route.get("recipients", []),
            abnormal=bool(expected_route and prediction.get("markAbnormal")),
            type=prediction.get("type", "") if expected_route else "",
            chartOwners=[],
            acknowledged=False,
            inIntake=not assigned,
        )
    ):
        raise RuntimeError("Unexpected mock change to the original, chart or inbox")
    prediction.update(
        inboxComment=client.review_note,
        commentStatus=comment_status,
        reviewStatus=review_status,
        delivery=delivery,
    )
    elapsed = decode_ms + round(1000 * (time.perf_counter() - start))
    return pk, data, pages, prediction, assigned, elapsed
