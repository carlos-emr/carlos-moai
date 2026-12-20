# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

from datetime import timedelta
from functools import wraps
from hashlib import sha256
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as start_session
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Prefetch
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import __version__, forms, ledger, shadow, workflow
from .adapters import carlos
from .models import Category, Filing, LoginLimit, Observation, Policy, Review


def context(request):
    return {
        "release": __version__.replace("-", " "),
        "clinic": settings.CLINIC,
        "demo": settings.DEMO,
        "connected": carlos.configured(),
        "section": request.resolver_match.url_name if request.resolver_match else "",
    }


def staff(view):
    @login_required
    @wraps(view)
    def gate(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied()
        try:
            ledger.binding()
        except ledger.Conflict:
            return JsonResponse(
                {"status": "Binding mismatch. Check the configured volume."}, status=503
            )
        try:
            return view(request, *args, **kwargs)
        except ledger.Conflict as e:
            messages.error(request, str(e))
            return redirect("worklist")
        except carlos.Unavailable:
            messages.error(
                request,
                "The CARLOS read could not be verified. Check the connection or permissions.",
            )
            return redirect("worklist")

    return gate


@require_GET
def health(request):
    try:
        ledger.binding()
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


@require_http_methods(["GET", "POST"])
def login(request):
    if request.user.is_authenticated:
        return redirect("worklist")
    form = AuthenticationForm(request, data=request.POST if request.method == "POST" else None)
    if request.method == "POST":
        key = sha256(request.POST.get("username", "").strip().casefold().encode()).hexdigest()
        now = timezone.now()
        with transaction.atomic():
            rate, _ = LoginLimit.objects.get_or_create(pk=key, defaults={"starts": now})
            if now - rate.starts > timedelta(minutes=10):
                rate.failures = 0
                rate.starts = now
            if rate.failures >= 10:
                return render(
                    request,
                    "login.html",
                    {"form": AuthenticationForm(), "throttled": True},
                    status=429,
                )
            rate.failures += 1
            rate.save()
        if form.is_valid() and form.get_user().is_staff:
            start_session(request, form.get_user())
            LoginLimit.objects.filter(pk=key).delete()
            ledger.audit("login", request.user)
            return redirect("worklist")
        messages.error(request, "Sign-in failed. Check your local staff account.")
    return render(request, "login.html", {"form": form})


@staff
@require_GET
def worklist(request):
    base = workflow.visibility(request.user).exclude(mode="shadow")
    junk = base.filter(source="upload", prediction__fields__mail="Junk", work__state="previewed")
    stats = {
        "junk": junk.count(),
        "all": base.count(),
        "waiting": base.filter(work__state__in=["review", "previewed"]).count(),
        "processing": base.filter(
            work__state__in=["queued", "analyzing", "applying", "verify"]
        ).count(),
        "closed": base.filter(work__state="closed").count(),
        "held": base.filter(work__state__in=["reconcile", "quarantined"]).count(),
    }
    states = {
        "waiting": ["review", "previewed"],
        "processing": ["queued", "analyzing", "applying", "verify"],
        "closed": ["closed"],
        "held": ["reconcile", "quarantined"],
    }
    tab = request.GET.get("tab", "all")
    docs = base.filter(work__state__in=states[tab]) if tab in states else base
    if tab == "junk":
        docs = junk
    page = Paginator(docs, 25).get_page(request.GET.get("page"))
    ledger.audit("list", request.user)
    page_template = "queue.html" if request.headers.get("HX-Request") else "worklist.html"
    return render(
        request,
        page_template,
        {
            "docs": page,
            "counts": stats,
            "tab": tab,
            "automatic": ledger.automatic_enabled(),
        },
    )


@staff
@require_POST
def upload(request):
    data = request.FILES.get("original")
    mode = request.POST.get("mode")
    if not data or data.size > settings.MAX_BYTES or mode not in workflow.MODES:
        raise ledger.Conflict("Choose a document up to 25 MiB and a read-only mode.")
    doc = workflow.enqueue(data.read(), request.user, mode)
    return redirect("detail", pk=doc.pk)


@staff
@require_POST
def sample(request):
    doc = workflow.sample(request.user, request.POST.get("mode", "assisted"))
    return redirect("detail", pk=doc.pk)


@staff
@require_POST
def import_stored(request):
    client = carlos.for_user(request.user)
    number = request.POST.get("number", "")
    raw = client.stored(number)
    metadata = {
        "number": number,
        "deployment": client.deployment,
        "directory": client.directory,
    }
    item = request.POST.get("item", "").strip()
    if item:
        metadata["worklist"] = carlos.worklist_snapshot(
            client, item, number, sha256(raw).hexdigest()
        )
    doc = workflow.enqueue(
        raw,
        request.user,
        request.POST.get("mode"),
        source="carlos",
        identity=[client.deployment, number],
        metadata=metadata,
    )
    return redirect("detail", pk=doc.pk)


def document(request, pk):
    doc = get_object_or_404(workflow.visibility(request.user), pk=pk)
    carlos.authorize(doc, request.user)
    return doc


@staff
@require_GET
def page_image(request, pk, number):
    doc = document(request, pk)
    if not hasattr(doc, "prediction") or not 1 <= number <= doc.prediction.pages:
        raise Http404()
    file = Path(doc.original.path).parent / f"{number}.jpg"
    if not file.is_file():
        raise Http404()
    ledger.audit("page", request.user, doc)
    return FileResponse(file.open("rb"), content_type="image/jpeg")


@staff
@require_GET
def detail(request, pk):
    doc = document(request, pk)
    ledger.audit("view", request.user, doc)
    is_shadow = doc.mode == "shadow"
    observed = doc.observations.order_by("-id").first()
    prediction = getattr(doc, "prediction", None)
    show = bool(prediction and (not is_shadow or observed))
    fields = prediction.fields if show else {}
    try:
        n = int(request.GET.get("page", "1"))
    except ValueError:
        raise Http404()
    if prediction and not 1 <= n <= prediction.pages:
        raise Http404()
    status, lines = workflow.compare(doc, observed) if observed else ("", [])
    last = doc.filings.order_by("-created").first()
    can_assign = (
        doc.work.state == "review"
        and doc.mode == "assisted"
        and doc.simulated
        and fields.get("action") == "Assign"
        and not ledger.binding().stopped
        and prediction.epoch == ledger.binding().control_epoch
    )
    return render(
        request,
        "detail.html",
        {
            "doc": doc,
            "shadow": is_shadow,
            "observed": observed,
            "fields": fields,
            "show": show,
            "current": n,
            "media": prediction,
            "lines": lines,
            "result": status,
            "check": last and last.pk in ledger.checks(),
            "last": last,
            "can_assign": can_assign,
            "action_label": workflow.ACTIONS.get(fields.get("action")),
            "recipient_labels": workflow.recipient_labels(workflow.outcome_fields(fields)),
            "actual_form": forms.Actual(),
            "correct_form": forms.Correction(initial=fields),
        },
    )


@staff
@require_POST
def command(request, pk):
    doc = document(request, pk)
    cmd = request.POST.get("action_name")
    version = request.POST.get("version", "")
    if cmd in ("directory", "skip_directory"):
        client = carlos.for_user(request.user) if cmd == "directory" else None
        workflow.finish_directory(doc, request.user, version, client)
    elif cmd == "approve":
        form = forms.Correction(request.POST)
        if not form.is_valid() or str(doc.work.version) != version:
            raise ledger.Conflict("Review the title, date and current version.")
        ledger.reserve(
            doc,
            request.user,
            {
                "title": form.cleaned_data["title"],
                "date": form.cleaned_data["date"].isoformat(),
            },
            request.session.get_expiry_date(),
        )
        messages.success(request, "The simulation is queued for verification.")
    elif cmd == "readback":
        if (
            doc.mode != "shadow"
            or doc.source != "carlos"
            or "worklist" not in doc.snapshot
            or not hasattr(doc, "prediction")
        ):
            raise PermissionDenied()
        client = carlos.for_user(request.user)
        actual = client.filing_details(doc)
        workflow.observe(
            doc,
            request.user,
            version,
            actual,
            doc.snapshot["worklist"]["item"],
            "CARLOS",
        )
        messages.success(
            request,
            "Read the current outcome from CARLOS. Timing of the staff action is unverified.",
        )
    elif cmd == "outcome":
        form = forms.Actual(request.POST)
        if not form.is_valid():
            raise ledger.Conflict("Check the outcome and evidence reference.")
        actual = form.cleaned_data
        ref = actual.pop("reference")
        workflow.observe(
            doc, request.user, version, {k: None if v == "" else v for k, v in actual.items()}, ref
        )
        messages.success(request, "Outcome recorded. The original proposal is now visible.")
    elif cmd == "review":
        workflow.review(
            doc,
            request.user,
            version,
            request.POST.get("finding"),
            request.POST.get("note", ""),
        )
        messages.success(request, "Finding saved in MOAI. No EMR changes.")
    elif cmd == "check":
        with transaction.atomic():
            doc = ledger.locked(doc.pk, version)
            filing = get_object_or_404(Filing, document=doc, pk=request.POST["filing"])
            ledger.office_check(filing, request.user, request.POST.get("result"))
        return redirect("checks")
    elif cmd == "finish":
        with transaction.atomic():
            doc = ledger.locked(doc.pk, version)
            if doc.mode != "preview" or doc.work.state != "previewed":
                raise ledger.Conflict("Only a completed preview can be archived.")
            ledger.advance(doc, "closed")
            ledger.audit("preview.archive", request.user, doc)
        messages.success(request, "Preview archived locally.")
    else:
        raise PermissionDenied()
    return redirect("detail", pk=pk)


@staff
@require_GET
def dashboard(request):
    docs = (
        workflow.visibility(request.user)
        .filter(mode="shadow")
        .prefetch_related(
            Prefetch(
                "observations",
                queryset=Observation.objects.order_by("-id").prefetch_related(
                    Prefetch("reviews", queryset=Review.objects.order_by("-id"))
                ),
            )
        )
    )
    view = request.GET.get("tab", "all")
    rows, stats = shadow.results(docs, view)
    ledger.audit("shadow.list", request.user)
    return render(
        request,
        "shadow.html",
        {
            "rows": Paginator(rows, 25).get_page(request.GET.get("page")),
            "counts": stats,
            "tab": view,
        },
    )


@staff
@require_GET
def checks(request):
    pending = Filing.objects.filter(
        pk__in=ledger.checks(), document__in=workflow.visibility(request.user)
    ).select_related("document")
    ledger.audit("office.list", request.user)
    return render(request, "checks.html", {"pending": pending})


@staff
@require_http_methods(["GET", "POST"])
def setup(request):
    if not request.user.is_superuser:
        raise PermissionDenied()
    catalog = None
    if request.method == "POST":
        cmd = request.POST.get("command")
        if cmd == "simulation":
            ledger.controls(request.POST.get("mode"), request.user)
            messages.success(
                request, "Simulation policy updated. Earlier approvals cannot dispatch."
            )
            return redirect("setup")
        if cmd == "catalog":
            client = carlos.for_user(request.user)
            client.check()
            catalog = client.list_types()
            ledger.audit("catalog.read", request.user)
        elif cmd == "mappings":
            with transaction.atomic():
                row = ledger.binding()
                if str(row.control_epoch) != request.POST.get("epoch"):
                    raise ledger.Conflict("Settings have changed. Refresh first.")
                mapping = forms.MappingForm(request.POST, current=Policy.mappings())
                if not mapping.is_valid():
                    messages.error(request, "Select an active type or leave the class unmapped.")
                else:
                    Policy.objects.update_or_create(pk=1, defaults={"type_map": mapping.mapping()})
                    row.stopped = True
                    row.control_epoch += 1
                    row.save(update_fields=["stopped", "control_epoch"])
                    ledger.audit("category.change", request.user)
                    messages.success(
                        request, "Mappings updated for new documents. Simulation paused."
                    )
            return redirect("setup")
        elif cmd == "type":
            existing = request.POST.get("existing")
            if existing and existing != request.POST.get("key"):
                raise ledger.Conflict("The original category key cannot change.")
            item = get_object_or_404(Category, pk=existing) if existing else None
            form = forms.TypeForm(request.POST, instance=item)
            if not form.is_valid():
                messages.error(
                    request,
                    "Check the type key, unique CARLOS value, label and guidance.",
                )
            else:
                with transaction.atomic():
                    row = ledger.binding()
                    if str(row.control_epoch) != request.POST.get("epoch"):
                        raise ledger.Conflict("Settings have changed. Refresh first.")
                    form.save()
                    row.stopped = True
                    row.control_epoch += 1
                    row.save(update_fields=["stopped", "control_epoch"])
                    ledger.audit("category.change", request.user)
                messages.success(
                    request,
                    "Classification updated for new documents. Simulation paused.",
                )
            return redirect("setup")
        else:
            raise PermissionDenied()
    row = ledger.binding()
    return render(
        request,
        "setup.html",
        {
            "types": Category.objects.all(),
            "mapping": forms.MappingForm(current=Policy.mappings()),
            "epoch": row.control_epoch,
            "catalog": catalog,
            "copy_mrp": settings.COPY_MRP,
            "mode": "stopped"
            if row.stopped
            else "automatic"
            if ledger.automatic_enabled()
            else "assisted",
        },
    )
