# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Check fixture ground truth independently of the provider resolver."""

import unittest

import pypdfium2 as pdfium

from .cases import generate
from .render import make_pdf


class RosterFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {r["id"]: r for _, r, _ in generate("native", 42, 1)}

    def test_clinic_sizes_and_roles(self):
        clinics = {}
        for r in self.rows.values():
            roster = r["roster"]
            self.assertEqual(clinics.setdefault(len(roster), roster), roster)
            names = {f"{p['firstName']} {p['lastName']}": p["providerNo"] for p in roster}
            self.assertEqual(len(names), len(roster))
            self.assertEqual(len(set(names.values())), len(roster))
            self.assertIn(r["primary"], names.values())
            signer = names[r["signerName"].split(" ", 1)[1]]
            self.assertNotIn(signer, (r["provider"], r["primary"]))
            self.assertNotEqual(r["provider"], r["primary"])
        self.assertEqual(set(clinics), {15, 25, 40, 60, 100})

    def test_explicit_recipient_or_review(self):
        cases = set()
        for r in self.rows.values():
            with self.subTest(record=r["id"]):
                case = r["providerCase"]
                cases.add(case)
                name = r["recipientName"].partition(" ")[2]
                matches = []
                initials = []
                for p in r["roster"]:
                    first, last = p["firstName"], p["lastName"]
                    if name in (f"{first} {last}", f"{last.upper()}, {first}", *p["aliases"]):
                        matches.append(p["providerNo"])
                    if name == f"{first[0]}. {last}":
                        initials.append(p["providerNo"])
                self.assertEqual(matches, [r["provider"]] if r["provider"] else [])
                self.assertEqual(bool(matches), case in {"full", "surname-first", "alias"})
                if case in {"ambiguous", "initial"}:
                    self.assertEqual(len(initials), 2 if case == "ambiguous" else 1)
        self.assertEqual(
            cases,
            {
                "full",
                "surname-first",
                "alias",
                "initial",
                "ambiguous",
                "unaccented",
                "external",
                "missing",
                "nonclinical",
            },
        )
        self.assertEqual(self.rows["safe06"]["providerCase"], "missing")
        for record in ("safe01", "safe16"):
            self.assertTrue(self.rows[record]["provider"])

    def test_pdf_exposes_names_without_routing_key(self):
        for key in ("safe01", "safe03", "safe06"):
            r = self.rows[key]
            pdf = make_pdf(r, "native")
            redacted = {**r, "provider": "", "primary": "", "roster": [], "providerCase": ""}
            self.assertEqual(pdf, make_pdf(redacted, "native"))
            with pdfium.PdfDocument(pdf) as doc:
                page = doc[0]
                text = page.get_textpage().get_text_bounded()
                label = "Copie à" if r["language"] == "fr" else "Copy to"
                self.assertIn(f"{label} {r['recipientName'] or '---'}", text)
                self.assertIn(r["signerName"], text)
