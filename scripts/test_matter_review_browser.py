# Run against a disposable review server; creates labeled fictional fixtures.
import os
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(
        **(
            {"executable_path": os.environ["JUDICEX_BROWSER_EXECUTABLE"]}
            if os.environ.get("JUDICEX_BROWSER_EXECUTABLE")
            else {}
        )
    )
    page = b.new_page(viewport={"width": 1440, "height": 1000})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(
        os.environ.get("JUDICEX_REVIEW_URL", "http://127.0.0.1:5054") + "/matter-review"
    )
    page.get_by_role("button", name="Northstar showcase", exact=True).click()
    page.get_by_role("button", name="Create Northstar showcase").click()
    page.wait_for_function(
        "document.querySelector('#matter').value.startsWith('demo:')"
    )
    page.get_by_role("button", name="Timeline", exact=True).click()
    page.locator("#date").fill("2026-12-08")
    page.locator("#title").fill("Demo review hearing")
    page.locator("#eventForm button").first.click()
    page.get_by_role("heading", name="2026-12-08 · Demo review hearing").wait_for()
    for name in [
        "Evidence map",
        "Citation explorer",
        "Draft review",
        "What changed?",
        "Deadline radar",
        "Client follow-up",
        "Health check",
        "Voice evidence",
    ]:
        page.get_by_role("button", name=name, exact=True).click()
        page.wait_for_timeout(200)
        assert page.locator("#featureView").inner_text() != "Loading…"
        assert not page.locator("#status").inner_text(), (
            name,
            page.locator("#status").inner_text(),
        )
    page.get_by_role("button", name="Client follow-up", exact=True).click()
    page.locator("[name=reviewer]").fill("Demo reviewer")
    page.get_by_role("button", name="Approve and save", exact=True).click()
    page.get_by_role("button", name="Copy approved message").wait_for()
    page.get_by_role("button", name="Draft review", exact=True).click()
    page.get_by_role("button", name="Edit Payment reminder").click()
    page.wait_for_function("document.querySelector('[name=content]').value.length > 0")
    page.locator("form").filter(has=page.locator("[name=draft_id]")).locator(
        "[name=reviewer]"
    ).fill("Demo author")
    page.get_by_role("button", name="Save revision", exact=True).click()
    page.get_by_role("button", name="Approve revision", exact=True).wait_for()
    page.locator("#featureView article [name=reviewer]").fill("Demo approver")
    page.get_by_role("button", name="Approve revision", exact=True).click()
    page.get_by_text("Decision by Demo approver", exact=False).wait_for()
    page.get_by_role("button", name="What changed?", exact=True).click()
    page.locator("[name=reviewer]").fill("Demo reviewer")
    page.get_by_role("button", name="Mark this brief reviewed").click()
    page.get_by_text("No changes since the last review.", exact=True).wait_for()
    page.get_by_role("button", name="Evidence map", exact=True).click()
    page.get_by_role("button", name="Open source", exact=True).first.click()
    page.locator("#sourceDialog").wait_for(state="visible")
    page.get_by_role("button", name="Close source").click()
    for width in [1440, 768, 390]:
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
    page.get_by_role("button", name="Voice evidence", exact=True).click()
    page.locator("#featureView > div > form").nth(1).locator("[name=title]").fill(
        "Browser typed transcript"
    )
    page.locator("[name=text]").fill("Payment was due on 2026-12-01.")
    page.get_by_role("button", name="Save typed transcript", exact=True).click()
    voice = page.locator("article").filter(
        has=page.get_by_role("heading", name="Browser typed transcript", exact=True)
    )
    voice.locator("[name=reviewer]").fill("Demo reviewer")
    voice.get_by_role(
        "button", name="Save reviewed transcript and extract facts"
    ).click()
    voice.get_by_role("button", name="View evidence transcript").wait_for()
    page.get_by_role("button", name="Citation explorer", exact=True).click()
    page.locator("[name=source_id]").select_option("review-demo-source")
    page.locator("[name=quote]").fill(
        "A payment reminder should identify the invoice and request evidence of any disputed payment."
    )
    page.locator("[name=rationale]").fill(
        "Fictional guidance supports requesting the receipt."
    )
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("button", name="Read legal source").wait_for()
    page.get_by_role("button", name="Deadline radar", exact=True).click()
    candidate = (
        page.locator("#featureView article").filter(has=page.locator("form")).first
    )
    candidate.locator("[name=reviewer]").fill("Demo reviewer")
    candidate.get_by_role("button", name="Confirm and add to timeline").click()
    page.get_by_text("Confirmed in timeline", exact=True).first.wait_for()
    page.get_by_role("button", name="Evidence map", exact=True).click()
    page.screenshot(path="/tmp/judicex-review-mobile.png", full_page=True)
    assert not errors, errors
    print(
        "PASS: all tabs, timeline, sources, draft approval, checkpoints, follow-ups, typed transcript, citations, deadline confirmation, responsive widths."
    )
    b.close()
