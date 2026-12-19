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
from .report import metrics, write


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
            for path in ["index.html", "confusion.csv", "results.csv", "summary.json"]:
                self.assertTrue(archive.read(path))
