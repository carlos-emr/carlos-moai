# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Intake, document processing, review and reconciliation. No remote writes here."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q

from . import identity as patient_identity
from . import inference, ledger, pipeline, skills
from .adapters import simulator
from .inbox import review_comment
from .models import Category, Document, Observation, Policy, Prediction, Review, Work

Conflict = ledger.Conflict
MODES = ("preview", "shadow")
ACTIONS = {
    "Assign": "Assign to provider inbox",
    "File": "File to chart",
    "Hold": "Hold for review",
}
FIELDS = (
    ("action", "Disposition"),
    ("mail", "Mail classification"),
    ("chart", "Patient reference"),
    ("type", "Document type"),
    ("title", "Description"),
    ("date", "Observation date"),
    ("provider", "Assigned provider"),
    ("recipients", "Recipients"),
    ("queue", "Queue"),
)


def enqueue(
    data,
    actor,
    mode="preview",
    *,
    source="upload",
    identity=None,
    revision=None,
    metadata=None,
):
    if not 0 < len(data) <= settings.MAX_BYTES:
        raise Conflict("Choose a nonempty document up to 25 MiB.")
    if source == "simulator":
        if (
            not settings.DEMO
            or data != simulator.REPORT.read_bytes()
            or mode not in ("assisted", "automatic", "shadow")
        ):
            raise Conflict("Only the training fixture is available for simulation.")
    elif source not in ("upload", "carlos") or mode not in MODES:
        raise Conflict("This source is read-only.")
    if not data.startswith((b"%PDF-", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"II*\0", b"MM\0*")):
        raise Conflict("Use a PDF, JPEG, PNG or TIFF document.")
    digest = hashlib.sha256(data).hexdigest()
    pk = uuid4()
    doc = Document(id=pk, creator=actor, mode=mode, source=source, sha256=digest)
    doc.original.save(f"{pk.hex}/original", ContentFile(data), save=False)
    try:
        with transaction.atomic():
            auth = ledger.binding()
            if source == "simulator" and mode == "automatic" and not ledger.automatic_enabled():
                raise Conflict("The test automation policy is off.")
            if source == "carlos" and not identity:
                raise Conflict("CARLOS requires a stable document reference.")
            token = hashlib.sha256(json.dumps([source, identity or pk.hex]).encode()).digest()
            version = hashlib.sha256(json.dumps([revision, digest]).encode()).digest()
            if Work.objects.filter(submission=token, revision=version).exists():
                raise Conflict("This submission is already recorded.")
            doc.snapshot = {
                **(metadata or {}),
                "epoch": auth.control_epoch,
                "type_map": Policy.mappings(),
                "categories": {
                    c.key: {"label": c.label, "native": c.native, "terms": c.terms}
                    for c in Category.objects.filter(enabled=True)
                },
            }
            doc.work = Work.objects.create(
                work_id=pk.bytes,
                input_ref=pk.bytes,
                scope_id=auth.pk,
                submission=token,
                revision=version,
                available_at=ledger.clock(),
            )
            doc.save()
            ledger.audit("intake", actor, doc, mode)
        return doc
    except Exception:
        doc.original.delete(save=False)
        raise


def sample(actor, mode):
    return enqueue(simulator.REPORT.read_bytes(), actor, mode, source="simulator")


def decode(data, path, *, render_limit=None):
    """Use the same bounded child process for office documents and synthetic benchmarks."""
    env = {
        "MOAI_TESSDATA": os.getenv("MOAI_TESSDATA", "/usr/share/tesseract-ocr/5/tessdata"),
        "OMP_THREAD_LIMIT": "1",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MOAI_OCR_MODELS": os.getenv("MOAI_OCR_MODELS", ""),
    }
    if render_limit is not None:
        env["MOAI_RENDER_LIMIT"] = str(render_limit)
    result = subprocess.run(
        [sys.executable, "-I", str(settings.ROOT / "moai/extract.py")],
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        cwd=path,
        env=env,
        timeout=110,
        check=True,
    )
    return json.loads(result.stdout)


