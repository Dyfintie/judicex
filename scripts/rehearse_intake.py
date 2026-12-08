"""Rehearse Judicex intake in two Firefox sessions with fictional data."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from judicex_memory_os.web_app import create_app


INVOICE = Path(__file__).resolve().parents[1] / "examples" / "dti_invoice.txt"
MATTER = "Asha Rao — unpaid invoice"
STORY = [
    "My name is Asha Rao.",
    "I sent the invoice to Northstar Studio on 12 November 2026 for 18,000 rupees.",
    "Payment was due on 30 November 2026.",
]


LAND = Path(__file__).resolve().parents[1] / "examples" / "dti_farm_boundary.txt"
LAND_STORY = [
    "My name is Shivam Mall. The village is Jhalwapur.",
    "My neighbour moved the fence into my field.",
    "I think it is Gat number 24.",
    "The paper says Gat number 42.",
    "I first noticed it on 18 November 2026.",
    "I want someone to measure the field.",
]


def supply_microphone_audio(client, sample):
    if not sample:
        return
    client.evaluate("""encoded => {
      const getUserMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      navigator.mediaDevices.getUserMedia = async options => {
        const context = new AudioContext();
        await context.resume();
        const stream = await getUserMedia(options);
        for (const track of stream.getAudioTracks()) {
          stream.removeTrack(track);
          track.stop();
        }
        const destination = context.createMediaStreamDestination();
        stream.addTrack(destination.stream.getAudioTracks()[0]);
        const bytes = Uint8Array.from(atob(encoded), character => character.charCodeAt(0));
        const audio = await context.decodeAudioData(bytes.buffer);
        window.playRehearsalAnswer = () => new Promise(resolve => {
          const source = context.createBufferSource();
          source.buffer = audio;
          source.connect(destination);
          source.onended = resolve;
          source.start();
        });
        return stream;
      };
    }""", base64.b64encode(sample.read_bytes()).decode())


def arrange_windows(lawyer, client):
    """Tile the two Firefox windows on X11 when a compatible WM is available."""
    wmctrl = shutil.which("wmctrl")
    if not wmctrl:
        print("Window tiling unavailable: install wmctrl or arrange the windows manually.", flush=True)
        return

    try:
        screen = lawyer.evaluate("""() => ({
            x: screen.availLeft || 0, y: screen.availTop || 0,
            width: screen.availWidth, height: screen.availHeight
        })""")
        markers = (f"Judicex Rehearsal Lawyer {os.getpid()}", f"Judicex Rehearsal Client {os.getpid()}")
        for page, marker in zip((lawyer, client), markers):
            page.evaluate("(title) => { document.title = title; }", marker)

        windows = {}
        for _ in range(20):
            listing = subprocess.check_output([wmctrl, "-l"], text=True, timeout=3)
            for line in listing.splitlines():
                for marker in markers:
                    if marker in line:
                        windows[marker] = line.split()[0]
            if len(windows) == 2:
                break
            time.sleep(0.1)
        if len(windows) != 2 or len(set(windows.values())) != 2:
            raise RuntimeError("Could not identify two separate Firefox windows")

        half = screen["width"] // 2
        for index, marker in enumerate(markers):
            window_id = windows[marker]
            subprocess.run([wmctrl, "-ir", window_id, "-b",
                            "remove,maximized_vert,maximized_horz"], check=True, timeout=3)
            x = screen["x"] + index * half
            width = (half if index == 0 else screen["width"] - half) - 16
            height = screen["height"] - 55
            subprocess.run([wmctrl, "-ir", window_id, "-e",
                            f"0,{x},{screen['y']},{width},{height}"], check=True, timeout=3)
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        print(f"Window tiling unavailable ({error}); arrange windows manually.", flush=True)


def rehearse(base_url, *, restart_app, sample=None, headed=False, profile="invoice", text_only=False, slow_mo=0):
    land = profile == "land"
    handout = LAND if land else INVOICE
    client_name = "Shivam Mall" if land else "Asha Rao"
    matter = "Shivam Mall — farm boundary dispute" if land else MATTER
    field = "parcel" if land else "due_date"
    selected = "42" if land else "30 November 2026"
    note = ("The fictional handout lists Gat 42. The boundary remains unconfirmed."
            if land else "Checked the payment due date against INV-DEMO-041.")
    rtc_config = json.loads(os.getenv("JUDICEX_INTAKE_RTC_CONFIG", "{}"))
    with sync_playwright() as playwright:
        browser = playwright.firefox.launch(
            headless=not headed,
            slow_mo=slow_mo,
            executable_path=os.getenv("JUDICEX_FIREFOX_EXECUTABLE") or None,
            firefox_user_prefs={
                "media.navigator.streams.fake": True,
                "media.navigator.permission.disabled": True,
                "media.autoplay.default": 0,
                "media.peerconnection.ice.loopback": not rtc_config.get("iceServers"),
                "network.proxy.type": 0,
            },
        )
        workspace = browser.new_context(accept_downloads=True, no_viewport=headed)
        guest = browser.new_context(no_viewport=headed)
        lawyer, client = workspace.new_page(), guest.new_page()
        if headed:
            arrange_windows(lawyer, client)
        errors = []
        for page in (lawyer, client):
            page.on("pageerror", lambda error: errors.append(str(error)))

        lawyer.goto(base_url + "/intake")
        lawyer.locator("#password").fill("demo-only")
        lawyer.get_by_role("button", name="Sign in").click()
        expect(lawyer.get_by_role("heading", name="Lawyer intake")).to_be_visible()
        lawyer.get_by_label("Intake type").select_option(profile)
        lawyer.get_by_role("button", name="New matter").click()
        lawyer.get_by_label("Matter title").fill(matter)
        if not land:
            lawyer.get_by_label("Client name").fill(client_name)
        lawyer.get_by_role("button", name="Create matter").click()
        expect(lawyer.locator("#selected-matter-title")).to_have_text(matter)
        matter_id = lawyer.locator("#matter").input_value()
        documents_url = "/documents?" + urlencode({"matter": matter_id})
        expect(lawyer.locator("#matter-documents")).to_have_attribute("href", documents_url)
        lawyer.get_by_role("button", name="Create invitation").click()
        expect(lawyer.locator("#invite")).not_to_be_empty()
        invite = lawyer.locator("#invite").input_value()
        room_id = parse_qs(urlsplit(invite).fragment)["room"][0]
        assert guest.request.get(f"{base_url}/api/intake/client/{room_id}").status == 404
        assert guest.request.get(f"{base_url}/api/intake/rooms/{room_id}").status == 401

        client.goto(base_url + "/intake/client")
        expect(client.locator("#status")).to_contain_text("Open the consultation link")
        expect(client.locator("#file")).to_be_disabled()
        expect(client.get_by_role("button", name="Share file with lawyer")).to_be_disabled()

        client.goto(invite)
        expect(client.locator("#file")).to_be_enabled()
        client.locator(".manual-statement summary").click()
        supply_microphone_audio(client, sample)
        expect(client.get_by_role("button", name="Share statement")).to_be_disabled()
        client.locator("#file").set_input_files(handout)
        client.get_by_role("button", name="Share file with lawyer").click()
        attachment = lawyer.get_by_role("link", name=handout.name)
        expect(attachment).to_be_visible()
        lawyer.get_by_role("button", name=f"Preview {handout.name}").click()
        preview = lawyer.get_by_role("dialog")
        expect(preview).to_contain_text("Gat number 42" if land else "Payment due: 30 November 2026")
        preview.get_by_role("button", name="Close").click()
        with lawyer.expect_download() as uploaded:
            attachment.click()
        assert uploaded.value.path().read_bytes() == handout.read_bytes()
        attachment_path = attachment.get_attribute("href")
        assert guest.request.get(base_url + attachment_path).status == 401

        client.locator("#consent").check()
        if not text_only:
            lawyer.locator("#join").click()
            try:
                client.locator("#join").click(timeout=15000)
            except Exception:
                print("Lawyer call status:", lawyer.locator("#status").text_content(), flush=True)
                print("Client call status:", client.locator("#status").text_content(), flush=True)
                raise
            for page in (lawyer, client):
                expect(page.locator("#status")).to_have_text("Video call connected.", timeout=20000)
                page.wait_for_function("""() => {
                  const video = document.querySelector('#remote');
                  return video.videoWidth > 0 && video.srcObject?.getAudioTracks().length === 1;
                }""", timeout=15000)
                if rtc_config.get("iceTransportPolicy") == "relay":
                    page.wait_for_function("""async () => {
                      const stats = await peer.getStats();
                      const transport = [...stats.values()].find(item => item.selectedCandidatePairId);
                      const pair = transport ? stats.get(transport.selectedCandidatePairId)
                        : [...stats.values()].find(item => item.type === "candidate-pair" && item.nominated && item.state === "succeeded");
                      return Boolean(pair && stats.get(pair.localCandidateId)?.candidateType === "relay");
                    }""", timeout=10000)
            playback = """async () => {
              const stats = await peer.getStats();
              const received = [...stats.values()].find(item => item.type === "inbound-rtp" &&
                (item.kind === "video" || item.mediaType === "video"));
              const remote = document.querySelector("#remote");
              return {frames: received?.framesDecoded ?? 0, time: remote.currentTime, paused: remote.paused};
            }"""
            first_playback = [page.evaluate(playback) for page in (lawyer, client)]
            client.get_by_role("button", name="Mute mic").click()
            expect(client.get_by_role("button", name="Record my answer")).to_be_disabled()
            assert not client.locator("#local").evaluate("(video) => video.srcObject.getAudioTracks()[0].enabled")
            client.get_by_role("button", name="Unmute mic").click()
            lawyer.get_by_role("button", name="Turn camera off").click()
            assert not lawyer.locator("#local").evaluate("(video) => video.srcObject.getVideoTracks()[0].enabled")
            lawyer.get_by_role("button", name="Turn camera on").click()

        def share(statement):
            client.locator("#turn").fill(statement)
            client.get_by_role("button", name="Share statement").click()
            expect(client.locator("#turn")).to_be_empty()

        if land:
            share(LAND_STORY[0])
            expect(lawyer.locator("#field-client")).to_have_value(client_name)
            expect(lawyer.locator("#field-village")).to_have_value("Jhalwapur")
            expect(lawyer.locator("#field-observed_date")).to_be_empty()
            share(LAND_STORY[1])
            expect(lawyer.locator("#field-issue")).to_have_value("My neighbour moved the fence into my field")
            expect(lawyer.locator("#next-step")).to_have_text("Do you know the Gat or survey number from your papers?")
            share(LAND_STORY[2])
            expect(lawyer.locator("#field-parcel")).to_have_value("24")
            share(LAND_STORY[3])
            expect(lawyer.locator("#field-parcel")).to_be_empty()
            expect(lawyer.locator("#source-parcel")).to_contain_text("The statements disagree")
            expect(lawyer.locator("#source-parcel")).to_contain_text("statement 3")
            expect(lawyer.locator("#source-parcel")).to_contain_text("statement 4")
            expect(lawyer.get_by_role("button", name="Use 24", exact=True)).to_be_visible()
            expect(lawyer.get_by_role("button", name="Use 42", exact=True)).to_be_visible()
            lawyer.get_by_role("button", name="Use 42", exact=True).click()
            expect(lawyer.locator("#field-parcel")).to_have_value("42")
            check = lawyer.get_by_role("button", name="Check gat or survey number")
            check.click()
            expect(lawyer.locator("#next-step")).to_have_text("When did you first see that the boundary had changed?")
            lawyer.get_by_role("button", name="Undo check of gat or survey number").click()
            expect(lawyer.locator("#next-step")).to_have_text("Do you know the Gat or survey number from your papers?")
            check.click()
            share(LAND_STORY[4])
            expect(lawyer.locator("#field-observed_date")).to_have_value("18 November 2026")
            expect(lawyer.locator("#next-step")).to_have_text("What would you like to happen next?")
            share(LAND_STORY[5])
            expect(lawyer.locator("#field-goal")).to_have_value("someone to measure the field")
            remaining = lawyer.locator("#next-questions .question-card")
            expect(remaining).to_have_count(2)
            expect(remaining.nth(0)).to_contain_text("How big is your field, in acres or guntha?")
            expect(remaining.nth(1)).to_contain_text("About how far did the fence or boundary move?")
        else:
            for line in STORY[:2]:
                share(line)
            expect(lawyer.locator("#field-other_party")).to_have_value("Northstar Studio")
            expect(lawyer.locator("#field-amount")).to_have_value("18,000 rupees")
            expect(lawyer.locator("#field-due_date")).to_be_empty()
            expect(lawyer.locator("#next-step")).to_have_text("What was the payment due date?")

            if sample:
                client.get_by_role("button", name="Record my answer").click()
                client.evaluate("() => window.playRehearsalAnswer()")
                client.get_by_role("button", name="Stop and transcribe").click()
                expect(client.locator("#turn")).to_have_value(re.compile(r"November.*2026", re.I), timeout=40000)
            share(STORY[2])
            expect(lawyer.locator("#field-due_date")).to_have_value("30 November 2026")
            share("Payment was due on 5 December 2026.")
            expect(lawyer.locator("#field-due_date")).to_be_empty()
            expect(lawyer.locator("#source-due_date")).to_contain_text("The statements disagree")
            expect(lawyer.locator("#source-due_date")).to_contain_text("statement 3")
            expect(lawyer.locator("#source-due_date")).to_contain_text("statement 4")

            lawyer.get_by_role("button", name="Use 30 November 2026").click()
            expect(lawyer.locator("#field-due_date")).to_have_value("30 November 2026")
            check_due_date = lawyer.get_by_role("button", name="Check payment due on")
            check_due_date.click()
            expect(lawyer.locator("#next-questions .question-card")).to_have_count(0)
            lawyer.get_by_role("button", name="Undo check of payment due on").click()
            expect(lawyer.locator("#next-step")).to_have_text("What was the payment due date?")
            check_due_date.click()
            expect(lawyer.locator("#next-questions .question-card")).to_have_count(0)
        expect(lawyer.locator("#transcript li")).to_have_count(6 if land else 4)
        lawyer.locator(".notes summary").click()
        lawyer.locator("#notes").fill(note)
        if not text_only:
            for page, initial in zip((lawyer, client), first_playback):
                current = page.evaluate(playback)
                assert current["frames"] >= initial["frames"] + 5, (initial, current)
                assert current["time"] > initial["time"] and not current["paused"], (initial, current)

            client.evaluate("""() => {
              Object.defineProperty(peer, "connectionState", {value: "failed"});
              peer.onconnectionstatechange();
            }""")
            expect(client.locator("#status")).to_contain_text("Select Reconnect video to reuse this invitation.")
            client.get_by_role("button", name="Reconnect video").click()
            expect(lawyer.locator("#join")).to_have_text("Rejoin with camera and mic")
            expect(client.locator("#join")).to_have_text("Rejoin with camera and mic")
            expect(client.locator("#join")).to_be_disabled()
            expect(lawyer.locator("#invite")).to_have_value(invite)
            assert client.url == invite
            expect(attachment).to_be_visible()
            expect(lawyer.locator("#transcript li")).to_have_count(6 if land else 4)
            expect(lawyer.locator(f"#field-{field}")).to_have_value(selected)
            expect(lawyer.locator("#notes")).to_have_value(note)
            lawyer.locator("#join").click()
            client.locator("#join").click(timeout=15000)
            for page in (lawyer, client):
                expect(page.locator("#status")).to_have_text("Video call connected.", timeout=20000)
                page.wait_for_function(f"async () => (await ({playback})()).frames >= 5", timeout=15000)

        lawyer.locator("#end").click()
        expect(client.locator("#status")).to_contain_text("The consultation has ended.")
        for page in (lawyer, client):
            assert page.locator("#local").evaluate("(video) => video.srcObject === null")
        lawyer.locator("#save").click()
        expect(lawyer.locator("#status")).to_have_text("Reviewed draft saved to the matter.")
        with lawyer.expect_download() as draft:
            lawyer.locator("#saved").click()
        text = draft.value.path().read_text()
        if land:
            for expected in (
                "Client name: Shivam Mall", "Village: Jhalwapur", "Gat or survey number: 42",
                "What changed: My neighbour moved the fence into my field",
                "First noticed on: 18 November 2026", "What the farmer wants: someone to measure the field",
                note, handout.name, *LAND_STORY,
            ):
                assert expected in text, expected
        else:
            assert "Payment due on: 30 November 2026" in text and "INV-DEMO-041" in text
        assert "Source references" in text and "Conflict resolved by lawyer" in text
        lawyer.reload(wait_until="domcontentloaded")
        expect(lawyer.locator("#status")).to_have_text("Reviewed draft loaded from the matter.")
        expect(lawyer.locator(f"#field-{field}")).to_have_value(selected)
        expect(lawyer.locator("#notes")).to_have_value(note)
        docs = workspace.request.get(f"{base_url}/api/matters/{matter_id}/documents").json()["documents"]
        assert len(docs) == 2
        workspace.request.post(base_url + "/api/matters", data={"title": "Other matter"})
        with lawyer.expect_popup() as opened:
            lawyer.locator("#matter-documents").click()
        matter_page = opened.value
        expect(matter_page.locator("#activeMatterMeta")).to_have_text(matter if land else f"{matter} · {client_name}", timeout=20000)
        expect(matter_page.locator("#pageContent")).to_contain_text("Reviewed client intake")

        restart_app()
        lawyer.reload(wait_until="domcontentloaded")
        expect(lawyer.locator("#status")).to_contain_text("Download the saved draft")
        expect(lawyer.locator("#save")).to_be_disabled()
        expect(lawyer.locator("#matter-documents")).to_have_attribute("href", documents_url)
        with lawyer.expect_download() as archived_draft:
            lawyer.locator("#saved").click()
        assert archived_draft.value.path().read_text() == text
        assert not errors, errors
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("invoice", "land"), default="invoice",
                        help="Fictional intake scenario (default: invoice)")
    parser.add_argument("--text-only", action="store_true", help="Skip video and reconnect; check typed intake and saving")
    parser.add_argument("--langgraph", action="store_true")
    parser.add_argument("--slow-mo", type=int, default=0, help="Delay browser operations in milliseconds")
    parser.add_argument("--headed", action="store_true", help="Show both Firefox windows during the rehearsal")
    parser.add_argument("--speech-sample", type=Path, help="WAV saying the payment was due on November 30, 2026")
    args = parser.parse_args()
    if args.slow_mo < 0:
        parser.error("--slow-mo must be non-negative")
    if args.text_only and args.speech_sample:
        parser.error("--speech-sample requires video")
    if args.profile == "land" and args.speech_sample:
        parser.error("--speech-sample is currently supported only for the invoice profile")
    with TemporaryDirectory() as work, patch.dict(os.environ, {
        "JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only",
        "JUDICEX_INTAKE_WORKFLOW": "langgraph" if args.langgraph else "",
    }):
        app = create_app(db_path=Path(work) / "intake.db")
        server = make_server("127.0.0.1", 0, app, threaded=True)
        runner = Thread(target=server.serve_forever, daemon=True)
        runner.start()

        def restart_app():
            restarted = create_app(db_path=Path(work) / "intake.db")
            restarted.secret_key = app.secret_key
            server.app = restarted

        try:
            rehearse(f"http://127.0.0.1:{server.server_port}", restart_app=restart_app,
                     sample=args.speech_sample, headed=args.headed, profile=args.profile, text_only=args.text_only, slow_mo=args.slow_mo)
        finally:
            server.shutdown()
            runner.join()
            server.server_close()
    speech = "local speech and typed fallback" if args.speech_sample else "typed statements"
    media = "video/reconnect skipped" if args.text_only else "WebRTC reconnect"
    print(f"Passed Firefox {args.profile} rehearsal with {speech}: invite, upload isolation, {media}, review, and draft recovery.")


if __name__ == "__main__":
    main()
