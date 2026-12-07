import io
import json
import tempfile
import unittest
import wave
from email.message import Message
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from judicex_memory_os.llm_provider import OpenAICompatibleClient
from judicex_memory_os.web_app import create_app


class IntakeClientPortalTests(unittest.TestCase):
    def _create_app_with_matter(self, folder: str):
        app = create_app(db_path=Path(folder) / "demo.db")
        lawyer = app.test_client()
        client = app.test_client()
        login = lawyer.post("/api/auth/login", json={"password": "demo-only"})
        self.assertEqual(login.status_code, 200)
        created = lawyer.post("/api/matters", json={"title": "Asha Rao — unpaid invoice"})
        self.assertIn(created.status_code, (200, 201))
        matter_id = created.json["matter"]["id"]
        return app, lawyer, client, matter_id

    def test_client_invite_isolation_and_auth_boundary(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        ):
            _, lawyer, client, matter_id = self._create_app_with_matter(folder)

            # Unauthenticated client cannot open lawyer pages or create rooms.
            self.assertEqual(client.post("/api/intake/rooms", json={"matter_id": matter_id}).status_code, 401)
            self.assertIn(b"Local password", client.get("/intake").data)

            # Invalid matter cannot create a room.
            self.assertEqual(lawyer.post("/api/intake/rooms", json={"matter_id": "matter:missing"}).status_code, 404)

            invitation = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
            room_id = invitation["id"]
            guest_room = f"/api/intake/client/{room_id}"
            headers = {"Authorization": f"Bearer {invitation['invite']}"}

            # Client portal page opens without lawyer login and includes consent & upload controls.
            portal_html = client.get("/intake/client")
            self.assertEqual(portal_html.status_code, 200)
            self.assertTrue(portal_html.cache_control.no_store)
            self.assertIn(b'id="consent"', portal_html.data)
            self.assertIn(b'id="upload"', portal_html.data)

            # Missing, malformed, or wrong invite tokens are rejected.
            self.assertEqual(client.get(guest_room).status_code, 404)
            self.assertEqual(client.get(guest_room, headers={"Authorization": "Bearer wrong-token"}).status_code, 404)
            malformed = client.get(guest_room, headers={"Authorization": "Bearer inválid"})
            self.assertEqual(malformed.status_code, 404)
            self.assertEqual(client.get("/api/intake/client/nonexistent", headers=headers).status_code, 404)

            # Valid invite token grants access to client room state without exposing lawyer-only fields.
            guest_state = client.get(guest_room, headers=headers)
            self.assertEqual(guest_state.status_code, 200)
            self.assertTrue(guest_state.cache_control.no_store)
            self.assertEqual(guest_state.json["files"], [])
            self.assertNotIn("turns", guest_state.json)
            self.assertNotIn("uploads", guest_state.json)

    def test_private_ice_configuration_requires_a_room_invite_or_lawyer_session(self):
        rtc_config = {
            "iceServers": [{
                "urls": "turn:relay.example.test:3478?transport=tcp",
                "username": "rehearsal",
                "credential": "fictional-test-credential",
            }],
            "iceTransportPolicy": "relay",
        }
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {
            "JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only",
            "JUDICEX_INTAKE_RTC_CONFIG": json.dumps(rtc_config),
        }):
            _, lawyer, client, matter_id = self._create_app_with_matter(folder)
            room = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
            guest_url = f"/api/intake/client/{room['id']}"
            lawyer_url = f"/api/intake/rooms/{room['id']}"
            self.assertNotIn(b"fictional-test-credential", client.get("/intake/client").data)
            self.assertEqual(client.get(guest_url).status_code, 404)
            self.assertEqual(client.get(lawyer_url).status_code, 401)
            guest = client.get(guest_url, headers={"Authorization": f"Bearer {room['invite']}"})
            for response in (guest, lawyer.get(lawyer_url)):
                self.assertEqual(response.json["rtc_config"], rtc_config)
                self.assertTrue(response.cache_control.no_store)

    def test_relay_call_keeps_the_invitation_open_after_a_candidate_free_answer(self):
        config = {"iceTransportPolicy": "relay"}
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {
            "JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only",
            "JUDICEX_INTAKE_RTC_CONFIG": json.dumps(config),
        }):
            _, lawyer, client, matter_id = self._create_app_with_matter(folder)
            room = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
            guest_url = f"/api/intake/client/{room['id']}"
            lawyer_url = f"/api/intake/rooms/{room['id']}"
            headers = {"Authorization": f"Bearer {room['invite']}"}
            relay_sdp = "v=0\r\na=candidate:1 1 UDP 1 192.0.2.1 49180 typ relay\r\n"
            offer = {"action": "offer", "description": {"type": "offer", "sdp": relay_sdp}}
            self.assertEqual(lawyer.post(lawyer_url, json=offer).status_code, 200)
            answer = {"action": "answer", "description": {"type": "answer", "sdp": "v=0\r\n"}}
            self.assertEqual(client.post(guest_url, json=answer, headers=headers).status_code, 422)
            self.assertIsNone(lawyer.get(lawyer_url).json["answer"])
            answer["description"]["sdp"] = relay_sdp
            self.assertEqual(client.post(guest_url, json=answer, headers=headers).status_code, 200)

            reconnect = {"action": "reconnect", "call_attempt": 1}
            self.assertEqual(client.post(guest_url, json=reconnect).status_code, 404)
            self.assertEqual(client.post(guest_url, json=reconnect, headers=headers).json["call_attempt"], 2)
            self.assertEqual(lawyer.post(lawyer_url, json=reconnect).json["call_attempt"], 2)
            self.assertEqual(lawyer.post(lawyer_url, json=offer).status_code, 409)
            self.assertEqual(client.post(guest_url, json=answer, headers=headers).status_code, 409)
            for state in (client.get(guest_url, headers=headers).json, lawyer.get(lawyer_url).json):
                self.assertIsNone(state["offer"])
                self.assertIsNone(state["answer"])
                self.assertFalse(state["ended"])

            offer["call_attempt"] = answer["call_attempt"] = 2
            self.assertEqual(client.post(guest_url, json=answer, headers=headers).status_code, 409)
            self.assertEqual(lawyer.post(lawyer_url, json=offer).status_code, 200)
            self.assertEqual(client.post(guest_url, json=answer, headers=headers).status_code, 200)
            self.assertEqual(lawyer.post(lawyer_url, json={"action": "end"}).status_code, 200)
            reconnect["call_attempt"] = 2
            self.assertEqual(client.post(guest_url, json=reconnect, headers=headers).status_code, 409)

    def test_reconnect_with_same_invitation_preserves_uploads_and_statements(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        ):
            _, lawyer, client, matter_id = self._create_app_with_matter(folder)
            room = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id, "profile": "land"}).json
            guest_url = f"/api/intake/client/{room['id']}"
            lawyer_url = f"/api/intake/rooms/{room['id']}"
            headers = {"Authorization": f"Bearer {room['invite']}"}
            host_sdp = "v=0\r\na=candidate:1 1 UDP 1 127.0.0.1 50000 typ host\r\n"

            upload = client.post(
                guest_url,
                headers=headers,
                data={"action": "upload", "file": (io.BytesIO(b"Gat number 42"), "handout.txt")},
            )
            self.assertEqual(upload.status_code, 200)
            share = client.post(
                guest_url,
                headers=headers,
                json={"action": "turn", "consent": True, "text": "My name is Ramesh Patil.", "id": str(uuid4())},
            )
            self.assertEqual(share.status_code, 200)

            self.assertEqual(
                lawyer.post(lawyer_url, json={"action": "offer", "description": {"type": "offer", "sdp": host_sdp}}).status_code,
                200,
            )
            self.assertEqual(
                client.post(
                    guest_url, headers=headers, json={"action": "answer", "description": {"type": "answer", "sdp": host_sdp}}
                ).status_code,
                200,
            )

            restarted = client.post(guest_url, headers=headers, json={"action": "reconnect", "call_attempt": 1})
            self.assertEqual(restarted.status_code, 200)
            self.assertEqual(restarted.json["call_attempt"], 2)
            self.assertEqual(
                lawyer.post(
                    lawyer_url,
                    json={"action": "offer", "call_attempt": 2, "description": {"type": "offer", "sdp": host_sdp}},
                ).status_code,
                200,
            )
            self.assertEqual(
                client.post(
                    guest_url,
                    headers=headers,
                    json={"action": "answer", "call_attempt": 2, "description": {"type": "answer", "sdp": host_sdp}},
                ).status_code,
                200,
            )

            lawyer_state = lawyer.get(lawyer_url).json
            guest_state = client.get(guest_url, headers=headers).json
            self.assertEqual(guest_state["files"], ["handout.txt"])
            self.assertEqual([item["filename"] for item in lawyer_state["uploads"]], ["handout.txt"])
            self.assertEqual([turn["text"] for turn in lawyer_state["turns"]], ["My name is Ramesh Patil."])

    def test_client_consent_enforced_for_share_and_transcribe(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        ):
            _, lawyer, client, matter_id = self._create_app_with_matter(folder)
            invitation = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
            guest_room = f"/api/intake/client/{invitation['id']}"
            headers = {"Authorization": f"Bearer {invitation['invite']}"}

            no_consent_turn = client.post(
                guest_room,
                headers=headers,
                json={"action": "turn", "consent": False, "text": "My name is Asha Rao.", "id": str(uuid4())},
            )
            self.assertEqual(no_consent_turn.status_code, 400)

            no_consent_transcribe = client.post(
                f"{guest_room}/transcribe",
                headers=headers,
                data={"consent": "no", "audio": (io.BytesIO(b"fake-audio"), "turn.webm")},
            )
            self.assertEqual(no_consent_transcribe.status_code, 400)

    def test_live_transcript_requires_both_participants_and_preserves_speakers(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        ), patch("judicex_memory_os.intake.speech_model") as speech:
            _, lawyer, client, matter_id = self._create_app_with_matter(folder)
            room = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
            guest_url = f"/api/intake/client/{room['id']}"
            lawyer_url = f"/api/intake/rooms/{room['id']}"
            headers = {"Authorization": f"Bearer {room['invite']}"}
            clip = io.BytesIO()
            with wave.open(clip, "wb") as audio:
                audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                audio.writeframes(b"\0" * 320)
            wav = {"data": clip.getvalue(), "content_type": "audio/wav"}
            sdp = "v=0\r\na=candidate:1 1 UDP 1 192.0.2.1 49180 typ relay\r\n"
            for browser, url, signal, auth in (
                (lawyer, lawyer_url, "offer", {}), (client, guest_url, "answer", headers),
            ):
                response = browser.post(url, headers=auth, json={
                    "action": signal, "description": {"type": signal, "sdp": sdp},
                })
                self.assertEqual(response.status_code, 200)

            consent = {"action": "caption_consent", "enabled": True}
            self.assertEqual(lawyer.post(lawyer_url, json=consent).status_code, 200)
            self.assertEqual(lawyer.post(lawyer_url + "/caption", **wav).status_code, 409)
            speech.assert_not_called()
            self.assertEqual(client.post(guest_url, json=consent, headers=headers).status_code, 200)
            for browser, url, auth, phrase in (
                (lawyer, lawyer_url, {}, "My name is Daniel Patel. What was the payment due date?"),
                (client, guest_url, headers, "Payment was due on 30 November 2026."),
            ):
                segment = SimpleNamespace(text=phrase)
                speech.return_value.transcribe.return_value = ([segment], None)
                self.assertEqual(browser.post(url + "/caption", headers=auth, **wav).status_code, 200)

            lawyer_state = lawyer.get(lawyer_url).json
            guest_state = client.get(guest_url, headers=headers).json
            self.assertEqual(lawyer_state["captions"], guest_state["captions"])
            self.assertEqual([line["speaker"] for line in guest_state["captions"]], ["lawyer", "client"])
            timestamps = [line["received_at"] for line in guest_state["captions"]]
            self.assertGreater(timestamps[0], 0)
            self.assertLessEqual(timestamps[0], timestamps[1])
            self.assertEqual(lawyer_state["form"]["client"]["value"], "")
            self.assertEqual(lawyer_state["form"]["due_date"]["value"], "30 November 2026")
            manual = {"action": "turn", "id": str(uuid4()), "consent": True, "text": "My name is Asha Rao."}
            for _ in range(2):
                self.assertEqual(client.post(guest_url, json=manual, headers=headers).status_code, 200)
            self.assertEqual(len(lawyer.get(lawyer_url).json["turns"]), 3)
            self.assertEqual(lawyer.post(lawyer_url, json={"action": "end"}).status_code, 200)
            self.assertTrue(lawyer.get(lawyer_url).json["ending"])
            done = {"action": "caption_finished"}
            self.assertEqual(lawyer.post(lawyer_url, json=done).status_code, 200)
            self.assertFalse(lawyer.get(lawyer_url).json["ended"])
            self.assertEqual(client.post(guest_url, json=done, headers=headers).status_code, 200)
            self.assertTrue(lawyer.get(lawyer_url).json["ended"])

    def test_cloud_captions_require_both_participants_and_only_finalize_into_intake(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {
            "JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only", "DEEPGRAM_API_KEY": "fake-test-key",
        }), patch("judicex_memory_os.intake.DeepgramStream") as deepgram:
            _, lawyer, client, matter_id = self._create_app_with_matter(folder)
            room = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
            guest_url = f"/api/intake/client/{room['id']}"
            lawyer_url = f"/api/intake/rooms/{room['id']}"
            headers = {"Authorization": f"Bearer {room['invite']}"}
            clip = io.BytesIO()
            with wave.open(clip, "wb") as audio:
                audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                audio.writeframes(b"\0" * 320)
            for caller, url, signal, auth in ((lawyer, lawyer_url, "offer", {}), (client, guest_url, "answer", headers)):
                self.assertEqual(caller.post(url, headers=auth, json={
                    "action": signal, "description": {
                        "type": signal, "sdp": "a=candidate:1 1 UDP 1 127.0.0.1 12345 typ host",
                    },
                }).status_code, 200)

            packet = {"headers": headers, "data": clip.getvalue(), "content_type": "audio/wav"}
            consent = {"action": "caption_consent", "enabled": True}
            lawyer.post(lawyer_url, json=consent)
            self.assertEqual(client.post(guest_url + "/caption?stream=1", **packet).status_code, 409)
            deepgram.assert_not_called()
            client.post(guest_url, headers=headers, json=consent)
            deepgram.return_value.rate = 16000
            stream_url = f"{guest_url}/caption?stream=1&packet={uuid4()}"
            self.assertEqual(client.post(stream_url, **packet).status_code, 200)
            self.assertEqual(client.post(stream_url, **packet).status_code, 200)
            deepgram.return_value.send.assert_called_once_with(b"\0" * 320)

            receive = deepgram.call_args.args[2]
            receive("My name is Shivam", False)
            lawyer_state = lawyer.get(lawyer_url).json
            self.assertEqual(lawyer_state["caption_interim"], {"client": "My name is Shivam"})
            self.assertEqual(lawyer_state["form"]["client"]["value"], "")
            receive("My name is Shivam Mall.", True)
            self.assertEqual(lawyer.get(lawyer_url).json["form"]["client"]["value"], "Shivam Mall")
            self.assertEqual(client.get(guest_url, headers=headers).json["caption_interim"], {})

            client.post(guest_url, headers=headers, json={**consent, "enabled": False})
            receive("My name is another name.", True)
            self.assertEqual(len(lawyer.get(lawyer_url).json["captions"]), 1)

    def test_manual_agent_uses_early_conversation_lines_with_consent(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {
            "JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only",
        }), patch("judicex_memory_os.intake.make_intake_agent") as make_agent:
            _, lawyer, client, matter_id = self._create_app_with_matter(folder)
            room = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id, "profile": "land"}).json
            guest_url = f"/api/intake/client/{room['id']}"
            lawyer_url = f"/api/intake/rooms/{room['id']}"
            auth = {"Authorization": f"Bearer {room['invite']}"}
            review = {"action": "agent_review"}
            self.assertEqual(lawyer.post(lawyer_url, json=review).status_code, 409)
            self.assertEqual(client.post(guest_url, headers=auth, json=review).status_code, 400)
            consent = {"action": "caption_consent", "enabled": True}
            lawyer.post(lawyer_url, json=consent)
            client.post(guest_url, headers=auth, json=consent)

            early = "All the old records show Jhalwapur."
            for text in [early, *[f"Follow-up detail {index}." for index in range(29)]]:
                self.assertEqual(client.post(guest_url, headers=auth, json={
                    "action": "turn", "id": str(uuid4()), "consent": True, "text": text,
                }).status_code, 200)
            make_agent.return_value.review.return_value = ([{
                "field": "village", "turn": 1, "quote": early, "value": "Jhalwapur",
            }], {})
            self.assertEqual(lawyer.post(lawyer_url, json=review).status_code, 200)

            deadline = monotonic() + 2
            while (state := lawyer.get(lawyer_url).json)["agent_review"] != "ready" and monotonic() < deadline:
                sleep(0.01)
            transcript, _, profile = make_agent.return_value.review.call_args.args
            self.assertEqual(profile, "land")
            self.assertEqual(len(transcript), 30)
            self.assertEqual(transcript[0]["text"], early)
            self.assertEqual(state["agent_reviewed_turns"], 30)
            self.assertEqual(state["form"]["village"]["value"], "Jhalwapur")

    def test_client_upload_validation_and_lawyer_sees_invoice(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        ):
            _, lawyer, client, matter_id = self._create_app_with_matter(folder)
            invitation = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
            room_id = invitation["id"]
            lawyer_room = f"/api/intake/rooms/{room_id}"
            guest_room = f"/api/intake/client/{room_id}"
            headers = {"Authorization": f"Bearer {invitation['invite']}"}

            # Reject unsupported extensions and empty files.
            bad_ext = client.post(
                guest_room,
                headers=headers,
                data={"action": "upload", "file": (io.BytesIO(b"MZ"), "payload.exe")},
            )
            self.assertEqual(bad_ext.status_code, 400)

            empty_file = client.post(
                guest_room,
                headers=headers,
                data={"action": "upload", "file": (io.BytesIO(b""), "empty.txt")},
            )
            self.assertEqual(empty_file.status_code, 400)

            unreadable = client.post(
                guest_room,
                headers=headers,
                data={"action": "upload", "file": (io.BytesIO(b"Fictional text, not a PDF"), "broken.pdf")},
            )
            self.assertEqual(unreadable.status_code, 422)
            self.assertEqual(lawyer.get(lawyer_room).json["files"], [])

            # Client uploads the sample invoice before joining video or checking statement consent.
            invoice_bytes = (
                b"FICTIONAL DEMO INVOICE\n"
                b"Invoice INV-DEMO-041\n"
                b"Issued by Asha Rao to Northstar Studio\n"
                b"Amount: INR 18,000\n"
            )
            uploaded = client.post(
                guest_room,
                headers=headers,
                data={"action": "upload", "file": (io.BytesIO(invoice_bytes), "dti_invoice.txt")},
            )
            self.assertEqual(uploaded.status_code, 200)

            # Lawyer sees the uploaded filename in the live intake room state.
            room_state = lawyer.get(lawyer_room)
            self.assertEqual(room_state.status_code, 200)
            self.assertEqual(room_state.json["files"], ["dti_invoice.txt"])

            # Lawyer sees and can open/download the invoice inside the same matter.
            matter_docs = lawyer.get(f"/api/matters/{matter_id}/documents")
            self.assertEqual(matter_docs.status_code, 200)
            docs = matter_docs.json["documents"]
            self.assertEqual(len(docs), 1)
            invoice_doc = docs[0]
            self.assertEqual(room_state.json["uploads"], [
                {"filename": "dti_invoice.txt", "document_id": invoice_doc["id"], "text_status": "ready"},
            ])
            self.assertEqual(invoice_doc["title"], "dti_invoice")
            self.assertEqual(invoice_doc["metadata"]["uploaded_filename"], "dti_invoice.txt")
            self.assertEqual(invoice_doc["metadata"]["intake_room"], room_id)

            preview = lawyer.get(f"/api/matter-documents/{invoice_doc['id']}/preview")
            self.assertEqual(preview.status_code, 200)
            self.assertIn("INV-DEMO-041", preview.json["document"]["content"])

            with lawyer.get(f"/api/matter-documents/{invoice_doc['id']}/download") as downloaded:
                self.assertEqual(downloaded.status_code, 200)
                self.assertIn(b"INR 18,000", downloaded.data)

            # Upload cap (10 files) and post-end lock are enforced.
            for idx in range(2, 11):
                extra = client.post(
                    guest_room,
                    headers=headers,
                    data={"action": "upload", "file": (io.BytesIO(b"note"), f"note_{idx}.txt")},
                )
                self.assertEqual(extra.status_code, 200)
            eleventh = client.post(
                guest_room,
                headers=headers,
                data={"action": "upload", "file": (io.BytesIO(b"note"), "note_11.txt")},
            )
            self.assertEqual(eleventh.status_code, 409)
            retry = client.post(
                guest_room,
                headers=headers,
                data={"action": "upload", "file": (io.BytesIO(invoice_bytes), "dti_invoice.txt")},
            )
            self.assertEqual(retry.status_code, 200)
            self.assertEqual(len(lawyer.get(lawyer_room).json["files"]), 10)

            self.assertEqual(lawyer.post(lawyer_room, json={"action": "end"}).status_code, 200)
            after_end = client.post(
                guest_room,
                headers=headers,
                data={"action": "upload", "file": (io.BytesIO(b"late"), "late.txt")},
            )
            self.assertEqual(after_end.status_code, 409)

    def test_copilot_reads_room_uploads_and_only_returns_known_sources(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        ), patch("judicex_memory_os.intake.make_intake_agent") as make_agent:
            _, lawyer, client, matter_id = self._create_app_with_matter(folder)
            room = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
            lawyer_url = f"/api/intake/rooms/{room['id']}"
            client_url = f"/api/intake/client/{room['id']}"
            headers = {"Authorization": f"Bearer {room['invite']}"}
            self.assertEqual(client.post(client_url, headers=headers, data={
                "action": "upload", "file": (io.BytesIO(b"Invoice amount: INR 18,000"), "invoice.txt"),
            }).status_code, 200)
            other = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
            self.assertEqual(client.post(f"/api/intake/client/{other['id']}", headers={
                "Authorization": f"Bearer {other['invite']}",
            }, data={"action": "upload", "file": (io.BytesIO(b"Other evidence"), "other.txt")}).status_code, 200)
            self.assertEqual(len(lawyer.get(lawyer_url).json["follow_ups"]), 3)
            prompt = {"query": "What is the invoice amount?"}
            self.assertEqual(client.post(lawyer_url + "/copilot", headers=headers, json=prompt).status_code, 401)
            make_agent.return_value.ask.return_value = ("The invoice shows INR 18,000 [D1].", ["D1", "D2", "T1"])
            result = lawyer.post(lawyer_url + "/copilot", json=prompt)
            self.assertEqual(result.status_code, 200)
            self.assertIn("INR 18,000", result.json["answer"])
            self.assertEqual([source["id"] for source in result.json["sources"]], ["D1"])
            _, _, transcript, documents, _ = make_agent.return_value.ask.call_args.args
            self.assertFalse(transcript)
            self.assertEqual([document["filename"] for document in documents], ["invoice.txt"])

            make_agent.return_value.stream_answer.side_effect = lambda *args: (
                text for text in ["The invoice shows ", "INR 18,000 [D", "1]."]
            )
            with lawyer.post(
                lawyer_url + "/copilot", json=prompt, headers={"Accept": "application/x-ndjson"}, buffered=False,
            ) as response:
                self.assertEqual(response.mimetype, "application/x-ndjson")
                chunks = iter(response.response)
                first = json.loads(next(chunks))
                self.assertEqual(first["message"], "Reading the intake draft")
                make_agent.return_value.stream_answer.assert_not_called()
                self.assertEqual(lawyer.post(lawyer_url + "/copilot", json=prompt).status_code, 409)
                events = [json.loads(chunk) for chunk in chunks]
                self.assertIn("Using extracted text from invoice.txt", [e.get("message") for e in events])
                self.assertEqual("".join(e["text"] for e in events if e["type"] == "delta"), result.json["answer"])
                self.assertEqual(events[-1]["sources"], result.json["sources"])
            self.assertEqual(lawyer.post(lawyer_url + "/copilot", json=prompt).status_code, 200)

    def test_model_stream_forwards_answer_text_only(self):
        raw = io.BytesIO(
            b'data: {"choices":[{"delta":{"reasoning_content":"private model trace"}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"The invoice includes "}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"the amount."},"finish_reason":"stop"}]}\n\n'
            b"data: [DONE]\n\n"
        )
        raw.headers = Message()
        raw.headers["Content-Type"] = "text/event-stream"
        provider = OpenAICompatibleClient(base_url="http://127.0.0.1:8317/v1", api_key="",
                                          provider_label="Test", api_key_required=False)
        with patch("judicex_memory_os.llm_provider.urlopen", return_value=raw):
            self.assertEqual(list(provider.stream_chat("test", [])), ["The invoice includes ", "the amount."])


