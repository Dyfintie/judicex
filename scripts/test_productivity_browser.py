"""Run against a disposable local server; creates fictional showcase matters."""

import os
from playwright.sync_api import sync_playwright

base = os.environ.get("JUDICEX_REVIEW_URL", "http://127.0.0.1:5054")
with sync_playwright() as p:
    browser = p.chromium.launch(
        **(
            {"executable_path": os.environ["JUDICEX_BROWSER_EXECUTABLE"]}
            if os.environ.get("JUDICEX_BROWSER_EXECUTABLE")
            else {}
        )
    )
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base + "/matter-review?tab=showcase")
    page.get_by_role("button", name="Load Mira Sen showcase").click()
    page.get_by_role("button", name="Start walkthrough").wait_for()
    mid = page.locator("#matter").input_value()
    assert "Mira Sen" in page.locator(".demo-profile-badge").inner_text()
    page.get_by_role("button", name="Start walkthrough").click()
    page.get_by_role("heading", name="1 · Introduce the case").wait_for()
    page.get_by_role("button", name="Next step").click()
    page.get_by_role("heading", name="Claims and evidence").wait_for()
    page.get_by_role("button", name="Exit presentation").click()

    page.get_by_role("button", name="Compare documents", exact=True).click()
    page.locator("[name=left]").select_option(label="DEMO invoice 1042")
    page.locator("[name=right]").select_option(
        label="DEMO invoice 1042 · corrected version"
    )
    page.locator("#featureView form button").click()
    page.locator("#featureView ins").filter(has_text="2200").wait_for()

    page.get_by_role("button", name="Evidence reader", exact=True).click()
    page.get_by_label("Draft", exact=True).select_option(label="DEMO payment reminder")
    page.get_by_role(
        "button",
        name="Citation · DEMO · Fictional payment guidance (not legal authority)",
    ).click()
    page.locator("#featureView mark").wait_for()
    assert "payment reminder" in page.locator("#featureView mark").inner_text()

    page.get_by_role("button", name="Notebook", exact=True).click()
    page.locator("[name=title]").fill("Rehearsal note")
    page.locator("[name=content]").fill("Confirm the bank receipt with the client.")
    page.locator("#featureView form button").click()
    page.get_by_role("heading", name="Rehearsal note", exact=True).wait_for()
    row = page.locator("article").filter(
        has=page.get_by_role("heading", name="Rehearsal note", exact=True)
    )
    row.get_by_role("button", name="Archive note").click()
    page.locator("#featureView details button").filter(
        has_text="Restore note"
    ).wait_for(state="attached")
    page.locator("#featureView details").locator("summary").click()
    page.get_by_role("button", name="Restore note").wait_for()
    page.get_by_role("button", name="Undo changes").click()
    undo = page.get_by_role("dialog", name="Recent changes")
    undo.get_by_role("button", name="Undo", exact=True).first.click()
    undo.get_by_role("button", name="Close", exact=True).click()
    page.get_by_role("heading", name="Rehearsal note", exact=True).wait_for(
        state="visible"
    )
    page.reload()
    page.get_by_role("heading", name="Matter notebook").wait_for()
    assert page.locator("#matter").input_value() == mid

    page.keyboard.press("Control+k")
    palette = page.get_by_role("dialog", name="Jump to a tool or matter")
    palette.locator("input").fill("DEMO service agreement")
    palette.get_by_role("link", name="Document · DEMO service agreement").click()
    page.locator("#sourceDialog").wait_for(state="visible")
    page.get_by_role("button", name="Close source", exact=True).click()
    page.get_by_role("button", name="Review inbox", exact=True).click()
    page.get_by_role("heading", name="Draft approval", exact=True).wait_for()

    for width in [1440, 768, 390]:
        page.set_viewport_size({"width": width, "height": 1000})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
    page.screenshot(path="/tmp/judicex-productivity-mobile.png")
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(base + "/workspace-home")
    page.get_by_role("heading", name="Resume your work").wait_for()
    page.locator("#recent a").first.wait_for()
    assert "Mira Sen" in page.locator("#recent").inner_text()
    page.goto(base + "/matter-review/" + mid + "/brief")
    page.get_by_role("heading", name="Approved draft revisions").wait_for()
    page.emulate_media(media="print")
    page.pdf(path="/tmp/judicex-demo-brief.pdf", format="A4", print_background=True)
    page.emulate_media(media="screen")

    page.goto(base + "/")
    page.locator("#newChatBtn").click()
    page.locator("#questionInput").fill("Unsent fictional demonstration question")
    page.reload()
    page.wait_for_function(
        "document.querySelector('#questionInput').value==='Unsent fictional demonstration question'"
    )
    page.locator("#questionInput").fill("")
    assert not errors, errors
    print(
        "PASS: populated profile, guided steps, comparison, citation highlight, notebook/undo, recovery, command search, inbox, responsive layouts, resume home, PDF, unsent chat recovery."
    )
    browser.close()
