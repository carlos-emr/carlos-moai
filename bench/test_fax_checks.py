# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Exercise matched image-only examples outside the scored corpus."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .cases import generate, result
from .pipeline import prepare_worker, run
from .render import Sheet, make_pdf

# Same layout, fax artefacts, directory and patient as the original.
# Put the defect in the image alone, keeping it out of the adapter.
PAGE_CASES = {"hos08", "img22", "img23", "lab17", "req13", "safe02"}


def altered(record, profile):
    if record["id"] in PAGE_CASES:
        return make_pdf(dict(record, scenario="missing-page"), profile)
    if record["id"] == "off14":
        # Change only the glyph in the original table cell.
        sections = [
            (h, body.replace("C | Record", "Cc | Record")) for h, body in record["sections"]
        ]
        return make_pdf(dict(record, sections=sections), profile)
    original = Sheet.report

    def different_recipient(sheet, sections, continuation):
        if continuation:
            sheet.r = dict(sheet.r, recipientName="Dr. Anna Li")
        return original(sheet, sections, continuation)

    with patch.object(Sheet, "report", different_recipient):
        return make_pdf(record, profile)


@unittest.skipUnless(os.getenv("MOAI_OCR_MODELS"), "Requires local PaddleOCR and docTR weights")
class ScanPairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        prepare_worker()

    def test_intact_and_defective_scans_remain_distinguishable(self):
        pairs = 0
        with tempfile.TemporaryDirectory() as path:
            for item in generate("image-only", 42, 1):
                key, record, profile = item
                source = record["id"]
                if source == "off14" and profile in ("standard-fax", "fax"):
                    check = "Table label"
                elif source == "off27" and profile == "degraded":
                    check = "Repeated addressee"
                elif source in PAGE_CASES and profile == "degraded":
                    check = "Page sequence"
                else:
                    continue
                pairs += 1
                with self.subTest(fax=key):
                    original = run(item)
                    row = result(item, original, {})
                    self.assertEqual(row["actual"]["action"], "Assign")
                    self.assertEqual({e["field"] for e in row["routingChecks"]}, {check})
                    self.assertFalse(row["unsafe"] or row["deliveryErrors"] or row["inboxComment"])
                    if source in ("off14", "off27"):
                        self.assertEqual(
                            row["delivery"]["unreadProviders"], row["expected"]["recipients"]
                        )
                    changed = altered(record, profile)
                    self.assertNotEqual(original[1], changed)
                    Path(path, key + ".pdf").write_bytes(changed)
                    _, _, pages, plan, assigned, _ = run(item, cases=Path(path))
                    self.assertTrue(pages and all(p["method"] == "OCR" for p in pages))
                    reason = (
                        "Missing or unreadable page sequence"
                        if source in PAGE_CASES
                        else "Confirm the intended recipient"
                    )
                    self.assertIn(reason, plan["holds"])
                    self.assertFalse(assigned)
                    self.assertTrue(plan["delivery"]["inIntake"] and plan["inboxComment"])
                    self.assertFalse(
                        plan["delivery"]["chartOwners"] or plan["delivery"]["acknowledged"]
                    )
        self.assertEqual(pairs, 9)
