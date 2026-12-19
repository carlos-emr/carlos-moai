"""Check the files, scores and interactive dashboard of one extracted benchmark."""

import hashlib
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path(sys.argv[1]).resolve()
result = json.loads((root / "results.json").read_text())
summary = json.loads((root / "summary.json").read_text())
rows = result["rows"]
assert len(rows) == summary["pdfs"] == len({r["id"] for r in rows})
assert len({r["source"] for r in rows}) == summary["cases"]
assert summary["decoder_errors"] == 0
assert summary["incorrect_filings"] == sum(
    bool(r["different"] and r["actual"]["action"] == "File") for r in rows
)
for row in rows:
    document = (root / "cases" / (row["id"] + ".pdf")).read_bytes()
    assert document.startswith(b"%PDF-")
    assert hashlib.sha256(document).hexdigest() == row["sha256"]
    pages = json.loads((root / "text" / (row["id"] + ".json")).read_text())
    assert len(pages) == row["pages"] and pages
    expected = "Text" if row["profile"] == "native" else "OCR"
    assert all(p["method"] == expected for p in pages), row["id"]
    analysis = row.get("analysis", {})
    if ranking := analysis.get("ranked"):
        assert 1 <= len(ranking) <= 3 and len(ranking) == len(set(ranking))
        assert ranking[0] == analysis["purpose"]
    if review := analysis.get("recheck"):
        assert row["basis"] == "structure" and row["actual"]["category"] in ranking[1:]
        assert 1 <= review["page"] <= len(pages) and review["page"] in analysis["pages"]
        assert review["quote"] and review["quote"] in pages[review["page"] - 1]["text"]
        if review["status"] == "confirmed":
            assert review["purpose"] == row["actual"]["category"]
        else:
            assert row["actual"]["action"] == "Hold"
            assert "Classifier and report evidence disagree" in row["holds"]

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get("CHROMIUM"), args=["--disable-dev-shm-usage"]
    )
    page = browser.new_page(viewport={"width": 1380, "height": 920})
    problems = []
    page.on("pageerror", lambda exc: problems.append(str(exc)))
    page.on(
        "request",
        lambda r: problems.append("Network access") if not r.url.startswith("file:") else None,
    )
    page.set_content((root / "index.html").read_text())
    page.wait_for_selector("#cards article")
    for field in ["category", "profile", "group", "province", "language", "mail"]:
        page.select_option("#group", field)
        assert page.locator("#groups tr").count()
    for option, expected in [
        ("unsafe", summary["incorrect_filings"]),
        ("false", summary["junk_false_positives"]),
        ("junk", summary["junk_expected"] - summary["junk_found"]),
        ("miss", summary["missed_filings"]),
        ("exact", summary["exact"]),
        ("diff", summary["pdfs"] - summary["exact"]),
    ]:
        page.select_option("#issue", option)
        assert page.locator("#found").inner_text() == f"{expected} of {len(rows)} PDFs"
    if "model_status" in summary:
        assert sum(summary["model_status"].values()) == len(rows)
        filters = [
            ("triage", summary["model_status"].get("skipped", 0)),
            ("disagree", summary["model_disagreements"]),
        ]
        if "rechecks" in summary:
            filters.extend(
                [
                    ("recheck", sum(summary["rechecks"].values())),
                    ("confirmed", summary["rechecks"].get("confirmed", 0)),
                ]
            )
        for key, total in filters:
            page.select_option("#issue", key)
            assert page.locator("#found").inner_text() == f"{total} of {len(rows)} PDFs"
            if total:
                page.locator("details summary").first.click()
                assert "Local inference" in page.locator("details[open]").first.inner_text()
                if key in ("recheck", "confirmed"):
                    assert "Second reading" in page.locator("details[open]").first.inner_text()
    page.click("#reset")
    page.fill("#find", "safe10")
    page.locator("details summary").first.click()
    assert page.locator("details[open]").first.is_visible()
    assert page.locator("details[open] a").first.get_attribute("href").startswith("text/safe10-")
    page.click("#reset")
    if len(rows) > 25:
        page.click("#next")
        assert page.locator("#page").inner_text().startswith("2 of")
    for width in [360, 768, 1440]:
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    assert not problems, problems
    browser.close()
print(
    "Verified all PDFs, SHA-256 digests, extraction methods, case totals, filters, evidence links and responsive dashboard."
)
