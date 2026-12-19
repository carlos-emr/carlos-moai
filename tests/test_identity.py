# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Fictional chart checks. All clinical reads in these tests are mocked."""

from unittest.mock import patch

from django.test import SimpleTestCase

from moai import identity, patient_fields
from moai.adapters.carlos import Carlos, Unavailable

from .test_pipeline import PERSON, REPORT, analyze, directory, packet


def assessment(*lines, method="Text"):
    facts = {"subject": {}, "evidence": [], "holds": []}
    pages = [{"method": method, "text": line} for line in lines]
    identity.extract(pages, facts, lambda _: False)
    return facts


def match(text, people=(PERSON,), method="Text"):
    return identity.match(assessment(text, method=method)["subject"], people)


NAME = "Patient Demo, Alex"
DOB = "DOB: 1981-01-01"
CARD = "OHIP ON 0123-456-782 XT"


class PatientBinding(SimpleTestCase):
    def test_each_exact_pair_can_match_independently(self):
        for fields, basis in [
            ([NAME, DOB], "name+dob"),
            ([NAME, CARD], "name+hin"),
            ([DOB, CARD], "dob+hin"),
            ([NAME, DOB, CARD], "name+dob+hin"),
        ]:
            with self.subTest(basis=basis):
                panel = "\n".join(fields)
                subject = assessment(panel)["subject"]
                self.assertEqual(identity.basis(subject), basis)
                self.assertEqual(match(panel), "23")
                self.assertFalse(match(panel, [PERSON, dict(PERSON, demographicNo=456)]))
                self.assertFalse(match(panel, [dict(PERSON, patientStatus="IN")]))
        self.assertFalse(match(DOB))
        self.assertFalse(match(NAME))
        self.assertFalse(match("Patient: Demo\n" + DOB))
        self.assertEqual(match(NAME + "\n" + DOB, [dict(PERSON, hin="", ver="", hcType="")]), "23")

    def test_present_contradictions_never_fall_back_to_a_pair(self):
        panel = "\n".join([NAME, DOB, CARD])
        for before, after in [
            ("Demo", "Demoe"),
            ("Alex", "Lex"),
            ("1981", "1982"),
            ("782", "781"),
            ("782", "78Z"),
            ("XT", "XX"),
            ("1981-01-01", "01/02/1981"),
            ("1981-01-01", "1981-02-29"),
        ]:
            with self.subTest(after=after):
                self.assertFalse(match(panel.replace(before, after)))
        self.assertFalse(match(NAME + "\n" + DOB + "\nOHIP: illegible"))
        self.assertFalse(match(panel + "\n" + CARD.replace("782", "783")))
        self.assertFalse(match(panel, [PERSON, dict(PERSON, hin="9999999999", demographicNo=24)]))
        self.assertFalse(
            match(panel, [PERSON, dict(PERSON, lastName="Different", demographicNo=24)])
        )

    def test_hin_only_requires_checksum_explicit_issuer_native_read_and_no_other_evidence(self):
        self.assertEqual(match(CARD), "23")
        self.assertFalse(match(CARD, method="OCR"))
        self.assertFalse(match(CARD, [PERSON, dict(PERSON, demographicNo=24)]))
        self.assertFalse(match(CARD.replace("XT", "XZ")))
        self.assertFalse(match(CARD.replace("782", "786"), [dict(PERSON, hin="0123456786")]))
        self.assertFalse(match("HIN: 0123456782 XT"))
        self.assertFalse(match("Tel: 0123456782"))
        self.assertFalse(match("MRN: 0123456782"))
        self.assertFalse(match(CARD + "\nDOB: illegible"))
        self.assertFalse(match("PHN: 9000000018"))
        self.assertFalse(
            match("RAMQ QC TEST12345 XT", [dict(PERSON, hin="TEST12345", hcType="QC")])
        )

    def test_bc_phn_and_ontario_version(self):
        bc = dict(PERSON, hcType="BC", hin="9000000018", ver=None)
        self.assertTrue(patient_fields.valid_for_lookup("BC", bc["hin"]))
        self.assertFalse(patient_fields.valid_for_lookup("BC", "9000000019"))
        for label in ["PHN BC", "BC PHN", "Personal Health Number BC", "BC personal health number"]:
            with self.subTest(label=label):
                field = label + ": 9000 000 018"
                self.assertEqual(match(field, [bc]), "23")
                self.assertEqual(match(field + "\n" + DOB, [bc], method="OCR"), "23")
                self.assertFalse(match(field + " ZZ\n" + DOB, [bc]))
        self.assertEqual(match("OHIP: 0123456782XT\n" + NAME), "23")
        self.assertEqual(match("HIN ON 0123 456 782\n" + NAME), "23")
        self.assertFalse(match("BC PHN: 0123456782\n" + NAME + "\n" + DOB))

    def test_bilingual_calendar_labels_and_non_identity_dates(self):
        for value in (
            "1981-01-01",
            "1981/01/01",
            "01 JAN 1981",
            "1 janvier 1981",
            "January 1, 1981",
        ):
            text = (
                f"Nom du patient: Demo, Alex Date de naissance: {value}\nDate du service 2023-06-01"
            )
            self.assertEqual(match(text), "23", value)
        self.assertEqual(patient_fields.birth_date("29 févr. 2000"), "2000-02-29")
        self.assertEqual(patient_fields.birth_date("28/03/1980"), "1980-03-28")
        self.assertFalse(match(NAME + "\nDate of service 1981-01-01"))
        self.assertFalse(match("Patient name: Alex Demo\nDOB 01/02/1981"))
        self.assertEqual(match("Patient name: Alex Demo\nDOB: 1981-01-01"), "23")
        self.assertFalse(patient_fields.birth_date("9999-12-01"))

    def test_last_page_blocks_a_match_even_when_only_first_page_is_classified(self):
        client = directory()
        result = analyze(
            packet(REPORT, REPORT, REPORT, REPORT.replace("1981", "1980")), client=client
        )
        self.assertEqual(result["analysis"]["pages"], [1])
        self.assertEqual(result["identityStatus"], "conflict")
        self.assertFalse(result["chart"])
        client.patients_for.assert_not_called()
        result = assessment(NAME, DOB)
        self.assertFalse(identity.basis(result["subject"]))


