import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from moai import ledger, workflow


class Command(BaseCommand):
    help = "Claim due work and reconcile remote outcomes. --once drains the current queue."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **opts):
        ledger.binding()
        while True:
            close_old_connections()
            try:
                if workflow.tick():
                    continue
            except ledger.Conflict:
                continue
            if opts["once"]:
                return
            time.sleep(1)