def extract(doc, path):
    with doc.original.open("rb") as src:
        data = src.read(settings.MAX_BYTES + 1)
    if hashlib.sha256(data).hexdigest() != doc.sha256:
        raise ValueError()
    pages = decode(data, path)
    trusted = simulator.eligible(doc)
    if trusted:
        facts = skills.propose(
            pages,
            doc.snapshot["categories"],
            trusted=True,
            candidates=[simulator.PATIENT],
            provider=simulator.ADDRESSEE,
            recipients=simulator.recipients(),
        )
    else:
        facts = pipeline.assess(
            pages,
            doc.snapshot["categories"],
            inference.configured(),
            type_map=doc.snapshot.get("type_map"),
        )
        # A shadow reviewer gets the same pre-seal step for every imported
        # document, so the presence of a button cannot reveal a patient hint.
        directory_step = (
            doc.source == "carlos"
            and doc.snapshot.get("directory")
            and (
                doc.mode == "shadow"
                or (patient_identity.basis(facts["subject"]) and facts["mail"] == "Patient")
            )
        )
        if not directory_step:
            facts = pipeline.resolve(facts)
    return facts, len(pages)


def save_prediction(doc, facts, pages):
    # The immutable prediction doubles as the local worklist comment. Shadow
    # reviewers only see it after they have recorded an independent outcome.
    evidence = facts.pop("evidence")
    comment = review_comment(facts)
    if comment:
        facts["reviewComment"] = comment
    Prediction.objects.create(
        document=doc, fields=facts, evidence=evidence, pages=pages, epoch=doc.snapshot["epoch"]
    )


def process(job):
    pk, version = job
    doc = ledger.locked(pk, version)
    root = Path(doc.original.path).parent
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        try:
            facts, count = extract(doc, tmp)
        except (OSError, ValueError, subprocess.SubprocessError):
            with transaction.atomic():
                doc = ledger.locked(pk, version)
                doc.reason = "Could not safely read every page. Check the original outside MOAI."
                doc.save(update_fields=["reason"])
                ledger.advance(doc, "quarantined")
                ledger.audit("decode", None, doc, "quarantined")
            return
        with transaction.atomic():
            doc = ledger.locked(pk, version)
            if doc.work.lease_until <= ledger.clock():
                raise Conflict("Lease expired")
            if (
                not doc.simulated
                and Document.objects.filter(sha256=doc.sha256).exclude(pk=pk).exists()
            ):
                facts["holds"].append("Identical content seen in another submission")
                facts.update(action="Hold", queue="Retained")
            for i in range(1, count + 1):
                Path(tmp, f"{i}.jpg").replace(root / f"{i}.jpg")
            if "subject" in facts:
                # The isolated worker has no network or CARLOS grants. Only the
                # importing staff member can run the optional read step.
                doc.snapshot["pending"] = {"facts": facts, "pages": count}
                doc.save(update_fields=["snapshot"])
                ledger.advance(doc, "review")
                ledger.audit("directory.pending", None, doc)
                return
            save_prediction(doc, facts, count)
            ledger.advance(doc, "previewed" if doc.mode in MODES else "review")
            ledger.audit("analyze", None, doc, facts["action"])
            if doc.mode == "automatic" and not facts["holds"]:
                try:
                    ledger.reserve(doc)
                except Conflict:
                    doc.reason = (
                        "MOAI review needed. Check the current assignment permissions and settings."
                    )
                    doc.save(update_fields=["reason"])
                    ledger.audit("automatic", None, doc, "held")


def finish_directory(doc, user, version, client):
    if (
        doc.source != "carlos"
        or doc.creator_id != user.pk
        or doc.mode not in MODES
        or "pending" not in doc.snapshot
        or doc.work.state != "review"
        or str(doc.work.version) != str(version)
    ):
        raise Conflict("The document is no longer waiting for a directory check.")
    if client and client.deployment != doc.snapshot["deployment"]:
        raise Conflict("The target deployment has changed.")
    # Authorize and finish transport outside the SQLite transaction.
    draft = doc.snapshot["pending"]
    facts = pipeline.resolve(draft["facts"], client)
    with transaction.atomic():
        doc = ledger.locked(doc.pk, version)
        if doc.work.state != "review" or "pending" not in doc.snapshot:
            raise Conflict("This document has already been analyzed.")
        doc.snapshot.pop("pending")
        doc.save(update_fields=["snapshot"])
        save_prediction(doc, facts, draft["pages"])
        ledger.advance(doc, "previewed")
        ledger.audit("directory.check", user, doc, "read" if client else "skipped")


def tick(*, prefer_batch=False):
    from . import batch_worker

    if ledger.reconcile() or ledger.dispatch():
        return True
    if prefer_batch and batch_worker.tick():
        return True
    job = ledger.claim()
    if job:
        process(job)
        return True
    return not prefer_batch and batch_worker.tick()


