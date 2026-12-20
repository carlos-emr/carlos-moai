# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""One short SQLite transaction per transition. Never hold a transaction over I/O."""

import json
import time
from datetime import timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from . import skills
from .models import Binding, Category, Document, Filing, Policy, Work


class Conflict(Exception):
    """A safe reason suitable for staff."""


def clock():
    return time.time_ns() // 1_000_000


def binding():
    row = Binding.objects.get()
    if row.adapter_key != ("simulator" if settings.DEMO else "carlos"):
        raise Conflict("This ledger belongs to another target. Use a separate clinic volume.")
    return row


def identifier(user):
    return UUID(int=user.pk if user else 0).bytes


def execute(query, *params):
    with connection.cursor() as cursor:
        cursor.execute(query, params)
        return cursor.fetchall() if cursor.description else cursor.rowcount


def audit(action, actor=None, doc=None, outcome="ok", operation=None):
    execute(
        """INSERT INTO audit_event(scope_id,actor_id,correlation_id,work_id,operation_id,action_code,outcome_code)
               VALUES(%s,%s,%s,%s,%s,%s,%s)""",
        binding().pk,
        identifier(actor),
        uuid4().bytes,
        doc.work_id if doc else None,
        operation.bytes if operation else None,
        action,
        outcome,
    )


def locked(doc_id, version=None):
    doc = Document.objects.select_related("work").get(pk=doc_id)
    if version is not None and str(doc.work.version) != str(version):
        raise Conflict("The record has changed. Refresh and review it again.")
    return doc


def advance(doc, state):
    work = doc.work
    work.state = state
    work.version += 1
    work.lease_until = work.lease_owner = None
    work.save(update_fields=["state", "version", "lease_until", "lease_owner"])


@transaction.atomic
def claim():
    now = clock()
    item = (
        Work.objects.filter(
            Q(state="queued") | Q(state="analyzing", lease_until__lte=now), available_at__lte=now
        )
        .order_by("available_at", "work_id")
        .first()
    )
    if item is None:
        return None
    item.lease_owner = uuid4().bytes
    item.lease_until = now + 150000
    item.lease_epoch += 1
    item.version += 1
    item.state = "analyzing"
    item.save()
    return Document.objects.get(work=item).pk, item.version


@transaction.atomic
def controls(mode, user):
    if (
        not user.is_superuser
        or not settings.DEMO
        or mode not in ("stopped", "assisted", "automatic")
    ):
        raise Conflict("Only a supervisor can configure simulation.")
    row = binding()
    row.stopped = mode == "stopped"
    row.control_epoch += 1
    row.save(update_fields=["stopped", "control_epoch"])
    Policy.objects.update_or_create(
        pk=1, defaults={"owner": user, "automatic": mode == "automatic", "activation": uuid4()}
    )
    audit("simulation." + mode, user)


def digest(plan):
    return sha256(
        json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).digest()


def automatic_enabled():
    return (
        settings.DEMO
        and not binding().stopped
        and Policy.objects.filter(
            pk=1, automatic=True, owner__is_active=True, owner__is_superuser=True
        ).exists()
    )


def active_type(doc, plan):
    """Require the same enabled patient type at intake, approval and dispatch."""
    key, native = plan["category"], plan["type"]
    original = doc.snapshot.get("categories", {}).get(key)
    return (
        isinstance(original, dict)
        and original.get("native") == native
        and Category.objects.filter(pk=key, native=native, enabled=True).exists()
    )


