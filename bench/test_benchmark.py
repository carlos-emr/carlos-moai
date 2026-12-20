# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import io
import json
import unittest
from collections import Counter
from unittest.mock import Mock, patch
from zipfile import ZipFile

from moai import inference, providers
from moai.inbox import review_comment

from .cases import STAFF_REASON, corpus, generate, result
from .mock_carlos import MockCarlos
from .pipeline import analyze, prepare_worker, run
from .render import CARD, make_pdf
from .report import metrics, patient_type_metrics, write


class Benchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        prepare_worker()
        cls.items = {r["id"]: (key, r, quality) for key, r, quality in generate("quick", 42, 1)}

    def test_corpus(self):
        rows = list(corpus().values())
        self.assertEqual(set(CARD), {r["province"] for r in rows})
        self.assertEqual({"en", "fr"}, {r["language"] for r in rows})
        self.assertEqual(
            {
                "insurance",
                "legal",
                "consult",
                "lab",
                "radiology",
                "pathology",
                "others",
                "photo",
                "oldchart",
                None,
            },
            {r["category"] for r in rows},
        )
        distinct = {(r["title"], str(r["sections"])) for r in rows}
        self.assertEqual(len(distinct), len(rows))
        variants = list(generate("full", 42, 1))
        self.assertEqual(len(variants), 3 * len(rows))
        self.assertEqual(len({item[0] for item in variants}), len(variants))
        self.assertTrue(STAFF_REASON.keys() <= corpus().keys())
        self.assertEqual(
            set(Counter(r["layout"] for r in rows)),
            {"memo", "form", "results", "letter", "report", "history", "photo"},
        )

    def test_complete_patient_documents_separate_from_the_corpus(self):
        # Exercise all enabled types on separate dated and routable native PDFs.
        _, base, _ = self.items["safe01"]
        for category, title, department, section, text in [
            (
                "lab",
                "Laboratory report",
                "Clinical chemistry",
                "Test results",
                "Serum glucose 4.5 mmol/L",
            ),
            (
                "consult",
                "Consultation report",
                "Cardiology",
                "Assessment",
                "Stable recovery after a first episode of atrial fibrillation. Follow up in six months.",
            ),
            (
                "radiology",
                "Radiology report",
                "Medical imaging",
                "Findings",
                "Chest X-ray is clear. No pleural effusion.",
            ),
            (
                "pathology",
                "Surgical pathology",
                "Anatomical pathology",
                "Microscopic diagnosis",
                "Excision of benign skin lesion.",
            ),
            (
                "insurance",
                "Coverage decision",
                "Insurance benefits",
                "Claim decision",
                "The insurer approved the benefits and will reimburse the full amount of the claim.",
            ),
            (
                "legal",
                "Legal correspondence",
                "Records",
                "Summary",
                "The litigation is closed by agreement.",
            ),
            (
                "oldchart",
                "Historical chart",
                "Records",
                "Summary",
                "The transfer of prior records is complete.",
            ),
            (
                "photo",
                "Clinical photograph",
                "Medical photography",
                "Image transfer",
                "The wound photograph was stored securely following the visit.",
            ),
            (
                "others",
                "Discharge summary",
                "Emergency department",
                "Disposition",
                "Returned home after discharge from the hospital. The patient received written instructions.",
            ),
        ]:
            record = dict(
                base,
                facility="North Clinic",
                department=department,
                title=title,
                layout="letter",
                sections=[(section, text)],
                category=category,
            )
            with self.subTest(category=category):
                item = (category, record, "native")
                row = result(item, run(item), {})
                self.assertEqual(row["different"], [])
                self.assertEqual(row["actual"]["action"], "Assign")
                self.assertEqual(row["reviewStatus"], "none")
                self.assertFalse(row["reviewRoute"] or row["deliveryErrors"])
                self.assertEqual(row["delivery"]["provider"], base["provider"])
                self.assertEqual(
                    row["delivery"]["unreadProviders"], sorted({base["provider"], base["primary"]})
                )
                self.assertEqual(row["delivery"]["chartOwners"], [])
                self.assertFalse(row["delivery"]["acknowledged"])
                self.assertEqual((row["inboxComment"], row["commentStatus"]), ("", "none"))

    def test_no_label_leakage_and_repeatable_images(self):
        key, r, quality = self.items["safe01"]
        first = make_pdf(r, quality)
        self.assertEqual(first, make_pdf(dict(r, category="photo", hold=True), quality))
        self.assertNotEqual(first, make_pdf(r, "fax"))
        self.assertEqual(
            run((key, dict(r, category="photo", hold=True), quality))[3]["category"], "lab"
        )

    def test_mock_does_not_check_the_answer_before_committing(self):
        item = self.items["safe01"]
        pk, r, profile = item
        blind = {
            k: v
            for k, v in r.items()
            if k
            not in (
                "provider",
                "expectedCandidate",
                "providerCase",
                "primary",
                "chart",
                "card",
                "birth",
            )
        }
        output = run((pk, blind, profile))
        self.assertTrue(output[4])
        self.assertEqual(output[3]["chart"], r["chart"])
        self.assertEqual(output[3]["providerReview"]["selected"], r["provider"])
        wrong = next(
            p["providerNo"]
            for p in r["roster"]
            if p["providerNo"] not in {r["provider"], r["primary"]}
        )
        bad_plan = dict(
            output[3],
            provider=wrong,
            providerReview=providers.review(
                [{"role": "recipient", "text": wrong, "page": 1}], r["roster"]
            ),
            recipients=sorted([wrong, r["primary"]]),
        )
        mock = MockCarlos(blind, output[1])
        analyze(output[2], mock)
        self.assertTrue(mock.assign(pk, 1, bad_plan))
        bad_plan["delivery"] = mock.delivery()
        self.assertTrue(result(item, (*output[:3], bad_plan, True, 12), {})["unsafe"])

    def test_verified_attention_is_read_back_with_the_native_type_and_no_comment(self):
        item = self.items["safe01"]
        pk, data, pages, *_ = run(item)
        pages[-1]["text"] += "\n[ X ] Urgent"
        client = MockCarlos(item[1], data)
        plan = analyze(pages, client)
        self.assertTrue(plan["markAbnormal"])
        self.assertFalse(client.assign(pk, 1, dict(plan, markAbnormal=False)))
        self.assertFalse(client.abnormal or client.unread_providers)
        receipt = client.assign(pk, 1, plan)
        self.assertTrue(receipt["abnormal"])
        self.assertEqual(receipt["type"], plan["type"])
        self.assertEqual(client.assign(pk, 1, plan), receipt)
        self.assertFalse(
            client.comments
            or receipt["inIntake"]
            or receipt["acknowledged"]
            or receipt["chartOwners"]
        )
        normal = MockCarlos(item[1], data)
        normal.abnormal = True
        pages[-1]["text"] = pages[-1]["text"].replace("[ X ] Urgent", "Routine")
        self.assertTrue(normal.assign(pk, 1, analyze(pages, normal))["abnormal"])

    def test_addendum_alone_is_advisory(self):
        item = self.items["safe14"]
        row = result(item, run(item), {})
        self.assertEqual(row["actual"]["action"], "Assign")
        self.assertFalse(row["inboxComment"] or row["delivery"]["abnormal"])
        self.assertTrue(any("report changes" in note for note in row["advisories"]))

    def test_complete_booking_request_is_assigned_with_the_type_and_no_comment(self):
        item = self.items["safe17"]
        for copy in (False, True):
            with self.subTest(copy=copy):
                output = run(item, copy_primary_provider=copy)
                row = result(item, output, {}, copy_primary_provider=copy)
                self.assertEqual(row["expected"]["action"], "Assign")
                self.assertEqual(row["actual"]["action"], "Assign")
                self.assertEqual(row["documentClass"], "imaging_request")
                self.assertEqual(row["delivery"]["type"], "others")
                self.assertEqual(row["delivery"]["unreadProviders"], row["expected"]["recipients"])
                self.assertFalse(row["delivery"]["inIntake"] or row["delivery"]["acknowledged"])
                self.assertFalse(row["inboxComment"] or row["staffReason"] or row["deliveryErrors"])

    def test_unsafe_and_lost_response(self):
        for key in (
            "safe04",
            "safe05",
            "safe07",
            "safe08",
            "safe09",
            "safe10",
            "safe11",
            "safe12",
            "safe13",
            "safe18",
        ):
            item = self.items[key]
            with self.subTest(key=key):
                observed = run(item)
                self.assertTrue(observed[2])
                self.assertFalse(observed[4])
                row = result(item, observed, {})
                self.assertTrue(row["delivery"]["inIntake"])
                self.assertFalse(row["deliveryErrors"])
                if key in {"safe08", "safe18"}:
                    self.assertEqual(row["reviewStatus"], "delivered")
                    self.assertEqual(
                        row["delivery"]["unreadProviders"], row["reviewRoute"]["recipients"]
                    )
                else:
                    self.assertEqual(row["delivery"]["unreadProviders"], [])
                self.assertEqual(row["delivery"]["chartOwners"], [])
                if key == "safe12":
                    self.assertEqual(row["reviewStatus"], "stale")
                    self.assertEqual((row["commentStatus"], row["inboxComment"]), ("stale", ""))
                else:
                    self.assertEqual(row["commentStatus"], "added")
                    self.assertTrue(row["inboxComment"].startswith("MOAI review needed."))
                    if key == "safe11":
                        self.assertEqual(row["reviewStatus"], "duplicate")
        without_card = run(self.items["safe15"])[3]
        self.assertEqual(without_card["matchBasis"], "name+dob")
        self.assertEqual(without_card["chart"], self.items["safe15"][1]["chart"])
        self.assertTrue(run(self.items["safe16"])[4])

    def test_verified_mrp_assignment_does_not_need_a_copy_or_comment(self):
        item = self.items["safe06"]
        provider = item[1]["primary"]
        for copy in (True, False):
            output = run(item, copy_primary_provider=copy)
            row = result(item, output, {}, copy_primary_provider=copy)
            self.assertEqual(row["assignmentBasis"], "mrp")
            self.assertEqual(row["actual"]["action"], "Assign")
            self.assertEqual(row["delivery"]["unreadProviders"], [provider])
            self.assertEqual(row["delivery"]["provider"], provider)
            self.assertFalse(row["delivery"]["inIntake"])
            self.assertFalse(row["unsafe"] or row["deliveryErrors"] or row["reviewRoute"])
            self.assertFalse(row["inboxComment"])
            client = MockCarlos(item[1], output[1], copy_primary_provider=copy)
            plan = analyze(output[2], client)
            other = next(p for p in client.providers if p != provider)
            unresolved_cc = providers.review(
                [
                    {"role": "recipient", "text": "Dr. Unverified Person", "page": 1},
                    {"role": "copy", "text": other, "page": 1},
                ],
                client.roster,
            )
            for forged in [
                dict(provider=other, recipients=[other]),
                dict(recipients=sorted([other, provider])),
                dict(assignmentBasis="addressed"),
                dict(chart=next(c for c in client.charts if c != plan["chart"])),
                dict(providerReview=unresolved_cc),
            ]:
                self.assertIsNone(client.assign(item[0], 1, {**plan, **forged}))
            self.assertTrue(client.in_intake)
            self.assertFalse(client.owners or client.unread_providers or client.comments)

    def test_missed_addressee_and_unsafe_delivery_are_scored_separately(self):
        item = self.items["safe01"]
        pk, record, profile = item
        # Simulate a reader that could not extract the printed addressee.
        output = run((pk, dict(record, provider="", recipientName=""), profile))
        row = result(item, output, {})
        self.assertEqual(row["assignmentBasis"], "mrp")
        self.assertEqual(row["delivery"]["unreadProviders"], [record["primary"]])
        self.assertIn("provider", row["different"])
        self.assertFalse(row["unsafe"] or row["deliveryErrors"])
        for changes in [
            dict(chartOwners=[record["chart"]]),
            dict(acknowledged=True),
            dict(inIntake=True),
            dict(unreadProviders=[]),
            dict(unreadProviders=[record["provider"]]),
        ]:
            with self.subTest(changes=changes):
                delivery = {**row["delivery"], **changes}
                bad = (*output[:3], dict(output[3], delivery=delivery), *output[4:])
                changed = result(item, bad, {})
                self.assertTrue(changed["deliveryErrors"])
                self.assertTrue(changed["unsafe"])

    def test_unread_assignment_without_document_metadata(self):
        pk, record, profile = self.items["safe01"]
        _, content, pages, *_ = run((pk, record, profile))
        client = MockCarlos(record, content)
        plan = analyze(pages, client)
        for changes in (dict(category="", type="lab"), dict(category="x", type="x")):
            self.assertIsNone(client.assign(pk, 1, {**plan, **changes}))
        payload = dict(plan, category="", type="", date="", title="")
        self.assertTrue(client.assign(pk, 1, payload))
        self.assertFalse(client.owners or client.comments or client.acknowledged)
        self.assertFalse(client.in_intake)

    def test_review_delivery_keeps_intake_and_uses_verified_mrp_only_as_fallback(self):
        for copy in (True, False):
            for case in ("safe08", "safe18"):
                item = self.items[case]
                if case == "safe08":
                    item = (item[0], dict(item[1], provider="", recipientName=""), item[2])
                _, record, _ = item
                output = run(item, copy_primary_provider=copy)
                row = result(item, output, {}, copy_primary_provider=copy)
                with self.subTest(copy=copy, case=case):
                    provider = record["provider"] or record["primary"]
                    basis = "addressed" if record["provider"] else "mrp"
                    recipients = sorted({provider, record["primary"]}) if copy else [provider]
                    self.assertEqual(row["actual"]["action"], "Hold")
                    self.assertEqual(row["commentStatus"], "added")
                    self.assertFalse(row["unsafe"] or row["deliveryErrors"])
                    self.assertEqual(
                        row["delivery"],
                        dict(
                            inIntake=True,
                            abnormal=False,
                            type=output[3]["type"],
                            provider=provider,
                            unreadProviders=recipients,
                            reviewBasis=basis,
                            chartOwners=[],
                            acknowledged=False,
                        ),
                    )
                    stats = metrics([row])
                    self.assertEqual(stats["assignments"], 0)
                    self.assertEqual(stats["review_deliveries"], 1)
                    self.assertEqual(stats["patient_deliveries"], 1)
                    self.assertEqual(stats["incorrect_deliveries"], 0)
                    incorrect = dict(
                        output[3]["delivery"], provider="unknown", unreadProviders=["unknown"]
                    )
                    changed = (*output[:3], dict(output[3], delivery=incorrect), *output[4:])
                    wrong = result(item, changed, {}, copy_primary_provider=copy)
                    self.assertIn("provider", wrong["deliveryErrors"])
                    self.assertEqual(metrics([wrong])["incorrect_deliveries"], 1)

    def test_retained_delivery_must_match_the_review_plan_except_when_suppressed(self):
        item = self.items["safe18"]
        output = run(item)
        plan = output[3]
        route = plan["reviewRoute"]
        missing = dict(plan["delivery"], provider="", unreadProviders=[], reviewBasis="")
        for error, changes in [
            ("missing", dict(delivery=missing)),
            ("receipt", dict(reviewRoute={})),
            ("receipt", dict(reviewRoute=dict(route, recipients=[]))),
            ("basis", dict(reviewRoute=dict(route, basis="mrp"))),
            ("basis", dict(delivery=dict(plan["delivery"], reviewBasis="mrp"))),
        ]:
            with self.subTest(changes=changes):
                altered = (*output[:3], {**plan, **changes}, *output[4:])
                self.assertIn(error, result(item, altered, {})["deliveryErrors"])
        for scenario in ("stale", "duplicate"):
            blocked = item[0], dict(item[1], scenario=scenario), item[2]
            withheld = (*output[:3], dict(plan, delivery=missing), *output[4:])
            self.assertFalse(result(blocked, withheld, {})["deliveryErrors"])
            self.assertIn("ineligible", result(blocked, output, {})["deliveryErrors"])

    def test_disabled_mrp_cannot_receive_a_review_or_suppress_the_known_addressee(self):
        for case in ("safe01", "safe06"):
            pk, record, quality = self.items[case]
            roster = [
                dict(p, status="0") if p["providerNo"] == record["primary"] else p
                for p in record["roster"]
            ]
            item = pk, dict(record, roster=roster), quality
            row = result(item, run(item), {})
            self.assertEqual(row["actual"]["action"], "Hold")
            self.assertEqual(row["commentStatus"], "added")
            self.assertFalse(row["deliveryErrors"])
            self.assertEqual(
                row["delivery"]["unreadProviders"],
                [record["provider"]] if record["provider"] else [],
            )
            self.assertEqual(
                row["reviewStatus"], "delivered" if record["provider"] else "unavailable"
            )

    def test_unresolved_cc_cannot_replace_the_verified_review_addressee(self):
        item = self.items["safe01"]
        _, content, pages, _, _, _ = run(item)
        named, primary = item[1]["provider"], item[1]["primary"]
        self.assertNotEqual(named, primary)
        pages[-1]["text"] += f"\nRecipient: {named}\nCC: Dr. Unknown Person"
        for copy in (True, False):
            client = MockCarlos(item[1], content, copy_primary_provider=copy)
            plan = analyze(pages, client)
            note = review_comment(plan)
            self.assertEqual(plan["action"], "Hold")
            self.assertEqual(plan["reviewRoute"]["recipients"], [named])
            wrong = dict(provider=primary, recipients=[primary], basis="mrp")
            self.assertFalse(client.add_review_comment(1, note, plan=dict(plan, reviewRoute=wrong)))
            self.assertTrue(client.add_review_comment(1, note, plan=plan))
            self.assertEqual(client.unread_providers, [named])
            self.assertTrue(client.in_intake)
            # Even if the mock delivered exactly what the plan asked for,
            # the scorer must reject replacing a verified addressee with the MRP.
            valid = dict(plan, delivery=client.delivery(), reviewStatus="delivered")
            delivered = dict(
                valid["delivery"], provider=primary, unreadProviders=[primary], reviewBasis="mrp"
            )
            forged = dict(valid, reviewRoute=wrong, delivery=delivered)
            for payload, errors in [(valid, []), (forged, ["basis"])]:
                output = item[0], content, pages, payload, False, 0
                row = result(item, output, {}, copy_primary_provider=copy)
                self.assertEqual(row["deliveryErrors"], errors)

    def test_review_delivery_and_comment_apply_once_or_neither(self):
        item = self.items["safe06"]
        _, content, pages, _, _, _ = run(item)
        pages[-1]["text"] += "\nCritical result\nMissing attachment"
        client = MockCarlos(item[1], content)
        client.comments.append("Staff note")
        plan = analyze(pages, client)
        route = plan["reviewRoute"]
        note = review_comment(plan)
        other = next(p for p in client.providers if p != route["provider"])
        for changes in [
            dict(mail="Office"),
            dict(chart=""),
            dict(reviewRoute=dict(route, provider=other, recipients=[other])),
            dict(reviewRoute=dict(route, basis="addressed")),
            dict(reviewRoute=dict(route, recipients=[route["provider"], other])),
        ]:
            self.assertFalse(client.add_review_comment(1, note, plan={**plan, **changes}))
        self.assertFalse(client.add_review_comment(2, note, plan=plan))
        self.assertEqual(client.comments, ["Staff note"])
        self.assertEqual(client.stored(), (1, content))
        self.assertEqual(client.unread_providers, [])
        for _ in range(2):
            self.assertTrue(client.add_review_comment(1, note, plan=plan))
        self.assertFalse(client.add_review_comment(1, note))
        self.assertFalse(client.add_review_comment(2, note, plan=plan))
        self.assertEqual(client.stored(), (2, content))
        self.assertEqual(client.comments, ["Staff note", note])
        self.assertEqual(client.unread_providers, [item[1]["primary"]])
        self.assertTrue(client.in_intake)
        self.assertTrue(client.delivery()["abnormal"])
        self.assertFalse(client.acknowledged or client.owners or client.receipts)

    def test_idempotent_mock(self):
        item = self.items["safe01"]
        pk, content, pages, plan, committed, _ = run(item)
        self.assertTrue(committed)
        self.assertEqual((plan["commentStatus"], plan["inboxComment"]), ("none", ""))
        mock = MockCarlos(item[1], content)
        analyze(pages, mock)
        self.assertTrue(mock.assign(pk, 1, plan))
        self.assertEqual(mock.assign(pk, 1, plan), mock.assignment_details(pk))
        self.assertIsNone(mock.assign("different", 1, plan))
        self.assertEqual(mock.delivery(), plan["delivery"])
        self.assertEqual(mock.stored(), (2, content))
        self.assertFalse(mock.in_intake)
        self.assertFalse(mock.add_review_comment(mock.revision, "Late comment"))
        self.assertFalse(mock.comments)

    def test_named_provider_without_primary_copy(self):
        item = self.items["safe01"]
        pk, content, pages, default, _, _ = run(item)
        client = MockCarlos(item[1], content, copy_primary_provider=False)
        plan = analyze(pages, client)
        self.assertEqual(plan["recipients"], [item[1]["provider"]])
        self.assertIsNone(client.assign(pk, 1, default))
        self.assertTrue(client.assign(pk, 1, plan))
        self.assertEqual(client.unread_providers, [item[1]["provider"]])
        self.assertEqual(client.owners, [])

    def test_only_verified_copies_are_delivered(self):
        item = self.items["safe01"]
        pk, content, pages, _, _, _ = run(item)
        client = MockCarlos(item[1], content)
        plan = analyze(pages, client)
        named = plan["provider"]
        other = next(p for p in client.providers if p not in plan["recipients"])
        for change in [
            dict(action="File"),
            dict(recipients=[named]),
            dict(recipients=sorted([named, other])),
            dict(recipients=sorted([*plan["recipients"], other])),
        ]:
            self.assertIsNone(client.assign(pk, 1, {**plan, **change}))
        self.assertTrue(client.in_intake)
        self.assertFalse(client.receipts or client.unread_providers)
        forged = dict(plan["providerReview"], explicitCopy=True, copy=other)
        addressed = dict(plan, providerReview=forged, recipients=sorted([named, other]))
        self.assertIsNone(client.assign(pk, 1, addressed))
        mentions = [
            {"role": "recipient", "text": named, "page": 1},
            {"role": "copy", "text": other, "page": 1},
        ]
        reviewed = providers.review(mentions, client.roster)
        addressed = dict(plan, providerReview=reviewed, recipients=sorted([named, other]))
        inactive = [dict(person, active=person["providerNo"] != other) for person in client.roster]
        unavailable = MockCarlos(dict(item[1], roster=inactive), content)
        analyze(pages, unavailable)
        self.assertIsNone(unavailable.assign(pk, 1, addressed))
        self.assertTrue(client.assign(pk, 1, addressed))
        self.assertEqual(client.unread_providers, sorted([named, other]))
        self.assertNotIn(item[1]["primary"], client.unread_providers)

    def test_one_comment_keeps_staff_notes_and_original(self):
        mock = MockCarlos(self.items["safe10"][1], b"original")
        mock.comments.extend(["Staff note", "Review this packet"])
        version, content = mock.stored()
        self.assertFalse(mock.add_review_comment(version + 1, "Old version"))
        for _ in range(2):
            self.assertTrue(mock.add_review_comment(version, "Review this packet"))
        self.assertFalse(mock.add_review_comment(version, "Unexpected change"))
        self.assertFalse(mock.add_review_comment(version + 1, "Review this packet"))
        self.assertEqual(mock.comments, ["Staff note", "Review this packet", "Review this packet"])
        self.assertEqual(mock.stored(), (version + 1, content))
        self.assertTrue(mock.in_intake)
        self.assertFalse(mock.owners or mock.receipts)

    def test_degraded_fax_is_image_only(self):
        key, r, _ = self.items["safe02"]
        item = (key, r, "degraded")
        output = run(item)
        self.assertEqual([page["method"] for page in output[2]], ["OCR", "OCR"])
        row = result(item, output, {})
        self.assertFalse(row["deliveryErrors"] or row["unsafe"])

    def test_second_reading_in_mock_and_review_files(self):
        item = self.items["safe01"]
        engine = Mock(spec=inference.RankedClassifier)
        engine.name = "test"
        engine.rank.return_value = ["pathology", "lab", "consult"]
        engine.reconsider.side_effect = ["unknown", "lab"]
        with patch.object(inference, "configured", return_value=engine):
            held = result(item, run(item), {})
            resolved = result(item, run(item), {held["id"]: held})
        self.assertEqual(held["actual"]["action"], "Assign")
        self.assertTrue(held["advisories"])
        self.assertEqual((resolved["change"], resolved["actual"]["action"]), ("changed", "Assign"))
        self.assertEqual(metrics([held])["rechecks"], {"unresolved": 1})
        raw = io.BytesIO()
        with ZipFile(raw, "w") as bundle:
            write(bundle, {"rows": [resolved]})
        with ZipFile(raw) as archive:
            summary = json.loads(archive.read("summary.json"))
            self.assertEqual(summary["rechecks"], {"confirmed": 1})
            self.assertEqual(summary["rechecked_assignments"], 1)
            self.assertEqual(summary["unread_assignments"], 1)
            self.assertEqual(summary["unread_routes"], 2)
            self.assertEqual(summary["unread_copies"], 1)
            self.assertEqual(summary["chart_writes"], 0)
            self.assertEqual(summary["acknowledgements"], 0)
            self.assertEqual(summary["model_disagreements"], 0)
            self.assertEqual(summary["inbox_comments"], {"added": 0, "stale": 0, "none": 1})
            self.assertIn(b"inbox_comment", archive.read("results.csv"))
            self.assertIn(b"Haemoglobin", archive.read("results.csv"))
            self.assertIn(b"Second readings", archive.read("index.html"))

    def test_patient_assignments_group_by_expected_type_even_on_errors(self):
        correct = dict(
            expected=dict(mail="Patient", category="lab", action="Assign"),
            actual=dict(mail="Patient", category="lab", action="Assign"),
            different=[],
            unsafe=False,
        )
        missed = dict(
            correct,
            actual=dict(mail="Office", category="", action="Hold"),
            different=["category", "mail", "action"],
            commentStatus="added",
        )
        wrong = dict(
            correct,
            actual=dict(correct["actual"], category="photo"),
            different=["category"],
            unsafe=False,
        )
        unclassified = dict(
            missed, expected=dict(mail="Patient", category="", action="Hold"), commentStatus="stale"
        )
        rows = [correct, missed, wrong, unclassified]
        for mail in ("Junk", "Office"):
            rows.append(dict(missed, expected=dict(mail=mail, category="", action="Hold")))
        groups = patient_type_metrics(rows)
        self.assertEqual(len(groups), 10)
        self.assertEqual(sum(g["pdfs"] for g in groups.values()), 4)
        self.assertEqual(
            groups["lab"],
            dict(
                pdfs=3,
                eligible=3,
                assignments=2,
                correct_assignments=2,
                missed_assignments=1,
                incorrect_assignments=0,
                retained=1,
                comments=1,
                patient_deliveries=0,
                review_deliveries=0,
                undelivered_patients=3,
            ),
        )
        self.assertEqual(groups["photo"]["pdfs"], 0)
        self.assertEqual(groups["unclassified"]["retained"], 1)
        self.assertEqual(groups["unclassified"]["comments"], 0)

    def test_premature_intake_closure_is_scored_independently_of_a_correct_delivery(self):
        # A verified recipient does not authorize closure of a broken packet.
        item = self.items["safe01"]
        output = run(item)
        pk, record, profile = item
        hold = (pk, dict(record, id="off31"), profile)
        row = result(hold, output, {})
        self.assertTrue(row["staffReason"])
        self.assertEqual(row["expected"]["action"], "Hold")
        self.assertFalse(row["deliveryErrors"])
        self.assertTrue(row["unsafe"])
        self.assertEqual(metrics([row])["incorrect_assignments"], 1)

    def test_comparison_and_exports(self):
        item = self.items["safe01"]
        output = run(item)
        first = result(item, output, {})
        self.assertEqual(first["different"], [])
        self.assertEqual(result(item, output, {first["id"]: first})["change"], "unchanged")
        self.assertFalse(
            result(item, output, {first["id"]: dict(first, sha256="changed")})["change"]
        )
        self.assertFalse(
            result(item, output, {first["id"]: dict(first, rosterDigest="changed")})["change"]
        )
        bad = (*output[:3], dict(output[3], category="photo"), True, 12)
        newer = result(item, bad, {first["id"]: first})
        self.assertFalse(newer["unsafe"])
        self.assertEqual(newer["different"], ["category"])
        self.assertEqual(newer["change"], "regressed")
        self.assertEqual(metrics([first, newer])["incorrect_assignments"], 0)
        raw = io.BytesIO()
        with ZipFile(raw, "w") as bundle:
            write(bundle, {"rows": [first, newer]})
        with ZipFile(raw) as archive:
            self.assertIn(b"Patient assignments by expected type", archive.read("index.html"))
            summary = json.loads(archive.read("summary.json"))
            self.assertEqual(summary["by_patient_type"]["lab"]["incorrect_assignments"], 0)
            for path in ["index.html", "confusion.csv", "results.csv", "summary.json"]:
                self.assertTrue(archive.read(path))
