# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Corroboration can resolve scan damage, never a different patient or destination."""

from copy import deepcopy

from django.test import SimpleTestCase

from moai import pipeline, providers
from moai.inbox import review_comment

from .test_pipeline import REPORT, analyze, directory, packet

STAMP = {"paddle": "PAGE 01/01", "doctr": "PAGE1/01"}
MISSING = "Missing or unreadable page sequence"


class PageChecks(SimpleTestCase):
    def test_recovered_stamp_preserves_original_and_independent_holds(self):
        page = dict(text="FAX\n" + REPORT, method="OCR", faxHeader=STAMP)
        original = deepcopy(page)
        plan = analyze([page])
        self.assertEqual(page, original)
        self.assertEqual(plan["action"], "Assign")
        self.assertFalse(review_comment(plan))
        evidence = [e for e in plan["evidence"] if e["field"] == "Page sequence"]
        self.assertEqual([(e["page"], e["text"]) for e in evidence], [(1, "PAGE 01/01")])
        damaged = analyze([dict(page, text=page["text"] + "\nMissing attachment")])
        self.assertEqual(damaged["action"], "Hold")
        self.assertIn("attachments", review_comment(damaged))

    def test_neither_page_counts_nor_a_single_engine_can_fill_in_missing_digits(self):
        page = dict(text="FAX\n" + REPORT, method="OCR", faxHeader=STAMP)
        for data in (
            dict(page, method="Text"),
            dict(page, faxHeader={}),
            dict(page, faxHeader=dict(STAMP, paddle="")),
            dict(page, faxHeader=dict(STAMP, doctr="PAGE1/02")),
            dict(page, faxHeader=dict(STAMP, paddle="PAGE 0I/01")),
            dict(page, faxHeader=dict(STAMP, doctr="1/1")),
            dict(page, text=REPORT),
        ):
            with self.subTest(data=data):
                self.assertIn(MISSING, pipeline.inspect_packet([data]))
        self.assertIn(MISSING, pipeline.inspect_packet([page, page]))

    def test_recheck_never_clears_a_wrong_total_or_multiple_page_marks(self):
        for marker in ("1/2", "02/02", "02/01", "1 sur 4", "1/1\nPAGE 2/2", "1/2\nPAGE 1/1"):
            page = dict(text=f"FAX PAGE {marker}\n{REPORT}", method="OCR", faxHeader=STAMP)
            with self.subTest(marker=marker):
                self.assertIn(MISSING, pipeline.inspect_packet([page]))

    def test_apparently_numeric_stamp_requires_damage_and_two_matching_word_reads(self):
        header = dict(STAMP, raw="81/81", digits=["01/01", "01/01"], dropout=True)
        page = dict(text="FAX PAGE 81/81\n" + REPORT, method="OCR", faxHeader=header)
        self.assertNotIn(MISSING, pipeline.inspect_packet([page]))
        for changes in (
            dict(dropout=False),
            dict(raw="81/91"),
            dict(digits=["01/01", "81/81"]),
            dict(digits=["01/01"]),
            dict(doctr="PAGE81/81"),
        ):
            with self.subTest(changes=changes):
                self.assertIn(
                    MISSING, pipeline.inspect_packet([dict(page, faxHeader={**header, **changes})])
                )
        for marker in ("81/82", "81/91", "81/01", "01/81"):
            other = dict(
                page, text=page["text"].replace("81/81", marker), faxHeader=dict(header, raw=marker)
            )
            self.assertIn(MISSING, pipeline.inspect_packet([other]))


