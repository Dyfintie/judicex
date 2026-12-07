"""Rehearse Judicex intake in two Firefox sessions with fictional data."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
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


def rehearse(base_url, *, restart_app, sample=None, headed=False):
    rtc_config = json.loads(os.getenv("JUDICEX_INTAKE_RTC_CONFIG", "{}"))
    with sync_playwright() as playwright:
        browser = playwright.firefox.launch(
            headless=not headed,
            executable_path=os.getenv("JUDICEX_FIREFOX_EXECUTABLE") or None,
            firefox_user_prefs={
                "media.navigator.streams.fake": True,
                "media.navigator.permission.disabled": True,
                "media.autoplay.default": 0,
                "media.peerconnection.ice.loopback": not rtc_config.get("iceServers"),
                "network.proxy.type": 0,
            },
        )
        workspace = browser.new_context(accept_downloads=True)
        guest = browser.new_context()
        lawyer, client = workspace.new_page(), guest.new_page()
        errors = []
        for page in (lawyer, client):
            page.on("pageerror", lambda error: errors.append(str(error)))

        lawyer.goto(base_url + "/intake")
        lawyer.locator("#password").fill("demo-only")
        lawyer.get_by_role("button", name="Sign in").click()
        expect(lawyer.get_by_role("heading", name="Lawyer intake")).to_be_visible()
        lawyer.get_by_role("button", name="New matter").click()
        lawyer.get_by_label("Matter title").fill(MATTER)
        lawyer.get_by_label("Client name").fill("Asha Rao")
        lawyer.get_by_role("button", name="Create matter").click()
        expect(lawyer.locator("#selected-matter-title")).to_have_text(MATTER)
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
        client.locator("#file").set_input_files(INVOICE)
        client.get_by_role("button", name="Share file with lawyer").click()
        attachment = lawyer.get_by_role("link", name=INVOICE.name)
        expect(attachment).to_be_visible()
        lawyer.get_by_role("button", name=f"Preview {INVOICE.name}").click()
        preview = lawyer.get_by_role("dialog")
        expect(preview).to_contain_text("Payment due: 30 November 2026")
        preview.get_by_role("button", name="Close").click()
        with lawyer.expect_download() as invoice:
            attachment.click()
        assert invoice.value.path().read_bytes() == INVOICE.read_bytes()
        attachment_path = attachment.get_attribute("href")
        assert guest.request.get(base_url + attachment_path).status == 401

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
        client.locator("#consent").check()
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
        check_due_date.click()
        expect(lawyer.locator("#next-step")).to_have_text("What was the payment due date?")
        check_due_date.click()
        expect(lawyer.locator("#next-questions .question-card")).to_have_count(0)
        lawyer.locator(".notes summary").click()
        lawyer.locator("#notes").fill("Checked the payment due date against INV-DEMO-041.")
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
        expect(lawyer.locator("#transcript li")).to_have_count(4)
        expect(lawyer.locator("#field-due_date")).to_have_value("30 November 2026")
        expect(lawyer.locator("#notes")).to_have_value("Checked the payment due date against INV-DEMO-041.")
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
        assert "Payment due on: 30 November 2026" in text and "INV-DEMO-041" in text
        assert "Source references" in text and "Conflict resolved by lawyer" in text
        lawyer.reload(wait_until="domcontentloaded")
        expect(lawyer.locator("#status")).to_have_text("Reviewed draft loaded from the matter.")
        expect(lawyer.locator("#field-due_date")).to_have_value("30 November 2026")
        expect(lawyer.locator("#notes")).to_have_value("Checked the payment due date against INV-DEMO-041.")
        docs = workspace.request.get(f"{base_url}/api/matters/{matter_id}/documents").json()["documents"]
        assert len(docs) == 2
        workspace.request.post(base_url + "/api/matters", data={"title": "Other matter"})
        with lawyer.expect_popup() as opened:
            lawyer.locator("#matter-documents").click()
        matter_page = opened.value
        expect(matter_page.locator("#activeMatterMeta")).to_have_text(f"{MATTER} · Asha Rao", timeout=20000)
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
    parser.add_argument("--langgraph", action="store_true")
    parser.add_argument("--headed", action="store_true", help="Show both Firefox windows during the rehearsal")
    parser.add_argument("--speech-sample", type=Path, help="WAV saying the payment was due on November 30, 2026")
    args = parser.parse_args()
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
                     sample=args.speech_sample, headed=args.headed)
        finally:
            server.shutdown()
            runner.join()
            server.server_close()
    speech = "local speech and typed fallback" if args.speech_sample else "typed statements"
    print(f"Passed Firefox rehearsal with {speech}: invite, upload isolation, WebRTC reconnect, review, and draft recovery.")


if __name__ == "__main__":
    main()
