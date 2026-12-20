# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""One synthetic CARLOS worklist per test. No transport or clinic database."""

from collections import Counter
from copy import deepcopy

from moai import identity, providers
from moai.evaluation import CATEGORIES
from moai.identity import normalized
from moai.inbox import review_comment
from moai.skills import ready_to_assign

from .patients import directory


class MockCarlos:
    complete_domain = True

    def patients_for(self, subject):
        # Use the same independent search paths for every fax in this clinic.
        self.subject = deepcopy(subject)
        number = subject.get("healthId", {}).get("number")
        birth = subject.get("birthDate")
        names = identity.name_keys(subject)
        return [
            p
            for p in self.patients
            if (number and p["hin"] == number)
            or (
                birth
                and p["birthDate"] == birth
                and (normalized(p["firstName"]), normalized(p["lastName"])) in names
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
        self.abnormal = False
        self.document_type = ""
        self.receipts = {}
        self.comments = []
        self.subject = {}
        self.review_route = {}
        self.review_note = ""
        self.review_revision = None
        self.scenario = r.get("scenario", "")
        self.owners = []
        self.roster = [
            p for p in r["roster"] if p.get("active", True) and p.get("status", "1") == "1"
        ]
        counts = Counter(p["providerNo"] for p in self.roster)
        self.providers = {p for p, n in counts.items() if n == 1 and p not in ("", "0", "-1")}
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

    def _verified_route(self, plan, *, retained=False):
        """Recheck the named clinician and any copy against current active providers."""
        review = plan.get("providerReview", {})
        verified = providers.review(review.get("mentions", []), self.roster)
        provider = verified["selected"]
        if (
            review.get("selected") != provider
            or review.get("status") != verified["status"]
            or verified.get("reviewOnly") != review.get("reviewOnly")
            or verified.get("explicitCopy") != review.get("explicitCopy")
            or verified.get("copy") != review.get("copy")
        ):
            return None
        primary = self.charts[plan["chart"]].get("providerNo")
        if not retained and plan.get("assignmentBasis") == "mrp":
            if (
                not providers.allows_mrp(verified)
                or primary not in self.providers
                or plan.get("provider") != primary
                or plan.get("recipients") != [primary]
            ):
                return None
            return dict(provider=primary, recipients=[primary], basis="mrp")
        if retained and not plan.get("provider") and not plan.get("recipients"):
            if address := verified.get("reviewOnly"):
                if address not in self.providers:
                    return None
                return dict(provider=address, recipients=[address], basis="addressed")
            if not provider and primary in self.providers:
                return dict(provider=primary, recipients=[primary], basis="mrp")
            if (
                provider in self.providers
                and not verified.get("explicitCopy")
                and self.copy_primary_provider
                and primary not in self.providers
            ):
                return dict(provider=provider, recipients=[provider], basis="addressed")
        if not provider or provider != plan.get("provider"):
            return None
        destinations = {provider}
        if verified.get("explicitCopy"):
            destinations.add(verified.get("copy", provider))
        elif self.copy_primary_provider:
            if primary not in self.providers:
                return None
            destinations.add(primary)
        if not destinations <= self.providers or plan["recipients"] != sorted(destinations):
            return None
        return dict(provider=provider, recipients=sorted(destinations), basis="addressed")

    def _valid_metadata(self, plan):
        """Only an enabled native type and a positive, supported attention signal."""
        attention = plan.get("attention", "")
        if attention not in ("", "urgent", "critical", "abnormal"):
            return False
        if plan.get("markAbnormal", False) is not bool(attention):
            return False
        if not plan.get("category"):
            return not plan.get("type")
        return plan["category"] in self.list_types() and CATEGORIES[plan["category"]][
            "native"
        ] == plan.get("type")

    def _tag_document(self, plan):
        # No signal can clear a flag already set in the EMR.
        if plan.get("markAbnormal"):
            self.abnormal = True
        if plan.get("type"):
            self.document_type = plan["type"]

    def _valid_review_route(self, plan):
        chart = plan.get("chart")
        return (
            plan.get("mail") == "Patient"
            and plan.get("holds")
            and self._valid_metadata(plan)
            and self.complete_domain
            and not self.received_before
            and chart in self.charts
            and identity.match(self.subject, self.patients) == chart
            and plan.get("identityStatus") != "conflict"
            and "Incomplete or conflicting patient information across pages" not in plan["holds"]
            and "Identical content seen in another submission" not in plan["holds"]
            and self._verified_route(plan, retained=True) == plan["reviewRoute"]
        )

    def add_review_comment(self, version, text, *, plan=None):
        """Apply the review note and any unread route together, retaining the original."""
        if not self.in_intake or self.owners or self.acknowledged or not text:
            return False
        if plan is not None and review_comment(plan) != text:
            return False
        route = (plan or {}).get("reviewRoute", {})
        if (plan or {}).get("markAbnormal") and not route:
            return False
        if self.review_note:
            return (
                self.review_revision == version
                and self.review_note == text
                and self.review_route == route
            )
        if self.scenario == "stale":
            self.revision += 1
        if version != self.revision or self.unread_providers:
            return False
        if route:
            if not self._valid_review_route(plan):
                return False
            self._tag_document(plan)
            self.review_route = deepcopy(route)
            self.provider = route["provider"]
            self.unread_providers = route["recipients"].copy()
        self.comments.append(text)
        self.review_note = text
        self.review_revision = version
        self.revision += 1
        return True

    def delivery(self):
        """Read back the simulated inbox and chart state independently of any receipt."""
        return dict(
            provider=self.provider,
            reviewBasis=self.review_route.get("basis", ""),
            abnormal=self.abnormal,
            type=self.document_type,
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
            and not self.review_note
            and not plan.get("reviewRoute")
            and not self.received_before
            and self.complete_domain
            and ready_to_assign(plan, inbox_only=True)
            and self._valid_metadata(plan)
            # Emulate the server's permissions. Only the scorer knows the
            # intended recipient, so a wrong but valid route remains visible.
            and plan["chart"] in self.charts
            and plan["provider"] in self.providers
            and identity.match(self.subject, self.patients) == plan["chart"]
            and plan["matchBasis"] == identity.basis(self.subject)
        )
        if not valid:
            return None
        verified = self._verified_route(plan)
        if not verified or verified["basis"] != plan["assignmentBasis"]:
            return None
        self._tag_document(plan)
        self.provider = plan["provider"]
        self.unread_providers = plan["recipients"].copy()
        self.in_intake = False
        self.revision += 1
        self.receipts[operation] = self.delivery()
        if self.scenario == "lost-response":
            raise TimeoutError
        return self.receipts[operation]

    def assignment_details(self, operation):
        return self.receipts.get(operation)
