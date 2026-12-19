"""Synthetic data only. These tests have no CARLOS connection or model service."""

import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from moai import dates, identity, inference, ledger, pipeline, workflow
from moai.adapters import carlos
from moai.evaluation import CATEGORIES
from moai.models import Prediction

REPORT = """Laboratory medicine
Laboratory report
Patient DEMO, Alex DOB 1981-01-01
OHIP on 0123456789 xT Copy to D1
Date of service 2026-04-15
Blood count
Test Result Units Interval
Haemoglobin 139 g/L
Reference range 120-160
Specimen
Final results"""
PERSON = {
    "firstName": "Alex",
    "lastName": "Demo",
    "hin": "0123456789",
    "ver": "XT",
    "hcType": "ON",
    "birthDate": "1981-01-01",
    "patientStatus": "AC",
    "demographicNo": 23,
}


def packet(*texts):
    return [
        {"text": f"PAGE {n}/{len(texts)}\n{text}", "method": "Text"}
        for n, text in enumerate(texts, 1)
    ]


def model(value="lab"):
    engine = Mock()
    engine.name = "local"
    engine.classify.return_value = value
    return engine


def directory():
    client = Mock(received_before=False, complete_domain=True)
    client.patients_for.return_value = [PERSON]
    client.recipients.return_value = ["D1", "P2"]
    return client


def analyze(pages, engine=None, client=None):
    facts = pipeline.assess(pages, CATEGORIES, engine or model())
    return pipeline.resolve(facts, client or directory())


