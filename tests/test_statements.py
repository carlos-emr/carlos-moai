# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import os
from unittest import TestCase
from unittest.mock import patch

from moai import inference, labels


class StatementSelection(TestCase):
    @patch.dict(os.environ, MOAI_FOCUSED_EXCERPTS="1")
    def test_conclusion_survives_long_history_without_dropping_negation(self):
        page = {
            "text": "Sending health centre\nRadiology service\nDiagnostic imaging\nRadiology report\n"
            "Patient: Smith, Pat DOB 02 MAR 1970\nHistory\n"
            + "Symptoms over the past three weeks after running. "
            * 6
            + "\nImpression\nNo acute fracture. Follow-up imaging is not recommended.\n"
            "Electronically signed by Dr. Brown"
        }
        selected = inference.excerpt([page])[0]["text"]
        self.assertIn("Radiology report", selected)
        self.assertIn("No acute fracture.", selected)
        self.assertIn("Follow-up imaging is not recommended.", selected)
        self.assertNotIn("Sending health centre", selected)
        self.assertLessEqual(len(selected), 300)
        self.assertEqual(labels.tokenizer().pipe_names, [])

    @patch.dict(os.environ, MOAI_FOCUSED_EXCERPTS="1")
    def test_wrapped_negative_statement_is_kept_together(self):
        page = {"text": "Imaging\nCT report\nPatient: Roy, Pat\nImpression\nNo\nacute fracture."}
        self.assertIn("No acute fracture.", inference.excerpt([page])[0]["text"])

    def test_english_and_french_identity_lines_stay_out_of_both_inputs(self):
        page = {
            "text": """Clinique Santé
Imagerie
Rapport de radiologie
Nom du patient: Roy, Max
Date de naissance: 14 mars 1998
PHN BC 9000 123 456
HIN ON 0000-123-456 AB
Signed by: Dr Morgan
Observations
Aucune anomalie visible.
Conclusion
Aucun changement."""
        }
        for mode in ("1", "0"):
            with patch.dict(os.environ, MOAI_FOCUSED_EXCERPTS=mode):
                text = inference.excerpt([page])[0]["text"]
                self.assertIn("Conclusion", text)
                for sensitive in ["Roy", "1998", "Morgan", "9000", "123-456"]:
                    self.assertNotIn(sensitive, text)

    def test_budget_counts_only_substantive_pages_in_both_modes(self):
        pages = [
            {"text": s} for s in ("Fax cover sheet", "Attachment", "Notes", "Addendum", "Letter")
        ]
        for mode in ("1", "0"):
            for cap in ("1", "2", "3"):
                with patch.dict(os.environ, MOAI_EXCERPT_PAGES=cap, MOAI_FOCUSED_EXCERPTS=mode):
                    samples = inference.excerpt(pages)
                    self.assertEqual([s["page"] for s in samples], list(range(2, 2 + int(cap))))
                    self.assertEqual(len(inference.excerpt(pages, limit=1)), 1)
