# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import unittest

from .report import provider_metrics, provider_rank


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
