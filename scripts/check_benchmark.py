# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Check the files, scores and interactive dashboard of one extracted benchmark."""

import csv
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path(sys.argv[1]).resolve()
result = json.loads((root / "results.json").read_text())
summary = json.loads((root / "summary.json").read_text())
rows = result["rows"]
# Keep verification of pre-assignment and earlier inbox reports reproducible.
provider_follow_up = result["version"] == "ca-fax-8"
mapped_types = provider_follow_up or result["version"] == "ca-fax-7"
independent_assignment = mapped_types or result["version"] == "ca-fax-6"
retained_delivery = independent_assignment or result["version"] == "ca-fax-5"
assignment = retained_delivery or result["version"] == "ca-fax-4"
success, metric = ("Assign", "assignments") if assignment else ("File", "filings")
if assignment:
    assert summary["chart_writes"] == summary["acknowledgements"] == 0
    assert summary["unread_assignments"] == summary["assignments"]
    assert summary["unread_routes"] == sum(len(r["delivery"]["unreadProviders"]) for r in rows)
    delivered = sum(bool(r["delivery"]["unreadProviders"]) for r in rows)
    assert summary["unread_routes"] == delivered + summary["unread_copies"]
    if retained_delivery:
        assert summary["review_status"] == Counter(r["reviewStatus"] for r in rows)
        assert summary["patient_pdfs"] == sum(r["expected"]["mail"] == "Patient" for r in rows)
        assert summary["incorrect_deliveries"] == sum(bool(r["deliveryErrors"]) for r in rows)
        assert summary["patient_deliveries"] == delivered - summary["incorrect_deliveries"]
        assert summary["review_deliveries"] == sum(
            bool(r["delivery"]["unreadProviders"])
            and r["delivery"]["inIntake"]
            and not r["deliveryErrors"]
            for r in rows
        )
        assert summary["undelivered_patients"] == sum(
            r["expected"]["mail"] == "Patient" and not r["delivery"]["unreadProviders"]
            for r in rows
        )
        review_mrp = sum(
            r["delivery"]["reviewBasis"] == "mrp" and not r["deliveryErrors"] for r in rows
        )
        assigned_mrp = sum(
            r.get("assignmentBasis") == "mrp" and not r["deliveryErrors"] for r in rows
        )
        assert summary["delivery_basis"]["mrp"] == assigned_mrp + review_mrp
        if independent_assignment:
            assert summary["mrp_instead_of_addressee"] == sum(
                bool(r["expectedProvider"])
                and r["delivery"]["provider"] != r["expectedProvider"]
                and "mrp" in (r["assignmentBasis"], r["delivery"]["reviewBasis"])
                and not r["deliveryErrors"]
                for r in rows
            )
            assert summary["assignment_basis"]["mrp"] == assigned_mrp
            assert summary["review_basis"]["mrp"] == review_mrp
            assert sum(summary["review_basis"].values()) == summary["review_deliveries"]
            assert sum(summary["assignment_basis"].values()) == (
                summary["patient_deliveries"] - summary["review_deliveries"]
            )
assert len(rows) == summary["pdfs"] == len({r["id"] for r in rows})
assert len({r["source"] for r in rows}) == summary["cases"]
assert summary["decoder_errors"] == 0
if provider_follow_up:
    intake_groups = {}
    for row in rows:
        status = row["reviewStatus"]
        if status == "stale":
            group = "unchecked"
        elif row["actual"]["action"] == "Assign":
            group = "assign"
        elif status == "delivered":
            group = "review"
        else:
            group = "staff" if row["actual"]["mail"] == "Patient" else "mail"
        intake_groups[row["id"]] = group
        if group in ("review", "staff"):
            assert row["holds"] and row["inboxComment"]
    assert Counter(intake_groups.values()) == Counter(summary["intake_groups"])
    assert summary["eligible_retained_after_delivery"] == sum(
        r["expected"]["action"] == "Assign" and r["reviewStatus"] == "delivered" for r in rows
    )