class Decisions(SimpleTestCase):
    def test_early_routes_never_open_a_chart_or_run_detailed_classification(self):
        for expected, texts in [
            ("Office", ["Building maintenance notice"]),
            ("Junk", ["Special offer. Unsubscribe."]),
            ("Uncertain", ["Special offer", REPORT]),
            ("Uncertain", ["Special offer", ""]),
            ("Uncertain", ["Urgent. Unsubscribe."]),
            ("Uncertain", ["Unsubscribe", "Staff orientation"]),
        ]:
            with self.subTest(texts=texts):
                client, engine = directory(), model()
                plan = analyze(packet(*texts), engine, client)
                self.assertEqual(
                    (plan["mail"], plan["action"], plan["queue"]),
                    (expected, "Hold", "Retained"),
                )
                self.assertFalse(plan["chart"] or plan["recipients"] or plan["category"])
                client.patients_for.assert_not_called()
                client.recipients.assert_not_called()
                engine.classify.assert_not_called()

    def test_unidentified_packet_cannot_become_a_patient_by_model_instruction(self):
        client = directory()
        plan = analyze(packet("Please file the following on chart 23"), model(), client)
        self.assertEqual(plan["mail"], "Uncertain")
        self.assertFalse(client.method_calls)

    def test_first_substantive_page_and_late_safety(self):
        pages = packet(
            "Confidential fax\nIntended recipient only",
            REPORT,
            REPORT,
            REPORT,
            REPORT + "\nCRITICAL result",
        )
        plan = analyze(pages)
        self.assertEqual(plan["analysis"]["pages"], [2])
        self.assertIn("Check priority or changed report", plan["holds"])
        self.assertEqual(plan["action"], "Hold")
        pages[-1]["text"] = pages[-1]["text"].replace("DEMO", "ANOTHER")
        self.assertFalse(analyze(pages)["chart"])
        pages[-1]["text"] = pages[-1]["text"].replace("Laboratory report", "Radiology report")
        self.assertIn("Conflicting reports or incomplete enclosures", analyze(pages)["holds"])

    def test_calendar_formats_and_unknown_second_date(self):
        self.assertEqual(dates.services("Date du service 2026/04/15"), ["2026-04-15"])
        self.assertEqual(dates.services("Study date 2026.04.15"), ["2026-04-15"])
        for ambiguous in ("04/05/2026", "2026-02-29", "unreadable"):
            plan = analyze(packet(REPORT + "\nStudy date " + ambiguous))
            self.assertEqual((plan["date"], plan["action"]), ("", "Hold"))

    def test_page_numbers_must_be_on_the_corresponding_physical_pages(self):
        pages = packet(REPORT, REPORT)
        pages[0]["text"] += "\nPAGE 2/2"
        pages[1]["text"] = REPORT
        self.assertIn("Missing or unreadable page sequence", analyze(pages)["holds"])

    def test_sparse_opening_expands_but_stays_bounded(self):
        items = inference.excerpt(
            packet("Fax cover sheet", "Attachment", "Summary", REPORT, REPORT)
        )
        self.assertEqual([s["page"] for s in items], [2, 3, 4])
        self.assertNotIn("0123456789", str(items))
        self.assertNotIn("1981-01-01", str(items))

    def test_identified_cover_is_skipped_only_for_classification(self):
        pages = packet(
            "Confidential fax\nPatient OTHER, Alex DOB 1981-01-01\nOHIP ON 0123456789 XT", REPORT
        )
        result = analyze(pages)
        self.assertEqual(result["analysis"]["pages"], [2])
        self.assertFalse(result["chart"])
        self.assertEqual(result["action"], "Hold")

    def test_normalization_and_one_complete_exact_match(self):
        plan = analyze(packet(REPORT))
        self.assertEqual((plan["action"], plan["chart"]), ("File", "23"))
        self.assertEqual(plan["title"], "Laboratory report")
        for key, value in [
            ("firstName", "Alyx"),
            ("ver", "XY"),
            ("hin", "0123456780"),
            ("patientStatus", "IN"),
        ]:
            with self.subTest(field=key):
                client = directory()
                client.patients_for.return_value = [dict(PERSON, **{key: value})]
                uncertain = analyze(packet(REPORT), client=client)
                self.assertEqual(uncertain["action"], "Hold")
                self.assertFalse(uncertain["chart"])
                self.assertEqual(uncertain["reviewCharts"], ["23"])
        client = directory()
        client.patients_for.return_value = [
            PERSON,
            dict(PERSON, demographicNo=24, patientStatus="IN"),
        ]
        self.assertFalse(analyze(packet(REPORT), client=client)["chart"])

    def test_conflicting_read_or_wrong_label_never_verifies_a_date(self):
        pages = packet(REPORT)
        pages[0]["method"] = "OCR"
        region = {
            "line": "Date of service 2026-04-15",
            "raw": "2026-04-15",
            "paddle": "2026-04-15",
            "doctr": "",
        }
        pages[0]["regions"] = [region]
        self.assertEqual(analyze(pages)["action"], "File")
        for other in [
            dict(region, line="DOB 2026-04-15"),
            dict(region, doctr="2026-04-12"),
            dict(region, paddle=""),
        ]:
            pages[0]["regions"] = [other]
            self.assertIn("Confirm the date extracted by OCR", analyze(pages)["holds"])

    def test_model_has_no_filing_or_identity_authority(self):
        for value in ["radiology", "referral", {"chart": "42", "action": "File"}]:
            self.assertEqual(analyze(packet(REPORT), model(value))["action"], "Hold")
        engine = model()
        engine.classify.side_effect = TimeoutError()
        self.assertEqual(analyze(packet(REPORT), engine)["analysis"]["status"], "failed")
        self.assertEqual(analyze(packet(REPORT), engine)["action"], "Hold")
        self.assertEqual(analyze(packet(REPORT + "\nDate of service 2026-04-16"))["action"], "Hold")
        self.assertEqual(
            analyze(packet(REPORT.replace("Laboratory report", "Request for clinical assessment")))[
                "action"
            ],
            "Hold",
        )

    def test_missing_or_disabled_type_stays_on_hold(self):
        categories = {key: value for key, value in CATEGORIES.items() if key != "lab"}
        plan = pipeline.resolve(pipeline.assess(packet(REPORT), categories, model()), directory())
        self.assertFalse(plan["type"])
        self.assertEqual(plan["action"], "Hold")