def recipient_labels(fields, *, show_copies=True):
    """Highlight copies only when the primary assignment is known."""
    recipients = fields.get("recipients")
    if recipients is None:
        return None
    if not recipients:
        return "None"
    primary = fields.get("provider") if show_copies else None
    return ", ".join(
        f"{recipient} (copy)" if primary and recipient != primary else recipient
        for recipient in sorted(recipients)
    )


def outcome_fields(fields, *, observed=False):
    """A retained item can have a review delivery but never an ordinary assignment."""
    if fields.get("action") != "Hold":
        return fields
    # Only a review route can authorize a proposed destination on a hold. Staff
    # observations record the provider and recipients directly on the outcome.
    route = fields.get("reviewRoute") or (fields if observed else {})
    return dict(fields, provider=route.get("provider"), recipients=route.get("recipients"))


def compare(doc, observation):
    if not observation:
        return "Awaiting outcome", []
    predicted = outcome_fields(doc.prediction.fields)
    actual = outcome_fields(observation.fields, observed=True)
    both_held = predicted["action"] == actual.get("action") == "Hold"
    sent = bool(actual.get("provider") or actual.get("recipients"))
    review = both_held and (
        predicted.get("reviewRoute")
        or sent
        or "Patient" in (predicted.get("mail"), actual.get("mail"))
    )
    lines = []
    for key, label in FIELDS:
        if (
            key == "mail"
            and not actual.get("mail")
            and predicted.get("mail") not in ("Junk", "Office")
        ):
            continue
        if both_held and key not in ("action", "mail"):
            if not review:
                continue
            if key in ("provider", "recipients"):
                label = "Review provider" if key == "provider" else "Review recipients"
            elif key != "chart" and (key != "queue" or not actual.get("queue")):
                continue
        # Previous chart filings did not distinguish an addressee from a copy.
        if (
            key == "provider"
            and not review
            and "Assign" not in (predicted["action"], actual.get("action"))
        ):
            continue
        a = predicted.get(key)
        b = actual.get(key)
        if key == "recipients":
            show_copies = bool(predicted.get("provider") and actual.get("provider"))
            a = recipient_labels(predicted, show_copies=show_copies) if a else None
            b = recipient_labels(actual, show_copies=show_copies)
        if review and key == "provider" and not sent and actual.get("recipients") == []:
            b = "None"
        if review and key in ("provider", "recipients") and not a and sent and b:
            state = "Different"
        elif not a or b is None or b == "":
            state = "Unknown"
        else:
            state = "Match" if a == b else "Different"
        if key == "action":
            a, b = ACTIONS.get(a, a), ACTIONS.get(b, b)
        lines.append((label, a, b, state))
    if observation.origin == "CARLOS":
        lines.append(("Action time", "After prediction", None, "Unknown"))
    statuses = {line[-1] for line in lines}
    return (
        "Discrepancy"
        if "Different" in statuses
        else "Incomplete"
        if "Unknown" in statuses
        else "Agreement"
    ), lines


@transaction.atomic
def observe(doc, user, version, actual, reference, origin="Staff"):
    doc = ledger.locked(doc.pk, version)
    if doc.mode != "shadow" or doc.work.state != "previewed" or not hasattr(doc, "prediction"):
        raise Conflict("This item cannot accept a shadow outcome.")
    row = Observation.objects.create(
        document=doc, actor=user, fields=actual, reference=reference, origin=origin
    )
    doc.work.version += 1
    doc.work.save(update_fields=["version"])
    ledger.audit("shadow.observe", user, doc, origin)
    return row


@transaction.atomic
def review(doc, user, version, finding, note):
    doc = ledger.locked(doc.pk, version)
    current = doc.observations.last()
    if (
        doc.mode != "shadow"
        or not current
        or finding not in ("agree", "correct", "escalate", "unclear")
    ):
        raise Conflict("A recorded outcome and finding are required.")
    Review.objects.create(observation=current, actor=user, finding=finding, note=note[:400])
    doc.work.version += 1
    doc.work.save(update_fields=["version"])
    ledger.audit("shadow.review", user, doc, finding)


def visibility(user):
    docs = Document.objects.select_related("work", "prediction", "creator")
    if not user.is_superuser:
        docs = docs.filter(creator=user)
    # Native chart documents are never implicitly visible to other administrators.
    return docs.filter(~Q(source="carlos") | Q(creator=user))
