# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Optional Beta 11 read paths for a clinic-provisioned, isolated Playwright page.

The adapter must establish and verify the signed-in reader separately. This reader
never performs login, navigates, opens a staff session, or clicks a control.
"""

import re
from datetime import date
from urllib.parse import urlsplit


class StoredView:
    def __init__(self, page, base, number):
        if not re.fullmatch("[1-9][0-9]{0,9}", str(number)) or urlsplit(base).scheme != "https":
            raise ValueError("Invalid document reference")
        self.url = base.rstrip("/") + f"/documentManager/ViewShowDocument?segmentID={number}"
        self.page = page
        self.number = str(number)

    def _read(self):
        if self.page.url != self.url:
            raise ValueError("Unexpected page")
        result = self.page.evaluate("""() => {
            const ids = document.querySelectorAll('input[name="documentId"]');
            if (ids.length !== 1 || !ids[0].form) return null;
            const form = ids[0].form;
            const one = name => {
                const fields = form.querySelectorAll('[name="' + name + '"]');
                return fields.length === 1 ? fields[0] : null;
            };
            const select = one('docType');
            if (!select || !select.options) return null;
            return {
                number:ids[0].value, type:select.value,
                types:Array.from(select.options).map(opt=>opt.value).filter(Boolean),
                chart:one('filedPatient')?.value,
                title:one('documentDescription')?.value,
                date:one('observationDate')?.value
            };
        }""")
        if not result or self.page.url != self.url or result["number"] != self.number:
            raise ValueError("Incomplete or mismatched document")
        return result

    def list_types(self):
        types = self._read()["types"]
        if not types or len(set(types)) != len(types) or not all(t.strip() for t in types):
            raise ValueError("Ambiguous type list")
        return types

    def details(self):
        raw = self._read()
        chart = raw.get("chart", "")
        if not re.fullmatch("[1-9][0-9]*", chart) or not raw["type"] or not raw.get("title"):
            raise ValueError("Incomplete filing")
        return {
            "chart": chart,
            "type": raw["type"],
            "title": raw["title"],
            "date": date.fromisoformat(raw["date"]).isoformat() if raw.get("date") else None,
            "queue": None,
            "recipients": None,
            "action": None,
        }