if mapped_types:
    labelled = [r for r in rows if r["expectedClass"]]
    assert len(labelled) == summary["class_expected"]
    assert summary["class_correct"] == sum(
        r["expectedClass"] == r["documentClass"] for r in labelled
    )
    assert summary["attention_expected"] == sum(bool(r["expectedAttention"]) for r in rows)
    assert summary["attention_detected"] == sum(bool(r["attention"]) for r in rows)
    assert summary["attention_differences"] == sum(
        r["attention"] != r["expectedAttention"] for r in rows
    )
    assert summary["abnormal_flags"] == sum(r["delivery"]["abnormal"] for r in rows)
    assert summary["abnormal_differences"] == sum(
        r["delivery"]["abnormal"]
        != bool(r["expectedAttention"] and r["delivery"]["unreadProviders"])
        for r in rows
    )
    for r in rows:
        receipt = r["delivery"]
        assert receipt["abnormal"] is bool(r["attention"] and receipt["unreadProviders"])
        assert receipt["type"] == (r["actual"]["category"] if receipt["unreadProviders"] else "")

if independent_assignment:
    assigned = [r for r in rows if r["actual"]["action"] == "Assign"]
    assert summary["incorrect_assignments"] == sum(r["unsafe"] for r in assigned)
    assert summary["correct_assignments"] == sum(not r["unsafe"] for r in assigned)
    assert summary["assigned_with_advisories"] == sum(bool(r["advisories"]) for r in assigned)
    assert summary["assigned_metadata_differences"] == sum(
        any(r["actual"][k] != r["expected"][k] for k in ("category", "date")) for r in assigned
    )
    for k in ("category", "date"):
        labelled = [r for r in rows if r["expected"][k]]
        assert summary[k + "_present"] == len(labelled)
        assert summary[k + "_present_matches"] == sum(
            r["actual"][k] == r["expected"][k] for r in labelled
        )
else:
    assert summary[f"incorrect_{metric}"] == sum(
        bool(r["different"] and r["actual"]["action"] == success) for r in rows
    )
for row in rows:
    if assignment:
        delivered = row["actual"]["action"] == "Assign"
        route = row["delivery"]
        assert route["chartOwners"] == [] and route["acknowledged"] is False
        assert route["inIntake"] is not delivered
        if independent_assignment:
            assert bool(row["assignmentBasis"]) == delivered
        if delivered:
            assert row["commentStatus"] == "none" and not row["inboxComment"]
            assert route["provider"] == row["actual"]["provider"]
            assert route["provider"] in route["unreadProviders"]
            assert 1 <= len(route["unreadProviders"]) <= 2
            assert sorted(set(route["unreadProviders"])) == row["actual"]["recipients"]
            if independent_assignment:
                assert not row["holds"] and not row["reviewRoute"] and not route["reviewBasis"]
                assert row["unsafe"] == bool(
                    row["deliveryErrors"] or row["expected"]["action"] != "Assign"
                )
                if row["assignmentBasis"] == "mrp":
                    assert route["unreadProviders"] == [route["provider"]]
                    assert not row["providerReview"]["selected"]
                else:
                    assert row["assignmentBasis"] == "addressed"
                    assert route["provider"] == row["providerReview"]["selected"]
        elif retained_delivery and route["unreadProviders"]:
            assert row["reviewStatus"] == "delivered" and row["commentStatus"] == "added"
            assert row["reviewRoute"]["provider"] == route["provider"]
            assert row["reviewRoute"]["recipients"] == route["unreadProviders"]
            assert route["provider"] in route["unreadProviders"]
            if route["reviewBasis"] == "mrp":
                assert route["unreadProviders"] == [route["provider"]]
                assert not row["providerReview"]["selected"] and not row["providerReview"].get(
                    "reviewOnly"
                )
            else:
                assert route["reviewBasis"] == "addressed"
                review = row["providerReview"]
                assert (review["selected"] or review.get("reviewOnly")) == route["provider"]
        else:
            assert not route["provider"] and not route["unreadProviders"]
    document = (root / "cases" / (row["id"] + ".pdf")).read_bytes()
    assert document.startswith(b"%PDF-")
    assert hashlib.sha256(document).hexdigest() == row["sha256"]
    pages = json.loads((root / "text" / (row["id"] + ".json")).read_text())
    assert len(pages) == row["pages"] and pages
    expected = "Text" if row["profile"] == "native" else "OCR"
    assert all(p["method"] == expected for p in pages), row["id"]
    analysis = row.get("analysis", {})
    if ranking := analysis.get("ranked"):
        assert 1 <= len(ranking) <= 3 and len(ranking) == len(set(ranking))
        assert ranking[0] == analysis["purpose"]
    if review := analysis.get("recheck"):
        assert row["basis"] == "structure" and row["actual"]["category"] in ranking[1:]
        assert 1 <= review["page"] <= len(pages) and review["page"] in analysis["pages"]
        assert review["quote"] and review["quote"] in pages[review["page"] - 1]["text"]
        if review["status"] == "confirmed":
            assert review["purpose"] == row["actual"]["category"]
        elif independent_assignment:
            assert "Classifier and report evidence disagree" in row["advisories"] + row["holds"]
        else:
            assert row["actual"]["action"] == "Hold"
            assert "Classifier and report evidence disagree" in row["holds"]

