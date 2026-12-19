# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from moai import ledger
from moai.models import Document


class Command(BaseCommand):
    help = "Prepare an isolated training volume with an operator-created supervisor."

    def handle(self, *args, **options):
        if not settings.DEMO or ledger.binding().adapter_key != "simulator":
            raise CommandError("Choose a training volume.")
        if not get_user_model().objects.filter(is_superuser=True, is_active=True).exists():
            self.stdout.write("Choose a local supervisor login for this training instance.")
            call_command("createsuperuser", interactive=True)
        if not Document.objects.exists():
            call_command("seed_demo")