class IntakeAgentTimeoutTests(unittest.TestCase):
    def test_timeout_defaults_to_30_seconds_and_accepts_a_valid_override(self):
        from judicex_memory_os.intake_agent import make_intake_agent

        base = {"JUDICEX_INTAKE_AGENT_URL": "http://127.0.0.1:9/v1", "JUDICEX_INTAKE_AGENT_MODEL": "demo"}
        for value, expected in (("", 30), ("180", 180.0), ("abc", 30), ("0", 30), ("9999", 30)):
            with self.subTest(value=value), patch.dict("os.environ", {**base, "JUDICEX_INTAKE_AGENT_TIMEOUT": value}):
                self.assertEqual(make_intake_agent().client.timeout, expected)

    def test_proxy_and_timeout_are_applied_to_the_same_agent(self):
        from judicex_memory_os.intake_agent import make_intake_agent

        with patch.dict("os.environ", {
            "JUDICEX_INTAKE_AGENT_URL": "http://100.64.0.1:8318/v1",
            "JUDICEX_INTAKE_AGENT_MODEL": "demo",
            "JUDICEX_INTAKE_AGENT_HTTP_PROXY": "http://127.0.0.1:1055",
            "JUDICEX_INTAKE_AGENT_TIMEOUT": "90",
        }), patch("judicex_memory_os.llm_provider.build_opener") as build_opener:
            agent = make_intake_agent()
            self.assertIs(agent.client.opener, build_opener.return_value)
            self.assertEqual(agent.client.timeout, 90)


if __name__ == "__main__":
    unittest.main()
