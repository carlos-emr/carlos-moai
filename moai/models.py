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
