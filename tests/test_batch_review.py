# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Protected PDF pages and revisioned website feedback for batch previews."""

import tempfile
from hashlib import sha256
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from PIL import Image

from moai import batches, ledger
from moai.models import (
    Batch,
    BatchFeedback,
    BatchItem,
    Document,
    Filing,
    Observation,
    SimulatedEffect,
)


class BatchReview(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        overrides = self.settings(MEDIA_ROOT=tmp.name)
        overrides.enable()
        self.addCleanup(overrides.disable)
        self.user = get_user_model().objects.create_user("owner", is_staff=True)
        self.client.force_login(self.user)
        self.batch = Batch.objects.create(owner=self.user, scope_id=ledger.binding().pk)
        self.result = {
            "mail": "Patient",
            "type": "Lab",
            "clinic": "Test clinic",
            "simulated": True,
            "lookup": "Confirmed",
            "chart": "Mock patient",
            "matchBasis": "name+dob",
            "health": "ON •••• 1234",
            "title": "Test <result>",
            "conditional": True,
            "outcome": "review",
            "recipient": "Dr. Roy",
            "basisLabel": "Verified addressee",
            "copy": "Dr. Chen",
            "reviewComment": "Check for missing pages.",
            "holds": ["Missing or unreadable page sequence"],
            "advisories": ["Check observation date"],
            "evidence": [{"page": 2, "field": "Title", "text": "Lab", "method": "OCR"}],
            "analysis": {
                "status": "ok",
                "model": "E5",
                "pages": [1, 2],
                "purpose": "Classification",
            },
        }
        self.row = BatchItem.objects.create(
            batch=self.batch,
            position=1,
            name="example.pdf",
            status="ready",
            result=self.result,
            version=4,
            pages=2,
            render_id=uuid4(),
        )
        self.folder = batches.render_dir(self.row)
        self.folder.mkdir(parents=True)
        for n in (1, 2):
            path = self.folder / f"{n}.jpg"
            Image.new("RGB", (4, 4), (80 * n, 0, 0)).save(path)
            self.row.page_digests.append(sha256(path.read_bytes()).hexdigest())
        self.row.save()
        self.url = reverse("batch_review", args=[self.batch.pk, self.row.pk])
        self.image = self.url + "pages/2/"
        self.feedback = self.url + "feedback/"
        self.payload = {
            "version": 4,
            "review_version": 0,
            "request_id": str(uuid4()),
            "verdict": "agree",
        }

    def test_view_only_serves_verified_pages_and_never_marks_reviewed(self):
        response = self.client.get(self.url)
        for text in (
            "No changes to CARLOS",
            "Test &lt;result&gt;",
            "Simulated proposal",
            "Inbox history not checked",
            "ON •••• 1234",
            "Matched on name, date of birth",
            "Check for missing pages.",
            "Provider + staff review",
            "Reasons for staff review",
            "Missing or unreadable page sequence",
            "Document notes",
            "Check observation date",
            "Dr. Roy",
            "Verified addressee",
            "Dr. Chen",
            'data-page="2"',
            self.image,
        ):
            self.assertContains(response, text)
        self.assertIn("no-store", response["Cache-Control"])
        page = self.client.get(self.image)
        self.assertEqual(page["Content-Type"], "image/jpeg")
        self.assertIn("no-store", page["Cache-Control"])
        self.assertEqual(b"".join(page.streaming_content), (self.folder / "2.jpg").read_bytes())
        for n in [0, 3]:
            self.assertEqual(self.client.get(f"{self.url}pages/{n}/").status_code, 404)
        self.row.refresh_from_db()
        self.assertEqual(self.row.review, "")
        self.assertFalse(self.row.feedback.exists())

    def test_unread_assignment_displays_advisories_separately_from_staff_review(self):
        self.row.result = dict(
            self.result,
            outcome="assign",
            basisLabel="Patient’s MRP",
            copy="",
            date="",
            type="",
            holds=[],
            reviewComment="",
            advisories=["Check observation date", "Uncertain <type>"],
        )
        self.row.save()
        response = self.client.get(self.url)
        for text in (
            "Patient’s MRP",
            "intake would close without a comment",
            "Unclassified",
            "Unknown",
            "Document notes",
            "Check observation date",
            "Uncertain &lt;type&gt;",
        ):
            self.assertContains(response, text)
        self.assertNotContains(response, "Suggested inbox comment")
        self.assertNotContains(response, "Reasons for staff review")

    def test_filters_and_forward_only_skip_preserve_list_position(self):
        def add(position, **attrs):
            return BatchItem(
                batch=self.batch,
                position=position,
                name=f"{position}.pdf",
                result=self.result,
                **attrs,
            )

        BatchItem.objects.bulk_create([add(n, status="processing") for n in range(2, 27)])
        second = add(27, status="ready", review="flag")
        third = add(28, status="ready")
        fourth = add(29, status="ready")
        fourth.result = dict(self.result, chart="", mail="Junk")
        BatchItem.objects.bulk_create([second, third, fourth])
        response = self.client.get(self.url)
        self.assertIn(str(second.pk), response.context["links"]["next"])
        self.assertIn(str(third.pk), response.context["links"]["skip"])
        filtered = self.client.get(self.url + "?type=Lab&outcome=review&review=unreviewed")
        links = filtered.context["links"]
        self.assertEqual(links["next"], links["skip"])
        self.assertIn(f"{third.pk}/?type=Lab&outcome=review&review=unreviewed", links["skip"])
        self.assertIn(
            str(fourth.pk), self.client.get(self.url + "?issue=junk").context["links"]["skip"]
        )
        last = self.client.get(self.url + "?issue=missing")
        self.assertNotIn("skip", last.context["links"])
        self.row.position = 30
        self.row.save()
        links = self.client.get(self.url).context["links"]
        self.assertIn(str(fourth.pk), links["previous"])
        self.assertIn(f"p=2#item-{self.row.pk}", links["back"])
        self.assertNotIn("skip", links)

    def test_class_filter_distinguishes_documents_with_the_same_carlos_type(self):
        self.row.result = dict(
            self.result, documentClass="referral", classLabel="Referral", type="others"
        )
        self.row.save()
        for position, kind in enumerate(("requisition", "referral"), 2):
            other = BatchItem.objects.create(
                batch=self.batch,
                position=position,
                status="ready",
                result=dict(self.result, documentClass=kind, type="others"),
            )
        response = self.client.get(self.url + "?documentClass=referral&type=others")
        self.assertContains(response, "Referral")
        self.assertContains(response, "CARLOS type")
        links = response.context["links"]
        self.assertIn(f"{other.pk}/?documentClass=referral&type=others", links["next"])
        self.assertEqual(links["next"], links["skip"])
        self.assertIn("documentClass=referral", links["back"])

    def test_navigation_separates_patient_exceptions_from_mail_and_feedback(self):
        items = []
        for position, (outcome, mail) in enumerate(
            [
                ("hold", "Office"),
                ("assign", "Patient"),
                ("hold", "Patient"),
                ("hold", "Junk"),
                ("unchecked", "Patient"),
            ],
            2,
        ):
            items.append(
                BatchItem.objects.create(
                    batch=self.batch,
                    position=position,
                    status="ready",
                    result=dict(self.result, outcome=outcome, mail=mail),
                )
            )
        self.assertEqual(
            [row["intakeGroup"] for row in batches.rows(self.batch)],
            ["review", "mail", "assign", "staff", "mail", "unchecked"],
        )
        for query, expected in (
            ("issue=exception", items[2]),
            ("outcome=staff", items[2]),
            ("outcome=mail", items[0]),
            ("outcome=hold", items[0]),
        ):
            with self.subTest(query=query):
                links = self.client.get(self.url + "?" + query).context["links"]
                self.assertIn(f"{expected.pk}/?{query}", links["next"])
                self.assertEqual(links["skip"], links["next"])
        self.assertNotIn(
            "next", self.client.get(self.url + "?outcome=mail&issue=exception").context["links"]
        )

    def test_lost_reply_stale_tabs_and_explicit_revision(self):
        agreed = self.client.post(self.feedback, self.payload)
        self.assertEqual(agreed.status_code, 200)
        self.assertEqual(
            agreed.json(),
            {
                "ok": True,
                "item": str(self.row.pk),
                "request_id": self.payload["request_id"],
                "version": 4,
                "review_version": 1,
                "review": "agree",
            },
        )
        flagged = dict(
            self.payload, verdict="flag", reason="Patient match", correction="<incorrect>"
        )
        for changes in (
            {},
            {"request_id": str(uuid4())},
            {"version": 3, "review_version": 1, "request_id": str(uuid4())},
        ):
            conflict = self.client.post(self.feedback, dict(flagged, **changes))
            self.assertEqual(conflict.status_code, 409)
            self.assertFalse(conflict.json()["ok"])
        self.assertEqual(BatchFeedback.objects.count(), 1)
        flagged.update(request_id=str(uuid4()), review_version=1)
        revised = self.client.post(self.feedback, flagged)
        self.assertEqual(revised.json()["review_version"], 2)
        self.assertEqual(self.client.post(self.feedback, self.payload).json(), agreed.json())
        self.row.refresh_from_db()
        self.assertEqual((self.row.review, self.row.review_version), ("flag", 2))
        self.assertEqual(self.row.result, self.result)
        self.assertEqual(self.row.feedback.filter(actor=self.user).count(), 2)
        history = self.client.get(self.url)
        self.assertContains(history, "Review history (2)")
        self.assertContains(history, "&lt;incorrect&gt;")
        for model in [Document, Observation, Filing, SimulatedEffect]:
            self.assertFalse(model.objects.exists())

    def test_cancelled_preserves_ready_feedback_archived_read_only(self):
        self.batch.cancelled = True
        self.batch.save()
        self.assertEqual(self.client.post(self.feedback, self.payload).status_code, 200)
        self.batch.archived = True
        self.batch.save()
        archived = self.client.get(self.url)
        self.assertContains(archived, "Agreed")
        self.assertNotContains(archived, 'id="feedback"')
        update = dict(self.payload, review_version=1, request_id=str(uuid4()))
        self.assertEqual(self.client.post(self.feedback, update).status_code, 409)
        self.assertEqual(self.row.feedback.count(), 1)

    def test_damaged_evidence_blocks_entire_review(self):
        for content in (b"wrong page", None):
            path = self.folder / "2.jpg"
            if content:
                path.write_bytes(content)
            else:
                path.unlink()
            self.assertEqual(self.client.get(self.image).status_code, 404)
            review = self.client.get(self.url)
            self.assertContains(review, "missing or damaged", status_code=409)
            self.assertNotContains(review, 'id="feedback"', status_code=409)
            self.assertEqual(self.client.post(self.feedback, self.payload).status_code, 409)
        self.assertFalse(BatchFeedback.objects.exists())

    def test_staff_owner_and_scope_required_for_every_route(self):
        def refused():
            for url in [self.url, self.image]:
                self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(self.feedback, self.payload).status_code, 404)

        admin = get_user_model().objects.create_user("other", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        refused()
        self.client.force_login(self.user)
        self.row.status = "processing"
        self.row.save()
        refused()
        self.row.status = "ready"
        self.row.save()
        self.batch.scope_id = uuid4().bytes
        self.batch.save()
        refused()
        self.assertFalse(BatchFeedback.objects.exists())

    def test_feedback_requires_authenticated_valid_post(self):
        self.assertEqual(self.client.get(self.feedback).status_code, 405)
        secured = Client(enforce_csrf_checks=True)
        secured.force_login(self.user)
        self.assertEqual(secured.post(self.feedback, self.payload).status_code, 403)
        for fields in [
            {"verdict": "skip"},
            {"verdict": "flag"},
            {"reason": "Patient match"},
            {"verdict": "flag", "reason": "unknown"},
            {"request_id": "broken"},
            {"verdict": "flag", "reason": "Other", "correction": "x" * 501},
        ]:
            rejected = self.client.post(self.feedback, dict(self.payload, **fields))
            self.assertEqual(rejected.status_code, 400)
            self.assertFalse(rejected.json()["ok"])
        self.client.logout()
        self.assertEqual(self.client.post(self.feedback, self.payload).status_code, 401)
        self.assertFalse(BatchFeedback.objects.exists())
