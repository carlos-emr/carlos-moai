# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import json
import sys

from django.core.management.base import BaseCommand, CommandError

from moai.evaluation import CASES, CATEGORIES, baseline, score, validate


class Command(BaseCommand):
    help = "Score the rules and optional model responses on the same synthetic cases."
    requires_system_checks = []

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument(
            "--inputs", action="store_true", help="Emit unlabeled cases as JSON Lines."
        )
        group.add_argument(
            "--responses", action="store_true", help="Read one JSON object per case from stdin."
        )

    def handle(self, *args, **opts):
        if opts["inputs"]:
            for case in CASES:
                self.stdout.write(json.dumps({k: case[k] for k in ("id", "pages")}))
            return
        results = {"rules": score(lambda _, pages: baseline(pages))}
        if opts["responses"]:
            # Keep IDs outside model control. Require exactly one line per case, in input order.
            stream = sys.stdin.buffer

            def model(key, pages):
                line = stream.readline(4200)
                if not line or len(line) >= 4200 or not line.startswith(key.encode() + b"\t"):
                    raise CommandError(
                        "Expected one bounded, tab-separated response per case in order."
                    )
                return validate(line.partition(b"\t")[2].rstrip(b"\r\n"), pages, CATEGORIES)

            results["candidate"] = score(model)
            if stream.read(1):
                raise CommandError("Unexpected additional responses.")
        self.stdout.write(json.dumps(results, indent=2))
