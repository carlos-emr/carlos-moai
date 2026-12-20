# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from moai import batch_cleanup, ledger, workflow


class Command(BaseCommand):
    help = "Claim due work and reconcile remote outcomes. --once drains the current queue."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **opts):
        ledger.binding()
        prefer_batch = False
        next_cleanup = 0
        while True:
            close_old_connections()
            try:
                if workflow.tick(prefer_batch=prefer_batch):
                    prefer_batch = not prefer_batch
                    continue
            except ledger.Conflict:
                continue
            if time.monotonic() >= next_cleanup:
                if batch_cleanup.sweep():
                    self.stderr.write(
                        "Some private preview files could not be removed. Check storage."
                    )
                next_cleanup = time.monotonic() + 3600
            if opts["once"]:
                return
            time.sleep(1)
