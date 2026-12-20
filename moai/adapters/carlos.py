# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""CARLOS Beta 11 read-only adapter. Settings and credentials stay on the server."""

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import requests
from django.conf import settings
from requests_oauthlib import OAuth1

from .. import identity, patient_fields, providers


class Unavailable(Exception):
    pass


def configured():
    return not settings.DEMO and Path(settings.CARLOS_CONFIG).is_file()


def read_path(operation, api, missing_paths, *args):
    """A missing implementation is configured explicitly. A failed API call propagates."""
    reader = api.get(operation)
    if reader is None:
        reader = missing_paths.get(operation)
    if reader is None:
        raise Unavailable()
    return reader(*args)


class Carlos:
    def __init__(self, config, user_id, *, stored_view=None):
        origin = urlsplit(config["base"])
        if (
            origin.scheme != "https"
            or not origin.hostname
            or origin.username is not None
            or origin.fragment
            or origin.query
        ):
            raise Unavailable()
        self.base = config["base"].rstrip("/") + "/ws/services"
        grant = config["readers"][str(user_id)]
        self.expected = str(grant["provider"])
        if self.expected in ("", "0", "-1"):
            raise Unavailable()
        self.auth = OAuth1(
            config["consumer"],
            config["consumer_secret"],
            grant["token"],
            grant["token_secret"],
        )
        self.directory = config.get("directory", False) is True
        self.approved = config.get("providerRoster", {})
        self.catalog = config.get("worklists", False) is True
        self.deployment = hashlib.sha256(self.base.encode()).hexdigest()
        # Only adapter code can supply a qualified page reader for the current user.
        self.view = stored_view

    def get(self, path, binary=False):
        return self._read(path, binary=binary)

    def _read(self, path, *, binary=False, query=None):
        try:
            with requests.Session() as session:
                session.trust_env = False
                request = session.get if query is None else session.post
                with request(
                    **({"json": query} if query is not None else {}),
                    url=self.base + path,
                    auth=self.auth,
                    timeout=(4, 15),
                    stream=True,
                    headers={"Accept-Encoding": "identity"},
                    allow_redirects=False,
                ) as r:
                    mime = r.headers.get("Content-Type", "").split(";")[0].lower()
                    want = "application/octet-stream" if binary else "application/json"
                    if r.status_code != 200 or mime != want:
                        raise Unavailable()
                    data = bytearray()
                    for chunk in r.iter_content(65536):
                        data.extend(chunk)
                        if len(data) > (settings.MAX_BYTES if binary else 1024**2):
                            raise Unavailable()
                    if not data or len(data) != int(r.headers.get("Content-Length", len(data))):
                        raise Unavailable()
                    if binary:
                        return bytes(data)
                    obj = json.loads(data)
                    if not isinstance(obj, dict):
                        raise Unavailable()
                    return obj
        except (requests.RequestException, ValueError, TypeError) as e:
            raise Unavailable() from e

    # Stock read grants cover visible charts only. They cannot prove uniqueness
    # across hidden records or authorize writes.
    complete_domain = False
    received_before = False

    @property
    def copy_primary_provider(self):
        return settings.COPY_MRP

    def _search(self, kind, term, active):
        start = 0
        total = None
        seen = set()
        while total is None or start < total:
            reply = self._read(
                f"/demographics/search?startIndex={start}&itemsToReturn=10",
                query={
                    "type": kind,
                    "term": term,
                    "active": active,
                    "params": {"sorting[DemographicNo]": "asc"},
                },
            )
            items = reply.get("content")
            count = reply.get("total")
            if (
                type(count) is not int
                or not 0 <= count <= 500
                or (total is not None and count != total)
                or not isinstance(items, list)
                or len(items) > 10
                or start + len(items) > count
                or (not items and start < count)
            ):
                raise Unavailable()
            total = count
            ids = []
            for item in items:
                if not isinstance(item, dict) or not re.fullmatch(
                    r"[1-9][0-9]{0,9}", str(item.get("demographicNo"))
                ):
                    raise Unavailable()
                ids.append(str(item["demographicNo"]))
            if tuple(ids) in seen:
                raise Unavailable()
            seen.add(tuple(ids))
            start += len(items)
            yield from ids

    def patients_for(self, subject):
        if not self.directory or not identity.basis(subject):
            raise Unavailable()
        health = subject.get("healthId", {})
        card = health.get("number", "")
        dob = subject.get("birthDate", "")
        names = identity.search_names(subject)
        if card and not patient_fields.valid_for_lookup(health["issuer"], card):
            raise Unavailable()
        if not all(len(v) <= 80 and re.fullmatch(identity.NAME, v) for pair in names for v in pair):
            raise Unavailable()
        if dob:
            try:
                if date.fromisoformat(dob).isoformat() != dob:
                    raise Unavailable()
            except ValueError as exc:
                raise Unavailable() from exc
        self.check()

        # Search the card when present. A name or DOB on its own need not
        # disclose other charts. Intersect those searches only for a complete pair.
        def search(kind, term):
            return {number for flag in (True, False) for number in self._search(kind, term, flag)}

        finalists = search("HIN", card) if card else set()
        if names and dob:
            same_birth = search("DOB", dob)
            for family, given in names:
                finalists |= same_birth & search("Name", f"{family}, {given}")
        if len(finalists) > 10:
            raise Unavailable()
        people = []
        self.primary = {}
        for number in sorted(finalists):
            record = self.get(f"/demographics/{number}")
            keys = ("firstName", "lastName", "patientStatus")
            if any(
                record.get(k) is not None and not isinstance(record[k], str)
                for k in ("ver", "hin", "hcType")
            ):
                raise Unavailable()
            if str(record.get("demographicNo")) != number or not all(
                isinstance(record.get(k), str) and record[k].strip() for k in keys
            ):
                raise Unavailable()
            if card and not (record.get("hin") and record.get("hcType")):
                raise Unavailable()
            try:
                birth = date(
                    *(int(record[k]) for k in ("dobYear", "dobMonth", "dobDay"))
                ).isoformat()
            except (KeyError, ValueError, TypeError, OverflowError) as exc:
                raise Unavailable() from exc
            self.primary[number] = str(record.get("providerNo") or "")
            people.append(
                dict(
                    {k: record[k] for k in keys},
                    demographicNo=number,
                    birthDate=birth,
                    hin=record.get("hin") or "",
                    hcType=record.get("hcType") or "",
                    ver=record.get("ver") or "",
                )
            )
        return people

    def provider_directory(self, chart):
        """Refresh approved physicians using the same reader who checked the chart."""
        primary = getattr(self, "primary", {}).get(chart, "")
        if not self.directory or not self.approved:
            return [], ""
        response = self.get("/providerService/providers_json")
        records = response.get("content")
        if (
            not isinstance(records, list)
            or type(response.get("total")) is not int
            or len(records) != response["total"]
            or not isinstance(self.approved, dict)
        ):
            raise Unavailable()
        seen = set()
        roster = []
        excluded = set()
        for record in records:
            if not isinstance(record, dict):
                raise Unavailable()
            number = record.get("providerNo")
            if not isinstance(number, str) or not number or number in seen:
                raise Unavailable()
            seen.add(number)
            first, last = record.get("firstName"), record.get("lastName")
            if number not in self.approved:
                if isinstance(first, str) and isinstance(last, str):
                    excluded.add(providers.collision_key(first + " " + last))
                continue
            aliases = self.approved[number]
            if (
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", number)
                or number == "0"
                or record.get("status") != "1"
                or not all(isinstance(v, str) and v.strip() for v in (first, last))
                or not isinstance(aliases, list)
                or not all(
                    isinstance(v, str) and providers.full_name(providers.normalized_name(v))
                    for v in aliases
                )
            ):
                raise Unavailable()
            roster.append(dict(providerNo=number, firstName=first, lastName=last, aliases=aliases))
        if len(roster) != len(self.approved):
            raise Unavailable()
        # A homonym outside this clinic must not make a name look unique.
        for person in roster:
            names = [person["firstName"] + " " + person["lastName"], *person["aliases"]]
            person["collisions"] = excluded.intersection(map(providers.collision_key, names))
        return roster, primary

    def check(self):
        if str(self.get("/oauth/info").get("login", "")) != self.expected:
            raise Unavailable()

    def list_types(self):
        return read_path(
            "listTypes",
            {"listTypes": self._catalog_types} if self.catalog else {},
            {"listTypes": self.view.list_types} if self.view else {},
        )

    def filing_details(self, doc):
        if self.deployment != doc.snapshot["deployment"]:
            raise Unavailable()

        def read_view():
            if self.view.number != doc.snapshot["number"]:
                raise Unavailable()
            return self.view.details()

        return read_path(
            "readFilingDetails",
            {"readFilingDetails": lambda: read_current(self, doc)} if self.catalog else {},
            {"readFilingDetails": read_view} if self.view else {},
        )

    def _catalog_types(self):
        data = self.get("/document/worklists/v1/catalog")
        values = data.get("types")
        if (
            data.get("version") != 1
            or not isinstance(values, list)
            or any(not isinstance(t, str) or not t.strip() for t in values)
            or len(set(values)) != len(values)
        ):
            raise Unavailable()
        return values

    def stored(self, number):
        if not re.fullmatch("[1-9][0-9]{0,9}", str(number)):
            raise Unavailable()
        self.check()
        return self.get(f"/document/{number}/content", binary=True)


