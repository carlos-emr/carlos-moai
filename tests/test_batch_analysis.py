# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Offline preview uses the normal planner, with no EMR adapter or benchmark answers."""

import json
import os
import tempfile
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings

from moai import batch_analysis as preview
from moai import workflow
from moai.models import Category


@override_settings(COPY_MRP=True)
@patch.dict(os.environ, {"MOAI_E5_MODELS": "", "MOAI_AI_SOCKET": ""})
class BatchAnalysis(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.samples = {}
        for name in preview.SAMPLES:
            pdf = preview.sample_path(name).read_bytes()
            with tempfile.TemporaryDirectory() as scratch:
                pages = workflow.decode(pdf, Path(scratch))
            cls.samples[name] = (pages, sha256(pdf).hexdigest())

    def analyze(self, name="imaging.pdf", clinic="mixed", *, digest=None, duplicate=False):
        pages, actual = self.samples[name]
        config = preview.snapshot(clinic)
        with self.assertNumQueries(0):
            return preview.analyze(pages, digest or actual, config, duplicate=duplicate)

    def test_mock_pack_contains_directory_and_intake_only(self):
        directories, intake = preview.catalog()
        self.assertEqual([o["size"] for o in preview.options()], [0, 15, 25, 40, 60, 100])
        for size, directory in directories.items():
            self.assertEqual(len(directory["provider"]), int(size))
            self.assertCountEqual(directory, ["patient", "provider"])
            self.assertEqual({p["patientStatus"] for p in directory["patient"]}, {"AC", "IN"})
        self.assertGreaterEqual(len(intake), 930)
        for digest, (clinic, received, changed) in intake.items():
            self.assertRegex(digest, "^[a-f0-9]{64}$")
            self.assertIn(clinic, directories)
            self.assertIs(type(received), bool)
            self.assertIs(type(changed), bool)
        self.assertTrue(any(received for _, received, _ in intake.values()))
        self.assertTrue(any(changed for _, _, changed in intake.values()))
        with self.assertRaises(preview.AnalysisError):
            preview.snapshot("other")
        with self.assertRaises(preview.AnalysisError):
            preview.sample_path("../synthetic-report.pdf")

    def test_clinic_unavailable_or_changed_never_falls_back_to_another_directory(self):
        config = preview.snapshot("mixed")
        pages, digest = self.samples["imaging.pdf"]
        with self.assertRaisesRegex(preview.AnalysisError, "version changed"):
            preview.analyze(pages, digest, dict(config, version="old"))
        with tempfile.TemporaryDirectory() as scratch, patch.object(preview, "ROOT", Path(scratch)):
            self.assertEqual(preview.options(), [])
            with self.assertRaisesRegex(preview.AnalysisError, "unavailable"):
                preview.snapshot("15")
            (Path(scratch) / "fictional.json").write_text("[]")
            with self.assertRaisesRegex(preview.AnalysisError, "verified"):
                preview.analyze(pages, digest, config)
            self.assertEqual(preview.snapshot()["clinic"], "documents")

    def test_documents_only_no_directory_check_or_destination(self):
        with patch.object(preview, "catalog", side_effect=AssertionError):
            proposal = self.analyze(clinic="documents")
        self.assertEqual(proposal["lookup"], "Not checked")
        self.assertEqual(proposal["outcome"], "unchecked")
        self.assertFalse(proposal["simulated"])
        self.assertEqual(proposal["addressee"], "Dr. Linda Choi")
        for key in ("chart", "provider", "recipients", "reviewRoute", "action", "reviewComment"):
            self.assertFalse(proposal[key])

    def test_sample_assignment_uses_frozen_categories_and_copy_setting(self):
        pages, digest = self.samples["imaging.pdf"]
        config = preview.snapshot("mixed")
        Category.objects.filter(key="radiology").update(enabled=False)
        with self.settings(COPY_MRP=False):
            self.assertNotIn("radiology", preview.snapshot()["categories"])
            no_copy = preview.analyze(pages, digest, dict(config, copy_mrp=False))
            proposal = preview.analyze(pages, digest, config)
        self.assertEqual(proposal["category"], "radiology")
        self.assertEqual(proposal["outcome"], "assign")
        self.assertEqual(proposal["recipient"], "Dr. Linda Choi")
        self.assertEqual(proposal["basisLabel"], "Verified addressee")
        self.assertEqual(proposal["copy"], "Dr. Jordan Peters")
        self.assertEqual(no_copy["copy"], "")
        self.assertEqual(proposal["reviewComment"], "")
        self.assertEqual(proposal["lookup"], "Confirmed")
        self.assertEqual(proposal["history"], "New, unchanged submission")
        self.assertFalse(proposal["conditional"])
        self.assertTrue(proposal["simulated"])
        self.assertEqual(proposal["analysis"]["status"], "disabled")
        self.assertNotIn("subject", proposal)
        patients = preview.catalog()[0]["15"]["patient"]
        record = next(p for p in patients if p["demographicNo"] == proposal["chart"])
        self.assertNotIn(record["hin"], json.dumps(proposal))
        self.assertEqual(proposal["health"], "SK •••• " + record["hin"][-4:])
        self.assertIn(proposal["date"], [e["text"] for e in proposal["evidence"]])

    def test_uncertain_heading_and_mrp_fallback_do_not_require_staff_review(self):
        for copy_mrp in (False, True):
            with self.subTest(copy_mrp=copy_mrp), self.settings(COPY_MRP=copy_mrp):
                proposal = self.analyze("hospital.pdf", "15")
                self.assertEqual(proposal["outcome"], "assign")
                self.assertEqual(proposal["basisLabel"], "Patient’s MRP")
                self.assertEqual(proposal["recipient"], "Dr. Sarah MacDonald")
                self.assertEqual(proposal["recipients"], [proposal["provider"]])
                self.assertEqual(proposal["copy"], "")
                self.assertFalse(proposal["reviewComment"])
                self.assertFalse(proposal["reviewRoute"])
                self.assertFalse(proposal["holds"])
                self.assertTrue(proposal["advisories"])
                self.assertEqual(proposal["action"], "Assign")

    def test_verified_follow_up_is_a_normal_preview_with_no_comment(self):
        pages, _ = self.samples["hospital.pdf"]
        for request in ("Please book a follow-up.", "Please sign and return.", "Report to follow."):
            with self.subTest(request=request):
                last = {**pages[-1], "text": pages[-1]["text"] + "\n" + request}
                proposal = preview.analyze(
                    [*pages[:-1], last], sha256(b"new").hexdigest(), preview.snapshot("15")
                )
                self.assertEqual(proposal["outcome"], "assign")
                self.assertEqual(proposal["basisLabel"], "Patient’s MRP")
                self.assertFalse(proposal["reviewComment"] or proposal["reviewRoute"])
                self.assertEqual(proposal["holds"], [])

    def test_missing_attachment_still_requires_staff_follow_up(self):
        pages, _ = self.samples["hospital.pdf"]
        last = {**pages[-1], "text": pages[-1]["text"] + "\nMissing attachment"}
        review = preview.analyze(
            [*pages[:-1], last], sha256(b"new").hexdigest(), preview.snapshot("15")
        )
        self.assertEqual(review["outcome"], "review")
        self.assertEqual(review["basisLabel"], "Patient’s MRP")
        self.assertEqual(review["recipient"], "Dr. Sarah MacDonald")
        self.assertIn("attachments", review["reviewComment"])
        self.assertEqual(review["action"], "Hold")

    def test_conflict_and_junk_examples(self):
        conflict = self.analyze("packet.pdf")
        self.assertEqual(conflict["lookup"], "Conflicting patient details")
        junk = self.analyze("flyer.pdf")
        self.assertEqual(junk["mail"], "Junk")
        for item in (conflict, junk):
            self.assertEqual(item["outcome"], "hold")
            self.assertTrue(item["reviewComment"])
            self.assertFalse(item["recipients"])
            self.assertFalse(item["chart"])

    def test_unknown_mixed_pdf_and_selected_clinic_without_history(self):
        digest = sha256(b"new submission").hexdigest()
        unknown = self.analyze(digest=digest)
        self.assertEqual(unknown["lookup"], "Clinic unknown")
        self.assertEqual(unknown["outcome"], "unchecked")
        self.assertFalse(unknown["provider"])
        self.assertFalse(unknown["reviewComment"])
        selected = self.analyze(clinic="15", digest=digest)
        self.assertEqual(selected["outcome"], "assign")
        self.assertEqual(selected["history"], "Inbox history not checked")
        self.assertTrue(selected["conditional"])
        other = self.analyze(clinic="25")
        self.assertEqual(other["lookup"], "No match in this mock clinic")
        self.assertFalse(other["provider"])
        self.assertTrue(other["conditional"])

    def test_repeated_selections_prior_receipt_and_changed_revision(self):
        repeated = self.analyze(duplicate=True)
        self.assertEqual(repeated["outcome"], "hold")
        self.assertIn("Identical content seen in another submission", repeated["holds"])
        directories, intake = preview.catalog()
        digest = self.samples["imaging.pdf"][1]
        with patch.object(preview, "catalog", return_value=(directories, dict(intake))) as catalog:
            catalog.return_value[1][digest] = ("15", True, False)
            received = self.analyze()
            self.assertEqual(received["history"], "Previously received")
            self.assertEqual(received["outcome"], "hold")
            catalog.return_value[1][digest] = ("15", False, True)
            changed = self.analyze()
            self.assertEqual(changed["history"], "Changed revision")
            self.assertEqual(changed["outcome"], "unchecked")
            self.assertFalse(changed["reviewComment"])
            self.assertFalse(changed["action"])
        for item in (repeated, received, changed):
            self.assertFalse(item["recipients"])
            self.assertFalse(item["reviewRoute"])

    def test_no_remote_backend_or_silent_model_fallback(self):
        with (
            patch.dict(os.environ, {"MOAI_AI_SOCKET": "unused"}),
            self.assertRaisesRegex(preview.AnalysisError, "local E5"),
        ):
            self.analyze()
        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, {"MOAI_E5_MODELS": root}),
            self.assertRaisesRegex(preview.AnalysisError, "classification failed"),
        ):
            self.analyze()
