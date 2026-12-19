"""CARLOS Beta 11 read-only adapter. Settings and credentials stay on the server."""

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import requests
from django.conf import settings
from requests_oauthlib import OAuth1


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
            config["consumer"], config["consumer_secret"], grant["token"], grant["token_secret"]
        )
        self.catalog = config.get("worklists", False) is True
        self.deployment = hashlib.sha256(self.base.encode()).hexdigest()
        # Only adapter code can supply a qualified page reader for the current user.
        self.view = stored_view

    def get(self, path, binary=False):
        try:
            with requests.Session() as session:
                session.trust_env = False
                with session.get(
                    self.base + path,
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
        or item.get("sha256") != digest
        or item.get("documentId") != int(number)
        or not re.fullmatch(r'"[A-Za-z0-9_-]{1,128}"', str(item.get("revision", "")))
        or not isinstance(item.get("memberships"), list)
        or len(item["memberships"]) != 1
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", str(item["memberships"][0]))
    ):
        raise Unavailable()
    return {"item": key, "source": item["memberships"][0], "revision": item["revision"]}


def read_current(client, doc):
    """An observed filing is current evidence. It cannot establish historical sequence."""
    ref = doc.snapshot["worklist"]
    key = ref["item"]
    if not client.catalog or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key):
        raise Unavailable()
    item = client.get(f"/document/worklists/v1/items/{key}")
    if (
        item.get("item") != key
        or item.get("kind") != "stored"
        or item.get("state") != "filed"
        or item.get("sha256") != doc.sha256
        or item.get("documentId") != int(doc.snapshot["number"])
        or not isinstance(item.get("revision"), str)
        or item["revision"] == ref["revision"]
        or not isinstance(item.get("memberships"), list)
        or ref["source"] in item["memberships"]
        or not isinstance(item.get("chartOwners"), list)
        or len(item["chartOwners"]) != 1
        or type(item["chartOwners"][0]) is not int
        or item["chartOwners"][0] < 1
        or not isinstance(item.get("providerNos"), list)
        or any(not isinstance(p, str) or p in ("", "0", "-1") for p in item["providerNos"])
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