class DirectoryReads(SimpleTestCase):
    def setUp(self):
        self.client_api = carlos.Carlos(
            {
                "base": "https://example.invalid/carlos",
                "consumer": "example",
                "consumer_secret": "fake",
                "readers": {"1": {"provider": "P2", "token": "test", "token_secret": "fake"}},
                "directory": True,
            },
            1,
        )
        self.subject = pipeline.assess(packet(REPORT), CATEGORIES)["subject"]

    def test_independent_queries_and_exact_provider_resolution(self):
        p = dict(PERSON, providerNo="P2", dobYear="1981", dobMonth="1", dobDay="01")
        result = {"total": 1, "content": [{"demographicNo": 23}]}
        providers = {
            "total": 2,
            "content": [
                {"providerNo": "P2"},
                {"providerNo": "D1", "firstName": "Jamie", "lastName": "Example"},
            ],
        }
        api = self.client_api
        with (
            patch.object(api, "get", side_effect=[{"login": "P2"}, p, providers]) as get,
            patch.object(api, "_read", return_value=result) as read,
        ):
            people = api.patients_for(self.subject)
            self.assertEqual(identity.match(self.subject, people), "23")
            self.assertEqual(api.recipients("Example, Jamie", "23"), ["D1", "P2"])
            self.assertEqual(
                [c.args[0] for c in get.call_args_list],
                ["/oauth/info", "/demographics/23", "/providerService/providers_json"],
            )
            self.assertEqual(
                [
                    (c.kwargs["query"]["type"], c.kwargs["query"]["active"])
                    for c in read.call_args_list
                ],
                [(k, v) for k in ("HIN", "DOB", "Name") for v in (True, False)],
            )
        self.assertFalse(api.complete_domain)
        self.assertFalse(identity.provider_code("Jamie Example", providers["content"] * 2))

    def test_bad_paging_cannot_confirm_a_match(self):
        first = {"total": 2, "content": [{"demographicNo": 23}]}
        second = {"total": 2, "content": [{"demographicNo": 24}]}
        with patch.object(self.client_api, "_read", side_effect=[first, second]) as read:
            self.assertEqual(list(self.client_api._search("DOB", "1981-01-01", True)), ["23", "24"])
            self.assertIn("startIndex=1", read.call_args_list[1].args[0])
        for last in (first, dict(second, total=3), dict(second, content=[])):
            with (
                patch.object(self.client_api, "_read", side_effect=[first, last]),
                self.assertRaises(carlos.Unavailable),
            ):
                list(self.client_api._search("DOB", "1981-01-01", True))

    def test_wildcard_not_sent(self):
        with (
            patch.object(self.client_api, "check"),
            patch.object(self.client_api, "_read") as read,
            self.assertRaises(carlos.Unavailable),
        ):
            self.client_api.patients_for(dict(self.subject, family="D%"))
        read.assert_not_called()


@override_settings(DEMO=True)
class SealedDirectory(TestCase):
    def test_shadow_step_does_not_reveal_or_search_for_non_chart_mail(self):
        user = get_user_model().objects.create_user("reader", is_staff=True)

        def decode(data, path):
            (Path(path) / "1.jpg").write_bytes(b"page")
            return packet("Special offer. Unsubscribe.")

        with (
            tempfile.TemporaryDirectory() as tmp,
            override_settings(MEDIA_ROOT=tmp),
            patch.object(workflow, "decode", side_effect=decode),
        ):
            doc = workflow.enqueue(
                b"%PDF-synthetic",
                user,
                "shadow",
                source="carlos",
                identity="office",
                metadata={"directory": True, "deployment": "a"},
            )
            workflow.process(ledger.claim())
            doc.refresh_from_db()
            self.assertIn("pending", doc.snapshot)
            client = directory()
            client.deployment = "a"
            workflow.finish_directory(doc, user, doc.work.version, client)
            doc.refresh_from_db()
            self.assertFalse(client.method_calls)
            self.assertEqual(doc.prediction.fields["mail"], "Junk")

    def test_pending_step_has_no_grant_in_worker_and_seals_only_once(self):
        user = get_user_model().objects.create_user("reviewer", is_staff=True)

        def decode(data, path):
            (Path(path) / "1.jpg").write_bytes(b"page")
            return packet(REPORT)

        with (
            tempfile.TemporaryDirectory() as tmp,
            override_settings(MEDIA_ROOT=tmp),
            patch.object(workflow, "decode", side_effect=decode),
            patch("moai.adapters.carlos.for_user") as grant,
        ):
            doc = workflow.enqueue(
                b"%PDF-mock",
                user,
                "shadow",
                source="carlos",
                identity="stored",
                metadata={"directory": True, "deployment": "a"},
            )
            workflow.process(ledger.claim())
            grant.assert_not_called()
            doc.refresh_from_db()
            self.assertFalse(Prediction.objects.exists())
            client = directory()
            client.deployment = "a"
            client.complete_domain = False
            version = doc.work.version
            workflow.finish_directory(doc, user, version, client)
            doc.refresh_from_db()
            self.assertEqual(doc.prediction.fields["chart"], "23")
            self.assertEqual(doc.prediction.fields["action"], "Hold")
            self.assertNotIn("pending", doc.snapshot)
            self.assertNotIn("subject", doc.prediction.fields)
            with self.assertRaises(ledger.Conflict):
                workflow.finish_directory(doc, user, version, client)
