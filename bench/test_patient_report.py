# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import unittest

from .report import identity_metrics


def example(expected, actual, target="", selected=""):
    blank = dict(name="", hin="", version="", dob="")
    return {
        "expected": {"chart": target},
        "actual": {"chart": selected},
        "identity": {
            "expected": {**blank, **expected},
            "actual": {**blank, **actual},
            "status": "partial",
        },
    }


class PatientReport(unittest.TestCase):
    def test_issuer_is_scored_even_when_digits_match(self):
        health = dict(hin="ON 0000000000", version="XT")
        stats = identity_metrics(
            [
                example(health, health),
                example(health, dict(hin="BC 0000000000", version="XQ")),
                example(health, {}),
                example({}, dict(hin="ON 0000000000")),
            ]
        )
        hin = stats["fields"]["hin"]
        self.assertEqual(hin, dict(expected=3, correct=1, missed=1, wrong=1, false_positives=1))
        self.assertEqual(stats["fields"]["version"]["wrong"], 1)

    def test_missing_dates_and_bc_versions_never_inflate_accuracy(self):
        patient = dict(hin="BC 9000000000", name="sample, robin")
        supplied = dict(patient, dob="1998-09-22")
        stats = identity_metrics(
            [
                example(patient, patient),
                example(patient, dict(supplied, version="XT")),
                example(supplied, dict(supplied, name="sample, rubin")),
                example({}, {}),
            ]
        )
        self.assertEqual(stats["fields"]["dob"]["expected"], 1)
        self.assertEqual(stats["fields"]["dob"]["false_positives"], 1)
        self.assertEqual(stats["fields"]["version"]["expected"], 0)
        self.assertEqual(stats["fields"]["version"]["false_positives"], 1)
        self.assertEqual(stats["fields"]["name"]["correct"], 2)

    def test_chart_misses_are_separate_from_wrong_chart_selections(self):
        stats = identity_metrics(
            [
                example({}, {}, "1", "1"),
                example({}, {}, "2"),
                example({}, {}, "3", "4"),
                example({}, {}, "", "5"),
                example({}, {}),
            ]
        )
        self.assertEqual(
            stats["chart"], dict(expected=3, confirmed=1, missed=1, wrong=2, wrong_without_target=1)
        )
