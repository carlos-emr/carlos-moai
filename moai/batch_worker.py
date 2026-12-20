# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Lease local preview work without sharing the clinical dispatch queue."""

import hashlib
import os
import subprocess
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import batch_analysis, batches, ledger, workflow
from .models import BatchItem, BatchWorker


def recover(now):
    for row in BatchItem.objects.select_related("batch").filter(
        lease_until__lte=now, batch__scope_id=ledger.binding().pk
    )[:32]:
        if row.status == "cancelled":
            BatchItem.objects.filter(pk=row.pk).update(
                reserved=0, attempt_id=None, lease_until=None
            )
        elif row.status == "processing":
            if row.tries >= 3:
                batches.end(
                    row, "failed", "Worker stopped repeatedly. Check service health and retry."
                )
            else:
                batches.end(row, "queued", "Worker interrupted. Queued for another attempt.")
        elif row.status == "uploading":
            batches.end(row, "awaiting", "Upload interrupted. Reselect the original PDF.")
        batches.audit(row.batch, "recover", row, worker=True)


@transaction.atomic
def claim():
    now = timezone.now()
    if not BatchWorker.objects.filter(seen__gte=now - timedelta(seconds=30)).exists():
        BatchWorker.objects.update_or_create(pk=1, defaults={"seen": now})
    recover(now)
    row = (
        BatchItem.objects.select_related("batch")
        .filter(
            status="queued",
            batch__scope_id=ledger.binding().pk,
            batch__cancelled=False,
            batch__archived=False,
        )
        .order_by("batch__created", "position")
        .first()
    )
    if not row:
        return None
    row.tries += 1
    if not batches.begin(row, "processing", batches.RENDER_LIMIT):
        batches.audit(row.batch, "space", row, worker=True)
    return row


@transaction.atomic
def pin(ticket, engine):
    row = batches.current(ticket)
    if not row:
        return False
    batch = row.batch
    if batch.model_version and engine != batch.model_version:
        raise batch_analysis.AnalysisError(
            "The worker configuration changed. Restore it or start a new batch."
        )
    if not batch.model_version:
        batch.model_version = engine
        batch.save(update_fields=["model_version"])
    return True


def prepare(ticket, path):
    with (batches.folder(ticket, ticket.original_id) / "original").open("rb") as source:
        raw = source.read(settings.MAX_BYTES + 1)
    if len(raw) != ticket.size or hashlib.sha256(raw).hexdigest() != ticket.sha256:
        raise batch_analysis.AnalysisError("Original PDF changed. Select it again in a new batch.")
    pages = workflow.decode(raw, path, render_limit=batches.RENDER_LIMIT)
    if not pages:
        raise ValueError("empty")
    hashes = []
    for number in range(1, len(pages) + 1):
        with (path / f"{number}.jpg").open("rb") as stream:
            image = stream.read()
            if not image:
                raise ValueError("missing page")
            hashes.append(hashlib.sha256(image).hexdigest())
            os.fsync(stream.fileno())
    batches.sync_folder(path)
    result = batch_analysis.analyze(
        pages, ticket.sha256, ticket.batch.config, duplicate=ticket.duplicate
    )
    return result, hashes


def process(ticket):
    path = batches.folder(ticket, ticket.attempt_id)
    keep = False
    created = False
    try:
        reason = ""
        try:
            if not pin(ticket, batch_analysis.model_version()):
                batches.release_cancelled(ticket)
                return
            try:
                path.mkdir(parents=True, exist_ok=False)
                created = True
            except FileExistsError:
                # Only the writer that created this directory may publish or discard it.
                return
            result, hashes = prepare(ticket, path)
        except batch_analysis.AnalysisError as error:
            reason = str(error)
        except (ValueError, subprocess.SubprocessError):
            reason = "Could not safely read every page. Check the PDF for damage, protection or page limits."
        except OSError:
            reason = "The original or its page images are unavailable. Check storage and retry."
        except Exception as exc:  # noqa: BLE001 - isolate a single document failure
            # Untrusted documents cannot stop service to other submissions.
            reason = f"Analysis failed ({type(exc).__name__}). Check the worker installation before retrying."
        with transaction.atomic():
            row = batches.current(ticket)
            if not row:
                return
            if reason:
                batches.end(row, "failed", reason)
            else:
                row.result = result
                row.render_id = ticket.attempt_id
                row.pages = len(hashes)
                row.page_digests = hashes
                batches.end(row, "ready")
            batches.audit(row.batch, row.status, row, worker=True)
        keep = not reason
    finally:
        if created and not keep:
            batches.discard(ticket, path)


def tick():
    ticket = claim()
    if ticket is None:
        return False
    if ticket.status == "processing":
        process(ticket)
    return True
