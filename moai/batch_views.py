# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Private batch pages and explicit, idempotent JSON acknowledgements."""

import json
from functools import wraps

from django.conf import settings
from django.core.exceptions import SuspiciousOperation
from django.db import DatabaseError
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from . import batch_analysis, batches, ledger
from .views import staff


def api(view):
    @wraps(view)
    def handle(request, *args, **kwargs):
        def reject(message, code):
            return JsonResponse({"ok": False, "error": message}, status=code)

        if not request.user.is_authenticated:
            return reject("Sign in to resume this preview.", 401)
        if not (request.user.is_active and request.user.is_staff):
            return reject("Staff access required.", 403)
        try:
            ledger.binding()
            return view(request, *args, **kwargs)
        except Http404:
            return reject("Preview unavailable.", 404)
        except ledger.Conflict as exc:
            return reject(str(exc), 409)
        except (batches.Invalid, batch_analysis.AnalysisError) as exc:
            return reject(str(exc), 400)
        except (SuspiciousOperation, UnicodeError, json.JSONDecodeError):
            return reject("Invalid request. Check the selected files.", 400)
        except (DatabaseError, OSError):
            return reject("Storage unavailable. Refresh the batch before retrying.", 503)

    return handle


def payload(request):
    if request.content_type != "application/json":
        raise batches.Invalid("Expected JSON.")
    data = json.loads(request.body)
    if not isinstance(data, dict):
        raise batches.Invalid("Expected a request object.")
    return data


@staff
@require_GET
def index(request):
    records = batches.visible(request.user)
    clinics = batch_analysis.options()
    ledger.audit("batch.list", request.user)
    return render(
        request,
        "batches.html",
        {
            "clinics": clinics,
            "samples": batch_analysis.SAMPLES if clinics else {},
            "uploads_enabled": settings.BATCH_UPLOADS,
            "copy_mrp": settings.COPY_MRP,
            "batches": [batches.summary(b) for b in records],
        },
    )


@staff
@require_GET
def sample(request, name):
    try:
        path = batch_analysis.sample_path(name)
    except batch_analysis.AnalysisError as exc:
        raise Http404() from exc
    ledger.audit("batch.sample", request.user)
    return FileResponse(
        path.open("rb"), content_type="application/pdf", as_attachment=True, filename=name
    )


@staff
@require_GET
def detail(request, pk):
    batch = batches.owned(request.user, pk)
    batches.audit(batch, "open")
    return render(request, "batch.html", {"batch": batches.summary(batch)})


@api
@require_POST
def create(request):
    batch = batches.register(request.user, payload(request))
    return JsonResponse({"ok": True, "batch": batches.summary(batch)})


@api
@require_GET
def status(request, pk):
    batch = batches.owned(request.user, pk)
    items = batches.rows(batch)
    batches.audit(batch, "status")
    return JsonResponse(
        {"ok": True, "batch": batches.summary(batch, (x["status"] for x in items)), "items": items}
    )


@api
@require_POST
def upload(request, pk, item):
    file = request.FILES.get("original")
    try:
        version = int(request.POST.get("version", ""))
    except ValueError as exc:
        raise batches.Invalid("Missing upload version.") from exc
    if file is None:
        raise batches.Invalid("Choose a PDF.")
    return JsonResponse(dict(ok=True, **batches.upload(request.user, pk, item, version, file)))


@api
@require_POST
def action(request, pk):
    data = payload(request)
    if "item" not in data or type(data.get("version")) is not int:
        raise batches.Invalid("Select an item or the entire batch.")
    if data["item"] is not None:
        batches.uuid_key(data["item"])
    return JsonResponse(dict(ok=True, **batches.command(request.user, pk, data)))