class ClinicLookup(SimpleTestCase):
    def setUp(self):
        self.api = Carlos(
            {
                "base": "https://example.invalid/carlos",
                "consumer": "example",
                "consumer_secret": "fake",
                "directory": True,
                "readers": {"1": {"provider": "D1", "token": "test", "token_secret": "fake"}},
            },
            1,
        )

    def test_independent_searches_never_send_blanks_or_unverified_test_numbers(self):
        for panel, kinds in [
            (CARD, ["HIN"]),
            (CARD + "\n" + NAME, ["HIN"]),
            (CARD + "\n" + DOB, ["HIN"]),
            (NAME + "\n" + DOB, ["DOB", "Name"]),
        ]:
            with (
                self.subTest(panel=panel),
                patch.object(self.api, "check"),
                patch.object(self.api, "_search", return_value=[]) as search,
            ):
                self.assertEqual(self.api.patients_for(assessment(panel)["subject"]), [])
                self.assertEqual(
                    [c.args[0] for c in search.call_args_list], [k for k in kinds for _ in range(2)]
                )
                self.assertTrue(all(c.args[1] for c in search.call_args_list))
        for card in ("OHIP 0005979625 BH", "BC PHN 9000 581 447", "RAMQ QC TEST29979 XT"):
            with patch.object(self.api, "check") as grant, self.assertRaises(Unavailable):
                self.api.patients_for(assessment(NAME + "\n" + card)["subject"])
            grant.assert_not_called()

    def test_carlos_checks_both_scan_spellings_for_active_and_inactive_competitors(self):
        text = NAME + "\n" + DOB
        subject = scanned(text, text.replace("Alex", "Álex"))
        with (
            patch.object(self.api, "check"),
            patch.object(self.api, "_search", return_value=[]) as search,
        ):
            self.assertEqual(self.api.patients_for(subject), [])
            self.assertCountEqual(
                [call.args for call in search.call_args_list],
                [
                    (key, term, active)
                    for key, term in (
                        ("DOB", "1981-01-01"),
                        ("Name", "Demo, Alex"),
                        ("Name", "Demo, Álex"),
                    )
                    for active in (True, False)
                ],
            )

    def test_bc_directory_can_omit_version(self):
        person = dict(
            PERSON,
            hcType="BC",
            hin="9000000018",
            providerNo="D1",
            dobYear=1981,
            dobMonth=1,
            dobDay=1,
        )
        del person["ver"]
        subject = assessment("PHN BC 9000000018\n" + DOB)["subject"]
        with (
            patch.object(self.api, "check"),
            patch.object(self.api, "_search", return_value=["23"]),
            patch.object(self.api, "get", return_value=person),
        ):
            self.assertEqual(identity.match(subject, self.api.patients_for(subject)), "23")


