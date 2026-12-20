# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Preview workers publish a complete result only for the current, unexpired attempt."""

import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from moai import batch_analysis, batch_worker, batches, ledger, workflow
from moai.adapters import carlos, simulator
from moai.models import (
    BatchItem,
    Document,
    Filing,
    Observation,
    Prediction,
    SimulatedEffect,
    Work,
)

from .test_batches import PDF, action, selection


@patch.dict(os.environ, {"MOAI_E5_MODELS": "", "MOAI_OCR_MODELS": "", "MOAI_AI_SOCKET": ""})
class BatchWorkerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("staff", is_staff=True, is_superuser=True)

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            self.settings(DATA=root, MEDIA_ROOT=root / "vault", COPY_MRP=True, BATCH_UPLOADS=True)
        )

    def queue(self, *files, clinic="documents"):
        manifest = {
            "id": str(uuid4()),
            "clinic": clinic,
            "items": [selection(pdf) for pdf in files],
        }
        batch = batches.register(self.user, manifest)
        for item, pdf in zip(batch.items.all(), files, strict=True):
            receipt = batches.upload(
                self.user, batch.pk, item.pk, item.version, SimpleUploadedFile(item.name, pdf)
            )
            self.assertEqual(receipt["status"], "queued")
        return batch

    def command(self, item, name):
        request = action(name, str(item.pk), item.version)
        return batches.command(self.user, item.batch_id, request)

    def expire(self, ticket):
        BatchItem.objects.filter(pk=ticket.pk).update(lease_until=timezone.now() - batches.LEASE)

    def check_unpublished(self, item, status):
        item.refresh_from_db()
        self.assertEqual(item.status, status)
        self.assertIsNone(item.render_id)
        self.assertFalse(item.result)
        self.assertFalse(item.page_digests)
        self.assertEqual(item.pages, 0)
        self.assertIsNone(item.attempt_id)
        self.assertIsNone(item.lease_until)
        self.assertEqual(item.reserved, 0)

    def test_real_mock_preview_and_review_survive_cancel_without_clinical_effects(self):
        ledger.controls("automatic", self.user)
        image = batch_analysis.sample_path("imaging.pdf").read_bytes()
        batch = self.queue(image, PDF, PDF + b"\n", clinic="mixed")
        with patch.object(carlos, "for_user") as adapter, patch.object(simulator, "assign") as send:
            self.assertTrue(workflow.tick())
            self.assertTrue(workflow.tick(prefer_batch=True))
            ready, trusted_sample, pending = batch.items.all()
            self.assertEqual(ready.status, "ready", ready.error)
            self.assertEqual(trusted_sample.status, "ready", trusted_sample.error)
            self.assertEqual(ready.result["recipient"], "Dr. Linda Choi")
            self.assertEqual(ready.result["outcome"], "assign")
            self.assertEqual(ready.result["analysis"]["status"], "disabled")
            batches.verify_pages(ready)
            self.assertEqual(ready.reserved, 0)
            self.client.force_login(self.user)
            url = f"/batches/{batch.pk}/review/{ready.pk}/"
            self.assertContains(self.client.get(url), "Dr. Linda Choi")
            review = {
                "version": ready.version,
                "review_version": 0,
                "request_id": uuid4(),
                "verdict": "agree",
            }
            self.assertTrue(self.client.post(url + "feedback/", review).json()["ok"])
            batches.command(self.user, batch.pk, action("cancel", version=batch.version))
            self.assertFalse(workflow.tick())
            adapter.assert_not_called()
            send.assert_not_called()
        self.check_unpublished(pending, "cancelled")
        ready.refresh_from_db()
        self.assertEqual(ready.status, "ready")
        self.assertEqual(ready.feedback.get().verdict, "agree")
        batches.verify_pages(ready)
        for model in (Work, Document, Prediction, Observation, Filing, SimulatedEffect):
            self.assertFalse(model.objects.exists())

    def test_shared_scheduler_prioritizes_reconciliation_and_respects_queue_preference(self):
        batch = self.queue(PDF)
        doc = workflow.enqueue(PDF, self.user)
        with patch.object(ledger, "reconcile", return_value=True):
            self.assertTrue(workflow.tick(prefer_batch=True))
        self.assertEqual(batch.items.get().status, "queued")
        self.assertTrue(workflow.tick(prefer_batch=True))
        self.assertEqual(batch.items.get().status, "ready")
        doc.work.refresh_from_db()
        self.assertEqual(doc.work.state, "queued")
        next_batch = self.queue(PDF)
        self.assertTrue(workflow.tick())
        doc.work.refresh_from_db()
        self.assertEqual(doc.work.state, "previewed")
        self.assertNotIn(
            "Identical content seen in another submission", doc.prediction.fields["holds"]
        )
        self.assertEqual(next_batch.items.get().status, "queued")

    def test_cancel_before_or_immediately_after_claim_stops_decode(self):
        first, second = self.queue(PDF, PDF).items.all()
        self.command(first, "cancel")
        ticket = batch_worker.claim()
        self.assertEqual(ticket.pk, second.pk)
        self.assertEqual(ticket.reserved, batches.RENDER_LIMIT)
        self.command(ticket, "cancel")
        with patch.object(workflow, "decode") as decoder:
            batch_worker.process(ticket)
            decoder.assert_not_called()
        self.check_unpublished(first, "cancelled")
        self.check_unpublished(second, "cancelled")
        self.assertEqual(second.attempts.get(phase="processing").outcome, "cancelled")
        self.assertIsNone(batch_worker.claim())

    def test_cancellation_during_processing_discards_late_success_and_failure(self):
        def finish_after_cancel(ticket, path):
            (path / "1.jpg").write_bytes(b"staged")
            self.command(ticket, "cancel")
            held.append(BatchItem.objects.get(pk=ticket.pk).reserved)
            if fail:
                raise ValueError("late failure")
            return {"outcome": "assign"}, ["digest"]

        for fail in (False, True):
            with self.subTest(fail=fail):
                held = []
                self.queue(PDF)
                ticket = batch_worker.claim()
                path = batches.folder(ticket, ticket.attempt_id)
                with patch.object(batch_worker, "prepare", side_effect=finish_after_cancel):
                    batch_worker.process(ticket)
                self.assertEqual(held, [batches.RENDER_LIMIT])
                self.check_unpublished(ticket, "cancelled")
                self.assertFalse(ticket.error)
                self.assertFalse(path.exists())

    def test_cancelled_worker_crash_releases_reservation_on_expiry_without_requeue(self):
        row = self.queue(PDF).items.get()
        ticket = batch_worker.claim()
        self.command(ticket, "cancel")
        row.refresh_from_db()
        self.assertEqual(row.reserved, batches.RENDER_LIMIT)
        self.expire(ticket)
        self.assertIsNone(batch_worker.claim())
        self.check_unpublished(row, "cancelled")
        self.assertEqual(row.attempts.get(pk=ticket.attempt_id).outcome, "cancelled")

    def test_expired_upload_requires_reselection_and_releases_space(self):
        data = {"id": str(uuid4()), "clinic": "documents", "items": [selection()]}
        item = batches.register(self.user, data).items.get()
        self.assertTrue(batches.begin(item, "uploading", item.size))
        self.expire(item)
        self.assertIsNone(batch_worker.claim())
        self.check_unpublished(item, "awaiting")
        self.assertIn("Reselect", item.error)
        self.assertEqual(item.attempts.get().outcome, "awaiting")

    def test_expired_worker_cannot_publish_or_overwrite_a_fresh_attempt(self):
        def expire_before_publish(ticket, path):
            self.expire(ticket)
            if fail:
                raise ValueError("late failure")
            return {"outcome": "assign"}, ["digest"]

        for fail in (False, True):
            with self.subTest(fail=fail):
                item = self.queue(PDF).items.get()
                old = batch_worker.claim()
                with patch.object(batch_worker, "prepare", side_effect=expire_before_publish):
                    batch_worker.process(old)
                item.refresh_from_db()
                self.assertEqual(item.status, "processing")
                self.assertFalse(item.result)
                fresh = batch_worker.claim()
                self.assertNotEqual(old.attempt_id, fresh.attempt_id)
                self.assertEqual(item.attempts.get(pk=old.attempt_id).outcome, "queued")
                batch_worker.process(old)
                self.assertIsNotNone(batches.current(fresh))
                self.command(fresh, "cancel")

    def test_repeated_expiry_is_bounded_and_manual_retry_reuses_verified_original(self):
        row = self.queue(PDF).items.get()
        for _ in range(3):
            self.expire(batch_worker.claim())
        self.assertIsNone(batch_worker.claim())
        self.check_unpublished(row, "failed")
        self.assertTrue(row.error)
        original = row.original_id
        self.command(row, "retry")
        retry = batch_worker.claim()
        self.assertEqual(retry.original_id, original)
        self.assertEqual(retry.tries, 1)
        self.assertEqual(row.attempts.filter(phase="processing").count(), 4)
        batch_worker.process(retry)
        row.refresh_from_db()
        self.assertEqual(row.status, "ready", row.error)
        self.assertEqual(row.render_id, retry.attempt_id)
        batch_worker.process(retry)
        batches.verify_pages(row)

    def test_worker_configuration_is_pinned_across_attempts(self):
        first, next_item = self.queue(PDF, PDF).items.all()
        self.assertTrue(batch_worker.tick())
        first.refresh_from_db()
        self.assertEqual(first.status, "ready", first.error)
        with patch.object(batch_analysis, "model_version", return_value="changed"):
            self.assertTrue(batch_worker.tick())
        self.check_unpublished(next_item, "failed")
        self.assertIn("configuration changed", next_item.error)
        self.command(next_item, "retry")
        self.assertTrue(batch_worker.tick())
        next_item.refresh_from_db()
        self.assertEqual(next_item.status, "ready", next_item.error)

    def test_changed_original_is_detected_before_decode(self):
        row = self.queue(PDF).items.get()
        original = batches.folder(row, row.original_id) / "original"
        original.write_bytes(PDF[:-1] + bytes([PDF[-1] ^ 1]))
        with patch.object(workflow, "decode") as decoder:
            self.assertTrue(batch_worker.tick())
            decoder.assert_not_called()
        self.check_unpublished(row, "failed")
        self.assertIn("Original PDF changed", row.error)

    def test_damaged_pdf_and_partial_decode_do_not_block_next_item(self):
        def partial_decode(raw, path, **kwargs):
            (path / "1.jpg").write_bytes(b"staged")
            return [{}, {}]

        batch = self.queue(b"%PDF-1.7 incomplete", PDF, PDF)
        damaged, partial, valid = batch.items.all()
        self.assertTrue(batch_worker.tick())
        batch.refresh_from_db()
        retry_first = action("retry", version=batch.version)
        with patch.object(workflow, "decode", side_effect=partial_decode):
            self.assertTrue(batch_worker.tick())
        with self.assertRaises(ledger.Conflict):
            batches.command(self.user, batch.pk, retry_first)
        for item in (damaged, partial):
            self.check_unpublished(item, "failed")
            self.assertTrue(item.error)
        self.assertFalse(any(batches.storage().rglob("*.jpg")))
        self.assertTrue(batch_worker.tick())
        valid.refresh_from_db()
        self.assertEqual(valid.status, "ready", valid.error)

    def test_reservation_refusal_and_over_budget_render_fail_without_partial_output(self):
        refused, too_large = self.queue(PDF, PDF).items.all()
        with patch.object(batches, "capacity", return_value=False):
            self.assertTrue(batch_worker.tick())
        self.check_unpublished(refused, "failed")
        self.assertEqual(refused.error, batches.NO_SPACE)
        with patch.object(batches, "RENDER_LIMIT", 1):
            self.assertTrue(batch_worker.tick())
        self.check_unpublished(too_large, "failed")
        self.assertTrue(too_large.error)
        self.assertFalse(any(batches.storage().rglob("*.jpg")))
