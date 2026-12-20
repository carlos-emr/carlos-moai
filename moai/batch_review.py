# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Owner-only review of sealed batch previews, independent of clinical decisions."""

from urllib.parse import urlencode
from uuid import uuid4

from django import forms
from django.db import transaction
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from . import batches, ledger
from .batch_views import api
from .models import BatchFeedback
from .views import staff

REASONS = (
    "Patient match",
    "Document type",
    "Observation date or title",
    "Provider or copy",
    "Inbox action or comment",
    "Missing or unreadable page",
    "Other",
)
DAMAGED = "The page evidence is missing or damaged. Review is blocked. Start a new preview."


class Assessment(forms.Form):
    version = forms.IntegerField(min_value=0)
    review_version = forms.IntegerField(min_value=0)
    request_id = forms.UUIDField()
    verdict = forms.ChoiceField(choices=[("agree", "Agree"), ("flag", "Flag issue")])
    reason = forms.ChoiceField(choices=[(s, s) for s in REASONS], required=False)
    correction = forms.CharField(required=False, max_length=500)

    def clean(self):
        data = super().clean()
        if data.get("verdict") == "flag" and not data.get("reason"):
            raise forms.ValidationError("Choose an issue.")
        if data.get("verdict") == "agree" and (data.get("reason") or data.get("correction")):
            raise forms.ValidationError("An agreement cannot include a correction.")
        return data


def _ready(user, pk, item):
    batch = batches.owned(user, pk)
    return batch, get_object_or_404(batch.items, pk=item, status="ready")


def _navigation(batch, item, params):
    """Respect list filters even when newer results have arrived during review."""
    rows = batches.rows(batch)
    filters = {
        key: params[key]
        for key in ("status", "documentClass", "type", "outcome", "review", "issue")
        if params.get(key)
    }

    def matches(row):
        # The original hold filter still covers both undelivered groups.
        if "outcome" in filters and filters["outcome"] not in (row["outcome"], row["intakeGroup"]):
            return False
        if any(
            row[key] != filters[key]
            for key in ("status", "documentClass", "type")
            if key in filters
        ):
            return False
        review = filters.get("review")
        if review == "unreviewed":
            if row["review"] or row["status"] != "ready":
                return False
        elif review and row["review"] != review:
            return False
        issue = filters.get("issue")
        if issue == "exception":
            return row["intakeGroup"] in ("review", "staff")
        if issue == "attention":
            return bool(row["attention"])
        if issue == "missing":
            return row["issue"]
        if issue == "junk":
            return row["mail"] == "Junk"
        return not issue

    back = reverse("batch", args=[batch.pk])
    links = {"back": back}
    neighbours = {}
    seen = False
    count = 0
    for row in rows:
        matching = matches(row)
        if matching:
            count += 1
        if row["id"] == str(item.pk):
            seen = True
            position = max(1, count)
            query = urlencode({**filters, "p": (position - 1) // 25 + 1})
            links["back"] = f"{back}?{query}#item-{item.pk}"
        elif matching and row["status"] == "ready":
            if not seen:
                neighbours["previous"] = row["id"]
            else:
                neighbours.setdefault("next", row["id"])
                if not row["review"]:
                    neighbours["skip"] = row["id"]
                    break
    query = "?" + urlencode(filters) if filters else ""
    for key, target in neighbours.items():
        links[key] = reverse("batch_review", args=[batch.pk, target]) + query
    return links


@staff
@require_GET
def detail(request, pk, item):
    batch, row = _ready(request.user, pk, item)
    factors = {"name": "name", "dob": "date of birth", "hin": "health number"}
    basis = row.result.get("matchBasis", "").split("+")
    context = {
        "match_basis": ", ".join(factors[key] for key in basis if key in factors),
        "batch": batch,
        "item": row,
        "intake_group": batches.intake_group(row.result),
        "links": _navigation(batch, row, request.GET),
        "fields": row.result,
        "reviews": row.feedback.select_related("actor").order_by("-version"),
        "request_id": uuid4(),
        "reasons": REASONS,
        "pages": range(1, row.pages + 1),
    }
    try:
        batches.verify_pages(row)
    except (OSError, ValueError):
        batches.audit(batch, "review.blocked", row)
        return render(request, "batch_review.html", dict(context, error=DAMAGED), status=409)
    batches.audit(batch, "review.view", row)
    return render(request, "batch_review.html", context)


@staff
@require_GET
def page(request, pk, item, number):
    batch, row = _ready(request.user, pk, item)
    if not 1 <= number <= row.pages:
        raise Http404()
    try:
        image = batches.page_file(row, number).open("rb")
    except (OSError, ValueError) as exc:
        batches.audit(batch, "page.blocked", row)
        raise Http404() from exc
    batches.audit(batch, "review.page", row)
    return FileResponse(image, content_type="image/jpeg")


@api
@require_POST
def feedback(request, pk, item):
    batch, row = _ready(request.user, pk, item)
    form = Assessment(request.POST)
    if not form.is_valid():
        return JsonResponse(
            {"ok": False, "error": "Check your review and choose a reason when flagging an issue."},
            status=400,
        )

    data = form.cleaned_data
    try:
        batches.verify_pages(row)
    except (OSError, ValueError) as exc:
        batches.audit(batch, "review.blocked", row)
        raise ledger.Conflict(DAMAGED) from exc

    # The SQLite write transaction begins only after the potentially slow evidence check.
    with transaction.atomic():
        batch, row = _ready(request.user, pk, item)
        if row.version != data["version"]:
            raise ledger.Conflict("The proposal has changed. Open it again before reviewing.")
        values = {key: data[key] for key in ("verdict", "reason", "correction")}
        revision = data["review_version"] + 1
        previous = row.feedback.filter(request_id=data["request_id"]).first()
        if previous:
            if previous.version != revision or any(
                getattr(previous, k) != v for k, v in values.items()
            ):
                raise ledger.Conflict("A different review was saved. Check the latest review.")
        else:
            if batch.archived:
                raise ledger.Conflict("This batch is archived. The review was not saved.")
            if row.review_version != data["review_version"]:
                raise ledger.Conflict("Another tab saved a review. Check it before making changes.")
            BatchFeedback.objects.create(
                item=row,
                actor=request.user,
                version=revision,
                request_id=data["request_id"],
                **values,
            )
            row.review = data["verdict"]
            row.review_version = revision
            row.save(update_fields=["review", "review_version"])
            batches.audit(batch, "review." + row.review, row)

    return JsonResponse(
        {
            "ok": True,
            "item": str(item),
            "request_id": str(data["request_id"]),
            "version": row.version,
            "review_version": revision,
            "review": data["verdict"],
        }
    )
