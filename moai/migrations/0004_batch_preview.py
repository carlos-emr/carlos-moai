# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only
import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('moai', '0003_policy'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='BatchWorker',
            fields=[
                ('key', models.PositiveIntegerField(default=1, primary_key=True, serialize=False)),
                ('seen', models.DateTimeField()),
            ],
        ),
        migrations.CreateModel(
            name='Batch',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('scope_id', models.BinaryField()),
                ('created', models.DateTimeField(auto_now_add=True)),
                ('manifest', models.CharField(max_length=64)),
                ('config', models.JSONField(default=dict)),
                ('model_version', models.CharField(blank=True, max_length=255)),
                ('version', models.PositiveIntegerField(default=1)),
                ('cancelled', models.BooleanField(default=False)),
                ('archived', models.BooleanField(default=False)),
                ('archived_at', models.DateTimeField(null=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ('-created',),
            },
        ),
        migrations.CreateModel(
            name='BatchItem',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('position', models.PositiveIntegerField()),
                ('name', models.CharField(max_length=255)),
                ('size', models.PositiveBigIntegerField(default=0)),
                ('sha256', models.CharField(blank=True, max_length=64)),
                ('duplicate', models.BooleanField(default=False)),
                ('status', models.CharField(db_index=True, default='awaiting', max_length=16)),
                ('version', models.PositiveIntegerField(default=1)),
                ('error', models.CharField(blank=True, max_length=255)),
                ('lease_until', models.DateTimeField(null=True)),
                ('attempt_id', models.UUIDField(null=True)),
                ('reserved', models.PositiveBigIntegerField(default=0)),
                ('tries', models.PositiveIntegerField(default=0)),
                ('original_id', models.UUIDField(null=True)),
                ('render_id', models.UUIDField(null=True)),
                ('page_digests', models.JSONField(default=list)),
                ('pages', models.PositiveIntegerField(default=0)),
                ('result', models.JSONField(default=dict)),
                ('review', models.CharField(blank=True, max_length=8)),
                ('review_version', models.PositiveIntegerField(default=0)),
                ('batch', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='items', to='moai.batch')),
            ],
            options={
                'ordering': ('position',),
            },
        ),
        migrations.CreateModel(
            name='BatchFeedback',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created', models.DateTimeField(auto_now_add=True)),
                ('version', models.PositiveIntegerField()),
                ('request_id', models.UUIDField()),
                ('verdict', models.CharField(max_length=8)),
                ('reason', models.CharField(blank=True, max_length=120)),
                ('correction', models.CharField(blank=True, max_length=500)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('item', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='feedback', to='moai.batchitem')),
            ],
        ),
        migrations.CreateModel(
            name='BatchAttempt',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created', models.DateTimeField(auto_now_add=True)),
                ('phase', models.CharField(max_length=16)),
                ('version', models.PositiveIntegerField()),
                ('outcome', models.CharField(blank=True, max_length=24)),
                ('error', models.CharField(blank=True, max_length=255)),
                ('item', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='attempts', to='moai.batchitem')),
            ],
        ),
        migrations.CreateModel(
            name='BatchCommand',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('request_id', models.UUIDField()),
                ('fingerprint', models.CharField(max_length=64)),
                ('receipt', models.JSONField()),
                ('batch', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='moai.batch')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('batch', 'request_id'), name='batch_command_id')],
            },
        ),
        migrations.AddConstraint(
            model_name='batchitem',
            constraint=models.UniqueConstraint(fields=('batch', 'position'), name='batch_position'),
        ),
        migrations.AddConstraint(
            model_name='batchitem',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['awaiting', 'uploading', 'queued', 'processing', 'failed', 'ready', 'cancelled'])), name='batch_status'),
        ),
        migrations.AddConstraint(
            model_name='batchfeedback',
            constraint=models.UniqueConstraint(fields=('item', 'version'), name='batch_review_version'),
        ),
        migrations.AddConstraint(
            model_name='batchfeedback',
            constraint=models.UniqueConstraint(fields=('item', 'request_id'), name='batch_review_request'),
        ),
    ]
