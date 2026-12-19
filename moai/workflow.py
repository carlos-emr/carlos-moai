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

from . import ledger, skills
from .adapters import simulator
from .models import Category, Document, Observation, Prediction, Review, Work

Conflict = ledger.Conflict
MODES = ("preview", "shadow")
FIELDS = (
    ("action", "Disposition"),
    ("mail", "Mail classification"),
    ("chart", "Chart"),
    ("type", "Document type"),
    ("title", "Description"),
    ("date", "Observation date"),
    ("recipients", "Recipients"),
    ("queue", "Queue"),
)


def enqueue(
    data, actor, mode="preview", *, source="upload", identity=None, revision=None, metadata=None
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


def decode(data, path):
    """Use the same bounded child process for office documents and synthetic benchmarks."""
    env = {
        "MOAI_TESSDATA": os.getenv("MOAI_TESSDATA", "/usr/share/tesseract-ocr/5/tessdata"),
        "OMP_THREAD_LIMIT": "1",
    }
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
    facts = skills.propose(
        pages,
        doc.snapshot["categories"],
        trusted=trusted,
        candidates=[simulator.PATIENT] if trusted else [],
        recipients=simulator.PROVIDERS if trusted else [],
    )
    return facts, len(pages)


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
            evidence = facts.pop("evidence")
            Prediction.objects.create(
                document=doc,
                fields=facts,
                evidence=evidence,
                pages=count,
                epoch=doc.snapshot["epoch"],
            )
            ledger.advance(doc, "previewed" if doc.mode in MODES else "review")
            ledger.audit("analyze", None, doc, facts["action"])
            if doc.mode == "automatic" and not facts["holds"]:
                try:
                    ledger.reserve(doc)
                except Conflict:
                    ledger.audit("automatic", None, doc, "held")


def tick():
    if ledger.reconcile() or ledger.dispatch():
        return True
    job = ledger.claim()
    if job:
        process(job)
        return True
    return False


def compare(doc, observation):
    if not observation:
        return "Awaiting outcome", []
    predicted = doc.prediction.fields
    lines = []
    for key, label in FIELDS:
        if (
            key == "mail"
            and not observation.fields.get("mail")
            and predicted.get("mail") not in ("Junk", "Office")
        ):
            continue
        if (
            key not in ("action", "mail")
            and predicted["action"] == observation.fields.get("action") == "Hold"
        ):
            continue
        a = predicted.get(key)
        b = observation.fields.get(key)
        if key == "recipients":
            a = ", ".join(sorted(a)) if a else None
            b = ", ".join(sorted(b)) if b is not None else None
        state = "Unknown" if a in (None, "") or b is None else "Match" if a == b else "Different"
        lines.append((label, a, b, state))
    if observation.origin == "CARLOS":
        lines.append(("Filing time", "After prediction", None, "Unknown"))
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