@transaction.atomic
def reserve(doc, actor=None, changes=None, session_expiry=None):
    """All task plans pass this gate. No live CARLOS write adapter is registered."""
    from .adapters import simulator

    doc = locked(doc.pk, doc.work.version)
    auth = binding()
    automatic = actor is None
    mode = "automatic" if automatic else "assisted"
    if (
        auth.stopped
        or not simulator.eligible(doc)
        or doc.mode != mode
        or doc.work.state != "review"
    ):
        raise Conflict("This item cannot be assigned in the current mode.")
    if automatic and (not automatic_enabled() or doc.snapshot.get("epoch") != auth.control_epoch):
        raise Conflict("Automation is paused or the profile changed.")
    if not automatic and not (actor.is_active and actor.is_staff):
        raise Conflict("A current reviewer account is required.")
    proposal = doc.prediction.fields
    if doc.prediction.epoch != auth.control_epoch or not skills.ready_to_assign(proposal):
        raise Conflict("The proposal is on hold or the configuration changed.")
    if not simulator.valid_route(proposal):
        raise Conflict("The inbox destination or copy policy changed.")
    if not active_type(doc, proposal):
        raise Conflict("The selected document type is no longer active.")
    if execute(
        """SELECT 1 FROM operation WHERE scope_id=%s AND submission=%s AND state<>'no_effect'
                  AND effect IN ('file','import')""",
        auth.pk,
        doc.work.submission,
    ):
        raise Conflict("This submission already has a recorded action. Check its receipt.")
    now = timezone.now()
    expiry = now + timedelta(minutes=5 if automatic else 15)
    if session_expiry is not None:
        expiry = min(expiry, session_expiry)
        if expiry <= now:
            raise Conflict("Sign in again to approve this action.")
    plan = {
        **proposal,
        "document": str(doc.pk),
        "sha256": doc.sha256,
        "validUntil": expiry.isoformat(),
    }
    if changes:
        if automatic or set(changes) - {"title", "date"}:
            raise Conflict("Invalid change to the approved plan.")
        plan.update(changes)
        if not skills.ready_to_assign(plan):
            raise Conflict("Review the title and observation date.")
    # Existing SQLite ledgers use the file family as the exclusive document slot.
    # The distinct step, action and dispatch checks exclude legacy chart-filing plans.
    filing = Filing.objects.create(document=doc, reviewer=actor, plan=plan)
    ref = filing.pk.bytes
    activation = Policy.objects.get(pk=1).activation.bytes if automatic else None
    execute(
        """INSERT INTO decision(scope_id,work_id,decision_id,profile_revision,step_key,effect,purpose,
                control_epoch,mode,principal_id,reviewer_id,activation_id,plan_ref,plan_digest,issued_at,expires_at)
                VALUES(%s,%s,%s,%s,'assign-provider-inbox','file',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        auth.pk,
        doc.work_id,
        ref,
        UUID(int=auth.control_epoch).bytes,
        doc.work_id,
        auth.control_epoch,
        mode,
        identifier(actor),
        None if automatic else identifier(actor),
        activation,
        ref,
        digest(plan),
        int(now.timestamp() * 1000),
        int(expiry.timestamp() * 1000),
    )
    execute(
        """INSERT INTO operation(scope_id,operation_id,work_id,submission,decision_id,mode,effect,purpose)
               VALUES(%s,%s,%s,%s,%s,%s,'file',%s)""",
        auth.pk,
        ref,
        doc.work_id,
        doc.work.submission,
        ref,
        mode,
        doc.work_id,
    )
    if doc.reason:
        doc.reason = ""
        doc.save(update_fields=["reason"])
    advance(doc, "applying")
    audit("inbox.reserve", actor, doc, mode, filing.pk)
    return filing


def mark(filing, old, state, terminal=False):
    updated = execute(
        """UPDATE operation SET state=%s,changed_at=%s,receipt_ref=%s
                       WHERE operation_id=%s AND state=%s""",
        state,
        clock(),
        filing.pk.bytes if terminal else None,
        filing.pk.bytes,
        old,
    )
    if updated != 1:
        raise Conflict("Another worker has this operation.")


def refused(filing, prior, code):
    mark(filing, prior, "no_effect", True)
    filing.receipt = {"state": "noEffect", "code": code}
    filing.save(update_fields=["receipt"])
    doc = filing.document
    doc.reason = "No change was made. The approval expired or was withdrawn."
    doc.save(update_fields=["reason"])
    advance(doc, "review")
    audit("inbox.refused", None, doc, code, filing.pk)


@transaction.atomic
def next_dispatch():
    from .adapters import simulator

    rows = execute("""SELECT operation_id,control_epoch,expires_at,plan_digest FROM operation
                    JOIN decision USING(scope_id,decision_id) WHERE state='reserved'
                    ORDER BY changed_at LIMIT 1""")
    if not rows:
        return None
    key, epoch, expiry, approved = rows[0]
    filing = Filing.objects.select_related("document__work", "reviewer").get(pk=UUID(bytes=key))
    doc = filing.document
    row = binding()
    actor = filing.reviewer
    valid_user = (actor.is_active and actor.is_staff) if actor else automatic_enabled()
    if (
        row.stopped
        or epoch != row.control_epoch
        or not valid_user
        or expiry <= clock()
        or digest(filing.plan) != approved
        or not settings.DEMO
        or not doc.simulated
        or doc.mode not in ("automatic", "assisted")
        or not skills.ready_to_assign(filing.plan)
        or not simulator.valid_route(filing.plan)
        or not active_type(doc, filing.plan)
    ):
        refused(filing, "reserved", "invalidated")
        return False
    mark(filing, "reserved", "sending")
    advance(doc, "verify")
    audit("inbox.send", actor, doc, "simulator", filing.pk)
    return filing


@transaction.atomic
def record(filing, receipt):
    from .adapters import simulator

    filing = Filing.objects.select_related("document__work").get(pk=filing.pk)
    doc = filing.document
    row = execute("SELECT state FROM operation WHERE operation_id=%s", filing.pk.bytes)[0][0]
    if row == "verified":
        return
    if row not in ("sending", "uncertain"):
        raise Conflict("Unexpected operation state.")
    if receipt and receipt.get("state") == "noEffect" and row == "sending":
        refused(filing, row, receipt["code"])
        return
    if (
        receipt
        and simulator.lookup(filing.pk) == receipt
        and simulator.verified(filing.pk, filing.plan, receipt)
    ):
        mark(filing, row, "verified", True)
        filing.receipt = receipt
        filing.save(update_fields=["receipt"])
        execute(
            """INSERT INTO office_check(scope_id,operation_id,owner_id,due_at)
                   VALUES(%s,%s,%s,%s)""",
            binding().pk,
            filing.pk.bytes,
            identifier(filing.reviewer or Policy.objects.get(pk=1).owner),
            clock() + 86400000,
        )
        advance(doc, "closed")
        audit("inbox.verified", None, doc, "verified", filing.pk)
    else:
        mark(filing, row, "uncertain")
        advance(doc, "reconcile")
        row = binding()
        row.stopped = True
        row.control_epoch += 1
        row.save(update_fields=["stopped", "control_epoch"])
        audit("inbox.hold", None, doc, "uncertain", filing.pk)


def reconcile():
    from .adapters import simulator

    # A lost response never authorizes another send.
    rows = execute(
        """SELECT operation_id FROM operation
                   WHERE state='sending' AND changed_at<=%s ORDER BY changed_at LIMIT 1""",
        clock() - 60000,
    )
    if not rows:
        return False
    filing = Filing.objects.get(pk=UUID(bytes=rows[0][0]))
    record(filing, simulator.lookup(filing.pk))
    return True


def dispatch():
    from .adapters import simulator

    filing = next_dispatch()
    if not filing:
        return filing is False
    try:
        receipt = simulator.assign(filing.document, filing.pk, filing.plan)
    except Exception:
        receipt = simulator.lookup(filing.pk)
    record(filing, receipt)
    return True


def checks():
    return [
        UUID(bytes=r[0])
        for r in execute(
            "SELECT operation_id FROM office_check WHERE checked_at IS NULL ORDER BY due_at"
        )
    ]


@transaction.atomic
def office_check(filing, actor, result):
    if not actor.is_staff or result not in ("confirmed", "correction"):
        raise Conflict("Invalid review.")
    if (
        execute(
            """UPDATE office_check SET reviewer_id=%s,checked_at=%s,result=%s
                  WHERE operation_id=%s AND checked_at IS NULL""",
            identifier(actor),
            clock(),
            result,
            filing.pk.bytes,
        )
        != 1
    ):
        raise Conflict("This office check has already been recorded.")
    if result == "correction":
        row = binding()
        row.stopped = True
        row.control_epoch += 1
        row.save(update_fields=["stopped", "control_epoch"])
        advance(filing.document, "reconcile")
    audit("office.check", actor, filing.document, result, filing.pk)
