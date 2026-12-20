# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Standalone review report. No remote resources, spreadsheet macros or patient data."""

import csv
import io
import json
import statistics
from collections import Counter
from pathlib import Path

from moai.evaluation import CATEGORIES

FIELDS = ("category", "mail", "date", "chart", "provider", "recipients", "action")
IDENTITY_FIELDS = ("name", "hin", "version", "dob")


def identity_metrics(rows):
    """Score printed identity evidence independently of the chart decision."""
    fields = {}
    for field in IDENTITY_FIELDS:
        pairs = [(r["identity"]["expected"][field], r["identity"]["actual"][field]) for r in rows]
        printed = [(e, a) for e, a in pairs if e]
        fields[field] = dict(
            expected=len(printed),
            correct=sum(e == a for e, a in printed),
            missed=sum(not a for _, a in printed),
            wrong=sum(bool(a) and a != e for e, a in printed),
            false_positives=sum(bool(a) and not e for e, a in pairs),
        )
    charts = [(r["expected"]["chart"], r["actual"]["chart"]) for r in rows]
    return dict(
        pdfs=len(rows),
        fields=fields,
        status=dict(Counter(r["identity"]["status"] for r in rows)),
        chart=dict(
            expected=sum(bool(e) for e, _ in charts),
            confirmed=sum(bool(e) and e == a for e, a in charts),
            missed=sum(bool(e) and not a for e, a in charts),
            wrong=sum(bool(a) and a != e for e, a in charts),
            wrong_without_target=sum(bool(a) and not e for e, a in charts),
        ),
    )


def provider_outcome(row):
    """Score the explicit addressee independently of the patient's usual provider."""
    target = row["expectedProvider"]
    selected = row["providerReview"].get("selected")
    if selected:
        return "confirmed" if selected == target else "wrong"
    return "unresolved" if target else "none"


def provider_rank(row):
    target = row.get("expectedCandidate", row["expectedProvider"])
    candidates = row["providerReview"].get("candidates", [])
    return next(
        (i for i, c in enumerate(candidates, 1) if target and c["providerNo"] == target), None
    )


def provider_metrics(rows):
    outcomes = Counter(provider_outcome(r) for r in rows)
    ranks = [provider_rank(r) for r in rows]
    # The intended physician can be known to the test even when the printed
    # name is too weak to authorize a route (e.g. a unique initial).
    review_ranks = [
        rank
        for r, rank in zip(rows, ranks, strict=True)
        if r.get("expectedCandidate") and not r["expectedProvider"]
    ]
    expected = sum(bool(r["expectedProvider"]) for r in rows)
    return dict(
        pdfs=len(rows),
        expected=expected,
        confirmed=outcomes["confirmed"],
        wrong=outcomes["wrong"],
        wrong_without_target=sum(
            not r["expectedProvider"] and bool(r["providerReview"].get("selected")) for r in rows
        ),
        unresolved=outcomes["unresolved"],
        rankable=expected + len(review_ranks),
        ranked=sum(rank is not None for rank in ranks),
        first=ranks.count(1),
        review_only=len(review_ranks),
        review_ranked=sum(rank is not None for rank in review_ranks),
        review_first=review_ranks.count(1),
        status=dict(Counter(r["providerReview"].get("status", "skipped") for r in rows)),
    )


def assignment_metrics(rows):
    """Score safe completion separately from type, date and addressee recognition."""
    assigned = [r for r in rows if r["actual"]["action"] == "Assign"]
    return dict(
        pdfs=len(rows),
        eligible=sum(r["expected"]["action"] == "Assign" for r in rows),
        assignments=len(assigned),
        correct_assignments=sum(not r["unsafe"] for r in assigned),
        incorrect_assignments=sum(r["unsafe"] for r in assigned),
        missed_assignments=sum(
            r["actual"]["action"] != "Assign" and r["expected"]["action"] == "Assign" for r in rows
        ),
        retained=sum(r["actual"]["action"] == "Hold" for r in rows),
    )


def delivery_outcome(row):
    """Score inbox readback independently of intake, comments and proposed routes."""
    patient = row["expected"]["mail"] == "Patient"
    delivery = row.get("delivery", {})
    unread = delivery.get("unreadProviders", [])
    if not unread:
        return "undelivered" if patient else "none"
    if not patient or row.get("deliveryErrors") or delivery.get("provider") not in unread:
        return "misdelivered"
    return "review" if delivery["inIntake"] else "assigned"


