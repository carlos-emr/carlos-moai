# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import io
import tempfile

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image, ImageDraw

from moai import ledger, skills, workflow
from moai.evaluation import CATEGORIES
from moai.models import Filing


def predict(*pages):
    return skills.propose(
        [{"text": p, "method": "Text"} for p in pages], CATEGORIES, recipients=["Q04"]
    )


class MailRules(SimpleTestCase):
    def test_non_chart_mail_has_no_recipient_or_type(self):
        for body, expected in [
            ("Vendor bulletin. Try our new lab results portal.", "Junk"),
            ("Offre spéciale. Prix promotionnel.", "Junk"),
            ("Transmission failed. Wrong number.", "Office"),
            ("Avis de fermeture du bureau", "Office"),
        ]:
            facts = predict(body)
            self.assertEqual(facts["mail"], expected)
            self.assertEqual((facts["action"], facts["queue"]), ("Hold", "Retained"))
            self.assertEqual((facts["type"], facts["chart"], facts["recipients"]), ("", "", []))
            self.assertTrue(any(e["field"] == "Mail" for e in facts["evidence"]))

    def test_patient_or_mixed_signal_requires_review(self):
        for second in (
            "Patient DOB 1977-02-04",
            "Observation date 2026-03-10",
            "",
            "Wrong fax number",
        ):
            facts = predict("Unsubscribe from this fax list", second)
            self.assertEqual(facts["mail"], "Uncertain")
            self.assertEqual(facts["action"], "Hold")
        notice = predict("Appointment confirmation for next week.")
        self.assertEqual((notice["mail"], notice["type"]), ("Patient", "others"))

    def test_incidental_test_terms_do_not_confirm_a_completed_report(self):
        for text in (
            "The specialist was in clinical haematology.",
            "Awaiting histology.",
            "Referral for a consultation.",
        ):
            self.assertTrue(any("No confirmed report" in hold for hold in predict(text)["holds"]))


@override_settings(DEMO=True)
class MailOffice(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        media = override_settings(MEDIA_ROOT=tmp.name)
        media.enable()
        self.addCleanup(media.disable)
        self.staff = get_user_model().objects.create_user("reviewer", is_staff=True)
        self.client.force_login(self.staff)
        image = Image.new("RGB", (1300, 350), "white")
        ImageDraw.Draw(image).text(
            (60, 80), "Vendor bulletin\nSpecial offer", font_size=60, fill="black"
        )
        stream = io.BytesIO()
        image.save(stream, "PNG")
        self.data = stream.getvalue()

    def test_filter_and_archive_are_local(self):
        doc = workflow.enqueue(self.data, self.staff)
        workflow.process(ledger.claim())
        doc.refresh_from_db()
        self.assertContains(self.client.get("/?tab=junk"), doc.reference)
        path = reverse("detail", args=[doc.pk])
        self.assertContains(self.client.get(path), "Possible junk")
        with self.assertRaises(ledger.Conflict):
            ledger.reserve(doc, self.staff)
        self.client.post(
            reverse("command", args=[doc.pk]),
            {"action_name": "finish", "version": doc.work.version},
        )
        self.assertNotContains(self.client.get("/?tab=junk"), doc.reference)
        self.assertContains(self.client.get("/?tab=closed"), doc.reference)
        self.assertEqual(doc.original.read(), self.data)
        self.assertFalse(Filing.objects.exists())

    def test_sealed_mail_false_positive_can_be_reviewed(self):
        doc = workflow.enqueue(self.data, self.staff, "shadow")
        workflow.process(ledger.claim())
        doc.refresh_from_db()
        path = reverse("detail", args=[doc.pk])
        self.assertNotContains(self.client.get("/?tab=junk"), doc.reference)
        self.assertNotContains(self.client.get(path), "Possible junk")
        obs = workflow.observe(
            doc, self.staff, doc.work.version, {"action": "Hold", "mail": "Office"}, "test"
        )
        status, fields = workflow.compare(doc, obs)
        self.assertEqual(status, "Discrepancy")
        self.assertIn(("Mail classification", "Junk", "Office", "Different"), fields)
        self.assertFalse(Filing.objects.exists())
