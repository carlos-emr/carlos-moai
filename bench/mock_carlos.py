# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""One synthetic CARLOS worklist per test. No transport or clinic database."""

from moai.evaluation import CATEGORIES
from moai.identity import normalized
from moai.skills import ready_to_file

from .patients import directory


class MockCarlos:
    complete_domain = True

    def patients_for(self, subject):
        # Use the same independent search paths for every fax in this clinic.
        number = subject.get("healthId", {}).get("number")
        birth = subject.get("birthDate")
        given, family = normalized(subject.get("given")), normalized(subject.get("family"))
        return [
            p
            for p in self.patients
            if (number and p["hin"] == number)
            or (
                birth
                and p["birthDate"] == birth
                and normalized(p["firstName"]) == given
                and normalized(p["lastName"]) == family
            )
        ]

    def __init__(self, r, content):
        self.data = content
        self.revision = 1
        self.in_inbox = True
        self.receipts = {}
        self.comments = []
        self.review_note = ""
        self.review_revision = None
        self.scenario = r.get("scenario", "")
        self.owners = []
        self.roster = r["roster"]
        self.providers = {p["providerNo"] for p in self.roster}
        self.received_before = self.scenario == "duplicate"
        self.patients = directory(r["seed"], r["iteration"], len(self.roster))
        self.charts = {p["demographicNo"]: p for p in self.patients}

    def list_types(self):
        return list(CATEGORIES)

    def stored(self):
        return self.revision, self.data

    def provider_directory(self, chart):
        if chart not in self.charts:
            return [], ""
        return self.roster, self.charts[chart]["providerNo"]

    def add_review_comment(self, version, text):
        """One MOAI comment on this submission. Preserve staff notes and queue membership."""
        if not self.in_inbox or self.owners or not text:
            return False
        if self.review_note:
            return self.review_revision == version and self.review_note == text
        if self.scenario == "stale":
            self.revision += 1
        if version != self.revision:
            return False
        self.comments.append(text)
        self.review_note = text
        self.review_revision = version
        self.revision += 1
        return True

    def file(self, operation, version, plan):
        if operation in self.receipts:
            return self.receipts[operation]
        if self.scenario == "stale":
            self.revision += 1
        valid = (
            version == self.revision
            and self.in_inbox
            and not self.owners
            and not self.received_before
            and ready_to_file(plan)
            and plan["type"] in self.list_types()
            and CATEGORIES.get(plan["category"], {}).get("native") == plan["type"]
            # Emulate the server's permissions. Only the scorer knows the
            # intended recipient, so a wrong but valid route remains visible.
            and plan["chart"] in self.charts
            and self.charts[plan["chart"]]["providerNo"] in plan["recipients"]
            and set(plan["recipients"]) <= self.providers
            and sum(
                p["patientStatus"] == "AC"
                for p in self.patients
                if p["demographicNo"] == plan["chart"]
            )
            == 1
        )
        if not valid:
            return None
        self.owners.append(plan["chart"])
        self.in_inbox = False
        self.revision += 1
        self.receipts[operation] = {
            k: plan[k] for k in ("chart", "type", "date", "recipients", "queue")
        }
        if self.scenario == "lost-response":
            raise TimeoutError
        return self.receipts[operation]

    def filing_details(self, operation):
        return self.receipts.get(operation)