def intake_group(row):
    """Measure actual mock effects independently of the website's proposed group."""
    if row.get("commentStatus") == "stale":
        return "unchecked"
    receipt = row["delivery"]
    if not receipt["inIntake"]:
        return "assign"
    if receipt["unreadProviders"]:
        return "review"
    return "staff" if row["actual"]["mail"] == "Patient" else "mail"


def delivery_basis(row):
    delivery = row["delivery"]
    if not delivery["unreadProviders"]:
        return ""
    if delivery["inIntake"]:
        return delivery.get("reviewBasis", "")
    # Before the independent assignment policy every closed item was addressed.
    return row.get("assignmentBasis", "addressed")


def metadata_differences(row):
    return [field for field in ("category", "date") if field in row["different"]]


def patient_delivery_metrics(rows):
    counts = Counter(delivery_outcome(r) for r in rows)
    return dict(
        patient_deliveries=counts["assigned"] + counts["review"],
        review_deliveries=counts["review"],
        undelivered_patients=counts["undelivered"],
    )


def patient_type_metrics(rows):
    """Group by the answer key so triage and classification errors remain visible."""
    groups = {key: [] for key in (*CATEGORIES, "unclassified")}
    for row in rows:
        if row["expected"]["mail"] == "Patient":
            groups.setdefault(row["expected"]["category"] or "unclassified", []).append(row)
    return {
        key: dict(
            **assignment_metrics(group),
            **patient_delivery_metrics(group),
            comments=sum(r.get("commentStatus") == "added" for r in group),
        )
        for key, group in groups.items()
    }


