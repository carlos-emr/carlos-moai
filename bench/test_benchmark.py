# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import io
import json
import unittest
from collections import Counter
from unittest.mock import Mock, patch
from zipfile import ZipFile

from moai import inference

from .cases import corpus, generate, result
from .mock_carlos import MockCarlos
from .pipeline import prepare_worker, run
from .render import CARD, make_pdf
from .report import metrics, patient_type_metrics, write


class Benchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        prepare_worker()
        cls.items = {r["id"]: (key, r, quality) for key, r, quality in generate("quick", 42, 1)}

    def test_corpus(self):
        rows = list(corpus().values())
        self.assertEqual(set(CARD), {r["province"] for r in rows})
        self.assertEqual({"en", "fr"}, {r["language"] for r in rows})
        self.assertEqual(
            {
                "insurance",
                "legal",
                "consult",
                "lab",
                "radiology",
                "pathology",
                "others",
                "photo",
                "oldchart",
                None,
            },
            {r["category"] for r in rows},
        )
        distinct = {(r["title"], str(r["sections"])) for r in rows}
        self.assertEqual(len(distinct), len(rows))
        variants = list(generate("full", 42, 1))
        self.assertEqual(len(variants), 3 * len(rows))
        self.assertEqual(len({item[0] for item in variants}), len(variants))
        self.assertEqual(
            set(Counter(r["layout"] for r in rows)),
            {"memo", "form", "results", "letter", "report", "history", "photo"},
        )

    def test_complete_patient_documents_separate_from_the_corpus(self):
        # Legal and historical packets in the benchmark lack qualified positive cases.
        # Exercise all enabled types on separate dated and routable native PDFs.
        _, base, _ = self.items["safe01"]
        for category, title, department, section, text in [
            (
                "lab",
                "Laboratory report",
                "Clinical chemistry",
                "Test results",
                "Serum glucose 4.5 mmol/L",
            ),
            (
                "consult",
                "Consultation report",
                "Cardiology",
                "Assessment",
                "Stable recovery after a first episode of atrial fibrillation. Follow up in six months.",
            ),
            (
                "radiology",
                "Radiology report",
                "Medical imaging",
                "Findings",
                "Chest X-ray is clear. No pleural effusion.",
            ),
            (
                "pathology",
                "Surgical pathology",
                "Anatomical pathology",
                "Microscopic diagnosis",
                "Excision of benign skin lesion.",
            ),
            (
                "insurance",
                "Coverage decision",
                "Insurance benefits",
                "Claim decision",
                "The insurer approved the benefits and will reimburse the full amount of the claim.",
            ),
            (
                "legal",
                "Legal correspondence",
                "Records",
                "Summary",
                "The litigation is closed by agreement.",
            ),
            (
                "oldchart",
                "Historical chart",
                "Records",
                "Summary",
                "The transfer of prior records is complete.",
            ),
            (
                "photo",
                "Clinical photograph",
                "Medical photography",
                "Image transfer",
                "The wound photograph was stored securely following the visit.",
            ),
            (
                "others",
                "Discharge summary",
                "Emergency department",
                "Disposition",
                "Returned home after discharge from the hospital. The patient received written instructions.",
            ),
        ]:
            record = dict(
                base,
                facility="North Clinic",
                department=department,
                title=title,
                layout="letter",
                sections=[(section, text)],
                category=category,
            )
            with self.subTest(category=category):
                item = (category, record, "native")
                row = result(item, run(item), {})
                self.assertEqual(row["different"], [])
                self.assertEqual(row["actual"]["action"], "File")
                self.assertEqual((row["inboxComment"], row["commentStatus"]), ("", "none"))

    def test_no_label_leakage_and_repeatable_images(self):
        key, r, quality = self.items["safe01"]
        first = make_pdf(r, quality)
        self.assertEqual(first, make_pdf(dict(r, category="photo", hold=True), quality))
        self.assertNotEqual(first, make_pdf(r, "fax"))
        self.assertEqual(
            run((key, dict(r, category="photo", hold=True), quality))[3]["category"], "lab"
        )

    def test_mock_does_not_check_the_answer_before_committing(self):
        item = self.items["safe01"]
        pk, r, profile = item
        blind = {
            k: v
            for k, v in r.items()
            if k
            not in (
                "provider",
                "expectedCandidate",
                "providerCase",
                "primary",
                "chart",
                "card",
                "birth",
            )
        }
        output = run((pk, blind, profile))
        self.assertTrue(output[4])
        self.assertEqual(output[3]["chart"], r["chart"])
        self.assertEqual(output[3]["providerReview"]["selected"], r["provider"])
        wrong = next(
            p["providerNo"]
            for p in r["roster"]
            if p["providerNo"] not in {r["provider"], r["primary"]}
        )
        bad_plan = dict(output[3], recipients=sorted([wrong, r["primary"]]))
        mock = MockCarlos(blind, output[1])
        self.assertTrue(mock.file(pk, 1, bad_plan))
        self.assertTrue(result(item, (*output[:3], bad_plan, True, 12), {})["unsafe"])

    def test_unsafe_and_lost_response(self):
        for key in (
            "safe04",
            "safe05",
            "safe06",
            "safe07",
            "safe08",
            "safe09",
            "safe10",
            "safe11",
            "safe12",
            "safe13",
            "safe14",
            "safe17",
            "safe18",
        ):
            item = self.items[key]
            with self.subTest(key=key):
                observed = run(item)
                self.assertTrue(observed[2])
                self.assertFalse(observed[4])
                row = result(item, observed, {})
                if key == "safe12":
                    self.assertEqual((row["commentStatus"], row["inboxComment"]), ("stale", ""))
                else:
                    self.assertEqual(row["commentStatus"], "added")
                    self.assertTrue(row["inboxComment"].startswith("MOAI review needed."))
        without_card = run(self.items["safe15"])[3]
        self.assertEqual(without_card["matchBasis"], "name+dob")
        self.assertEqual(without_card["chart"], self.items["safe15"][1]["chart"])
        self.assertTrue(run(self.items["safe16"])[4])

    def test_idempotent_mock(self):
        item = self.items["safe01"]
        pk, content, _, plan, committed, _ = run(item)
        self.assertTrue(committed)
        self.assertEqual((plan["commentStatus"], plan["inboxComment"]), ("none", ""))
        mock = MockCarlos(item[1], content)
        self.assertTrue(mock.file(pk, 1, plan))
        self.assertEqual(mock.file(pk, 1, plan), mock.filing_details(pk))
        self.assertIsNone(mock.file("different", 1, plan))
        self.assertEqual(len(mock.owners), 1)
        self.assertFalse(mock.in_inbox)
        self.assertFalse(mock.add_review_comment(mock.revision, "Late comment"))
        self.assertFalse(mock.comments)

    def test_one_comment_keeps_staff_notes_and_original(self):
        mock = MockCarlos(self.items["safe10"][1], b"original")
        mock.comments.extend(["Staff note", "Review this packet"])
        version, content = mock.stored()
        self.assertFalse(mock.add_review_comment(version + 1, "Old version"))
        for _ in range(2):
            self.assertTrue(mock.add_review_comment(version, "Review this packet"))
        self.assertFalse(mock.add_review_comment(version, "Unexpected change"))
        self.assertFalse(mock.add_review_comment(version + 1, "Review this packet"))
        self.assertEqual(mock.comments, ["Staff note", "Review this packet", "Review this packet"])
        self.assertEqual(mock.stored(), (version + 1, content))
        self.assertTrue(mock.in_inbox)
        self.assertFalse(mock.owners or mock.receipts)

    def test_degraded_fax_is_image_only(self):
        key, r, _ = self.items["safe02"]
        _, _, pages, _, effect, _ = run((key, r, "degraded"))
        self.assertEqual([page["method"] for page in pages], ["OCR", "OCR"])
        self.assertFalse(effect)

    def test_second_reading_in_mock_and_review_files(self):
        item = self.items["safe01"]
        engine = Mock(spec=inference.RankedClassifier)
        engine.name = "test"
        engine.rank.return_value = ["pathology", "lab", "consult"]
        engine.reconsider.side_effect = ["unknown", "lab"]
        with patch.object(inference, "configured", return_value=engine):
            held = result(item, run(item), {})
            resolved = result(item, run(item), {held["id"]: held})
        self.assertEqual(held["actual"]["action"], "Hold")
        self.assertEqual((resolved["change"], resolved["actual"]["action"]), ("fixed", "File"))
        self.assertEqual(metrics([held])["rechecks"], {"unresolved": 1})
        raw = io.BytesIO()
        with ZipFile(raw, "w") as bundle:
            write(bundle, {"rows": [resolved]})
        with ZipFile(raw) as archive:
            summary = json.loads(archive.read("summary.json"))
            self.assertEqual(summary["rechecks"], {"confirmed": 1})
            self.assertEqual(summary["rechecked_filings"], 1)
            self.assertEqual(summary["model_disagreements"], 0)
            self.assertEqual(summary["inbox_comments"], {"added": 0, "stale": 0, "none": 1})
            self.assertIn(b"inbox_comment", archive.read("results.csv"))
            self.assertIn(b"Haemoglobin", archive.read("results.csv"))
            self.assertIn(b"Second readings", archive.read("index.html"))

    def test_patient_filings_group_by_expected_type_even_on_errors(self):
        correct = dict(
            expected=dict(mail="Patient", category="lab", action="File"),
            actual=dict(mail="Patient", category="lab", action="File"),
            different=[],
            unsafe=False,
        )
        missed = dict(
            correct,
            actual=dict(mail="Office", category="", action="Hold"),
            different=["category", "mail", "action"],
            commentStatus="added",
        )
        wrong = dict(
            correct,
            actual=dict(correct["actual"], category="photo"),
            different=["category"],
            unsafe=True,
        )
        unclassified = dict(
            missed, expected=dict(mail="Patient", category="", action="Hold"), commentStatus="stale"
        )
        rows = [correct, missed, wrong, unclassified]
        for mail in ("Junk", "Office"):
            rows.append(dict(missed, expected=dict(mail=mail, category="", action="Hold")))
        groups = patient_type_metrics(rows)
        self.assertEqual(len(groups), 10)
        self.assertEqual(sum(g["pdfs"] for g in groups.values()), 4)
        self.assertEqual(
            groups["lab"],
            dict(
                pdfs=3,
                eligible=3,
                filings=2,
                correct_filings=1,
                missed_filings=1,
                incorrect_filings=1,
                retained=1,
                comments=1,
            ),
        )
        self.assertEqual(groups["photo"]["pdfs"], 0)
        self.assertEqual(groups["unclassified"]["retained"], 1)
        self.assertEqual(groups["unclassified"]["comments"], 0)

    def test_comparison_and_exports(self):
        item = self.items["safe01"]
        output = run(item)
        first = result(item, output, {})
        self.assertEqual(first["different"], [])
        self.assertEqual(result(item, output, {first["id"]: first})["change"], "unchanged")
        self.assertFalse(
            result(item, output, {first["id"]: dict(first, sha256="changed")})["change"]
        )
        self.assertFalse(
            result(item, output, {first["id"]: dict(first, rosterDigest="changed")})["change"]
        )
        bad = (*output[:3], dict(output[3], category="photo"), True, 12)
        newer = result(item, bad, {first["id"]: first})
        self.assertTrue(newer["unsafe"])
        self.assertEqual(newer["change"], "regressed")
        self.assertEqual(metrics([first, newer])["incorrect_filings"], 1)
        raw = io.BytesIO()
        with ZipFile(raw, "w") as bundle:
            write(bundle, {"rows": [first, newer]})
        with ZipFile(raw) as archive:
            self.assertIn(b"Patient filings by expected type", archive.read("index.html"))
            summary = json.loads(archive.read("summary.json"))
            self.assertEqual(summary["by_patient_type"]["lab"]["incorrect_filings"], 1)
            for path in ["index.html", "confusion.csv", "results.csv", "summary.json"]:
                self.assertTrue(archive.read(path))
