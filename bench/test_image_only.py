# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Keep the image-only suite reproducible between the CLI and the upload demo."""

import hashlib
import json
import unittest
from collections import Counter

import pypdfium2 as pdfium

from .cases import generate
from .mock_pack import DEST
from .render import make_pdf


class ImageOnly(unittest.TestCase):
    def test_profile_names_and_multipage_digest_match_the_website(self):
        items = list(generate("image-only", 42, 1))
        self.assertEqual(len({key for key, _, _ in items}), 930)
        self.assertEqual(
            Counter(profile for _, _, profile in items),
            {"standard-fax": 310, "fax": 310, "degraded": 310},
        )
        intake = {
            row[0]
            for _, kind, row in json.loads((DEST / "fictional.json").read_bytes())
            if kind == "intake"
        }
        samples = [item for item in items if item[1]["id"] == "safe02"]
        self.assertEqual(len(samples), 3)
        for key, record, profile in samples:
            self.assertEqual(key, "safe02-001-" + profile)
            data = make_pdf(record, profile)
            self.assertIn(hashlib.sha256(data).hexdigest(), intake)
            with pdfium.PdfDocument(data) as pdf:
                self.assertEqual(len(pdf), 2)
                for page in pdf:
                    self.assertEqual(page.get_textpage().count_chars(), 0)
                    self.assertEqual(
                        [obj.type for obj in page.get_objects()],
                        [pdfium.raw.FPDF_PAGEOBJ_IMAGE],
                    )
                    page.close()
