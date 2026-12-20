# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Fictional physician names, with no chart access outside the mock directory."""

import json
from unittest.mock import patch

from django.test import SimpleTestCase

from moai import providers, skills
from moai.adapters.carlos import Carlos, Unavailable
from moai.inbox import review_comment

from .test_pipeline import PERSON, REPORT, analyze, directory, packet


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

    def test_labelled_copy_resolves_separately_and_never_replaces_the_addressee(self):
        for fields in [
            "To: Dr. Kate Patel\nCC: Dre Émilie Roy",
            "Copie à Dre Émilie Roy | Destinataire: Dr. Kate Patel",
            "Recipient: 82 | Copy to: 23",
        ]:
            with self.subTest(fields=fields):
                result = resolve(fields)
                self.assertTrue(providers.has_destination(result["mentions"]))
                self.assertEqual((result["selected"], result["copy"]), ("82", "23"))
                self.assertTrue(result["explicitCopy"])
        repeated = resolve("Recipient: Katherine Patel\nCC: Dr. Kate Patel")
        self.assertEqual(repeated["selected"], "82")
        self.assertTrue(repeated["explicitCopy"])
        self.assertNotIn("copy", repeated)
        single = resolve("Copy to: Dr. Kate Patel")
        self.assertEqual(single["selected"], "82")
        self.assertNotIn("explicitCopy", single)

    def test_ambiguous_or_missing_destinations_prevent_partial_delivery(self):
        for text, status in [
            ("To: 82\nCC:", "unmatched"),
            ("To:\nCC: 82", "unmatched"),
            ("To: 82\nCC: Dr. Unknown Person", "unmatched"),
            ("To: 82\nCC: É. Roy", "ambiguous"),
            ("To: 82\nCC: Emilie Roy", "suggested"),
            ("To: É. Roy\nCC: 82", "ambiguous"),
            ("To: 82\nCC: 23\nCC: 67", "conflict"),
            ("To: 82\nRecipient: 67\nCC: 23", "conflict"),
            ("To: 82\nDr. Kate Patel", "conflict"),
        ]:
            with self.subTest(text=text):
                result = resolve(text)
                self.assertEqual((result["selected"], result["status"]), ("", status))
                self.assertNotIn("copy", result)
                if status in ("ambiguous", "suggested"):
                    self.assertTrue(result["candidates"])
                    self.assertTrue(result["copyCandidates"])

    def test_pipeline_gates_and_whole_packet_conflicts(self):
        client = directory()
        client.provider_directory.return_value = ROSTER, "23"
        letter = REPORT.replace("D1", "Dr. Kate Patel")
        good = analyze(packet(letter, letter), client=client)
        self.assertEqual(good["recipients"], ["23", "82"])
        self.assertEqual(good["action"], "Assign")
        self.assertEqual(good["assignmentBasis"], "addressed")
        self.assertFalse(review_comment(good))
        self.assertEqual([m["page"] for m in good["providerReview"]["mentions"]], [1, 2])
        for second in ("Dr. Éric Roy", "Kate Patle", "---"):
            decision = analyze(packet(letter, REPORT.replace("D1", second)), client=client)
            self.assertEqual(decision["providerReview"]["status"], "conflict")
            self.assertFalse(decision["recipients"])
            self.assertEqual(decision["action"], "Hold")
        client.provider_directory.return_value = ROSTER, "82"
        self.assertEqual(analyze(packet(letter), client=client)["recipients"], ["82"])
        client.provider_directory.return_value = ROSTER, "Dr. Émilie Roy"
        decision = analyze(packet(letter), client=client)
        self.assertFalse(decision["recipients"])
        self.assertEqual(decision["action"], "Hold")

    def test_missing_or_uncertain_addressee_assigns_only_to_the_patients_mrp(self):
        client = directory()
        # Choose an MRP who is never one of the OCR candidates.
        client.provider_directory.return_value = ROSTER, "102"
        for default_copy in (False, True):
            client.copy_primary_provider = default_copy
            for recipient, status in (
                ("", "unmatched"),
                ("Copy to K. Patel", "suggested"),
                ("Recipient: Emilie Roy", "suggested"),
                ("Copy to Dr. Unknown Person", "unmatched"),
                ("Copy to É. Roy", "ambiguous"),
                ("\nTo: É. Roy", "ambiguous"),
            ):
                with self.subTest(recipient=recipient, copy=default_copy):
                    result = analyze(packet(REPORT.replace("Copy to D1", recipient)), client=client)
                    self.assertEqual(result["providerReview"]["status"], status)
                    self.assertFalse(result["providerReview"]["selected"])
                    self.assertEqual(
                        (result["action"], result["queue"]), ("Assign", "Provider inbox")
                    )
                    self.assertEqual(result["assignmentBasis"], "mrp")
                    self.assertEqual(result["provider"], "102")
                    self.assertEqual(result["recipients"], ["102"])
                    self.assertFalse(result["holds"])
                    self.assertTrue(skills.ready_to_assign(result, inbox_only=True))
                    self.assertFalse(review_comment(result))
                    self.assertNotIn("reviewRoute", result)

    def test_unverified_additional_copy_never_falls_back_to_a_completed_mrp_assignment(self):
        client = directory()
        client.provider_directory.return_value = ROSTER, "102"
        for fields in (
            "To: 82\nCC: Dr Unknown Person",
            "To: 82\nCC: É. Roy",
            "To: 82\nCC:",
            "To: É. Roy\nCC: Dr. Kate Patel",
            "To: 82\nRecipient: 67",
        ):
            with self.subTest(fields=fields):
                report = REPORT.replace("Copy to D1", "\n" + fields)
                plan = analyze(packet(report), client=client)
                self.assertFalse(providers.allows_mrp(plan["providerReview"]))
                self.assertEqual((plan["action"], plan["queue"]), ("Hold", "Retained"))
                self.assertFalse(plan["recipients"])
                self.assertNotIn("assignmentBasis", plan)
                self.assertTrue(review_comment(plan))

    def test_inline_addressee_after_health_number_is_not_overridden_by_a_copy(self):
        client = directory()
        client.provider_directory.return_value = ROSTER, "102"
        # OCR can merge the last columns. The explicit copied provider must
        # never be promoted to the primary recipient in this packet.
        report = REPORT.replace("Copy to D1", "To: 82\nCC: 67")
        plan = analyze(packet(report), client=client)
        self.assertEqual((plan["provider"], plan["recipients"]), ("82", ["67", "82"]))
        self.assertEqual(plan["assignmentBasis"], "addressed")
        unresolved = analyze(packet(report.replace("CC: 67", "CC: É. Roy")), client=client)
        self.assertEqual(unresolved["action"], "Hold")
        self.assertEqual(unresolved["reviewRoute"]["recipients"], ["82"])

    def test_only_processing_exceptions_survive_mrp_fallback_and_uncertain_metadata(self):
        client = directory()
        client.provider_directory.return_value = ROSTER, "102"
        report = REPORT.replace("Copy to D1", "To: É. Roy").replace("2026-04-15", "---")
        urgent = analyze(packet(report + "\nCritical result"), client=client)
        self.assertTrue(urgent["markAbnormal"])
        self.assertEqual((urgent["action"], urgent["recipients"]), ("Assign", ["102"]))
        self.assertFalse(review_comment(urgent))
        for request in ("Please call the patient.", "Results pending", "Please sign and return."):
            with self.subTest(request=request):
                plan = analyze(packet(report + "\n" + request), client=client)
                self.assertEqual((plan["action"], plan["recipients"]), ("Assign", ["102"]))
                self.assertIn("Confirm the observation date", plan["advisories"])
                self.assertFalse(review_comment(plan))
                self.assertNotIn("reviewRoute", plan)
        held = analyze(
            packet(report + "\nPlease call the patient.\nMissing attachment"), client=client
        )
        self.assertEqual(held["action"], "Hold")
        self.assertIn("Confirm the observation date", held["advisories"])
        self.assertEqual(
            held["reviewRoute"], {"basis": "mrp", "provider": "102", "recipients": ["102"]}
        )
        self.assertIn("attachments", review_comment(held))

    def test_inactive_direct_provider_or_required_copy_blocks_completion(self):
        client = directory()
        for inactive in ("82", "23"):
            with self.subTest(inactive=inactive):
                roster = [dict(p, active=p["providerNo"] != inactive) for p in ROSTER]
                client.provider_directory.return_value = roster, "23"
                result = analyze(packet(REPORT.replace("D1", "82")), client=client)
                self.assertEqual(result["action"], "Hold")
                self.assertFalse(result["recipients"])
                if inactive == "82":
                    self.assertNotIn("reviewRoute", result)
                else:
                    self.assertEqual(result["reviewRoute"]["recipients"], ["82"])

    def test_clinical_attention_does_not_wait_for_staff_to_complete_intake(self):
        client = directory()
        client.provider_directory.return_value = ROSTER, "23"
        letter = REPORT.replace("D1", "Dr. Kate Patel")
        for held in [
            letter + "\nCritical result\nMissing attachment",
            letter + "\nPlease call the patient.\nPage missing.",
            letter + "\nAttachment incomplete.",
        ]:
            result = analyze(packet(held), client=client)
            self.assertEqual(result["action"], "Hold")
            self.assertTrue(review_comment(result))
            self.assertEqual(
                result["reviewRoute"],
                {
                    "provider": "82",
                    "basis": "addressed",
                    "recipients": ["23", "82"],
                },
            )
        client.copy_primary_provider = False
        result = analyze(packet(letter + "\nUrgent"), client=client)
        self.assertEqual(result["recipients"], ["82"])
        self.assertTrue(result["markAbnormal"])
        self.assertNotIn("reviewRoute", result)
        self.assertNotIn("reviewRoute", analyze(packet(letter), client=client))
        client.copy_primary_provider = True
        client.provider_directory.return_value = ROSTER, ""
        missing_mrp = analyze(packet(letter), client=client)
        self.assertEqual(missing_mrp["action"], "Hold")
        self.assertEqual(missing_mrp["reviewRoute"]["recipients"], ["82"])

    def test_review_never_uses_an_unknown_patient_or_unverified_mrp(self):
        letter = REPORT.replace("Copy to D1", "")
        client = directory()
        for roster, primary in [
            (ROSTER, ""),
            (ROSTER, "99"),
            (ROSTER, "0"),
            ([dict(ROSTER[0], active=False)], "23"),
            ([dict(ROSTER[0], status="0")], "23"),
            (ROSTER * 2, "23"),
        ]:
            client.provider_directory.return_value = roster, primary
            plan = analyze(packet(letter), client=client)
            self.assertEqual((plan["action"], plan["recipients"]), ("Hold", []))
            self.assertNotIn("reviewRoute", plan)
        client.provider_directory.return_value = ROSTER, "23"
        for reason in ["received_before", "complete_domain", "ambiguous", "unmatched"]:
            client.received_before = reason == "received_before"
            client.complete_domain = reason != "complete_domain"
            if reason == "ambiguous":
                client.patients_for.return_value = [PERSON, dict(PERSON, demographicNo=41)]
            if reason == "unmatched":
                client.patients_for.return_value = []
            plan = analyze(packet(letter), client=client)
            self.assertEqual((plan["action"], plan["recipients"]), ("Hold", []))
            self.assertNotIn("reviewRoute", plan)
        for body in ["Building maintenance notice", "Special offer. Unsubscribe."]:
            self.assertNotIn("reviewRoute", analyze(packet(body), client=client))

    def test_explicit_copy_takes_precedence_over_an_automatic_copy(self):
        client = directory()
        client.provider_directory.return_value = ROSTER, "23"
        report = REPORT.replace("D1", "Dr. Éric Roy")
        for address in ("From: Dr. John Smyth | To: Dr. Kate Patel", "To : Dr. Kate Patel"):
            decision = analyze(packet(report + "\n" + address), client=client)
            self.assertEqual(decision["action"], "Assign")
            self.assertEqual(decision["provider"], "82")
            self.assertEqual(decision["recipients"], ["67", "82"])
        same = analyze(packet(report + "\nRecipient: 67"), client=client)
        self.assertEqual(same["recipients"], ["67"])
        uncertain = analyze(packet(report + "\nRecipient: Dr. Patel"), client=client)
        self.assertEqual((uncertain["action"], uncertain["recipients"]), ("Hold", []))
        bad_copy = analyze(packet(REPORT + "\nRecipient: 82"), client=client)
        self.assertEqual((bad_copy["action"], bad_copy["recipients"]), ("Hold", []))
        self.assertEqual(
            bad_copy["reviewRoute"],
            {"provider": "82", "recipients": ["82"], "basis": "addressed"},
        )
        for field in ["CC:", "CC: É. Roy", "CC: 23\nCC: 67"]:
            held = analyze(
                packet(REPORT.replace("Copy to D1", field) + "\nRecipient: 82"), client=client
            )
            self.assertEqual(held["action"], "Hold")
            self.assertEqual(held["reviewRoute"], bad_copy["reviewRoute"])
        self.assertEqual(uncertain["reviewRoute"]["provider"], "23")

    def test_cover_and_inline_addressees_can_reveal_conflicts(self):
        client = directory()
        client.provider_directory.return_value = ROSTER, "23"
        report = REPORT.replace("D1", "Dr. Kate Patel")
        for other in [
            packet("Confidential fax\nTo: Dr. Émilie Roy", report),
            packet(
                "Confidential fax\nTo: Dr. Émilie Roy",
                "Confidential fax\nTo: Dr. Kate Patel",
                REPORT.replace("Copy to D1", ""),
            ),
            packet(
                "Confidential fax\nTo: Dr. Émilie Roy\nand Dr. Kate Patel",
                REPORT.replace("Copy to D1", ""),
            ),
            packet(report + "\nFrom: Dr. John Smyth | To: Dr. Émilie Roy\nTo: 67"),
            packet(report + "\nTo : Dr. Émilie Roy\nCC: Dr. Éric Roy"),
            packet(report + "\nCopy to Dr. Kate Patel\nand Dr. Émilie Roy"),
        ]:
            decision = analyze(other, client=client)
            self.assertEqual(decision["providerReview"]["status"], "conflict")
            self.assertEqual(decision["action"], "Hold")
        cover_only = packet(
            "Confidential fax\nTo: Dr. Kate Patel", REPORT.replace("Copy to D1", "")
        )
        result = analyze(cover_only, client=client)
        self.assertEqual(result["assignmentBasis"], "mrp")
        self.assertEqual(result["recipients"], ["23"])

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
