# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Verify the optional CARLOS screen reader with a local synthetic DOM."""

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from moai.adapters.stored_view import StoredView  # noqa: E402

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    context = browser.new_context(service_workers="block")
    page = context.new_page()
    # The only navigation is intercepted locally and always fulfilled here.
    html = """<form><input name="documentId" value="201">
          <select name="docType"><option value="">Choose</option>
          <option>lab</option><option selected>radiology</option></select>
          <input name="documentDescription" value="Synthetic">
          <input name="filedPatient" value="73001">
          <input name="observationDate" value="2026-04-12"></form>"""
    context.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html"))
    view = StoredView(page, "https://synthetic.invalid/carlos", 201)
    page.goto(view.url)
    assert view.list_types() == ["lab", "radiology"]
    assert view.details() == dict(
        chart="73001",
        type="radiology",
        title="Synthetic",
        date="2026-04-12",
        queue=None,
        recipients=None,
        action=None,
    )
    page.set_content(html + html)
    try:
        view.details()
    except ValueError:
        pass
    else:
        raise AssertionError("Ambiguous form accepted")
    context.close()
    browser.close()
    print("PASS missing-path reader on synthetic DOM, incomplete evidence and ambiguity")
