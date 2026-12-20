# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Owner-scoped PDF trials. No clinical document, simulator or operation is created."""

import hashlib
import os
import re
import shutil
from collections import Counter
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.db.models import F, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone

from . import batch_analysis, ledger
from .models import Batch, BatchAttempt, BatchCommand, BatchItem, BatchWorker

ACTIVE = ("awaiting", "uploading", "queued", "processing")
STATES = ACTIVE + ("ready", "failed", "cancelled")
LEASE = timedelta(seconds=180)
RENDER_LIMIT = 128 * 1024**2
HEADROOM = 128 * 1024**2
NO_SPACE = "Not enough private storage. Free space and retry."
BAD_FILE = "Select a nonempty PDF of up to 25 MiB in a new preview."


class Invalid(Exception):
    """Safe input validation error shown by the website."""


def uuid_key(value):
    try:
        return UUID(str(value))
    except ValueError as exc:
        raise Invalid("Missing or invalid request reference.") from exc


def visible(user):
    return Batch.objects.filter(owner=user, scope_id=ledger.binding().pk)


def owned(user, pk):
    return get_object_or_404(visible(user), pk=pk)


def audit(batch, event, item=None, *, worker=False):
    # Audit references survive payload expiry. Neither filenames nor findings enter this log.
    ledger.execute(
        """INSERT INTO audit_event(scope_id,actor_id,correlation_id,action_code,outcome_code,detail_ref)
           VALUES(%s,%s,%s,%s,%s,%s)""",
        batch.scope_id,
        ledger.identifier(None if worker else batch.owner),
        batch.pk.bytes,
        "batch." + event,
        "ok",
        item.pk.bytes if item else None,
    )


def expiration(batch):
    days = batch.config.get("retention_days")
    if batch.archived and batch.archived_at and days:
        return batch.archived_at + timedelta(days=days)


def retention(batch):
    if batch.archived:
        expiry = expiration(batch)
        if expiry:
            return timezone.localtime(expiry).strftime("Expires %b %d, %Y %H:%M %Z.")
    elif settings.BATCH_RETENTION_DAYS:
        days = settings.BATCH_RETENTION_DAYS
        return f"Expires {days} day{'s' if days != 1 else ''} after archiving."
    return "No automatic expiry."


def summary(batch, statuses=None):
    counts = Counter(
        statuses if statuses is not None else batch.items.values_list("status", flat=True)
    )
    stalled = (
        bool(counts["processing"] or counts["queued"])
        and not BatchWorker.objects.filter(seen__gte=timezone.now() - LEASE).exists()
    )
    return {
        "id": str(batch.pk),
        "created": timezone.localtime(batch.created).strftime("%b %d, %Y %H:%M"),
        "clinic": batch.config["label"],
        "mode": batch.config["clinic"],
        "version": batch.version,
        "total": sum(counts.values()),
        "archived": batch.archived,
        "cancelled": batch.cancelled,
        "counts": {k: counts[k] for k in STATES},
        "stalled": stalled,
        "copy_mrp": batch.config["copy_mrp"],
        "retention": retention(batch),
    }


def intake_group(plan):
    """Split undelivered patient faxes from mail triage without changing the saved decision."""
    outcome = plan.get("outcome", "")
    if outcome == "hold":
        return "staff" if plan.get("mail") == "Patient" else "mail"
    return outcome


def rows(batch):
    items = []
    for row in batch.items.all():
        plan = row.result
        items.append(
            dict(
                id=str(row.pk),
                position=row.position,
                name=row.name,
                size=row.size,
                sha256=row.sha256,
                status=row.status,
                version=row.version,
                duplicate=row.duplicate,
                error=row.error,
                pages=row.pages,
                retryable=bool(
                    settings.BATCH_UPLOADS
                    and row.status == "failed"
                    and row.sha256
                    and 0 < row.size <= settings.MAX_BYTES
                    and row.error != BAD_FILE
                ),
                review=row.review,
                intakeGroup=intake_group(plan),
                markAbnormal=bool(plan.get("markAbnormal")),
                issue=plan.get("mail") == "Patient" and not plan.get("chart"),
                **{
                    k: plan.get(k, "")
                    for k in (
                        "clinic",
                        "lookup",
                        "mail",
                        "type",
                        "outcome",
                        "recipient",
                        "copy",
                        "documentClass",
                        "classLabel",
                        "attention",
                    )
                },
            )
        )
    return items


def require_admission():
    if not settings.BATCH_UPLOADS:
        raise ledger.Conflict("New uploads are paused. Existing results remain available.")


