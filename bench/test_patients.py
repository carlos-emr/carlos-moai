# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Check the fictional charts and printed identity panels without the extraction code."""

import unittest
from collections import Counter
from datetime import date

import pypdfium2 as pdfium

from moai.evaluation import CATEGORIES

from .cases import expected, generate
from .patients import directory
from .render import make_pdf
from .rosters import CLINIC_SIZES, clinic


class PatientFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {r["id"]: r for _, r, _ in generate("native", 42, 1)}
        cls.charts = {size: directory(42, 1, size) for size in CLINIC_SIZES}

    def test_eligibility_depends_on_the_submission_for_every_patient_type(self):
        for category in CATEGORIES:
            record = dict(self.rows["safe01"], category=category)
            with self.subTest(category=category):
                self.assertEqual(expected(record)["action"], "Assign")
                # Legacy hold labels, optional metadata and a missing direct
                # addressee are independent of an unread clinical handoff.
                for change in ({"hold": True}, {"date": False}, {"provider": ""}):
                    self.assertEqual(expected({**record, **change})["action"], "Assign")
                for change in (
                    {"primary": ""},
                    {"mail": "Office"},
                    {"mail": "Junk"},
                    {"scenario": "ambiguous"},
                    {"scenario": "duplicate"},
                ):
                    self.assertEqual(expected({**record, **change})["action"], "Hold")
        self.assertEqual(expected(dict(record, category=None))["action"], "Assign")
        self.assertEqual(expected(dict(record, provider=""))["recipients"], [record["primary"]])
        self.assertEqual(expected(dict(record, provider="", primary=""))["action"], "Hold")

    def test_directory_is_shared_and_isolated(self):
        numbers = Counter()
        seen = set()
        for size, patients in self.charts.items():
            allowed = {p["providerNo"] for p in clinic(42, size)}
            self.assertGreater(len(patients), 400)
            self.assertEqual(directory(42, 1, size), patients)
            fresh = directory(42, 1, size)
            fresh[0]["hin"] = "edited"
            self.assertEqual(directory(42, 1, size), patients)
            for p in patients:
                self.assertNotIn(p["demographicNo"], seen)
                self.assertIn(p["providerNo"], allowed)
                seen.add(p["demographicNo"])
                numbers[p["hin"]] += 1
        self.assertEqual(
            {k: v for k, v in numbers.items() if v > 1}, {self.rows["safe04"]["card"]: 2}
        )

    def test_numeric_identifiers_are_deliberately_invalid_in_both_provinces(self):
        for patients in self.charts.values():
            for p in patients:
                number = p["hin"]
                if p["hcType"] not in ("ON", "BC"):
                    self.assertRegex(number, r"^TEST[0-9]{5}$")
                    continue
                if p["hcType"] == "ON":
                    self.assertRegex(number, r"^000[0-9]{7}$")
                    self.assertRegex(p["ver"], r"^[A-Z]{2}$")
                else:
                    self.assertRegex(number, r"^9000[0-9]{6}$")
                    self.assertEqual(p["ver"], "")
                digits = list(map(int, number))
                doubled = [x * 2 for x in digits[::2]]
                total = sum(digits[1::2]) + sum(x if x < 10 else x - 9 for x in doubled)
                self.assertNotEqual(total % 10, 0)
                bc = sum(
                    d * w for d, w in zip(digits[1:], (2, 4, 8, 5, 10, 9, 7, 3, 1), strict=True)
                )
                self.assertNotEqual(bc % 11, 0)

    def test_linked_chart_and_near_neighbours(self):
        for r in self.rows.values():
            patients = self.charts[len(r["roster"])]
            same_number = [p for p in patients if p["hin"] == r["card"]]
            chart = [p for p in patients if p["demographicNo"] == r["chart"]]
            scenario = r.get("scenario")
            if r.get("mail", "Patient") != "Patient" or scenario == "unknown-patient":
                self.assertFalse(same_number or chart)
                continue
            with self.subTest(case=r["id"]):
                self.assertEqual(len(same_number), 2 if scenario == "ambiguous" else 1)
                self.assertEqual(len(chart), 1)
                p = chart[0]
                self.assertIn(p, same_number)
                self.assertEqual(
                    (p["firstName"], p["lastName"], p["birthDate"]),
                    (r["given"], r["family"], r["birth"]),
                )
                self.assertEqual(
                    (p["hcType"], p["ver"], p["providerNo"]),
                    (r["province"], r["version"], r["primary"]),
                )
                self.assertEqual(p["patientStatus"], "IN" if scenario == "inactive" else "AC")
                if "age" in r:
                    day, dob = date.fromisoformat(r["observed"]), date.fromisoformat(p["birthDate"])
                    self.assertEqual(
                        day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day)),
                        r["age"],
                    )
                near = [
                    q
                    for q in patients
                    if q["hin"] != p["hin"]
                    and q["hin"][:-1] == p["hin"][:-1]
                    and q["lastName"] == p["lastName"]
                ]
                self.assertTrue(
                    any(
                        q["firstName"] == p["firstName"] and q["birthDate"] != p["birthDate"]
                        for q in near
                    )
                )
                self.assertTrue(
                    any(
                        q["birthDate"] == p["birthDate"] and q["firstName"] != p["firstName"]
                        for q in near
                    )
                )

    def test_printed_panels_and_missing_fields(self):
        patterns = Counter()
        for r in self.rows.values():
            if r["province"] not in ("ON", "BC") or r.get("mail", "Patient") != "Patient":
                continue
            patterns[r["province"], r["hasHin"], r["hasDob"], r["hasName"]] += 1
            if r["id"].startswith("safe") or not r["hasHin"]:
                self.assertTrue(r["hasName"])
            with pdfium.PdfDocument(make_pdf(r, "native")) as doc:
                page = doc[int(bool(r.get("cover")))]
                text = page.get_textpage().get_text_bounded()
                name = f"{r['family']}, {r['given']}"
                self.assertEqual(name in text, r["hasName"])
                self.assertIn(f"Patient {name if r['hasName'] else '---'}", text)
                self.assertIn(f"{r['cardLabel']} {r['cardText']}", text)
                self.assertIn(f"{r['dobLabel']} {r['dobText']}", text)
                self.assertNotIn(r["chart"], text)
                self.assertEqual(r["hasDob"], r["dobText"] != "---")
                expected = r["card"] + r["version"] if r["hasHin"] else ""
                self.assertEqual(r["cardText"].replace("-", "").replace(" ", ""), expected)
        for province in ("ON", "BC"):
            self.assertEqual(patterns[province, True, True, False], 3)
            self.assertEqual(patterns[province, True, False, False], 2)
            for hin, dob in ((True, True), (True, False), (False, True)):
                self.assertGreater(patterns[province, hin, dob, True], 0)
