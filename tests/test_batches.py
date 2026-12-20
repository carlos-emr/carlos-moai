# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Website upload receipts, preview isolation and interruption recovery."""

import tempfile
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from moai import batches, ledger
from moai.adapters import simulator
from moai.models import Batch, BatchItem, Document, Filing, SimulatedEffect, Work

PDF = simulator.REPORT.read_bytes()


def selection(data=PDF, name="private-report.pdf"):
    return {"id": str(uuid4()), "name": name, "size": len(data), "sha256": sha256(data).hexdigest()}


def action(command, item=None, version=1):
    return {"request_id": str(uuid4()), "action": command, "item": item, "version": version}


class BatchAPI(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("owner", is_staff=True)
        cls.admin = get_user_model().objects.create_user("admin", is_staff=True, is_superuser=True)
        cls.nonstaff = get_user_model().objects.create_user("visitor")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        override = self.settings(MEDIA_ROOT=self.root / "vault", DATA=self.root)
        override.enable()
        self.addCleanup(override.disable)
        self.client.force_login(self.owner)
        self.item = selection()
        self.manifest = {"id": str(uuid4()), "clinic": "documents", "items": [self.item]}
        self.url = f"/batches/{self.manifest['id']}/"

    def register(self, manifest=None):
        return self.client.post(
            "/batches/create/", manifest or self.manifest, content_type="application/json"
        )

    def upload(self, item, data=PDF, version=1):
        return self.client.post(
            self.url + f"upload/{item}/",
            {"version": version, "original": SimpleUploadedFile("private-report.pdf", data)},
        )

    def send(self, request):
        return self.client.post(self.url + "action/", request, content_type="application/json")

    def status(self):
        response = self.client.get(self.url + "status/")
        self.assertIn("no-store", response["Cache-Control"])
        return self.success(response)

    def success(self, response):
        self.assertEqual(response.status_code, 200, response.content[:250])
        payload = response.json()
        self.assertTrue(payload["ok"], payload)
        return payload

    def rejected(self, response):
        self.assertTrue(400 <= response.status_code < 500, response.status_code)
        self.assertFalse(response.json()["ok"])
        self.assertTrue(response.json()["error"])

    def test_manifest_preserves_every_selection_in_order_and_replays_once(self):
        items = [
            selection(data=f"synthetic {i}".encode(), name=f"test-{i}.pdf") for i in range(930)
        ]
        self.manifest["items"] = items
        for _ in range(2):
            registered = self.success(self.register())["batch"]
            self.assertEqual(registered["id"], self.manifest["id"])
        data = self.status()
        self.assertEqual(data["batch"]["total"], 930)
        self.assertEqual(data["batch"]["counts"]["awaiting"], 930)
        self.assertEqual([row["id"] for row in data["items"]], [item["id"] for item in items])
        self.rejected(self.register(dict(self.manifest, items=items[::-1])))
        self.rejected(self.register(dict(self.manifest, id=str(uuid4()))))
        self.assertEqual(Batch.objects.count(), 1)
        self.assertEqual(BatchItem.objects.count(), 930)

    def test_invalid_registration_is_atomic(self):
        for change in (
            {"items": []},
            {"items": [self.item, self.item]},
            {"items": [self.item, {"id": "invalid"}]},
            {"id": "not-a-uuid"},
            {"clinic": "carlos"},
        ):
            with self.subTest(fields=list(change)):
                self.rejected(self.register(self.manifest | change))
                self.assertFalse(Batch.objects.exists())
                self.assertFalse(BatchItem.objects.exists())

    def test_bad_selections_do_not_block_valid_neighbours(self):
        self.manifest["items"] += [
            dict(selection(b""), sha256=""),
            dict(selection(), size=settings.MAX_BYTES + 1, sha256=""),
        ]
        self.success(self.register())
        self.success(self.upload(self.item["id"]))
        data = self.status()
        self.assertEqual([i["status"] for i in data["items"]], ["queued", "failed", "failed"])
        self.assertTrue(all(i["error"] for i in data["items"][1:]))
        self.assertEqual(sum(data["batch"]["counts"].values()), 3)

    def test_expired_session_staff_access_and_csrf(self):
        self.success(self.register())
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.owner)
        self.assertEqual(
            csrf.post(
                self.url + "action/", action("cancel"), content_type="application/json"
            ).status_code,
            403,
        )
        self.client.logout()
        for actor in (None, self.nonstaff):
            if actor:
                self.client.force_login(actor)
            self.rejected(self.register())
            self.rejected(self.client.get(self.url + "status/"))
            self.rejected(self.upload(self.item["id"]))
            self.rejected(self.send(action("cancel")))
        self.assertEqual(BatchItem.objects.get().status, "awaiting")

    def test_another_administrator_cannot_see_or_change_an_owners_batch(self):
        self.success(self.register())
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get("/batches/"), self.manifest["id"])
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.rejected(self.register())
        self.rejected(self.client.get(self.url + "status/"))
        self.rejected(self.upload(self.item["id"]))
        self.rejected(self.send(action("cancel")))
        self.rejected(self.send(action("retry", self.item["id"])))
        self.assertEqual(BatchItem.objects.get().status, "awaiting")

    def test_item_is_bound_to_its_batch_and_clinic_scope(self):
        self.success(self.register())
        other = selection()
        self.success(self.register(dict(self.manifest, id=str(uuid4()), items=[other])))
        self.rejected(self.upload(other["id"]))
        self.rejected(self.send(action("cancel", other["id"])))
        Batch.objects.filter(pk=self.manifest["id"]).update(scope_id=uuid4().bytes)
        self.rejected(self.client.get(self.url + "status/"))
        self.rejected(self.upload(self.item["id"]))
        self.rejected(self.send(action("cancel")))
        self.assertEqual(BatchItem.objects.filter(status="awaiting").count(), 2)

    def test_upload_replay_and_separate_identical_files_never_dispatch(self):
        ledger.controls("automatic", self.admin)
        second = selection(name="duplicate.pdf")
        self.manifest["items"].append(second)
        self.success(self.register())
        first = self.success(self.upload(self.item["id"]))
        self.assertEqual(first["id"], self.item["id"])
        self.assertEqual(first["status"], "queued")
        self.rejected(self.upload(self.item["id"], PDF[:-1] + b"X"))
        self.assertEqual(self.success(self.upload(self.item["id"])), first)
        self.success(self.upload(second["id"]))
        data = self.status()
        self.assertEqual(data["batch"]["counts"]["queued"], 2)
        self.assertTrue(all(row["duplicate"] for row in data["items"]))
        self.assertNotContains(self.client.get("/"), self.item["name"])
        self.assertEqual(self.client.get(f"/documents/{self.item['id']}/").status_code, 404)
        self.assertIsNone(ledger.claim())
        for model in (Work, Document, Filing, SimulatedEffect):
            self.assertFalse(model.objects.exists())
        self.assertFalse(any("private-report" in str(p) for p in self.root.rglob("*")))

    def test_cancel_one_then_remaining_is_replayable_and_fences_late_uploads(self):
        other = selection(PDF + b"\n")
        self.manifest["items"].append(other)
        self.success(self.register())
        accepted = self.success(self.upload(self.item["id"]))
        self.rejected(self.send(action("archive")))
        self.rejected(self.send(action("cancel", self.item["id"])))  # Stale item version.
        cancel_one = action("cancel", self.item["id"], accepted["version"])
        first = self.success(self.send(cancel_one))
        self.assertEqual(first, self.success(self.send(cancel_one)))
        self.rejected(self.send(dict(cancel_one, item=other["id"])))
        data = self.status()
        self.assertEqual([r["status"] for r in data["items"]], ["cancelled", "awaiting"])
        cancel_all = action("cancel", version=data["batch"]["version"])
        receipt = self.success(self.send(cancel_all))
        self.assertEqual(receipt, self.success(self.send(cancel_all)))
        self.rejected(self.upload(other["id"], PDF + b"\n"))
        data = self.status()
        self.assertEqual(data["batch"]["counts"]["cancelled"], 2)
        self.assertTrue(data["batch"]["cancelled"])
        self.rejected(self.send(action("retry", version=data["batch"]["version"])))
        self.success(self.send(action("archive", version=data["batch"]["version"])))
        self.assertTrue(self.status()["batch"]["archived"])

    def test_same_name_and_size_cannot_replace_content_on_resume(self):
        self.success(self.register())
        digest = self.item["sha256"]
        changed = PDF[:-1] + bytes([PDF[-1] ^ 1])
        response = self.upload(self.item["id"], changed)
        self.rejected(response)
        self.assertEqual(response.status_code, 409)
        row = self.status()["items"][0]
        self.assertEqual(row["sha256"], digest)
        self.assertEqual(row["status"], "awaiting")
        self.success(self.upload(row["id"], version=row["version"]))
        self.assertEqual(self.status()["items"][0]["status"], "queued")

    def test_cancellation_during_upload_discards_the_late_original(self):
        self.success(self.register())

        def cancel_before_publish(_fd):
            self.success(self.send(action("cancel")))

        with patch("moai.batches.sync_folder", side_effect=cancel_before_publish):
            response = self.upload(self.item["id"])
        self.assertEqual(response.status_code, 409)
        item = BatchItem.objects.get()
        self.assertEqual(item.status, "cancelled")
        self.assertEqual(item.attempts.get().outcome, "cancelled")
        self.assertIsNone(item.original_id)
        self.assertEqual(item.reserved, 0)
        self.assertFalse(any(self.root.rglob("original")))

    def test_failed_write_is_visible_and_bulk_retry_requires_original_bytes(self):
        self.manifest["items"].append(dict(selection(), sha256=""))
        self.success(self.register())
        with patch("moai.batches.os.fsync", side_effect=OSError("storage unavailable")):
            failed = self.success(self.upload(self.item["id"]))
        self.assertEqual(failed["status"], "failed")
        self.assertTrue(failed["error"])
        self.assertFalse(any(self.root.rglob("original")))
        request = action("retry", version=self.status()["batch"]["version"])
        self.assertEqual(self.success(self.send(request)), self.success(self.send(request)))
        one, unreadable = self.status()["items"]
        self.assertEqual(one["status"], "awaiting")
        self.assertEqual(unreadable["status"], "failed")
        self.rejected(self.upload(one["id"], version=1))
        self.success(self.upload(one["id"], version=one["version"]))
        item = BatchItem.objects.get(pk=one["id"])
        self.assertCountEqual(item.attempts.values_list("outcome", flat=True), ["failed", "queued"])

    def test_content_validation_is_independent_of_extension(self):
        data = b"Not a PDF"
        invalid = selection(data, name="mislabelled.pdf")
        self.manifest["items"].append(invalid)
        self.success(self.register())
        receipt = self.success(self.upload(invalid["id"], data))
        self.assertEqual(receipt["status"], "failed")
        self.assertTrue(receipt["error"])
        self.assertFalse(self.status()["items"][1]["retryable"])
        self.rejected(self.send(action("retry", invalid["id"], receipt["version"])))
        self.success(self.upload(self.item["id"]))
        self.assertEqual([r["status"] for r in self.status()["items"]], ["queued", "failed"])

    def test_retry_uses_accepted_original_and_does_not_reset_other_items(self):
        other = selection(PDF + b"\n")
        self.manifest["items"].append(other)
        self.success(self.register())
        self.success(self.upload(self.item["id"]))
        BatchItem.objects.filter(pk=self.item["id"]).update(
            status="failed", error="Worker interrupted"
        )
        before = self.status()["items"]
        retry = action("retry", self.item["id"], before[0]["version"])
        receipt = self.success(self.send(retry))
        self.assertEqual(receipt, self.success(self.send(retry)))
        after = self.status()["items"]
        self.assertEqual(after[0]["status"], "queued")
        self.assertGreater(after[0]["version"], before[0]["version"])
        self.assertEqual(after[1], before[1])
        self.rejected(self.send(action("retry", self.item["id"], before[0]["version"])))
        self.assertEqual(self.status()["items"], after)

    def test_missing_or_malformed_item_cannot_cancel_a_whole_batch(self):
        self.success(self.register())
        request = action("cancel")
        del request["item"]
        for data in (
            request,
            action("cancel", ""),
            action("cancel", False),
            action("cancel", version=True),
        ):
            with self.subTest(data=data):
                self.rejected(self.send(data))
        self.assertEqual(self.status()["items"][0]["status"], "awaiting")

    def test_concurrent_reservation_prevents_overcommit_and_releases_on_cancellation(self):
        other = selection(PDF + b"\n")
        self.manifest["items"].append(other)
        self.success(self.register())
        existing = BatchItem.objects.get(pk=other["id"])
        self.assertTrue(batches.begin(existing, "uploading", other["size"]))
        # Both files fit individually but not simultaneously.
        disk = SimpleNamespace(free=batches.HEADROOM + len(PDF) + 1)
        with patch("moai.batches.shutil.disk_usage", return_value=disk):
            denied = self.success(self.upload(self.item["id"]))
            self.assertEqual(denied["status"], "failed")
            self.assertTrue(denied["error"])
            self.success(self.send(action("cancel", other["id"], existing.version)))
            existing.refresh_from_db()
            self.assertEqual(existing.reserved, other["size"])
            self.assertFalse(batches.capacity(len(PDF)))
            batches.release_cancelled(existing)
            existing.refresh_from_db()
            self.assertEqual(existing.reserved, 0)
            retry = self.success(self.send(action("retry", self.item["id"], denied["version"])))
            self.assertEqual(retry["status"], "awaiting")
            accepted = self.success(self.upload(self.item["id"], version=retry["version"]))
        self.assertEqual(accepted["status"], "queued")
        self.assertFalse(BatchItem.objects.filter(reserved__gt=0).exists())

    def test_bulk_retry_refuses_a_changed_set_of_failures(self):
        second = selection(PDF + b" second")
        self.manifest["items"].append(second)
        self.success(self.register())
        with patch("moai.batches.capacity", return_value=False):
            self.success(self.upload(self.item["id"]))
            stale = action("retry", version=self.status()["batch"]["version"])
            self.success(self.upload(second["id"], PDF + b" second"))
        self.rejected(self.send(stale))
        self.assertEqual(self.status()["batch"]["counts"]["failed"], 2)

    def test_paused_deployment_retains_status_and_cancellation(self):
        self.success(self.register())
        with self.settings(BATCH_UPLOADS=False):
            self.assertContains(self.client.get("/batches/"), "New uploads are paused")
            self.rejected(self.register(dict(self.manifest, id=str(uuid4()), items=[selection()])))
            self.rejected(self.upload(self.item["id"]))
            self.assertEqual(self.status()["batch"]["counts"]["awaiting"], 1)
            self.success(self.send(action("cancel")))
            self.assertEqual(self.status()["batch"]["counts"]["cancelled"], 1)
