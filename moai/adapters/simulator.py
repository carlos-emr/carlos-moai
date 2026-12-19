# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A deterministic, local target limited to an immutable test fixture."""

import hashlib
import json
from datetime import datetime

from django.conf import settings
from django.utils import timezone

from moai.models import SimulatedEffect

REPORT = settings.ROOT / "examples/synthetic-report.pdf"
EXAMPLE = json.loads((settings.ROOT / "examples/unattended-filing.json").read_text())
PATIENT = EXAMPLE["plan"]["patient"]
PROVIDERS = {"A17": "Dr. Avery Synthetic", "Q04": "Office review"}
DIGEST = EXAMPLE["item"]["sha256"]


def eligible(document):
    return (
        settings.DEMO
        and document.simulated
        and document.sha256 == DIGEST
        and hashlib.sha256(REPORT.read_bytes()).hexdigest() == DIGEST
    )


def lookup(operation):
    entry = SimulatedEffect.objects.filter(pk=operation).first()
    return entry.receipt if entry else None


def file(document, operation, plan):
    """Simulate the separate EMR commit, including the approval deadline."""
    from django.db import transaction

    with transaction.atomic():
        prior = lookup(operation)
        if prior:
            return prior
        if not eligible(document):
            raise ValueError("Only the synthetic report may be filed")
        now = timezone.now()
        if now >= datetime.fromisoformat(plan["validUntil"]):
            return {"state": "noEffect", "code": "expired"}
        if plan["chart"] != str(PATIENT["demographicNo"]) or set(plan["recipients"]) != set(
            PROVIDERS
        ):
            return {"state": "noEffect", "code": "stale"}
        fields = {
            k: plan[k]
            for k in ("type", "title", "chart", "date", "recipients", "queue", "sha256", "document")
        }
        receipt = {
            "state": "committed",
            "operation": str(operation),
            "committedAt": now.isoformat(),
            "createdUnreadProviderNos": fields["recipients"],
            "committed": fields,
            "observed": fields,
        }
        SimulatedEffect.objects.create(
            operation=operation, submission=document.work.submission, receipt=receipt
        )
        return receipt


def verified(operation, plan, receipt):
    try:
        if (
            receipt["operation"] != str(operation)
            or receipt["state"] != "committed"
            or datetime.fromisoformat(receipt["committedAt"])
            >= datetime.fromisoformat(plan["validUntil"])
            or sorted(receipt["createdUnreadProviderNos"]) != sorted(plan["recipients"])
        ):
            return False
        keys = ("type", "title", "chart", "date", "recipients", "queue", "sha256", "document")
        expected = {key: plan[key] for key in keys}
        return receipt["committed"] == receipt["observed"] == expected
    except (ValueError, KeyError, TypeError):
        return False
