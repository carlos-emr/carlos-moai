# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from moai import ledger, workflow
from moai.adapters import simulator
from moai.models import Document


class Command(BaseCommand):
    help = "Create local training cases for an empty simulator."

    def add(self, user, mode):
        with transaction.atomic():
            doc = workflow.sample(user, mode)
            claim = ledger.claim()
        workflow.process(claim)
        doc.refresh_from_db()
        return doc

    def handle(self, *args, **options):
        user = get_user_model().objects.filter(is_active=True, is_superuser=True).first()
        if not settings.DEMO or not user or Document.objects.exists():
            raise CommandError("Requires an empty MOAI_DEMO=1 volume with a local supervisor.")
        ledger.controls("assisted", user)
        for index, delta in enumerate(
            [
                None,
                {},
                {"action": "File", "provider": None, "queue": "Completed"},
                {"action": "Hold", "provider": None, "recipients": [], "queue": "Retained"},
                {"chart": None},
                {"provider": "Q04", "recipients": ["A17", "Q04"]},
            ]
        ):
            doc = self.add(user, "shadow")
            if delta is not None:
                actual = dict(
                    action="Assign",
                    chart="73001",
                    date="2026-04-12",
                    type="radiology",
                    title="Left wrist radiograph",
                    queue="Provider inbox",
                    provider=simulator.ADDRESSEE,
                    recipients=simulator.recipients(),
                )
                workflow.observe(
                    doc, user, doc.work.version, {**actual, **delta}, f"SIM-{index}", "Simulator"
                )
        doc = self.add(user, "assisted")
        ledger.reserve(doc, user)
        ledger.dispatch()
        self.add(user, "assisted")
        self.stdout.write("Created six shadow cases, an assisted document and an office check.")
