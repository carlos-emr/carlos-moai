# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import io
import json
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase

from moai import evaluation as ev
from moai.skills import describe


class Evaluations(SimpleTestCase):
    def test_synthetic_baseline_and_source_pages(self):
        report = ev.score(lambda _, pages: ev.baseline(pages))
        self.assertEqual(report["differences"], [])
        self.assertEqual(report["abstained"], report["unknown"])
        self.assertEqual(
            {case["category"] for case in ev.CASES if case["category"]}, set(ev.CATEGORIES)
        )
        info = describe([dict(text=p, method="Text") for p in ev.CASES[5]["pages"]], ev.CATEGORIES)
        self.assertEqual([s["page"] for s in info["evidence"] if s["field"] == "Date"], [2])

    def test_strict_output_and_grounding(self):
        pages = ev.CASES[5]["pages"]
        category = dict(value="radiology", page=2, quote="Radiology report")
        value = dict(value="2026-04-02", page=2, quote="Study date: 2026-04-02")
        valid = dict(category=category, date=value)

        def check(data):
            return ev.validate(json.dumps(data).encode(), pages, ev.CATEGORIES)

        self.assertEqual(check(valid), ev.baseline(pages))
        for data in (
            dict(valid, chart="73001"),
            dict(valid, action="File"),
            dict(valid, date=dict(value, value="2026-02-30")),
            dict(valid, date=dict(value, quote="Radiology report")),
            dict(valid, category=dict(category, value="referral")),
            dict(valid, category=dict(category, page=1)),
            dict(valid, category=dict(category, page=True)),
            dict(valid, category=dict(category, page=3)),
            dict(valid, category=dict(category, quote="not on page")),
        ):
            with self.assertRaises(ValueError):
                check(data)
        for raw in [b'{"category":null,"category":null,"date":null}', b"x" * 4097]:
            with self.assertRaises(ValueError):
                ev.validate(raw, pages, ev.CATEGORIES)

    def test_offline_comparison(self):
        out = io.StringIO()
        call_command("evaluate", "--inputs", stdout=out)
        inputs = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertTrue(all(set(row) == {"id", "pages"} for row in inputs))
        replies = [row["id"] + '\t{"category":null,"date":null}\n' for row in inputs]
        replies[0] = 'S01\t{"chart":"73001"}\n'
        out = io.StringIO()
        with patch("sys.stdin", io.TextIOWrapper(io.BytesIO("".join(replies).encode()))):
            call_command("evaluate", "--responses", stdout=out)
        result = json.loads(out.getvalue())["candidate"]
        self.assertEqual(result["invalid"], 1)
        self.assertEqual(result["correct"], 0)
        self.assertIn("S01", result["differences"])
        with (
            patch("sys.stdin", io.TextIOWrapper(io.BytesIO(b"S02\t{}\n"))),
            self.assertRaises(CommandError),
        ):
            call_command("evaluate", "--responses", stdout=io.StringIO())
