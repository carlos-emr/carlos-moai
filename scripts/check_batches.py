# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Exercise manual batch previews on a disposable localhost demo with Chromium.

Set MOAI_TEST_USER, MOAI_TEST_PASSWORD, optional MOAI_PORT and CHROMIUM.
The default test uses the bundled fictional PDFs. Use --cases DIR for the full
image-only fixture set. Add --batch-id UUID to inspect an existing full run
without submitting files or saving feedback. With --results, compare completed
web previews to a separate offline benchmark on the same PDF digests.
"""

import argparse
import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path
from time import monotonic
from uuid import UUID

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = f"http://127.0.0.1:{int(os.getenv('MOAI_PORT', '8080'))}"
SAMPLES = [
    ROOT / "examples/mock-clinic" / f"{k}.pdf" for k in ("imaging", "hospital", "packet", "flyer")
]


def status(page):
    key = UUID(page.locator("#batch-board").get_attribute("data-id"))
    response = page.request.get(f"{BASE}/batches/{key}/status/", max_redirects=0)
    assert response.status == 200
    current = response.json()
    response.dispose()
    assert current["ok"] and current["batch"]["id"] == str(key)
    assert Counter(r["status"] for r in current["items"]) == Counter(current["batch"]["counts"])
    return current


def start(page, files, clinic):
    if clinic:
        page.check("#mock-clinic")
        page.select_option("#clinic-choice", clinic)
    else:
        expect(page.locator("#documents-only")).to_be_checked()
    page.set_input_files("#pdf-files", files)
    page.click("#start-preview")
    page.wait_for_url(re.compile(r"/batches/[\da-f-]{36}/"), timeout=120_000)
    page.locator(f'#batch-board[data-total="{len(files)}"]').wait_for()
    print("Started", page.locator("#batch-board").get_attribute("data-id"), flush=True)


def finished(page, timeout=180):
    deadline = monotonic() + timeout
    while True:
        try:
            page.locator('#batch-board[data-remaining="0"]').wait_for(timeout=15_000)
            return status(page)
        except PlaywrightTimeout:
            current = status(page)["batch"]
            print("Progress", current["counts"], flush=True)
            if current["stalled"] or monotonic() > deadline:
                raise RuntimeError("Batch stalled or exceeded test duration")


def check_page_image(viewer):
    image = viewer.locator("#pdf-page")
    expect(image).to_be_visible(timeout=30_000)
    expect(image).not_to_have_js_property("naturalWidth", 0)


def open_pdf(page, row):
    with page.context.expect_page() as opened:
        page.locator(f"#item-{row['id']} a[href*='/review/']").click()
    viewer = opened.value
    check_page_image(viewer)
    assert f"/review/{row['id']}/" in viewer.url
    return viewer


def save(viewer, verdict, stale=False):
    original_url = viewer.url
    if verdict == "flag":
        viewer.get_by_role("button", name="Flag issue", exact=True).click()
        viewer.select_option("#flag-reason", index=1)
        viewer.fill("#correction", "Fictional review note")
    with viewer.expect_response(lambda r: r.url.endswith("/feedback/")) as reply:
        label = "Agree" if verdict == "agree" else "Save flag"
        viewer.get_by_role("button", name=label, exact=True).click()
    assert reply.value.status == (409 if stale else 200)
    if stale:
        expect(viewer.locator("#feedback-error")).to_be_visible()
        expect(viewer.locator("#correction")).to_have_value("Fictional review note")
    else:
        viewer.wait_for_url(lambda url: url != original_url)
    viewer.close()


def check_intake_groups(page, items):
    """Check the counts and filters against the underlying simulated decisions."""
    totals = Counter()
    for row in items:
        group = row["outcome"]
        if group == "hold":
            group = "staff" if row["mail"] == "Patient" else "mail"
        assert row["intakeGroup"] == group
        totals[group] += 1
    for group in ("assign", "review", "staff", "mail", "unchecked"):
        expect(page.locator(f'#outcomes [data-group="{group}"] strong')).to_have_text(
            str(totals[group])
        )
        page.select_option("#batch-filters select[name=outcome]", group)
        expect(page.locator("#match-count")).to_have_text(f"{totals[group]} of {len(items)}")
    page.click("#reset-filters")
    page.select_option("#batch-filters select[name=issue]", "exception")
    expect(page.locator("#match-count")).to_have_text(
        f"{totals['review'] + totals['staff']} of {len(items)}"
    )
    page.click("#reset-filters")
    print("PASS patient exceptions and mail triage", totals)


def review(page):
    submissions = []

    def observe(request):
        if request.method == "POST" and "/batches/" in request.url:
            submissions.append(request.method)

    page.on("request", observe)
    page.set_input_files("#pdf-files", SAMPLES)
    page.get_by_role("button", name="Remove flyer.pdf", exact=True).click()
    page.click("#cancel-selection")
    expect(page.locator("#start-preview")).to_be_disabled()
    page.remove_listener("request", observe)
    assert not submissions
    start(page, SAMPLES, "15")
    current = finished(page)
    assert current["batch"]["counts"]["ready"] == len(SAMPLES), [
        (row["status"], row["error"]) for row in current["items"]
    ]
    files = {r["name"]: r for r in current["items"]}
    report, letter = files["imaging.pdf"], files["hospital.pdf"]
    assert report["outcome"] == letter["outcome"] == "assign"
    assert letter["recipient"] == "Dr. Sarah MacDonald" and not letter["copy"]
    assert files["flyer.pdf"]["mail"] == "Junk"
    assert files["packet.pdf"]["lookup"] == "Conflicting patient details"
    check_intake_groups(page, current["items"])
    mail = open_pdf(page, files["flyer.pdf"])
    expect(mail.get_by_text("Reasons for mail triage", exact=True)).to_be_visible()
    expect(mail.get_by_text("Reasons for staff review", exact=True)).to_have_count(0)
    expect(mail.get_by_text("Suggested inbox comment", exact=True)).to_be_visible()
    mail.close()
    viewer = open_pdf(page, letter)
    expect(viewer.get_by_text("Patient’s MRP", exact=True)).to_be_visible()
    expect(viewer.get_by_text("Suggested inbox comment", exact=True)).to_have_count(0)
    expect(viewer.get_by_text("Reasons for staff review", exact=True)).to_have_count(0)
    expect(viewer.locator(".advisories li").first).to_be_visible()
    viewer.get_by_role("button", name="Zoom in", exact=True).click()
    viewer.get_by_role("button", name="Zoom out", exact=True).click()
    viewer.get_by_role("button", name="Next page", exact=True).click()
    expect(viewer.locator("#pdf-page")).to_have_attribute("src", re.compile(r"/pages/2/$"))
    check_page_image(viewer)
    viewer.get_by_role("link", name="Skip", exact=True).click()
    viewer.wait_for_url(lambda url: letter["id"] not in url)
    viewer.close()
    assert not any(r["review"] for r in status(page)["items"])

    first = open_pdf(page, report)
    second = open_pdf(page, report)
    save(first, "agree")
    save(second, "flag", stale=True)
    save(open_pdf(page, letter), "flag")
    page.reload()
    page.select_option("#batch-filters select[name=review]", "flag")
    expect(page.locator("#batch-rows tr")).to_have_count(1)
    expect(page.locator("#batch-rows")).to_contain_text(letter["name"])
    assert {r["id"]: r["review"] for r in status(page)["items"] if r["review"]} == {
        report["id"]: "agree",
        letter["id"]: "flag",
    }
    print("PASS mock clinic, page navigation, skip, agree, flag, stale tab and review filter")


def cancel(page):
    # Hold some transfers in the browser until the first preview is visible.
    # Never change a server response or rely on a particular OCR speed.
    held = []

    def delay(route):
        held.append(route)
        if len(held) == 1:
            route.continue_()

    page.goto(BASE + "/batches/")
    page.route("**/upload/*/", delay)
    start(page, SAMPLES[:3], "")
    page.locator("#batch-rows a[href*='/review/']").first.wait_for(timeout=120_000)
    done = [r for r in status(page)["items"] if r["status"] == "ready"]
    assert len(done) == 1 and done[0]["outcome"] == "unchecked"
    save(open_pdf(page, done[0]), "agree")
    waiting = [r for r in status(page)["items"] if r["status"] == "awaiting"]
    assert len(waiting) == 2
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator(f"#item-{waiting[0]['id']} [data-action=cancel]").click()
    expect(page.locator("#batch-board")).to_have_attribute("data-remaining", "1")
    assert status(page)["batch"]["counts"]["cancelled"] == 1
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#cancel-remaining")
    result = finished(page)
    assert len(held) == 3
    for route in held[1:]:
        with page.expect_response(route.request.url) as reply:
            route.continue_()
        assert reply.value.status == 409
    page.unroute("**/upload/*/", delay)
    assert result["batch"]["counts"]["cancelled"] == 2
    page.reload()
    after = finished(page)
    assert after["batch"]["cancelled"]
    assert after["items"] == result["items"]
    assert next(r for r in after["items"] if r["id"] == done[0]["id"])["review"] == "agree"
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#archive-batch")
    expect(page.locator("#batch-state")).to_have_text("Archived")
    archived = open_pdf(page, done[0])
    expect(archived.get_by_text("This batch is archived. Reviews are read-only.")).to_be_visible()
    archived.close()
    print(
        "PASS documents only, single and bulk cancellation, late uploads, review preserved, archive"
    )


def resume(page):
    # Simulate a lost connection after registration but before sending the bytes.
    page.goto(BASE + "/batches/")
    original = SAMPLES[0]
    page.route("**/upload/*/", lambda route: route.abort())
    start(page, [original], "mixed")
    expect(page.locator("#batch-error")).to_contain_text("Transfer interrupted")
    original_row = status(page)["items"][0]
    assert original_row["status"] == "awaiting"
    page.unroute("**/upload/*/")
    page.reload()
    expect(page.locator("#resume-button")).to_be_visible()
    content = original.read_bytes()
    page.set_input_files(
        "#resume-files",
        {"name": original.name, "mimeType": "application/pdf", "buffer": b"X" + content[1:]},
    )
    expect(page.locator("#batch-notice")).to_contain_text("1 file was skipped")
    assert status(page)["items"] == [original_row]
    page.set_input_files("#resume-files", original)
    saved = finished(page)["items"]
    assert len(saved) == 1 and saved[0]["id"] == original_row["id"]
    assert saved[0]["status"] == "ready" and saved[0]["outcome"] == "assign"
    print(
        "PASS interrupted transfer, changed bytes rejected, original reselected and processed once"
    )


def compare_results(items, clinic_data, path):
    """Compare only fields visible on the website. Keep answer keys off the server."""
    run = json.loads(path.read_bytes())
    assert run["suite"] == "image-only" and len(run["rows"]) == len(items)
    predictions = {row["sha256"]: row for row in run["rows"]}
    assert predictions.keys() == {item["sha256"] for item in items}
    names = {
        (int(size), person["providerNo"]): f"Dr. {person['firstName']} {person['lastName']}"
        for size, kind, person in clinic_data
        if kind == "provider"
    }
    categories = json.loads((ROOT / "defaults/carlos/document-types.json").read_bytes())
    for item in items:
        row = predictions[item["sha256"]]
        actual, receipt = row["actual"], row["delivery"]
        primary = receipt["provider"]
        copies = [p for p in receipt["unreadProviders"] if p != primary]
        outcome = "review" if primary else "hold"
        if row["scenario"] == "stale":
            outcome = "unchecked"
        elif not receipt["inIntake"]:
            outcome = "assign"
        visible = {
            "mail": actual["mail"],
            "type": categories[actual["category"]]["type"] if actual["category"] else "",
            "recipient": names[row["rosterSize"], primary] if primary else "",
            "copy": ", ".join(names[row["rosterSize"], p] for p in copies),
            "outcome": outcome,
        }
        if "intakeGroup" in item:
            group = outcome
            if outcome == "hold":
                group = "staff" if actual["mail"] == "Patient" else "mail"
            visible["intakeGroup"] = group
        if "documentClass" in row:
            visible.update(
                documentClass=row["documentClass"],
                attention=row["attention"],
                markAbnormal=receipt["abnormal"],
            )
        for field, expected in visible.items():
            assert item[field] == expected, (row["id"], field)
        assert (item["lookup"] == "Confirmed") == bool(actual["chart"]), row["id"]
    print("PASS web proposals match the offline run")


def full(page, directory, batch_id, timeout, results=None):
    clinic_data = json.loads((ROOT / "examples/mock-clinic/fictional.json").read_bytes())
    known = {record[0] for _, kind, record in clinic_data if kind == "intake"}
    originals = {}
    if directory:
        import pypdfium2 as pdfium

        paths = sorted(directory.glob("*.pdf"))
        assert len(paths) == 930, "Expected exactly 930 fictional fax PDFs"
        pages = 0
        for file in paths:
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
            with pdfium.PdfDocument(file) as doc:
                originals[digest] = len(doc)
                for pdf_page in doc:
                    assert pdf_page.get_textpage().count_chars() == 0
                    images = list(pdf_page.get_objects())
                    assert len(images) == 1 and images[0].type == pdfium.raw.FPDF_PAGEOBJ_IMAGE
                    pages += 1
                    pdf_page.close()
        assert len(originals) == 930 and pages == 1101
        assert originals.keys() <= known, "Unrecognized files in fictional fixture directory"
    if batch_id:
        page.goto(f"{BASE}/batches/{batch_id}/")
    else:
        start(page, paths, "mixed")
        preview = page.locator("#batch-rows a[href*='/review/']").first
        preview.wait_for(timeout=timeout * 1000)
        assert int(page.locator("#batch-board").get_attribute("data-remaining")) > 0
        with page.context.expect_page() as opened:
            preview.click()
        check_page_image(opened.value)
        opened.value.close()
    current = finished(page, timeout)
    items = current["items"]
    assert current["batch"]["mode"] == "mixed"
    assert len(items) == 930 and all(r["status"] == "ready" for r in items)
    assert sum(r["pages"] for r in items) == 1101
    received = {r["sha256"]: r["pages"] for r in items}
    assert len(received) == 930 and received.keys() <= known
    if directory:
        assert received == originals
    assert all(r["clinic"] and r["clinic"] != "Clinic unknown" for r in items)
    assert any(r["outcome"] == "assign" for r in items)
    if results:
        compare_results(items, clinic_data, results)
    check_intake_groups(page, items)
    # Several MOAI classes may share a CARLOS type. Both filters must apply.
    by_type = Counter(
        (r["documentClass"], r["type"]) for r in items if r.get("documentClass") and r["type"]
    )
    common = [pair for pair in by_type if pair[1] == "others" and pair[0] != "others"]
    if common:
        page.select_option("#batch-filters select[name=type]", "others")
        for kind, target in common:
            page.select_option("#batch-filters select[name=documentClass]", kind)
            expect(page.locator("#match-count")).to_have_text(f"{by_type[kind, target]} of 930")
            first = next(r for r in items if r["documentClass"] == kind and r["type"] == target)
            cell = page.locator(f"#item-{first['id']} td").nth(2)
            expect(cell).to_contain_text(first["classLabel"])
            expect(cell).to_contain_text("CARLOS · others")
        page.click("#reset-filters")
    # Exercise the same authenticated image route as the viewer for every page.
    # Dispose each response immediately so the browser never holds the entire run.
    prefix = f"{BASE}/batches/{UUID(current['batch']['id'])}/review/"
    for row in items:
        for number in range(1, row["pages"] + 1):
            url = f"{prefix}{UUID(row['id'])}/pages/{number}/"
            response = page.request.get(url, max_redirects=0)
            try:
                assert response.status == 200
                assert response.headers["content-type"] == "image/jpeg"
                assert "no-store" in response.headers["cache-control"]
                data = response.body()
                assert data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9")
            finally:
                response.dispose()
    print("PASS 930 previews, 1,101 pages", Counter(r["outcome"] for r in items))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, help="Directory of 930 fictional image-only PDFs")
    parser.add_argument("--batch-id", type=UUID, help="Inspect an existing full batch only")
    parser.add_argument(
        "--results", type=Path, help="Compare previews with image-only results.json"
    )
    parser.add_argument("--timeout", type=int, default=5400, help="Full run timeout in seconds")
    args = parser.parse_args()
    if args.results and not (args.cases or args.batch_id):
        parser.error("--results requires --cases or --batch-id")
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("CHROMIUM"), args=["--disable-dev-shm-usage"]
        )
        page = browser.new_page(viewport={"width": 1360, "height": 900})
        errors = []
        page.context.on("weberror", lambda error: errors.append(type(error.error).__name__))
        page.goto(BASE + "/")
        page.fill("#id_username", os.environ["MOAI_TEST_USER"])
        page.fill("#id_password", os.environ["MOAI_TEST_PASSWORD"])
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.get_by_text("Simulator · Synthetic data", exact=True).wait_for()
        page.get_by_role("link", name="Upload PDFs", exact=True).click()
        if args.cases or args.batch_id:
            full(page, args.cases, args.batch_id, args.timeout, args.results)
        else:
            review(page)
            cancel(page)
            resume(page)
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    main()
