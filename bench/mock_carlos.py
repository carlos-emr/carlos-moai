# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""One synthetic CARLOS worklist per test. No transport or clinic database."""

from moai import providers
from moai.evaluation import CATEGORIES
from moai.identity import normalized
from moai.skills import ready_to_assign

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

    def __init__(self, r, content, *, copy_primary_provider=True):
        self.data = content
        self.revision = 1
        self.in_intake = True
        self.copy_primary_provider = copy_primary_provider
        self.provider = ""
        self.unread_providers = []
        self.acknowledged = False
        self.receipts = {}
        self.comments = []
        self.review_note = ""
        self.review_revision = None
        self.scenario = r.get("scenario", "")
        self.owners = []
        self.roster = [p for p in r["roster"] if p.get("active", True)]
        self.providers = {p["providerNo"] for p in self.roster}
        self.received_before = self.scenario == "duplicate"
        self.patients = directory(r["seed"], r["iteration"], len(r["roster"]))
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
        if not self.in_intake or self.owners or self.unread_providers or not text:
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

    def delivery(self):
        """Read back the simulated inbox and chart state independently of any receipt."""
        return dict(
            provider=self.provider,
            unreadProviders=self.unread_providers.copy(),
            chartOwners=self.owners.copy(),
            acknowledged=self.acknowledged,
            inIntake=self.in_intake,
        )

    def assign(self, operation, version, plan):
        if operation in self.receipts:
            return self.receipts[operation]
        if self.scenario == "stale":
            self.revision += 1
        valid = (
            version == self.revision
            and self.in_intake
            and not self.owners
            and not self.unread_providers
            and not self.acknowledged
            and not self.received_before
            and ready_to_assign(plan)
            and plan["type"] in self.list_types()
            and CATEGORIES.get(plan["category"], {}).get("native") == plan["type"]
            # Emulate the server's permissions. Only the scorer knows the
            # intended recipient, so a wrong but valid route remains visible.
            and plan["chart"] in self.charts
            and plan["provider"] in self.providers
            and sum(
                p["patientStatus"] == "AC"
                for p in self.patients
                if p["demographicNo"] == plan["chart"]
            )
            == 1
        )
        if not valid:
            return None
        # Recheck named destinations against the roster, including any explicit copy.
        review = plan.get("providerReview", {})
        verified = providers.review(review.get("mentions", []), self.roster)
        if (
            verified["selected"] != plan["provider"]
            or review.get("selected") != plan["provider"]
            or verified.get("explicitCopy") != review.get("explicitCopy")
            or verified.get("copy") != review.get("copy")
        ):
            return None
        destinations = {plan["provider"]}
        if verified.get("explicitCopy"):
            destinations.add(verified.get("copy", plan["provider"]))
        elif self.copy_primary_provider:
            primary = self.charts[plan["chart"]].get("providerNo")
            if primary not in self.providers:
                return None
            destinations.add(primary)
        if plan["recipients"] != sorted(destinations):
            return None
        self.provider = plan["provider"]
        self.unread_providers = sorted(destinations)
        self.in_intake = False
        self.revision += 1
        self.receipts[operation] = self.delivery()
        if self.scenario == "lost-response":
            raise TimeoutError
        return self.receipts[operation]

    def assignment_details(self, operation):
        return self.receipts.get(operation)