def for_user(user):
    try:
        if not configured() or not user.is_active or not user.is_staff:
            raise Unavailable()
        return Carlos(json.loads(Path(settings.CARLOS_CONFIG).read_text()), user.pk)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Unavailable() from e


def authorize(doc, user):
    if doc.source != "carlos":
        return
    if user.pk != doc.creator_id:
        raise Unavailable()
    client = for_user(user)
    if client.deployment != doc.snapshot["deployment"]:
        raise Unavailable()
    data = client.stored(doc.snapshot["number"])
    if hashlib.sha256(data).hexdigest() != doc.sha256:
        raise Unavailable()


def worklist_snapshot(client, key, number, digest):
    """Validate a stored submission before enrolling it in read-only shadow review."""
    if not client.catalog or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key):
        raise Unavailable()
    item = client.get(f"/document/worklists/v1/items/{key}")
    if (
        item.get("item") != key
        or item.get("kind") != "stored"
        or item.get("state") != "eligible"
        or item.get("chartOwners") != []
        or item.get("providerNos") != []
        or item.get("sha256") != digest
        or item.get("documentId") != int(number)
        or not re.fullmatch(r'"[A-Za-z0-9_-]{1,128}"', str(item.get("revision", "")))
        or not isinstance(item.get("memberships"), list)
        or len(item["memberships"]) != 1
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", str(item["memberships"][0]))
    ):
        raise Unavailable()
    return {
        "item": key,
        "source": item["memberships"][0],
        "revision": item["revision"],
        "unrouted": True,
    }


