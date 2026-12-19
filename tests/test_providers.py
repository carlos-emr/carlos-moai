# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Fictional physician names, with no chart access outside the mock directory."""

import json
from unittest.mock import patch

from django.test import SimpleTestCase

from moai import providers
from moai.adapters.carlos import Carlos, Unavailable

from .test_pipeline import REPORT, analyze, directory, packet


def doctor(number, given, family, *aliases):
    return dict(providerNo=number, firstName=given, lastName=family, aliases=list(aliases))


ROSTER = [
    doctor("23", "Émilie", "Roy"),
    doctor("67", "Éric", "Roy"),
    doctor("82", "Katherine", "Patel", "Kate Patel"),
    doctor("102", "Jean-Luc", "O’Connor"),
]


def resolve(text, roster=ROSTER):
    evidence = list(providers.mentions(text, 1))
    return providers.review(evidence, roster)


class ProviderReview(SimpleTestCase):
    def test_only_explicit_addressees_can_supply_a_destination(self):
        other = """Ordering physician: Dr Katherine Patel
        Author: Dr. Éric Roy
        From: Dr Jean-Luc O'Connor
        Médecin référent: Dre Émilie Roy
        Transmission électronique par Dr Katherine Patel"""
        self.assertFalse(resolve(other)["selected"])
        result = resolve(other + "\nCopie à : Dre ROY, Émilie | Signed by: Dr. Kate Patel")
        self.assertEqual(
            [m["role"] for m in result["mentions"]],
            ["ordering", "author", "sender", "referring", "signer", "copy", "signer"],
        )
        self.assertEqual((result["selected"], result["status"]), ("23", "exact"))
        self.assertFalse(resolve("Return to Dr. Kate Patel")["selected"])
        self.assertFalse(resolve("10 cc Dr. Kate Patel")["selected"])
        self.assertFalse(resolve("Do not copy to Dr. Kate Patel")["selected"])
        self.assertFalse(resolve("Ne pas envoyer de copie à Dre Émilie Roy")["selected"])

    def test_complete_names_approved_aliases_and_literal_codes(self):
        for field, expected, method in [
            ("Recipient: Dr. Jean-Luc O'Connor", "102", "name"),
            ("CC: Dr Kate Patel, M.D.", "82", "alias"),
            ("Copie à Dre E\u0301milie Roy", "23", "name"),
            ("Copyto Dr.Éric Roy", "67", "name"),
            ("To: 102", "102", "code"),
        ]:
            with self.subTest(field=field):
                review = resolve(field)
                self.assertEqual(review["selected"], expected)
                self.assertEqual(review["candidates"][0]["method"], method)
                self.assertNotIn("aliases", json.dumps(review))

    def test_review_only_even_for_perfect_abbreviation_or_normalized_score(self):
        for field, first in [
            ("Dr K. Patel", "82"),
            ("Dr Émilie Ryo", "23"),
            ("Emilie Roy", "23"),
            ("Dr. Patel", "82"),
            ("Dr. Katherine M. Patel", "82"),
            ("Jean Luc OConnor", "102"),
        ]:
            with self.subTest(field=field):
                result = resolve("Copy to " + field)
                self.assertEqual((result["selected"], result["status"]), ("", "suggested"))
                self.assertEqual(result["candidates"][0]["providerNo"], first)
        for value in ["", "---", "99999", "Dr. Zora White", "D9", "X" * 140]:
            self.assertEqual(resolve("Destinataire: " + value)["status"], "unmatched")

    def test_no_tie_break_by_iteration_or_clinic_id(self):
        for label, extra in [
            ("É. Roy", []),
            ("Jean-Luc O'Connor", [doctor("20", "Jean Luc", "O'Connor")]),
            ("Éric Roy", [doctor("99", "Éric", "Roy")]),
            ("Émilie Roy", [doctor("20", "Emilie", "Roy")]),
            ("Kate Patel", [doctor("20", "Kate", "Patel")]),
            ("Katherine Patel", [doctor("20", "Kay", "Patel", "Katherine Patel")]),
        ]:
            with self.subTest(label=label):
                text = "CC: " + label
                result = resolve(text, ROSTER + extra)
                self.assertEqual(result, resolve(text, list(reversed(ROSTER + extra))))
                self.assertEqual((result["status"], result["selected"]), ("ambiguous", ""))
                self.assertLessEqual(len(result["candidates"]), 3)

    def test_pipeline_gates_and_whole_packet_conflicts(self):
        client = directory()
        client.provider_directory.return_value = ROSTER, "23"
        letter = REPORT.replace("D1", "Dr. Kate Patel")
        good = analyze(packet(letter, letter), client=client)
        self.assertEqual(good["recipients"], ["23", "82"])
        self.assertEqual(good["action"], "File")
        self.assertEqual([m["page"] for m in good["providerReview"]["mentions"]], [1, 2])
        for second in ("Dr. Éric Roy", "Kate Patle", "---"):
            decision = analyze(packet(letter, REPORT.replace("D1", second)), client=client)
            self.assertEqual(decision["providerReview"]["status"], "conflict")
            self.assertFalse(decision["recipients"])
            self.assertEqual(decision["action"], "Hold")
        for variant in ("K. Patel", "É. Roy", "Emilie Roy", "Dr Zora White"):
            decision = analyze(packet(REPORT.replace("D1", variant)), client=client)
            self.assertFalse(decision["recipients"])
            self.assertEqual(decision["action"], "Hold")
        client.provider_directory.return_value = ROSTER, "82"
        self.assertEqual(analyze(packet(letter), client=client)["recipients"], ["82"])
        client.provider_directory.return_value = ROSTER, "Dr. Émilie Roy"
        decision = analyze(packet(letter), client=client)
        self.assertFalse(decision["recipients"])
        self.assertEqual(decision["action"], "Hold")

    def test_cover_and_inline_addressees_can_reveal_conflicts(self):
        client = directory()
        client.provider_directory.return_value = ROSTER, "23"
        report = REPORT.replace("D1", "Dr. Kate Patel")
        for other in [
            packet("Confidential fax\nTo: Dr. Émilie Roy", report),
            packet(report + "\nFrom: Dr. John Smyth | To: Dr. Émilie Roy"),
            packet(report + "\nTo : Dr. Émilie Roy"),
            packet(report + "\nCopy to Dr. Kate Patel\nand Dr. Émilie Roy"),
        ]:
            decision = analyze(other, client=client)
            self.assertEqual(decision["providerReview"]["status"], "conflict")
            self.assertEqual(decision["action"], "Hold")
        cover_only = packet(
            "Confidential fax\nTo: Dr. Kate Patel", REPORT.replace("Copy to D1", "")
        )
        self.assertFalse(analyze(cover_only, client=client)["recipients"])

    def test_chart_required_before_roster_lookup(self):
        client = directory()
        client.patients_for.return_value = []
        result = analyze(packet(REPORT), client=client)
        client.provider_directory.assert_not_called()
        self.assertEqual(result["providerReview"]["status"], "skipped")


