# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('moai', '0004_batch_preview'),
    ]

    operations = [
        migrations.AddField(
            model_name='policy',
            name='type_map',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
