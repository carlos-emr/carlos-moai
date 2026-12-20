# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import tempfile
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from moai import batch_analysis, document_types, ledger, workflow
from moai.models import Category, Document, Filing, Policy, SimulatedEffect, Work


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

    def pending_automatic(self, proposal):
        # Exercise the reservation boundary with a sealed plan. The UI still
        # accepts only the built-in sample for simulated filing.
        doc = workflow.sample(self.user, "automatic")
        workflow.save_prediction(doc, dict(proposal, evidence=[]), pages=1)
        ledger.advance(doc, "review")
        return doc

    def test_every_enabled_patient_type_can_be_reserved_and_verified(self):
        template = self.sample().prediction.fields
        Category.objects.create(key="referral", native="Referral note", label="Referral")
        ledger.controls("automatic", self.user)
        for category in Category.objects.filter(enabled=True):
            with self.subTest(category=category.key):
                plan = dict(
                    template, category=category.key, type=category.native, title=category.label
                )
                doc = self.pending_automatic(plan)
                filing = ledger.reserve(doc)
                self.assertIsNone(filing.reviewer)
                self.assertTrue(ledger.dispatch())
                filing.refresh_from_db()
                self.assertEqual(filing.receipt["committed"]["type"], category.native)
                self.assertIn(filing.pk, ledger.checks())

    def test_forged_or_incomplete_proposals_do_not_reserve(self):
        template = self.sample().prediction.fields
        Category.objects.create(key="junk", native="Advertising", label="Advertising")
        ledger.controls("automatic", self.user)
        for field in (
            "holds",
            "action",
            "mail",
            "category",
            "type",
            "title",
            "date",
            "chart",
            "provider",
            "recipients",
            "queue",
        ):
            with self.subTest(missing=field):
                proposal = template.copy()
                del proposal[field]
                doc = self.pending_automatic(proposal)
                with self.assertRaises(ledger.Conflict):
                    ledger.reserve(doc)
        for change in (
            {"action": "File", "queue": "Completed"},
            {"provider": "Q04"},
            {"recipients": ["A17", "Q04", "X"]},
            {"recipients": ["A17", "A17"]},
            {"recipients": ["Q04"]},
            {"mail": "Junk"},
            {"mail": "Office"},
            {"mail": "Uncertain"},
            {"category": "junk", "type": "Advertising"},
            {"reviewComment": "Needs staff review"},
            {"reviewRoute": {"provider": "A17", "basis": "mrp", "recipients": ["A17"]}},
            {"queue": "Retained"},
            {"holds": ["Check the original"]},
            {"action": "Hold"},
            {"date": "2026-02-31"},
            # A preview may route without these fields. Adding preview evidence
            # to the trusted training plan must never relax the dispatch gate.
            {"date": "", "assignmentBasis": "addressed", "matchBasis": "name+dob"},
            {"title": "", "assignmentBasis": "addressed", "matchBasis": "name+dob"},
            {"category": "", "type": "", "assignmentBasis": "addressed", "matchBasis": "name+dob"},
            {"type": "unmapped"},
            {"recipients": []},
            {"chart": ""},
        ):
            with self.subTest(change=change):
                doc = self.pending_automatic({**template, **change})
                with self.assertRaises(ledger.Conflict):
                    ledger.reserve(doc)
        self.assertFalse(Filing.objects.exists())
        self.assertFalse(SimulatedEffect.objects.exists())

    def test_invalid_assisted_edits_cannot_weaken_a_complete_plan(self):
        doc = self.sample()
        for changes in ({"title": " "}, {"date": "2026-02-31"}):
            with self.subTest(changes=changes), self.assertRaises(ledger.Conflict):
                ledger.reserve(doc, self.user, changes)
        self.assertFalse(Filing.objects.exists())

    def test_automatic_type_must_be_enabled_at_intake_reservation_and_dispatch(self):
        template = self.sample().prediction.fields
        ledger.controls("automatic", self.user)
        category = Category.objects.create(
            key="referral", native="Referral note", label="Referral", enabled=False
        )
        proposal = dict(template, category=category.key, type=category.native)
        before = self.pending_automatic(proposal)
        category.enabled = True
        category.save()
        with self.assertRaises(ledger.Conflict):
            ledger.reserve(before)
        pending = self.pending_automatic(proposal)
        approved = self.pending_automatic(proposal)
        ledger.reserve(approved)
        category.enabled = False
        category.save()
        with self.assertRaises(ledger.Conflict):
            ledger.reserve(pending)
        self.assertFalse(ledger.next_dispatch())
        self.assertFalse(SimulatedEffect.objects.exists())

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

    def test_mapping_update_freezes_old_documents_and_invalidates_approval(self):
        doc = self.sample()
        ledger.reserve(doc, self.user)
        before = batch_analysis.snapshot()
        category = Category.objects.create(
            key="orders", label="Orders", native="Req", guidance="Lab and imaging orders"
        )
        epoch = ledger.binding().control_epoch
        form = {
            **{kind: "auto:" for kind in document_types.CLASSES},
            "command": "mappings",
            "epoch": epoch,
            "fallback": "others",
            "referral": "-",
            "requisition": "orders",
            "imaging_request": "orders",
        }
        self.assertContains(self.client.get("/setup/"), "Document type mapping")
        self.client.post("/setup/", dict(form, requisition="unknown"))
        self.assertEqual(Policy.mappings(), {})
        self.assertEqual(ledger.binding().control_epoch, epoch)
        self.assertEqual(self.client.post("/setup/", form).status_code, 302)
        current = batch_analysis.snapshot()
        self.assertEqual(
            current["type_map"],
            dict(fallback="others", referral="", requisition="orders", imaging_request="orders"),
        )
        self.assertEqual(doc.snapshot["type_map"], {})
        self.assertEqual(before["type_map"], {})
        self.assertTrue(ledger.binding().stopped)
        self.assertFalse(ledger.next_dispatch())
        stale = self.client.post("/setup/", dict(form, fallback="-"), follow=True)
        self.assertContains(stale, "Settings have changed. Refresh first.")
        self.assertEqual(current["type_map"], Policy.mappings())
        ledger.controls("assisted", self.user)
        self.assertEqual(current["type_map"], Policy.mappings())
        category.enabled = False
        category.save()
        self.assertContains(self.client.get("/setup/"), "previous target is disabled")
        invalid = dict(form, epoch=ledger.binding().control_epoch, fallback="-")
        self.client.post("/setup/", invalid)
        self.assertEqual(current["type_map"], Policy.mappings())
        self.assertNotIn("orders", batch_analysis.snapshot()["categories"])
        self.assertEqual(current["categories"]["orders"]["native"], "Req")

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