class ClinicScope(SimpleTestCase):
    def setUp(self):
        self.api = Carlos(
            {
                "base": "https://clinic.invalid/carlos",
                "consumer": "fake",
                "consumer_secret": "fake",
                "readers": {"1": {"provider": "23", "token": "test", "token_secret": "fake"}},
                "directory": True,
                "providerRoster": {"23": [], "82": ["Kate Patel"]},
            },
            1,
        )
        self.api.primary = {"40": "23"}
        self.data = [
            dict(p, status="1", email="ignored@invalid", aliases=["Untrusted Alias"])
            for p in ROSTER
        ]

    def lookup(self, data, total=None):
        response = dict(content=data, total=len(data) if total is None else total)
        with patch.object(self.api, "get", return_value=response):
            return self.api.provider_directory("40")[0]

    def test_minimal_fresh_roster_and_unapproved_homonym(self):
        roster = self.lookup(self.data)
        self.assertEqual([p["providerNo"] for p in roster], ["23", "82"])
        self.assertNotIn("email", roster[0])
        self.assertFalse(resolve("CC: Untrusted Alias", roster)["selected"])
        self.assertEqual(resolve("CC: Kate Patel", roster)["selected"], "82")
        conflict = self.lookup([*self.data, dict(self.data[0], providerNo="97")])
        self.assertEqual(resolve("CC: Émilie Roy", conflict)["status"], "ambiguous")
        self.assertFalse(resolve("CC: 97", conflict)["selected"])
        folded = self.lookup([*self.data, dict(self.data[0], providerNo="98", firstName="Emilie")])
        self.assertEqual(resolve("CC: Émilie Roy", folded)["status"], "ambiguous")

    def test_inactive_incomplete_duplicate_or_malformed_roster_cannot_route(self):
        for changed in [
            self.data[1:],
            self.data * 2,
            [dict(self.data[0], status="0"), *self.data[1:]],
            [dict(self.data[0], firstName=None), *self.data[1:]],
        ]:
            with self.assertRaises(Unavailable):
                self.lookup(changed)
        with self.assertRaises(Unavailable):
            self.lookup(self.data, total=9)
        for value in ("Kate Patel", ["K. Patel"], [23], ["Patel"]):
            self.api.approved["82"] = value
            with self.assertRaises(Unavailable):
                self.lookup(self.data)
        self.api.approved = {}
        with patch.object(self.api, "get") as read:
            self.assertEqual(self.api.provider_directory("40"), ([], ""))
            read.assert_not_called()