def read_current(client, doc):
    """Read the observed disposition. Never infer unread delivery from a chart link."""
    ref = doc.snapshot["worklist"]
    key = ref["item"]
    if not client.catalog or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key):
        raise Unavailable()
    item = client.get(f"/document/worklists/v1/items/{key}")
    if (
        item.get("item") != key
        or item.get("kind") != "stored"
        or item.get("state") not in ("filed", "assigned")
        or item.get("sha256") != doc.sha256
        or item.get("documentId") != int(doc.snapshot["number"])
        or not re.fullmatch(r'"[A-Za-z0-9_-]{1,128}"', str(item.get("revision", "")))
        or item["revision"] == ref["revision"]
        or not isinstance(item.get("memberships"), list)
        or ref["source"] in item["memberships"]
        or not isinstance(item.get("chartOwners"), list)
        or not isinstance(item.get("providerNos"), list)
        or any(
            not isinstance(p, str) or not re.fullmatch(r"\S+", p) or p in ("0", "-1")
            for p in item["providerNos"]
        )
        or len(set(item["providerNos"])) != len(item["providerNos"])
    ):
        raise Unavailable()
    if item["state"] == "assigned":
        # Optional proposed worklist evidence. A recipient list alone does not
        # identify the primary clinician or establish unread delivery.
        recipients = item["providerNos"]
        unread = item.get("unreadProviderNos")
        if (
            ref.get("unrouted") is not True
            or item["chartOwners"]
            or item["memberships"]
            or item.get("hasUnassignedRoute") is not False
            or item.get("acknowledged") is not False
            or not 1 <= len(recipients) <= 2
            or item.get("assignedProviderNo") not in recipients
            or not isinstance(unread, list)
            or not all(isinstance(p, str) for p in unread)
            or sorted(unread) != sorted(recipients)
        ):
            raise Unavailable()
        return {
            "action": "Assign",
            "chart": None,
            "provider": item["assignedProviderNo"],
            "recipients": sorted(recipients),
            "queue": "Provider inbox",
            "type": item.get("type") or None,
            "title": item.get("description") or None,
            "date": item.get("observationDate"),
        }
    if (
        len(item["chartOwners"]) != 1
        or type(item["chartOwners"][0]) is not int
        or item["chartOwners"][0] < 1
    ):
        raise Unavailable()
    if not all(isinstance(item.get(k), str) and item[k].strip() for k in ("type", "description")):
        raise Unavailable()
    return {
        "action": "File",
        "chart": str(item["chartOwners"][0]),
        "type": item["type"],
        "title": item["description"],
        "date": item.get("observationDate"),
        "recipients": sorted(set(item["providerNos"])),
        "queue": "Completed",
    }