def register(user, data):
    key = uuid_key(data.get("id"))
    manifest = ledger.digest(data).hex()
    prior = visible(user).filter(pk=key).first()
    if prior:
        if prior.manifest != manifest:
            raise ledger.Conflict("This request already identifies a different batch.")
        return prior
    require_admission()
    clinic = data.get("clinic", "documents")
    entries = data.get("items")
    if not isinstance(clinic, str) or not isinstance(entries, list) or not entries:
        raise Invalid("Choose PDFs and a preview option.")
    if clinic != "documents" and clinic not in {x["id"] for x in batch_analysis.options()}:
        raise Invalid("Select an available mock clinic.")
    config = batch_analysis.snapshot(clinic)
    items = []
    ids = set()
    for position, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            raise Invalid("Invalid selection.")
        ident = uuid_key(entry.get("id"))
        name, size, digest = entry.get("name"), entry.get("size"), entry.get("sha256")
        if (
            ident in ids
            or not isinstance(name, str)
            or not name.strip()
            or len(name) > 255
            or any(ord(ch) < 32 or ch in "/\\" for ch in name)
        ):
            raise Invalid("Each item needs a distinct key and a valid display name.")
        if (
            type(size) is not int
            or not 0 <= size < 2**63
            or not isinstance(digest, str)
            or (digest and not re.fullmatch("[0-9a-f]{64}", digest))
        ):
            raise Invalid("Invalid file size or content fingerprint.")
        ids.add(ident)
        reason = ""
        if not 0 < size <= settings.MAX_BYTES:
            reason = BAD_FILE
        elif not digest:
            reason = "File unreadable on this device. Select it again in a new preview."
        items.append(
            BatchItem(
                id=ident,
                batch_id=key,
                position=position,
                name=name,
                size=size,
                sha256=digest,
                status="failed" if reason else "awaiting",
                error=reason,
            )
        )
    counts = Counter(i.sha256 for i in items if i.sha256)
    for i in items:
        i.duplicate = counts[i.sha256] > 1
    with transaction.atomic():
        batch, created = Batch.objects.get_or_create(
            pk=key,
            defaults={
                "owner": user,
                "scope_id": ledger.binding().pk,
                "manifest": manifest,
                "config": config,
            },
        )
        if not created:
            if (
                batch.owner_id != user.pk
                or batch.scope_id != ledger.binding().pk
                or batch.manifest != manifest
            ):
                raise ledger.Conflict("Batch request conflict. Reload My batches.")
            return batch
        if BatchItem.objects.filter(pk__in=ids).exists():
            raise ledger.Conflict("Use new item references for this batch.")
        BatchItem.objects.bulk_create(items, batch_size=30)
        audit(batch, "register")
        return batch


def storage():
    return Path(settings.MEDIA_ROOT) / "batches"


def folder(item, ref):
    if not ref:
        raise ValueError("Missing artifact")
    return storage() / item.batch_id.hex / item.pk.hex / ref.hex


def render_dir(item):
    return folder(item, item.render_id)


def page_file(item, number):
    if (
        item.status != "ready"
        or not 1 <= number <= item.pages
        or len(item.page_digests) != item.pages
    ):
        raise ValueError("Page unavailable")
    path = render_dir(item) / f"{number}.jpg"
    if hashlib.sha256(path.read_bytes()).hexdigest() != item.page_digests[number - 1]:
        raise ValueError("Page changed")
    return path


def verify_pages(item):
    if not item.pages:
        raise ValueError("Missing pages")
    for n in range(1, item.pages + 1):
        page_file(item, n)


def capacity(needed):
    # Called under SQLite's IMMEDIATE transaction. Reserve before writing any vault data.
    held = BatchItem.objects.filter(reserved__gt=0).aggregate(total=Sum("reserved"))["total"] or 0
    return shutil.disk_usage(settings.DATA).free >= HEADROOM + needed + held


def begin(item, phase, needed):
    if not capacity(needed):
        end(item, "failed", NO_SPACE)
        return False
    item.version += 1
    record = BatchAttempt.objects.create(item=item, phase=phase, version=item.version)
    item.attempt_id = record.pk
    item.status = phase
    item.error = ""
    item.reserved = needed
    item.lease_until = timezone.now() + LEASE
    item.save()
    return True


def current(ticket):
    return (
        BatchItem.objects.select_related("batch")
        .filter(
            pk=ticket.pk,
            version=ticket.version,
            status=ticket.status,
            attempt_id=ticket.attempt_id,
            lease_until__gt=timezone.now(),
            batch__cancelled=False,
            batch__archived=False,
            batch__scope_id=ledger.binding().pk,
        )
        .first()
    )


def end(item, status, error=""):
    if status == "failed":
        # The set shown in the "Retry failed" confirmation just changed.
        Batch.objects.filter(pk=item.batch_id).update(version=F("version") + 1)
    if item.attempt_id:
        BatchAttempt.objects.filter(pk=item.attempt_id).update(outcome=status, error=error)
    item.status = status
    item.error = error
    item.version += 1
    item.reserved = 0
    item.attempt_id = item.lease_until = None
    item.save()


def receipt(item):
    return {"id": str(item.pk), "version": item.version, "status": item.status, "error": item.error}


def sync_folder(path):
    # Persist each new directory entry before publishing a reference to the files.
    if os.name == "posix":
        for directory in (path, *path.parents[:5]):
            descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)


