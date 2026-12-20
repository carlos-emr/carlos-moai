# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Local, unread provider inbox delivery for the immutable training document."""

import hashlib
import json
from datetime import datetime

from django.conf import settings
from django.utils import timezone

from moai.models import SimulatedEffect
from moai.skills import ready_to_assign

REPORT = settings.ROOT / "examples/synthetic-report.pdf"
EXAMPLE = json.loads((settings.ROOT / "examples/unattended-filing.json").read_text())
# Reuse the synthetic identity and bytes only. The training patient has a distinct MRP.
PATIENT = dict(EXAMPLE["plan"]["patient"], providerNo="Q04")
ADDRESSEE = "A17"
PROVIDERS = {ADDRESSEE: "Dr. Avery Synthetic", "Q04": "Dr. Quinn Synthetic"}
DIGEST = EXAMPLE["item"]["sha256"]


def recipients():
    routes = {ADDRESSEE}
    if settings.COPY_MRP:
        routes.add(PATIENT["providerNo"])
    return sorted(routes) if routes <= PROVIDERS.keys() else []


def valid_route(plan):
    return (
        ready_to_assign(plan)
        and plan["chart"] == str(PATIENT["demographicNo"])
        and plan["provider"] == ADDRESSEE
        and sorted(plan["recipients"]) == recipients()
    )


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


def delivery(plan):
    # Allowlist the inbox effect. Never forward the patient match as chart ownership.
    keys = (
        "action",
        "provider",
        "recipients",
        "queue",
        "type",
        "title",
        "date",
        "sha256",
        "document",
    )
    return dict(
        {key: plan[key] for key in keys},
        chartOwners=[],
        acknowledged=False,
        inIntake=False,
    )


def assign(document, operation, plan):
    """Transfer the training item to unread inboxes, without a chart write."""
    from django.db import transaction

    with transaction.atomic():
        prior = lookup(operation)
        if prior:
            return prior
        if not eligible(document):
            raise ValueError("Only the synthetic report may be assigned")
        now = timezone.now()
        if now >= datetime.fromisoformat(plan["validUntil"]):
            return {"state": "noEffect", "code": "expired"}
        if (
            not valid_route(plan)
            or plan["document"] != str(document.pk)
            or plan["sha256"] != document.sha256
        ):
            return {"state": "noEffect", "code": "stale"}
        fields = delivery(plan)
        receipt = {
            "state": "committed",
            "operation": str(operation),
            "committedAt": now.isoformat(),
            "createdUnreadProviderNos": list(fields["recipients"]),
            "committed": fields,
            "observed": delivery(plan),
        }
        SimulatedEffect.objects.create(
            operation=operation, submission=document.work.submission, receipt=receipt
        )
        return receipt


def verified(operation, plan, receipt):
    try:
        if (
            not ready_to_assign(plan)
            or receipt["operation"] != str(operation)
            or receipt["state"] != "committed"
            or datetime.fromisoformat(receipt["committedAt"])
            >= datetime.fromisoformat(plan["validUntil"])
            or sorted(receipt["createdUnreadProviderNos"]) != sorted(plan["recipients"])
        ):
            return False
        return receipt["committed"] == receipt["observed"] == delivery(plan)
    except (ValueError, KeyError, TypeError):
        return False
