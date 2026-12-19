# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import tempfile
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from moai import ledger, workflow
from moai.models import Category, Document, SimulatedEffect, Work


class Access(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(
            "local", password="local-test-password"
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        overrides = self.settings(MEDIA_ROOT=tmp.name)
        overrides.enable()
        self.addCleanup(overrides.disable)
        self.client.force_login(self.user)
        ledger.controls("assisted", self.user)

    def sample(self):
        doc = workflow.sample(self.user, "assisted")
        workflow.process(ledger.claim())
        return ledger.locked(doc.pk)

    def test_login_and_disable(self):
        self.client.logout()
        response = self.client.post(
            "/login/", {"username": "local", "password": "local-test-password"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.user.password.startswith("argon2$"))
        self.assertEqual(self.client.get("/").status_code, 200)
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_inactive_account_cannot_dispatch(self):
        doc = self.sample()
        ledger.reserve(doc, self.user)
        self.user.is_active = False
        self.user.save()
        self.assertFalse(ledger.next_dispatch())
        self.assertFalse(SimulatedEffect.objects.exists())

    def test_session_deadline(self):
        doc = self.sample()
        with self.assertRaises(ledger.Conflict):
            ledger.reserve(doc, self.user, session_expiry=timezone.now() - timedelta(seconds=1))

    def test_type_changed_after_approval(self):
        doc = self.sample()
        ledger.reserve(doc, self.user)
        c = Category.objects.get(pk="radiology")
        self.client.post(
            "/setup/",
            {
                "command": "type",
                "existing": c.pk,
                "key": c.pk,
                "label": c.label,
                "native": c.native,
                "guidance": c.guidance,
                "terms": "radiology",
                "epoch": ledger.binding().control_epoch,
            },
        )
        self.assertFalse(Category.objects.get(pk="radiology").enabled)
        self.assertTrue(ledger.binding().stopped)
        self.assertFalse(ledger.next_dispatch())
        self.assertEqual(doc.prediction.fields["type"], "radiology")
        self.assertFalse(SimulatedEffect.objects.exists())

    def test_later_revision_cannot_file_or_import(self):
        doc = self.sample()
        ledger.reserve(doc, self.user)
        ledger.dispatch()
        original = doc.work
        work = Work.objects.create(
            work_id=uuid.uuid4().bytes,
            input_ref=uuid.uuid4().bytes,
            scope_id=original.scope_id,
            submission=original.submission,
            revision=b"R" * 32,
        )
        for effect in ["file", "import"]:
            ref = uuid.uuid4().bytes
            ledger.execute(
                """INSERT INTO decision(scope_id,work_id,decision_id,profile_revision,step_key,effect,purpose,
                    control_epoch,mode,principal_id,reviewer_id,plan_ref,plan_digest,issued_at,expires_at)
                    VALUES(%s,%s,%s,%s,'review',%s,%s,0,'assisted',%s,%s,%s,%s,1,2)""",
                work.scope_id,
                work.pk,
                ref,
                ref,
                effect,
                ref,
                ref,
                ref,
                ref,
                b"D" * 32,
            )
            with (
                self.assertRaisesRegex(IntegrityError, "operation.submission"),
                transaction.atomic(),
            ):
                ledger.execute(
                    """INSERT INTO operation(scope_id,operation_id,work_id,submission,decision_id,mode,effect,purpose)
                                      VALUES(%s,%s,%s,%s,%s,'assisted',%s,%s)""",
                    work.scope_id,
                    ref,
                    work.pk,
                    work.submission,
                    ref,
                    effect,
                    ref,
                )
        self.assertEqual(len(ledger.checks()), 1)
        self.assertEqual(Document.objects.count(), 1)