def scanned(text, first, second=None, *, checks=(), method="OCR", extra=()):
    facts = {"subject": {}, "holds": [], "evidence": []}
    readings = [first, first if second is None else second]
    panel = {"readings": readings, "checks": checks}
    pages = [{"method": method, "text": text, "patientPanel": panel}, *extra]
    identity.extract(pages, facts, lambda _: False)
    return facts["subject"]


class ScanEvidence(SimpleTestCase):
    def test_separator_noise_is_limited_to_scans_and_preserves_every_digit(self):
        for field in ("Date.of birth, 1 981-01-01 |", "1 DOB 01.JAN 1981 ;"):
            self.assertEqual(match(NAME + "\n" + field, method="OCR"), "23")
            self.assertFalse(match(NAME + "\n" + field))
        for field in ("DOB 1 982-01-01", "DOB O1 JAN 1981", "DOB 01/02/1981"):
            self.assertFalse(match("\n".join([NAME, CARD, field]), method="OCR"))

    def test_distinguish_interview_heading_from_another_patient(self):
        text = NAME + "\n" + DOB
        self.assertEqual(match(text + "\nPatient interview Allergy history, details unclear"), "23")
        for other in (
            "Patient Interview, Anne",
            "Patient: Interview Smith, Anne",
            "Patient Lo, Jo",
        ):
            self.assertFalse(match(text + "\n" + other))

    def test_read_cover_only_without_any_patient_fields(self):
        sheet = "To Practice\nFrom Lab\nPages 2\nPlease keep this cover page"
        for first, expected in [(sheet, "23"), (sheet + "\nPatient Yu, Hana", ""), ("Pages 2", "")]:
            result = assessment(first, NAME + "\n" + DOB, method="OCR")
            self.assertEqual(identity.match(result["subject"], [PERSON]), expected)

    def test_restore_mark_without_discarding_an_unaccented_competitor(self):
        text = NAME + "\n" + DOB
        accented = text.replace("Alex", "Álex")
        person = dict(PERSON, firstName="Álex")
        subject = scanned(text, accented)
        self.assertEqual(identity.match(subject, [person]), "23")
        self.assertFalse(identity.match(subject, [PERSON]))
        for status in ("AC", "IN"):
            duplicate = dict(PERSON, demographicNo=56, patientStatus=status)
            self.assertFalse(identity.match(subject, [person, duplicate]))
        for original in ("Alexa", "Àlex"):
            self.assertFalse(
                identity.match(scanned(text.replace("Alex", original), accented), [person])
            )
        self.assertFalse(identity.match(scanned(text, accented, text), [person]))
        self.assertFalse(identity.match(scanned(text, accented, method="Text"), [person]))
        self.assertFalse(identity.match(scanned(text, accented.replace("1981", "1982")), [person]))
        extra = [{"text": text.replace("Demo", "Other"), "method": "OCR"}]
        self.assertFalse(identity.match(scanned(text, accented, extra=extra), [person]))

    def test_split_health_card_needs_one_number_and_two_consistent_rereads(self):
        base = NAME + "\n" + DOB + "\n"
        joined = base + CARD
        split = base + "OHIP ON\nDate of service 2001-03-23\n0123-456-782 XT"
        self.assertEqual(identity.match(scanned(split, joined), [PERSON]), "23")
        for page, second in (
            (split, joined.replace("782", "783")),
            (split, joined.replace("XT", "XP")),
            (split.replace("782", "783"), joined),
            (split + "\nOther number\n0123-456-783 XT", joined),
            (split.replace("782", "783") + "\n" + CARD, joined),
            (split.replace("ON", "BC"), joined),
        ):
            with self.subTest(page=page):
                self.assertFalse(identity.match(scanned(page, joined, second), [PERSON]))
        self.assertFalse(identity.match(scanned(split, joined, ""), [PERSON]))
        self.assertFalse(identity.match(scanned("OHIP ON\n0123-456-782 XT", CARD), [PERSON]))

    def test_disputed_card_or_dob_blocks_lookup_even_if_original_would_match(self):
        text = "\n".join([NAME, DOB, CARD])
        for old, new in (("XT", "XA"), ("782", "783"), ("1981", "1982")):
            subject = scanned(text, text.replace(old, new), text)
            self.assertTrue(subject["conflict"])
            self.assertFalse(identity.basis(subject))
            self.assertFalse(identity.match(subject, [PERSON]))

    def test_damaged_version_cannot_disappear(self):
        for suffix in ("XTZ", "X1", "XT1", "Version 22", "#77", "XT/AA", "XT 6", "XT-77"):
            text = "\n".join([NAME, DOB, CARD.replace("XT", suffix)])
            self.assertFalse(match(text), suffix)
        for suffix in ("Copy to Dr. Chan", "Copie à Dr Roy", "CC: Dr. Chan"):
            self.assertEqual(match(NAME + "\n" + CARD.replace("XT", suffix)), "23")

    def test_repeated_version_letter_requires_full_confirmation(self):
        card = "OHIP 0123456782 XT"
        good = NAME + "\n" + card
        bad = good + "t"
        proof = dict(line=card, raw=PERSON["hin"], paddle=PERSON["hin"], doctr=PERSON["hin"])
        self.assertEqual(identity.match(scanned(bad, good, checks=[proof]), [PERSON]), "23")
        for text in (good + "z", bad.replace("782", "783"), good.replace("XT", "XA")):
            self.assertFalse(identity.match(scanned(text, good, checks=[proof]), [PERSON]))
        self.assertFalse(identity.match(scanned(bad, good, bad, checks=[proof]), [PERSON]))
        self.assertFalse(identity.match(scanned(bad, good), [PERSON]))

    def test_independent_readers_are_bound_to_the_exact_alphanumeric_field(self):
        card = "RAMQ QC ABCD57821 XT"
        person = dict(PERSON, hin="ABCD57821", hcType="QC")
        text = "\n".join((NAME, DOB, card))
        bad = text.replace("D5", "DS")
        proof = dict(line=card, raw=person["hin"], paddle=person["hin"], doctr=person["hin"])
        self.assertEqual(identity.match(scanned(bad, text, checks=[proof]), [person]), "23")
        for modified in (dict(doctr="ABCD57822"), dict(line="Other " + card), dict(raw="ABCD")):
            self.assertFalse(
                identity.match(scanned(bad, text, checks=[proof | modified]), [person])
            )
        for a, b in (("7821", "7822"), ("QC", "MB"), ("XT", "XX"), ("ABCD", "ABCE")):
            self.assertFalse(
                identity.match(scanned(bad.replace(a, b), text, checks=[proof]), [person])
            )
