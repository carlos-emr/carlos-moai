# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Preview cleanup may only discard abandoned or deliberately expired artifacts."""

import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from moai import batch_cleanup, batch_worker, batches
from moai.models import Batch, BatchAttempt
from tests.test_batches import action, selection


class CleanupTests(TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.enterContext(self.settings(DATA=Path(root.name), MEDIA_ROOT=Path(root.name) / "vault"))
        self.owner = get_user_model().objects.create_user("demo", is_staff=True)
        self.batch = batches.register(self.owner, {"id": str(uuid4()), "items": [selection()]})
        self.item = self.batch.items.get()

    def artifact(self, outcome):
        attempt = BatchAttempt.objects.create(
            item=self.item, phase="processing", version=1, outcome=outcome
        )
        path = batches.folder(self.item, attempt.pk)
        path.mkdir(parents=True)
        (path / "1.jpg").write_bytes(b"evidence")
        return attempt.pk, path

    def test_sweep_excludes_published_and_current_attempts(self):
        abandoned, old = self.artifact("queued")
        self.item.original_id, original = self.artifact("queued")
        self.item.render_id, render = self.artifact("ready")
        self.item.attempt_id, live = self.artifact("cancelled")
        self.item.save()
        self.assertEqual(batch_cleanup.sweep(), 0)
        self.assertTrue(old.exists())
        BatchAttempt.objects.update(created=timezone.now() - 2 * batches.LEASE)
        self.assertEqual(batch_cleanup.sweep(), 0)
        self.assertFalse(old.exists())
        for path in (live, original, render):
            self.assertTrue(path.exists())
        self.assertTrue(self.item.attempts.filter(pk=abandoned).exists())
        # A crash can leave no published file references at all. An expired
        # cancelled writer must then release its reservation and staging files.
        self.item.status = "cancelled"
        self.item.original_id = self.item.render_id = None
        self.item.reserved = batches.RENDER_LIMIT
        self.item.lease_until = timezone.now() - batches.LEASE
        self.item.save()
        batch_worker.recover(timezone.now())
        self.item.refresh_from_db()
        self.assertEqual(self.item.reserved, 0)
        self.assertEqual(batch_cleanup.sweep(), 0)
        self.assertFalse(live.exists())

    def archive(self):
        batches.command(self.owner, self.batch.pk, action("cancel"))
        batches.command(self.owner, self.batch.pk, action("archive", version=2))
        self.batch.refresh_from_db()

    def test_retention_starts_on_archive_and_preserves_opaque_audit(self):
        _, folder = self.artifact("ready")
        with self.settings(BATCH_RETENTION_DAYS=30):
            self.assertIn("30 days", batches.retention(self.batch))
            self.archive()
        self.assertIn("Expires", batches.summary(self.batch)["retention"])
        batch_cleanup.sweep()
        self.assertTrue(folder.is_dir())
        Batch.objects.update(archived_at=timezone.now() - timedelta(days=31))
        with patch("moai.batch_cleanup.shutil.rmtree", side_effect=PermissionError):
            self.assertEqual(batch_cleanup.sweep(), 1)
        self.assertTrue(Batch.objects.exists())
        self.assertEqual(batch_cleanup.sweep(), 0)
        self.assertFalse(Batch.objects.exists())
        self.assertFalse(folder.exists())
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM audit_event WHERE correlation_id=%s AND action_code='batch.expire'",
                [self.batch.pk.bytes],
            )
            self.assertEqual(cursor.fetchone()[0], 1)

    def test_default_archive_does_not_expire_retroactively(self):
        with self.settings(BATCH_RETENTION_DAYS=0):
            self.archive()
        Batch.objects.update(archived_at=timezone.now() - timedelta(days=31))
        with self.settings(BATCH_RETENTION_DAYS=1):
            self.assertIn("No automatic expiry", batches.retention(self.batch))
            batch_cleanup.sweep()
        self.assertTrue(Batch.objects.exists())

    def test_no_other_scope_recovery_or_deletion(self):
        _, path = self.artifact("failed")
        self.item.status = "uploading"
        self.item.lease_until = timezone.now() - batches.LEASE
        self.item.save()
        BatchAttempt.objects.update(created=timezone.now() - 2 * batches.LEASE)
        Batch.objects.update(scope_id=uuid4().bytes)
        batch_worker.recover(timezone.now())
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "uploading")
        batch_cleanup.sweep()
        self.assertTrue(path.exists())