def release_cancelled(ticket):
    # A cancelled writer retains its disk allowance until it exits or its lease expires.
    BatchItem.objects.filter(pk=ticket.pk, status="cancelled", attempt_id=ticket.attempt_id).update(
        reserved=0, attempt_id=None, lease_until=None
    )


def discard(ticket, path):
    shutil.rmtree(path, ignore_errors=True)
    release_cancelled(ticket)


def upload(user, pk, key, version, file):
    with transaction.atomic():
        batch = owned(user, pk)
        item = get_object_or_404(batch.items, pk=key)
    if file.size != item.size or file.size > settings.MAX_BYTES:
        raise ledger.Conflict("File size changed. Reselect the original PDF.")
    data = file.read(settings.MAX_BYTES + 1)
    if hashlib.sha256(data).hexdigest() != item.sha256:
        raise ledger.Conflict("Content changed. Reselect the original PDF.")
    with transaction.atomic():
        batch = owned(user, pk)
        ticket = batch.items.get(pk=key)
        if ticket.original_id:
            return receipt(ticket)
        require_admission()
        if (
            batch.cancelled
            or batch.archived
            or ticket.status != "awaiting"
            or ticket.version != version
        ):
            raise ledger.Conflict("The selection changed. Refresh the batch before retrying.")
        if not data.startswith(b"%PDF-"):
            end(ticket, "failed", BAD_FILE)
            audit(batch, "reject", ticket)
            return receipt(ticket)
        if not begin(ticket, "uploading", len(data)):
            audit(batch, "space", ticket)
            return receipt(ticket)
    path = folder(ticket, ticket.attempt_id)
    keep = False
    try:
        error = ""
        try:
            path.mkdir(parents=True, exist_ok=False)
            with (path / "original").open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            sync_folder(path)
        except OSError:
            error = "The PDF could not be stored. Check storage and retry."
        with transaction.atomic():
            row = current(ticket)
            if not row:
                raise ledger.Conflict("Upload no longer active. Check the batch status.")
            if not error:
                row.original_id = ticket.attempt_id
            end(row, "failed" if error else "queued", error)
            audit(batch, "upload.failed" if error else "upload", row)
        keep = not error
        return receipt(row)
    finally:
        if not keep:
            discard(ticket, path)


@transaction.atomic
def command(user, pk, data):
    batch = owned(user, pk)
    request_id = uuid_key(data.get("request_id"))
    digest = ledger.digest(data).hex()
    prior = BatchCommand.objects.filter(batch=batch, request_id=request_id).first()
    if prior:
        if prior.fingerprint != digest:
            raise ledger.Conflict("This request ID was already used.")
        return prior.receipt
    item = get_object_or_404(batch.items, pk=uuid_key(data["item"])) if data.get("item") else None
    target = item or batch
    action = data.get("action")
    if batch.archived or data.get("version") != target.version:
        raise ledger.Conflict("This selection changed. Refresh before continuing.")
    if action == "archive" and not item:
        if batch.items.filter(status__in=ACTIVE).exists():
            raise ledger.Conflict("Finish or cancel outstanding work first.")
        batch.archived = True
        batch.archived_at = timezone.now()
        batch.config["retention_days"] = settings.BATCH_RETENTION_DAYS
        status = "archived"
    elif action == "cancel":
        if batch.cancelled or (item and item.status not in ACTIVE):
            raise ledger.Conflict("Already finished. Refresh to see current results.")
        pending = batch.items.filter(status__in=ACTIVE)
        if item:
            pending = pending.filter(pk=item.pk)
        else:
            batch.cancelled = True
        BatchAttempt.objects.filter(item__in=pending, outcome="").update(outcome="cancelled")
        pending.update(status="cancelled", version=F("version") + 1, error="")
        status = "cancelled"
    elif action == "retry" and not batch.cancelled:
        require_admission()
        failed = (
            batch.items.filter(status="failed")
            .exclude(sha256="")
            .exclude(error=BAD_FILE)
            .filter(size__gt=0, size__lte=settings.MAX_BYTES)
        )
        if item:
            failed = failed.filter(pk=item.pk)
        if not failed.exists():
            raise ledger.Conflict("No retryable failures. Replace invalid files in a new batch.")
        for missing, state in ((True, "awaiting"), (False, "queued")):
            failed.filter(original_id__isnull=missing).update(
                tries=0, status=state, version=F("version") + 1, error=""
            )
        if item:
            Batch.objects.filter(pk=batch.pk).update(version=F("version") + 1)
        status = "retry"
    else:
        raise Invalid("Unsupported action for this batch.")
    if item:
        item.refresh_from_db()
        result = receipt(item)
    else:
        batch.version += 1
        batch.save()
        result = {"id": str(batch.pk), "status": status, "version": batch.version}
    audit(batch, action, item)
    BatchCommand.objects.create(
        batch=batch, request_id=request_id, fingerprint=digest, receipt=result
    )
    return result
