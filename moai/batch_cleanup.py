# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Idempotent housekeeping for the current site's private preview vault."""

import shutil

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from . import batches, ledger
from .models import Batch, BatchAttempt


def _remove(folder):
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        pass  # Already removed before a restart.


def sweep():
    scope = ledger.binding().pk
    now = timezone.now()
    failures = 0
    # Attempt directories are never reused. Leave live leases and both published
    # references alone even when cancellation or a new retry wins the race.
    abandoned = (
        BatchAttempt.objects.filter(item__batch__scope_id=scope, created__lt=now - batches.LEASE)
        .exclude(outcome__in=("", "ready"))
        .exclude(phase="uploading", outcome="queued")
        .exclude(pk=F("item__attempt_id"))
        .exclude(pk=F("item__original_id"))
        .exclude(pk=F("item__render_id"))
        .select_related("item", "item__batch")
    )
    for attempt in abandoned.iterator():
        try:
            _remove(batches.folder(attempt.item, attempt.pk))
        except OSError:
            batches.audit(attempt.item.batch, "cleanup.failed", attempt.item, worker=True)
            failures += 1

    # Archive is read-only. Remove evidence before its ledger references so a
    # crash or storage failure leaves enough information for an idempotent retry.
    archives = Batch.objects.filter(scope_id=scope, archived=True)
    for batch in archives.iterator():
        expires = batches.expiration(batch)
        if not expires or expires > now or batch.items.filter(reserved__gt=0).exists():
            continue
        try:
            _remove(batches.storage() / batch.pk.hex)
        except OSError:
            batches.audit(batch, "expiry.failed", worker=True)
            failures += 1
            continue
        with transaction.atomic():
            expired = archives.filter(pk=batch.pk, archived_at=batch.archived_at).first()
            if expired:
                batches.audit(expired, "expire", worker=True)
                expired.delete()
    return failures