identity = summary.get("identity")
if any("identity" in r for r in rows):
    assert identity and identity["pdfs"] == len(rows)
    fields = ("name", "hin", "version", "dob")
    regions = identity["by_region"]
    assert set(regions) == {"ON", "BC", "other"}
    groups = {key: [] for key in regions}
    with (root / "results.csv").open(newline="") as stream:
        for row, record in zip(rows, csv.DictReader(stream), strict=True):
            groups.get(row["province"], groups["other"]).append(row)
            evidence = row["identity"]
            assert row["id"] == record["id"]
            assert record["identity_status"] == evidence["status"]
            assert json.loads(record["review_charts"]) == row.get("reviewCharts", [])
            errors = [k for k in fields if evidence["actual"][k] != evidence["expected"][k]]
            assert record["identity_differences"] == ", ".join(errors)
            for side in ("actual", "expected"):
                for key in fields:
                    value = evidence[side][key]
                    safe = "'" + value if value.startswith(("+", "-", "=", "@")) else value
                    assert record[f"identity_{key}_{side}"] == safe
    for subset, stats in [(rows, identity), *((groups[k], regions[k]) for k in regions)]:
        assert stats["pdfs"] == len(subset)
        assert stats["status"] == Counter(r["identity"]["status"] for r in subset)
        for key in fields:
            values = [
                (r["identity"]["expected"][key], r["identity"]["actual"][key]) for r in subset
            ]
            field = stats["fields"][key]
            assert field["correct"] == sum(bool(e) and e == a for e, a in values)
            assert field["missed"] == sum(bool(e) and not a for e, a in values)
            assert field["expected"] == sum(bool(e) for e, _ in values)
            assert field["wrong"] == field["expected"] - field["correct"] - field["missed"]
            assert field["false_positives"] == sum(not e and bool(a) for e, a in values)
        charts = stats["chart"]
        assert charts["expected"] == sum(bool(r["expected"]["chart"]) for r in subset)
        assert charts["confirmed"] == sum(
            bool(r["expected"]["chart"]) and "chart" not in r["different"] for r in subset
        )
        assert charts["wrong"] == sum(
            bool(r["actual"]["chart"]) and "chart" in r["different"] for r in subset
        )
        assert charts["missed"] == sum(
            not r["actual"]["chart"] and "chart" in r["different"] for r in subset
        )
        assert charts["wrong_without_target"] == sum(
            not r["expected"]["chart"] and "chart" in r["different"] for r in subset
        )

