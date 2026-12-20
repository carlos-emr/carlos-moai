# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""One clinic and EMR binding per installation. The first two tables come from ledger.sql."""

import uuid

from django.conf import settings
from django.db import models


class Binding(models.Model):
    scope_id = models.BinaryField(primary_key=True)
    deployment_id = models.BinaryField()
    site_id = models.BinaryField()
    adapter_key = models.TextField()
    contract_major = models.IntegerField(default=1)
    stopped = models.BooleanField(default=True)
    control_epoch = models.IntegerField(default=0)

    class Meta:
        managed = False
        db_table = "binding"


class Work(models.Model):
    work_id = models.BinaryField(primary_key=True)
    scope_id = models.BinaryField()
    submission = models.BinaryField()
    revision = models.BinaryField()
    input_ref = models.BinaryField()
    state = models.TextField(default="queued")
    version = models.IntegerField(default=1)
    lease_owner = models.BinaryField(null=True)
    lease_until = models.BigIntegerField(null=True)
    lease_epoch = models.IntegerField(default=0)
    available_at = models.BigIntegerField(default=0)

    class Meta:
        managed = False
        db_table = "work"


class Category(models.Model):
    key = models.SlugField(primary_key=True, max_length=40)
    native = models.CharField(max_length=60, unique=True)
    label = models.CharField(max_length=90)
    guidance = models.TextField()
    terms = models.TextField(blank=True)
    enabled = models.BooleanField(default=True)


class Document(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    work = models.OneToOneField(Work, db_constraint=False, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    source = models.CharField(max_length=20)
    mode = models.CharField(max_length=20)
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    original = models.FileField()
    sha256 = models.CharField(max_length=64)
    snapshot = models.JSONField(default=dict)
    reason = models.CharField(max_length=200, blank=True)
    claimed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    claim_until = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["mode", "created"]), models.Index(fields=["sha256"])]

    @property
    def reference(self):
        return self.id.hex[:8].upper()

    @property
    def simulated(self):
        return self.source == "simulator"


class Prediction(models.Model):
    document = models.OneToOneField(
        Document, primary_key=True, on_delete=models.PROTECT, related_name="prediction"
    )
    created = models.DateTimeField(auto_now_add=True)
    fields = models.JSONField()
    evidence = models.JSONField()
    pages = models.IntegerField()
    epoch = models.PositiveIntegerField()


class Observation(models.Model):
    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name="observations")
    created = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    fields = models.JSONField()
    origin = models.CharField(max_length=20)
    reference = models.CharField(max_length=100)


class Review(models.Model):
    observation = models.ForeignKey(Observation, on_delete=models.PROTECT, related_name="reviews")
    created = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    finding = models.CharField(max_length=32)
    note = models.CharField(max_length=400, blank=True)


class Filing(models.Model):
    """Protected request for one ledger operation. Only the worker can dispatch it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name="filings")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    plan = models.JSONField()
    created = models.DateTimeField(auto_now_add=True)
    receipt = models.JSONField(null=True)


class SimulatedEffect(models.Model):
    """The simulator's durable operation lookup survives a worker restart."""

    operation = models.UUIDField(primary_key=True)
    submission = models.BinaryField(unique=True)
    receipt = models.JSONField()


class LoginLimit(models.Model):
    bucket = models.CharField(primary_key=True, max_length=64)
    starts = models.DateTimeField()
    failures = models.PositiveIntegerField(default=0)


class Policy(models.Model):
    """One clinic per volume. Automation covers enabled patient types in the training simulator."""

    key = models.PositiveSmallIntegerField(primary_key=True, default=1)
    automatic = models.BooleanField(default=False)
    activation = models.UUIDField(default=uuid.uuid4)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    updated = models.DateTimeField(auto_now=True)
    type_map = models.JSONField(default=dict, blank=True)

    @classmethod
    def mappings(cls):
        return cls.objects.filter(pk=1).values_list("type_map", flat=True).first() or {}


class Batch(models.Model):
    """Private, read-only trials. No Document, Work or dispatch relationship."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    scope_id = models.BinaryField()
    created = models.DateTimeField(auto_now_add=True)
    manifest = models.CharField(max_length=64)
    config = models.JSONField(default=dict)
    model_version = models.CharField(max_length=255, blank=True)
    version = models.PositiveIntegerField(default=1)
    cancelled = models.BooleanField(default=False)
    archived = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ("-created",)


class BatchItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="items")
    position = models.PositiveIntegerField()
    name = models.CharField(max_length=255)
    size = models.PositiveBigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    duplicate = models.BooleanField(default=False)
    status = models.CharField(max_length=16, default="awaiting", db_index=True)
    version = models.PositiveIntegerField(default=1)
    error = models.CharField(max_length=255, blank=True)
    lease_until = models.DateTimeField(null=True)
    attempt_id = models.UUIDField(null=True)
    reserved = models.PositiveBigIntegerField(default=0)
    tries = models.PositiveIntegerField(default=0)
    original_id = models.UUIDField(null=True)
    render_id = models.UUIDField(null=True)
    page_digests = models.JSONField(default=list)
    pages = models.PositiveIntegerField(default=0)
    result = models.JSONField(default=dict)
    review = models.CharField(max_length=8, blank=True)
    review_version = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("position",)
        constraints = (
            models.UniqueConstraint(fields=["batch", "position"], name="batch_position"),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "awaiting",
                        "uploading",
                        "queued",
                        "processing",
                        "failed",
                        "ready",
                        "cancelled",
                    ]
                ),
                name="batch_status",
            ),
        )


class BatchAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    item = models.ForeignKey(BatchItem, on_delete=models.CASCADE, related_name="attempts")
    created = models.DateTimeField(auto_now_add=True)
    phase = models.CharField(max_length=16)
    version = models.PositiveIntegerField()
    outcome = models.CharField(max_length=24, blank=True)
    error = models.CharField(max_length=255, blank=True)


class BatchCommand(models.Model):
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE)
    request_id = models.UUIDField()
    fingerprint = models.CharField(max_length=64)
    receipt = models.JSONField()

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=["batch", "request_id"], name="batch_command_id"),
        )


class BatchFeedback(models.Model):
    item = models.ForeignKey(BatchItem, on_delete=models.CASCADE, related_name="feedback")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    version = models.PositiveIntegerField()
    request_id = models.UUIDField()
    verdict = models.CharField(max_length=8)
    reason = models.CharField(max_length=120, blank=True)
    correction = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=["item", "version"], name="batch_review_version"),
            models.UniqueConstraint(fields=["item", "request_id"], name="batch_review_request"),
        )


class BatchWorker(models.Model):
    """Last compatible worker heartbeat for this installation."""

    key = models.PositiveIntegerField(primary_key=True, default=1)
    seen = models.DateTimeField()