class AddressChecks(SimpleTestCase):
    def test_only_an_identified_table_row_is_excluded(self):
        row = "Cc Notes from last appointment"
        page = packet(REPORT + "\nA Intake history\nB Previous visits\n" + row)[0]
        scan = dict(page, method="OCR", tableLabel=row)
        self.assertEqual(analyze([scan])["action"], "Assign")
        for data in (
            dict(scan, method="Text"),
            dict(scan, tableLabel=""),
            dict(scan, text=scan["text"].replace("A Intake", "Other")),
            dict(scan, text=scan["text"] + "\n" + row),
            dict(scan, text=scan["text"] + "\nCC: Dr. Jamie Example"),
        ):
            with self.subTest(data=data):
                self.assertEqual(analyze([data])["action"], "Hold")
        for line in ("Cc Dr. John Smith", "Cc 1234", "Cc: Jane Doe", "Cc Jane Doe"):
            data = dict(scan, text=scan["text"].replace(row, line), tableLabel=line)
            self.assertEqual(analyze([data])["action"], "Hold")

    def test_a_second_glyph_can_only_raise_a_copy_conflict(self):
        text = REPORT + "\nA Intake history\nB Previous visits\nCe Notes from last appointment"
        scan = dict(packet(text)[0], method="OCR", possibleCopy=True)
        plan = analyze([scan])
        self.assertEqual(plan["action"], "Hold")
        self.assertEqual(plan["providerReview"]["status"], "conflict")
        self.assertFalse(providers.allows_mrp(plan["providerReview"]))
        self.assertTrue(review_comment(plan))
        self.assertIn("Check a possible CC", [e["text"] for e in plan["evidence"]])

    def repeated(self):
        pages = packet(REPORT.replace("D1", "Dr. Eric Roy"), REPORT.replace("D1", "Dr. Enc Roy"))
        for page, name in zip(pages, ("Dr. Eric Roy", "Dr. Enc Roy"), strict=True):
            page.update(method="OCR", copyName={"original": name, "readings": ["Eric", "Eric"]})
        return pages

    def test_repeated_name_preserves_both_spellings_and_only_allows_mrp(self):
        plan = analyze(self.repeated())
        self.assertEqual(
            (plan["action"], plan["assignmentBasis"], plan["recipients"]), ("Assign", "mrp", ["P2"])
        )
        review = plan["providerReview"]
        self.assertTrue(review["repeatedCopy"])
        self.assertEqual([m["text"] for m in review["mentions"]], ["Dr. Eric Roy", "Dr. Enc Roy"])
        self.assertFalse(review["selected"] or review_comment(plan))
        client = directory()
        client.provider_directory.return_value = (client.provider_directory.return_value[0], "")
        self.assertEqual(analyze(self.repeated(), client=client)["action"], "Hold")

    def test_name_conflicts_and_separate_copies_are_never_silently_collapsed(self):
        for change in (
            "no evidence",
            "native",
            "disagree",
            "different name",
            "other label",
            "different surname",
            "possible hidden copy",
            "same page",
            "additional copy",
            "additional recipient",
        ):
            pages = self.repeated()
            second = pages[1]
            if change == "no evidence":
                pages[0].pop("copyName")
            elif change == "native":
                second["method"] = "Text"
            elif change == "disagree":
                second["copyName"]["readings"][1] = "Enc"
            elif change == "other label":
                second["copyName"]["original"] = "Dr. John Doe"
            elif change == "possible hidden copy":
                second["possibleCopy"] = True
            elif change == "same page":
                second["text"] += "\nCopy to Dr. Marie Li"
            elif change.startswith("additional"):
                second["text"] += "\n" + ("CC: P2" if change.endswith("copy") else "Recipient: D1")
            else:
                other = "Dr. Erin Roy" if change == "different name" else "Dr. Enc Lee"
                second["text"] = second["text"].replace("Dr. Enc Roy", other)
                second["copyName"]["original"] = other
            with self.subTest(change=change):
                decision = analyze(pages)
                self.assertEqual(decision["action"], "Hold")
                self.assertFalse(providers.allows_mrp(decision["providerReview"]))

    def test_either_exact_roster_entry_keeps_two_spellings_in_conflict(self):
        for given in ("Eric", "Enc"):
            client = directory()
            client.provider_directory.return_value[0].append(
                dict(providerNo="X9", firstName=given, lastName="Roy")
            )
            plan = analyze(self.repeated(), client=client)
            self.assertEqual(plan["action"], "Hold")
            self.assertEqual(plan["providerReview"]["status"], "conflict")