providers = summary.get("providers")
if any("rosterSize" in row for row in rows):
    assert providers and providers["pdfs"] == len(rows)
    counts = Counter()
    sizes = Counter(str(row["rosterSize"]) for row in rows)
    assert sizes == {k: v["pdfs"] for k, v in providers["by_roster_size"].items()}
    with (root / "results.csv").open(newline="") as stream:
        for row, record in zip(rows, csv.DictReader(stream), strict=True):
            assert record["id"] == row["id"] and 15 <= row["rosterSize"] <= 100
            review = row["providerReview"]
            target, selected = row["expectedProvider"], review.get("selected", "")
            known = row.get("expectedCandidate", target)
            assert not target or known == target
            candidates = review.get("candidates", [])
            ids = [c["providerNo"] for c in candidates]
            assert len(set(ids)) == len(ids)
            assert all(0 <= c["score"] <= 100 and c["name"] and c["method"] for c in candidates)
            assert all(1 <= m["page"] <= row["pages"] for m in review.get("mentions", []))
            if selected:
                assert review["status"] == "exact" and selected in ids
            assert record["provider_selected"] == selected
            assert record["provider_expected"] == target
            if "routingChecks" in row:
                checks = row["routingChecks"]
                assert all(1 <= c["page"] <= row["pages"] and c["method"] for c in checks)
                assert record["routing_checks"] == ", ".join(
                    f"{c['field']} (p. {c['page']})" for c in checks
                )
            if independent_assignment:
                if mapped_types:
                    if provider_follow_up:
                        assert record["intake_group"] == intake_groups[row["id"]]
                    assert record["document_class"] == row["documentClass"]
                    assert record["attention_detected"] == row["attention"]
                    assert record["delivered_type"] == row["delivery"]["type"]
                    assert record["abnormal"] == str(row["delivery"]["abnormal"])
                assert record["assignment_basis"] == row["assignmentBasis"]
                assert record["expected_staff_reason"] == row["staffReason"]
                assert record["advisories"] == " / ".join(row["advisories"])
                assert record["metadata_differences"] == ", ".join(
                    k for k in ("category", "date") if k in row["different"]
                )
            assert record["candidate_expected"] == known
            assert json.loads(record["provider_candidates"]) == candidates
            assert record["provider_rank"] == (str(ids.index(known) + 1) if known in ids else "")
            counts["expected"] += bool(target)
            counts["confirmed"] += bool(selected) and selected == target
            counts["unresolved"] += bool(target) and not selected
            counts["wrong"] += bool(selected) and selected != target
            counts["wrong_without_target"] += bool(selected) and not target
            counts["rankable"] += bool(known)
            counts["ranked"] += bool(known) and known in ids
            counts["first"] += bool(known) and ids[:1] == [known]
            counts["review_only"] += bool(known) and not target
            counts["review_ranked"] += bool(known) and not target and known in ids
            counts["review_first"] += bool(known) and not target and ids[:1] == [known]
    for key, count in counts.items():
        assert providers[key] == count == sum(s[key] for s in providers["by_roster_size"].values())

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get("CHROMIUM"), args=["--disable-dev-shm-usage"]
    )
    page = browser.new_page(viewport={"width": 1380, "height": 920})
    problems = []
    page.on("pageerror", lambda exc: problems.append(str(exc)))
    page.on(
        "request",
        lambda r: problems.append("Network access") if not r.url.startswith("file:") else None,
    )
    page.set_content((root / "index.html").read_text())
    page.wait_for_selector("#cards article")
    if "appVersion" in result:
        assert result["appVersion"].replace("-", " ") in page.locator("#version").inner_text()
    if assignment:
        delivery = page.locator("#delivery").inner_text()
        if retained_delivery:
            assert f"{summary['assignments']} completed assignments" in delivery
            if independent_assignment:
                assert (
                    f"{summary['review_deliveries']} retained for staff with unread delivery"
                    in delivery
                )
                page.select_option("#unread", "different-mrp")
                assert page.locator("#found").inner_text() == (
                    f"{summary['mrp_instead_of_addressee']} of {len(rows)} PDFs"
                )
                for basis, outcome in (("assignment", "assigned"), ("review", "review")):
                    total = summary[basis + "_basis"]["mrp"]
                    page.select_option("#unread", outcome + "-mrp")
                    assert page.locator("#found").inner_text() == f"{total} of {len(rows)} PDFs"
            else:
                assert (
                    f"{summary['review_deliveries']} retained and delivered for review" in delivery
                )
            for option, total in [
                ("review", summary["review_deliveries"]),
                ("undelivered", summary["undelivered_patients"]),
                ("misdelivered", summary["incorrect_deliveries"]),
                ("mrp", summary["delivery_basis"]["mrp"]),
            ]:
                page.select_option("#unread", option)
                assert page.locator("#found").inner_text() == f"{total} of {len(rows)} PDFs"
            page.click("#reset")
        else:
            assert f"{summary['assignments']} unread assignments" in delivery
        assert f"{summary['unread_copies']} unread copies" in delivery
        assert "0 chart writes" in delivery and "0 acknowledgements" in delivery
    if groups_by_type := summary.get("by_patient_type"):
        assert page.locator("#patientFilings tr").count() == len(groups_by_type)
        for key, totals in groups_by_type.items():
            group = [
                row
                for row in rows
                if row["expected"]["mail"] == "Patient"
                and (row["expected"]["category"] or "unclassified") == key
            ]
            assert len(group) == totals["pdfs"]
            assert totals["eligible"] == sum(r["expected"]["action"] == success for r in group)
            assert totals[metric] == sum(r["actual"]["action"] == success for r in group)
            assert totals["comments"] == sum(r.get("commentStatus") == "added" for r in group)
            page.select_option("#patientType", key)
            assert page.locator("#found").inner_text() == f"{len(group)} of {len(rows)} PDFs"
        page.click("#reset")
    if "inbox_comments" in summary:
        counts = summary["inbox_comments"]
        assert Counter(counts) == Counter(r["commentStatus"] for r in rows)
        assert counts["none"] == summary[metric]
        for row in rows:
            assert bool(row["inboxComment"]) == (row["commentStatus"] == "added")
            assert (row["commentStatus"] == "none") == (row["actual"]["action"] == success)
        page.fill("#find", "MOAI review needed")
        assert page.locator("#found").inner_text() == f"{counts['added']} of {len(rows)} PDFs"
        if counts["added"]:
            page.locator("details summary").first.click()
            assert "Comment added" in page.locator("details[open]").first.inner_text()
        page.click("#reset")
    for field in ["category", "profile", "group", "province", "language", "mail"]:
        page.select_option("#group", field)
        assert page.locator("#groups tr").count()
    for option, expected in [
        ("unsafe", summary[f"incorrect_{metric}"]),
        ("false", summary["junk_false_positives"]),
        ("junk", summary["junk_expected"] - summary["junk_found"]),
        ("miss", summary[f"missed_{metric}"]),
        ("exact", summary["exact"]),
        ("diff", summary["pdfs"] - summary["exact"]),
    ]:
        page.select_option("#issue", option)
        assert page.locator("#found").inner_text() == f"{expected} of {len(rows)} PDFs"
    if "model_status" in summary:
        assert sum(summary["model_status"].values()) == len(rows)
        filters = [
            ("triage", summary["model_status"].get("skipped", 0)),
            ("disagree", summary["model_disagreements"]),
        ]
        if "routing_check_pdfs" in summary:
            assert summary["routing_check_pdfs"] == sum(bool(r["routingChecks"]) for r in rows)
            filters.append(("routingChecks", summary["routing_check_pdfs"]))
        if provider_follow_up:
            totals = summary["intake_groups"]
            exceptions = totals["review"] + totals["staff"]
            assert f"{exceptions} patient exceptions" in page.locator("#intake").inner_text()
            filters.extend(
                [
                    ("exception", exceptions),
                    ("mail", totals["mail"]),
                    ("extra", summary["eligible_retained_after_delivery"]),
                ]
            )
        if mapped_types:
            filters.extend(
                [
                    ("attention", summary["attention_detected"]),
                    ("abnormal", summary["abnormal_flags"]),
                    ("mapped", summary["mapped_to_others"]),
                    ("classDiff", summary["class_expected"] - summary["class_correct"]),
                    (
                        "flagDiff",
                        sum(
                            bool({"attention", "abnormal"}.intersection(r["different"]))
                            for r in rows
                        ),
                    ),
                ]
            )
        if independent_assignment:
            filters.extend(
                [
                    ("advised", summary["assigned_with_advisories"]),
                    ("metadata", summary["assigned_metadata_differences"]),
                ]
            )
        if "rechecks" in summary:
            filters.extend(
                [
                    ("recheck", sum(summary["rechecks"].values())),
                    ("confirmed", summary["rechecks"].get("confirmed", 0)),
                ]
            )
        for key, total in filters:
            page.select_option("#issue", key)
            assert page.locator("#found").inner_text() == f"{total} of {len(rows)} PDFs"
            if total:
                page.locator("details summary").first.click()
                assert "Local inference" in page.locator("details[open]").first.inner_text()
                if key in ("recheck", "confirmed"):
                    assert "Second reading" in page.locator("details[open]").first.inner_text()
                if key == "routingChecks":
                    detail = page.locator("details[open]").first.inner_text()
                    assert "Page and recipient OCR checks" in detail
                    example = next(r for r in rows if r["routingChecks"])
                    for check in example["routingChecks"]:
                        assert (
                            f"Page {check['page']} · {check['field']} · {check['text']}" in detail
                        )
                if key == "advised":
                    assert "Advisories" in page.locator("details[open]").first.inner_text()
    page.click("#reset")
    if mapped_types:
        for kind, total in Counter(r["documentClass"] for r in rows if r["documentClass"]).items():
            page.select_option("#documentClass", kind)
            assert page.locator("#found").inner_text() == f"{total} of {len(rows)} PDFs"
        page.click("#reset")
    if identity:
        assert page.locator("#regions tr").count() == len(regions) + 1
        for key, stats in regions.items():
            page.select_option("#region", key)
            assert page.locator("#found").inner_text() == f"{stats['pdfs']} of {len(rows)} PDFs"
        page.click("#reset")
        for key, total in [
            ("missed", identity["chart"]["missed"]),
            ("wrong", identity["chart"]["wrong"]),
            ("review", sum(bool(r.get("reviewCharts")) for r in rows)),
            ("conflict", identity["status"].get("conflict", 0)),
            ("any", sum(r["identity"]["expected"] != r["identity"]["actual"] for r in rows)),
            (
                "unexpected",
                sum(
                    any(
                        not r["identity"]["expected"][k] and r["identity"]["actual"][k]
                        for k in fields
                    )
                    for r in rows
                ),
            ),
            *(
                (k, v["expected"] - v["correct"] + v["false_positives"])
                for k, v in identity["fields"].items()
            ),
        ]:
            page.select_option("#identity", key)
            assert page.locator("#found").inner_text() == f"{total} of {len(rows)} PDFs"
        page.click("#reset")
        example = next((r for r in rows if r.get("reviewCharts")), rows[0])
        page.fill("#find", example["id"])
        page.locator("details summary").first.click()
        body = page.locator("details[open]").first.inner_text()
        assert "Patient identity" in body
        for value in [*example["identity"]["expected"].values(), *example.get("reviewCharts", [])]:
            assert value in body
        page.click("#reset")
    if providers:
        assert page.locator("#rosters tr").count() == len(sizes) + 1
        for size, total in sizes.items():
            page.select_option("#size", size)
            assert page.locator("#found").inner_text() == f"{total} of {len(rows)} PDFs"
        page.click("#reset")
        uncertain = sum(
            providers["status"].get(s, 0)
            for s in ("suggested", "conflict", "unmatched", "ambiguous")
        )
        for key, total in [
            ("confirmed", providers["confirmed"]),
            ("wrong", providers["wrong"]),
            ("unresolved", providers["unresolved"]),
            ("uncertain", uncertain),
            ("review", providers["review_only"]),
        ]:
            page.select_option("#routing", key)
            assert page.locator("#found").inner_text() == f"{total} of {len(rows)} PDFs"
        page.click("#reset")
        example = next((r for r in rows if r["providerReview"].get("candidates")), None)
        if example:
            page.fill("#find", example["id"])
            page.locator("details summary").first.click()
            detail = page.locator("details[open]").first.inner_text()
            assert example["recipientName"] in detail
            for c in example["providerReview"]["candidates"]:
                assert c["name"] in detail and c["method"] in detail
            page.click("#reset")
    page.fill("#find", "safe10")
    page.locator("details summary").first.click()
    assert page.locator("details[open]").first.is_visible()
    assert page.locator("details[open] a").first.get_attribute("href").startswith("text/safe10-")
    page.click("#reset")
    if len(rows) > 25:
        page.click("#next")
        assert page.locator("#page").inner_text().startswith("2 of")
    for width in [360, 768, 1440]:
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    assert not problems, problems
    browser.close()
print(
    "Verified all PDFs, SHA-256 digests, extraction methods, case totals, filters, evidence links and responsive dashboard."
)
