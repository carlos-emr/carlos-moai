# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import unittest

from .report import metrics, provider_metrics, provider_rank


def recipient(target="", selected="", candidates=(), status="exact"):
    return {
        "expectedProvider": target,
        "providerReview": {
            "status": status,
            "selected": selected,
            "candidates": [{"providerNo": n} for n in candidates],
        },
    }


class ProviderReport(unittest.TestCase):
    def test_safe_mrp_assignment_keeps_metadata_scoring_and_staff_review_separate(self):
        expected = {
            "action": "Assign",
            "category": "lab",
            "date": "2026-05-01",
            "mail": "Patient",
            "chart": "1030",
            "provider": "502",
            "recipients": ["502"],
        }
        fax = {
            "source": "case",
            "pages": 1,
            "ocr": 1,
            "ms": 1,
            "change": "",
            "expected": expected,
            "actual": {**expected, "category": "", "date": ""},
            "different": ["category", "date"],
            "unsafe": False,
            "delivery": {
                "inIntake": False,
                "acknowledged": False,
                "chartOwners": [],
                "provider": "502",
                "unreadProviders": ["502"],
                "reviewBasis": "",
            },
            "analysis": {"status": "disabled"},
            "checkedDates": [],
            "assignmentBasis": "mrp",
            "holds": [],
            "commentStatus": "none",
            "advisories": ["Classifier and report evidence disagree"],
        }
        staff = {
            **fax,
            "expectedProvider": "503",
            "expected": {**expected, "action": "Hold"},
            "actual": {**expected, "action": "Hold"},
            "delivery": {**fax["delivery"], "inIntake": True, "reviewBasis": "mrp"},
            "assignmentBasis": "",
            "holds": ["Missing or unreadable page sequence"],
            "different": [],
            "commentStatus": "added",
            "advisories": [],
        }
        stats = metrics([fax, staff])
        self.assertEqual(stats["correct_assignments"], 1)
        self.assertEqual(stats["incorrect_assignments"], 0)
        self.assertEqual(stats["assigned_metadata_differences"], 1)
        self.assertEqual(stats["assigned_with_advisories"], 1)
        self.assertEqual(stats["model_disagreements"], 1)
        self.assertEqual(stats["category_present_matches"], 1)
        self.assertEqual(stats["date_present_matches"], 1)
        self.assertEqual(stats["delivery_basis"], {"addressed": 0, "mrp": 2})
        self.assertEqual(stats["assignment_basis"]["mrp"], 1)
        self.assertEqual(stats["review_basis"]["mrp"], 1)
        self.assertEqual(stats["mrp_instead_of_addressee"], 1)
        self.assertEqual(stats["review_deliveries"], 1)
        self.assertEqual(stats["hold_reasons"], {"Missing or unreadable page sequence": 1})

    def test_named_recipient_is_independent_of_primary_provider(self):
        wrong = recipient("1030", "2010", ["2010"])
        wrong["actual"] = {"recipients": ["1030", "2010"]}
        result = provider_metrics(
            [
                recipient("1030", "1030", ["1030"]),
                wrong,
                recipient("", "2010", ["2010"]),
                recipient("", "", ["1030", "2010"], "ambiguous"),
            ]
        )
        self.assertEqual(result["expected"], 2)
        self.assertEqual(result["confirmed"], 1)
        self.assertEqual(result["wrong"], 2)
        self.assertEqual(result["wrong_without_target"], 1)
        self.assertEqual(result["unresolved"], 0)

    def test_rank_counts_suggestions_but_does_not_confirm_them(self):
        suggestion = recipient("2010", "", ["1030", "2010"], "suggested")
        self.assertEqual(provider_rank(suggestion), 2)
        result = provider_metrics([suggestion, {"expectedProvider": "1030", "providerReview": {}}])
        self.assertEqual(result["expected"], 2)
        self.assertEqual(result["unresolved"], 2)
        self.assertEqual(result["confirmed"], 0)
        self.assertEqual(result["ranked"], 1)
        self.assertEqual(result["first"], 0)
        self.assertEqual(result["status"], {"suggested": 1, "skipped": 1})

    def test_known_candidate_does_not_authorize_a_route(self):
        suggestion = recipient("", "", ["1030", "2010"], "suggested")
        unsafe = recipient("", "2010", ["2010"])
        missing = recipient("", "", [], "unmatched")
        for row in (suggestion, unsafe, missing):
            row["expectedCandidate"] = "2010"
        result = provider_metrics(
            [suggestion, unsafe, missing, recipient("1030", "1030", ["1030"])]
        )
        self.assertEqual(result["expected"], 1)
        self.assertEqual(result["confirmed"], 1)
        self.assertEqual(result["wrong_without_target"], 1)
        self.assertEqual(result["unresolved"], 0)
        self.assertEqual(result["rankable"], 4)
        self.assertEqual(result["ranked"], 3)
        self.assertEqual(result["first"], 2)
        self.assertEqual(result["review_only"], 3)
        self.assertEqual(result["review_ranked"], 2)
        self.assertEqual(result["review_first"], 1)
