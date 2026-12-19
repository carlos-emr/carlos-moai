# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Run against a disposable local demo. Requires Python Playwright and Chromium."""

import os
from getpass import getpass
from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
url = f"http://127.0.0.1:{int(os.getenv('MOAI_PORT', '8080'))}"
username = os.environ.get("MOAI_TEST_USER") or input("Test supervisor login: ")
password = os.environ.get("MOAI_TEST_PASSWORD") or getpass("Test password: ")

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get("CHROMIUM"), args=["--disable-dev-shm-usage"]
    )
    page = browser.new_page(viewport={"width": 1300, "height": 920})

    page.set_default_timeout(30000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda msg: errors.append(msg.text[:150]) if msg.type == "error" else None)

    def click(text):
        page.get_by_role("button", name=text, exact=True).click()

    def go(path):
        page.goto(url + path)

    go("/")
    page.get_by_text("0.8 alpha", exact=False).first.wait_for()
    page.fill("#id_username", username)
    page.fill("#id_password", password)
    click("Sign in")
    print("logged in", flush=True)
    page.get_by_text("Simulator · Synthetic data", exact=True).wait_for()
    go("/setup/")
    assert page.locator("details").count() >= 9
    click("Assisted only")
    go("/")
    click("Add document")
    click("Use sample report")
    click("Approve simulated assignment")
    page.get_by_text("Verified simulator receipt").wait_for()
    page.get_by_text("Provider inbox · A17", exact=True).wait_for()
    page.get_by_text("Chart unchanged", exact=False).wait_for()
    assert not page.get_by_text("MOAI review needed", exact=False).count()
    click("Confirm")
    print("assisted inbox assignment + office check", flush=True)
    go("/setup/")
    click("Enable unattended simulation")
    go("/")
    click("Add document")
    page.locator('form[action="/sample/"] select').select_option("automatic")
    click("Use sample report")
    page.get_by_text("Verified simulator receipt").wait_for()
    page.get_by_text("Provider inbox · A17", exact=True).wait_for()
    page.get_by_text("Chart unchanged", exact=False).wait_for()
    click("Flag and pause")
    go("/setup/")
    page.get_by_text("Stopped", exact=True).wait_for()
    print("automatic inbox assignment + correction pause", flush=True)
    go("/shadow/")
    click("Add document")
    click("Use sample report")
    page.get_by_text("Record the actual outcome").wait_for()
    assert not page.get_by_text("Left wrist radiograph").count()
    assert not page.locator(".compare").count()
    page.select_option('select[name="action"]', "Assign")
    page.fill('input[name="provider"]', "Q04")
    page.fill('input[name="chart"]', "73001")
    page.fill('input[name="reference"]', "Case-test")
    page.fill('input[name="type"]', "radiology")
    page.fill('input[name="title"]', "Left wrist radiograph")
    page.fill('input[name="date"]', "2026-04-12")
    page.fill('input[name="recipients"]', "Q04, A17")
    page.select_option('select[name="queue"]', "Provider inbox")
    click("Record and compare")
    page.get_by_text("Discrepancy", exact=True).wait_for()
    page.locator(".compare .Different").filter(has_text="Assigned provider").wait_for()
    page.locator(".compare").get_by_text("A17 (copy)", exact=False).wait_for()
    page.select_option('select[name="finding"]', "agree")
    click("Save finding")
    page.get_by_text("Finding saved", exact=False).wait_for()
    page.get_by_text("Record a later outcome").click()
    page.select_option('select[name="action"]', "File")
    page.select_option('select[name="queue"]', "Completed")
    page.fill('input[name="reference"]', "Case-chart")
    click("Record and compare")
    page.get_by_text("Discrepancy", exact=True).wait_for()
    page.locator(".compare").get_by_text("Assign to provider inbox", exact=True).wait_for()
    page.locator(".compare").get_by_text("File to chart", exact=True).wait_for()
    print("sealed shadow → provider and copy discrepancy → chart filing discrepancy", flush=True)
    go("/")
    click("Add document")
    page.locator("input[type=file]").set_input_files(root / "examples/synthetic-report.pdf")
    click("Process document")
    page.get_by_text("No confirmed chart match").wait_for()
    page.get_by_text("Provider confirmation needed", exact=True).wait_for()
    click("Archive preview")
    print("uploaded preview → archive", flush=True)
    if os.getenv("MOAI_BENCHMARK_RUN"):
        if os.getenv("MOAI_AI") == "1":
            case = Path(os.environ["MOAI_BENCHMARK_RUN"]) / "cases" / "safe03-001-fax.pdf"
            go("/")
            click("Add document")
            page.locator("input[type=file]").set_input_files(case)
            click("Process document")
            page.get_by_text("multilingual-e5-small-int8", exact=False).first.wait_for()
            page.get_by_text("Date cross-check", exact=False).wait_for()
            page.get_by_text("No confirmed chart match").wait_for()
            click("Archive preview")
            print("French fax, local classifier and date evidence", flush=True)
            disputed = case.with_name("con04-001-native.pdf")
            if disputed.is_file():
                go("/shadow/")
                click("Add document")
                page.locator("input[type=file]").set_input_files(disputed)
                click("Process document")
                page.get_by_text("Record the actual outcome").wait_for()
                assert not page.get_by_text("First suggestion").count()
                assert not page.get_by_text("Second reading").count()
                assert not page.get_by_text("Recipient check").count()
                assert not page.get_by_text("Provider confirmation needed").count()
                assert not page.get_by_text("Proposed provider review").count()
                assert not page.get_by_text("Copy ·").count()
                page.select_option('select[name="action"]', "Hold")
                page.select_option('select[name="mail"]', "Patient")
                page.fill('input[name="provider"]', "Q04")
                page.fill('input[name="recipients"]', "Q04")
                page.fill('input[name="reference"]', "synthetic-consult")
                click("Record and compare")
                page.get_by_text("Discrepancy", exact=True).wait_for()
                page.get_by_text("Provider confirmation needed", exact=True).wait_for()
                page.locator(".compare .Different").filter(has_text="Review provider").wait_for()
                page.get_by_text("First suggestion").wait_for()
                if page.get_by_text("Second reading").count():
                    page.get_by_text("Second reading consult").wait_for()
                    page.get_by_text("Agrees with the report structure").wait_for()
                    page.get_by_text("Report result ·").click()
                else:
                    page.get_by_text("First suggestion consult").wait_for()
                    page.get_by_text("Copy ·").first.click()
                page.get_by_text("Recipient check").wait_for()
                page.get_by_text("Copy ·").first.wait_for()
                assert page.url.endswith("?page=1")
                page.get_by_text("No confirmed chart match").wait_for()
                print(
                    "Classification and recipient sealed, compared and linked to source page",
                    flush=True,
                )
        demo_path = Path(os.environ["MOAI_BENCHMARK_RUN"]) / "cases" / "safe10-001-native.pdf"
        go("/")
        click("Add document")
        page.locator("input[type=file]").set_input_files(demo_path)
        click("Process document")
        page.get_by_text("Possible junk · review required").wait_for()
        assert not page.get_by_text("Provider confirmation needed").count()
        page.get_by_text("Suggested inbox comment").wait_for()
        page.get_by_text("MOAI review needed. Possible junk fax. Check all pages.").wait_for()
        path = page.url
        go("/")
        page.get_by_role("link", name="Possible junk").first.click()
        page.locator("td a.doc").first.click()
        assert page.url == path
        click("Archive preview")
        go("/shadow/")
        click("Add document")
        page.locator("input[type=file]").set_input_files(demo_path)
        click("Process document")
        page.get_by_text("Record the actual outcome").wait_for()
        assert not page.get_by_text("Possible junk fax").count()
        assert not page.get_by_text("Suggested inbox comment").count()
        page.select_option('select[name="action"]', "Hold")
        page.select_option('select[name="mail"]', "Office")
        page.fill('input[name="reference"]', "test-mail")
        click("Record and compare")
        page.get_by_text("Discrepancy", exact=True).wait_for()
        page.get_by_text("Suggested inbox comment").wait_for()
        print("Possible junk review, archive, sealed false positive", flush=True)
    for w in (360, 390, 768, 1024, 1366):
        page.set_viewport_size(dict(width=w, height=900))
        for path in ("/", "/shadow/", "/checks/", "/setup/"):
            go(path)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"), (path, w)
    click("Sign out")
    page.get_by_role("button", name="Sign in").wait_for()
    assert not errors, errors
    print("PASS sign out, no console errors")
    browser.close()