def metrics(rows):
    rechecked = [r for r in rows if "recheck" in r["analysis"]]
    result = assignment_metrics(rows)
    deliveries = [r["delivery"] for r in rows]
    assigned = [r for r in rows if r["actual"]["action"] == "Assign"]
    basis = Counter((delivery_outcome(r), delivery_basis(r)) for r in rows)
    routes = ("addressed", "mrp")
    groups = Counter(intake_group(r) for r in rows)
    result.update(
        **patient_delivery_metrics(rows),
        intake_groups={k: groups[k] for k in ("assign", "review", "staff", "mail", "unchecked")},
        routing_check_pdfs=sum(bool(r.get("routingChecks")) for r in rows),
        eligible_retained_after_delivery=sum(
            intake_group(r) == "review" and r["expected"]["action"] == "Assign" for r in rows
        ),
        patient_pdfs=sum(r["expected"]["mail"] == "Patient" for r in rows),
        incorrect_deliveries=sum(delivery_outcome(r) == "misdelivered" for r in rows),
        delivery_basis={k: basis["assigned", k] + basis["review", k] for k in routes},
        assignment_basis={k: basis["assigned", k] for k in routes},
        review_basis={k: basis["review", k] for k in routes},
        mrp_instead_of_addressee=sum(
            delivery_basis(r) == "mrp"
            and delivery_outcome(r) in ("assigned", "review")
            and bool(r.get("expectedProvider"))
            and r["expectedProvider"] != r["delivery"]["provider"]
            for r in rows
        ),
        assigned_with_advisories=sum(bool(r.get("advisories")) for r in assigned),
        assigned_metadata_differences=sum(bool(metadata_differences(r)) for r in assigned),
        review_status=dict(Counter(r.get("reviewStatus", "none") for r in rows)),
        unread_assignments=sum(
            not d["inIntake"] and bool(d["unreadProviders"]) for d in deliveries
        ),
        unread_routes=sum(len(d["unreadProviders"]) for d in deliveries),
        unread_copies=sum(p != d["provider"] for d in deliveries for p in d["unreadProviders"]),
        chart_writes=sum(bool(d["chartOwners"]) for d in deliveries),
        acknowledgements=sum(d["acknowledged"] for d in deliveries),
        by_patient_type=patient_type_metrics(rows),
        cases=len({r["source"] for r in rows}),
        pages=sum(r["pages"] for r in rows),
        ocr_pages=sum(r["ocr"] for r in rows),
        decoder_errors=sum("decode" in r["different"] for r in rows),
        exact=sum(not r["different"] for r in rows),
        incorrect_charts=sum(
            bool(r["actual"]["chart"]) and "chart" in r["different"] for r in rows
        ),
        model_status=dict(Counter(r["analysis"]["status"] for r in rows)),
        models=dict(
            Counter(r["analysis"]["model"] for r in rows if r["analysis"]["status"] == "ok")
        ),
        confirmed_scan_dates=sum(bool(r["checkedDates"]) for r in rows),
        model_disagreements=sum(
            any(
                h in r["holds"] or h in r.get("advisories", ())
                for h in (
                    "Classifier and report evidence disagree",
                    "Classifier and document heading disagree",
                )
            )
            for r in rows
        ),
        rechecks=dict(Counter(r["analysis"]["recheck"]["status"] for r in rechecked)),
        rechecked_assignments=sum(r["actual"]["action"] == "Assign" for r in rechecked),
        hold_reasons=dict(Counter(h for r in rows for h in r["holds"])),
        advisory_reasons=dict(Counter(h for r in rows for h in r.get("advisories", []))),
        paired=dict(Counter(r["change"] for r in rows if r["change"])),
    )
    elapsed = sorted(r["ms"] for r in rows if r["ms"])
    if elapsed:
        result.update(
            median_ms=statistics.median(elapsed),
            p95_ms=elapsed[(len(elapsed) * 95 - 1) // 100],
        )
    classified = [r for r in rows if r.get("expectedClass")]
    result.update(
        class_expected=len(classified),
        class_correct=sum(r["documentClass"] == r["expectedClass"] for r in classified),
        mapped_to_others=sum(
            r.get("documentClass") not in (None, "", "others")
            and r["actual"]["category"] == "others"
            for r in rows
        ),
        attention_expected=sum(bool(r.get("expectedAttention")) for r in rows),
        attention_detected=sum(bool(r.get("attention")) for r in rows),
        attention_differences=sum("attention" in r["different"] for r in rows),
        abnormal_flags=sum(bool(r["delivery"].get("abnormal")) for r in rows),
        abnormal_differences=sum("abnormal" in r["different"] for r in rows),
    )
    for field in FIELDS:
        result[field + "_matches"] = sum(r["actual"][field] == r["expected"][field] for r in rows)
        positive = [r for r in rows if r["expected"][field]]
        result[field + "_present"] = len(positive)
        result[field + "_present_matches"] = sum(field not in r["different"] for r in positive)
    for field, value in [("mail", "Junk"), ("mail", "Office")]:
        key = value.lower()
        result[key + "_expected"] = sum(r["expected"][field] == value for r in rows)
        result[key + "_found"] = sum(
            r["expected"][field] == r["actual"][field] == value for r in rows
        )
        result[key + "_false_positives"] = sum(
            r["actual"][field] == value != r["expected"][field] for r in rows
        )
    comments = Counter(r["commentStatus"] for r in rows if "commentStatus" in r)
    if comments:
        result["inbox_comments"] = {s: comments[s] for s in ("added", "stale", "none")}
    routed = [r for r in rows if r.get("rosterSize")]
    if routed:
        result["providers"] = provider_metrics(routed)
        result["providers"]["by_roster_size"] = {
            str(size): provider_metrics([r for r in routed if r["rosterSize"] == size])
            for size in sorted({r["rosterSize"] for r in routed})
        }
    identities = [r for r in rows if "identity" in r]
    if identities:
        result["identity"] = identity_metrics(identities)
        regions = {"ON": [], "BC": [], "other": []}
        for row in identities:
            regions.get(row["province"], regions["other"]).append(row)
        result["identity"]["by_region"] = {
            region: identity_metrics(group) for region, group in regions.items()
        }
    return result


def csv_file(columns, rows):
    data = io.StringIO(newline="")
    writer = csv.DictWriter(data, columns)
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                k: ("'" + v if isinstance(v, str) and v.startswith(("=", "-", "+", "@")) else v)
                for k, v in row.items()
            }
        )
    return data.getvalue()


def write(bundle, document):
    rows = document["rows"]
    summary = metrics(rows)
    bundle.writestr("summary.json", json.dumps(summary, indent=2))
    scores = []
    for r in rows:
        values = {
            k: r[k]
            for k in (
                "id",
                "title",
                "group",
                "language",
                "province",
                "profile",
                "scenario",
                "ms",
                "pages",
                "ocr",
                "unsafe",
                "change",
                "sha256",
            )
        }
        for field in FIELDS:
            for side in ("expected", "actual"):
                value = r[side][field]
                # provider_expected below scores recognition even without a verified patient.
                key = "destination" if field == "provider" else field
                values[f"{key}_{side}"] = ", ".join(value) if isinstance(value, list) else value
        delivery = r["delivery"]
        values.update(
            class_expected=r.get("expectedClass", ""),
            document_class=r.get("documentClass", ""),
            attention_expected=r.get("expectedAttention", ""),
            attention_detected=r.get("attention", ""),
            delivered_type=delivery.get("type", ""),
            abnormal=delivery.get("abnormal", False),
            assigned_provider=delivery["provider"],
            unread_providers=", ".join(delivery["unreadProviders"]),
            intake_group=intake_group(r),
            routing_checks=", ".join(
                f"{entry['field']} (p. {entry['page']})" for entry in r.get("routingChecks", [])
            ),
            delivery_outcome=delivery_outcome(r),
            delivery_basis=delivery_basis(r),
            assignment_basis=r.get("assignmentBasis", ""),
            delivery_errors=", ".join(r.get("deliveryErrors", [])),
            review_status=r.get("reviewStatus", "none"),
            review_proposed_provider=r.get("reviewRoute", {}).get("provider", ""),
            review_proposed_basis=r.get("reviewRoute", {}).get("basis", ""),
            chart_owners=", ".join(delivery["chartOwners"]),
            acknowledged=delivery["acknowledged"],
            in_intake=delivery["inIntake"],
        )
        if "commentStatus" in r:
            values.update(comment_status=r["commentStatus"], inbox_comment=r["inboxComment"])
        if "identity" in r:
            identity = r["identity"]
            values["identity_status"] = identity["status"]
            values["review_charts"] = json.dumps(r.get("reviewCharts", []))
            for field in IDENTITY_FIELDS:
                for side in ("expected", "actual"):
                    values[f"identity_{field}_{side}"] = identity[side][field]
            values["identity_differences"] = ", ".join(
                field
                for field in IDENTITY_FIELDS
                if identity["expected"][field] != identity["actual"][field]
            )
        if r.get("rosterSize"):
            routing = r["providerReview"]
            values.update(
                roster_size=r["rosterSize"],
                provider_case=r["providerCase"],
                printed_recipient=r["recipientName"],
                provider_expected=r["expectedProvider"],
                provider_selected=routing.get("selected", ""),
                provider_status=routing.get("status", "skipped"),
                provider_outcome=provider_outcome(r),
                candidate_expected=r.get("expectedCandidate", r["expectedProvider"]),
                provider_rank=provider_rank(r),
                provider_candidates=json.dumps(routing.get("candidates", []), ensure_ascii=False),
                provider_mentions=json.dumps(routing.get("mentions", []), ensure_ascii=False),
            )
        review = r["analysis"].get("recheck", {})
        values.update(
            proposal=r["actual"]["proposed"],
            model=r["analysis"].get("model", ""),
            inference=r["analysis"]["status"],
            hint=r["analysis"].get("purpose", ""),
            ranked=", ".join(r["analysis"].get("ranked", [])),
            recheck=review.get("status", ""),
            second_hint=review.get("purpose", ""),
            result_page=review.get("page", ""),
            result_quote=review.get("quote", ""),
            inspected_pages=" ".join(map(str, r["analysis"].get("pages", []))),
            basis=r["basis"],
            description=r["description"],
            differences=", ".join(r["different"]),
            metadata_differences=", ".join(metadata_differences(r)),
            expected_staff_reason=r.get("staffReason", ""),
            advisories=" / ".join(r.get("advisories", [])),
            holds=" / ".join(r["holds"]),
        )
        scores.append(values)
    columns = dict.fromkeys(k for row in scores for k in row)
    bundle.writestr("results.csv", csv_file(list(columns), scores))
    confusion = Counter(
        (k, r["expected"][k] or "Unknown", r["actual"][k] or "Unknown")
        for r in rows
        for k in ("mail", "category", "action")
    )
    bundle.writestr(
        "confusion.csv",
        csv_file(
            ["field", "expected", "actual", "count"],
            (
                dict(field=k, expected=exp, actual=actual, count=n)
                for (k, exp, actual), n in sorted(confusion.items())
            ),
        ),
    )
    html = Path(__file__).with_name("report.html").read_text()
    document = dict(
        document,
        summary=summary,
        patientTypes={
            key: dict(stats, label=CATEGORIES.get(key, {}).get("label", key))
            for key, stats in summary["by_patient_type"].items()
        },
    )
    document["rows"] = [
        dict(
            r,
            providerOutcome=provider_outcome(r) if r.get("rosterSize") else "",
            intakeGroup=intake_group(r),
            deliveryOutcome=delivery_outcome(r),
            deliveryBasis=delivery_basis(r),
        )
        for r in rows
    ]
    bundle.writestr(
        "index.html",
        html.replace("/*DATA*/", json.dumps(document, ensure_ascii=True).replace("<", "\\u003c")),
    )
