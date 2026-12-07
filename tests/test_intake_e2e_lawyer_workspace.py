import io
import tempfile
import unittest
import wave
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from judicex_memory_os.web_app import create_app


class IntakeLawyerWorkspaceE2ETests(unittest.TestCase):
    def test_farm_whatsapp_sends_once_after_call_end(self):
        sent = Event()

        def submit_report(*args):
            sent.set()
            return "submitted"

        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {
            "JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only",
            "JUDICEX_INTAKE_WHATSAPP_TO": "15550000123@s.whatsapp.net",
            "JUDICEX_INTAKE_AGENT_URL": "",
        }), patch("judicex_memory_os.intake.send_intake_report", side_effect=submit_report) as send:
            app = create_app(db_path=Path(folder) / "farm.db")
            lawyer, client = app.test_client(), app.test_client()
            lawyer.post("/api/auth/login", json={"password": "demo-only"})
            matter = lawyer.post("/api/matters", json={"title": "Fictional farm dispute"}).json["matter"]
            room = lawyer.post("/api/intake/rooms", json={"matter_id": matter["id"], "profile": "land"}).json
            review = f"/api/intake/rooms/{room['id']}"
            guest = f"/api/intake/client/{room['id']}"
            headers = {"Authorization": f"Bearer {room['invite']}"}
            end = {"action": "end", "whatsapp_draft": {"fields": {"parcel": "42"}, "notes": "Checked the handout."}}
            self.assertEqual(client.post(guest, headers=headers, json=end).status_code, 403)
            self.assertNotIn("whatsapp_status", client.get(guest, headers=headers).json)
            for caller, route, auth, signal in ((lawyer, review, {}, "offer"), (client, guest, headers, "answer")):
                self.assertEqual(caller.post(route, headers=auth, json={
                    "action": signal, "description": {
                        "type": signal, "sdp": "a=candidate:1 1 UDP 1 127.0.0.1 12345 typ host",
                    },
                }).status_code, 200)
                self.assertEqual(caller.post(route, headers=auth, json={
                    "action": "caption_consent", "enabled": True,
                }).status_code, 200)

            self.assertEqual(lawyer.post(review, json=end).status_code, 200)
            self.assertEqual(lawyer.get(review).json["whatsapp_status"], "waiting")
            send.assert_not_called()
            audio = io.BytesIO()
            with wave.open(audio, "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                wav.writeframes(b"\x00" * 320)
            last_caption = "I first noticed it on 18 November 2026."
            with patch("judicex_memory_os.intake.speech_model") as model:
                model.return_value.transcribe.return_value = ([SimpleNamespace(text=last_caption)], {})
                self.assertEqual(client.post(
                    guest + "/caption", headers=headers, data=audio.getvalue(), content_type="audio/wav",
                ).status_code, 200)
            lawyer.post(review, json={"action": "caption_finished"})
            client.post(guest, headers=headers, json={"action": "caption_finished"})
            self.assertTrue(sent.wait(2))
            self.assertEqual(lawyer.post(review, json=end).status_code, 200)
            send.assert_called_once()
            recipient, call_id, report = send.call_args.args
            self.assertEqual((recipient, call_id), ("15550000123@s.whatsapp.net", room["id"]))
            self.assertIn("Gat or survey number: 42", report)
            self.assertIn("First noticed on: 18 November 2026", report)
            self.assertIn(f"Client: {last_caption}", report)
            self.assertIn("Checked the handout.", report)
            self.assertIn("Source references", report)

    def test_farm_boundary_profile_conflict_and_reviewed_draft(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {
            "JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only",
            "JUDICEX_INTAKE_WORKFLOW": "",
        }):
            app = create_app(db_path=Path(folder) / "farm.db")
            lawyer, client = app.test_client(), app.test_client()
            lawyer.post("/api/auth/login", json={"password": "demo-only"})
            matter = lawyer.post("/api/matters", json={"title": "Fictional farm dispute"}).json["matter"]
            request = {"matter_id": matter["id"]}
            self.assertEqual(lawyer.post("/api/intake/rooms", json={**request, "profile": "unknown"}).status_code, 400)
            invoice = lawyer.post("/api/intake/rooms", json=request).json
            self.assertIn("amount", lawyer.get(f"/api/intake/rooms/{invoice['id']}").json["form"])
            room = lawyer.post("/api/intake/rooms", json={**request, "profile": "land"}).json
            review = f"/api/intake/rooms/{room['id']}"
            guest = f"/api/intake/client/{room['id']}"
            headers = {"Authorization": f"Bearer {room['invite']}"}
            for line in (
                "My name is Ramesh Patil. The village is Lotus.", "My neighbour moved the fence into my field.",
                "I think it is Gat number 24.", "The paper says Gat number 42.",
                "I first noticed it on 18 November 2026.", "I want someone to measure the field.",
            ):
                response = client.post(guest, headers=headers, json={
                    "action": "turn", "text": line, "id": str(uuid4()), "consent": True,
                })
                self.assertEqual(response.status_code, 200)
            state = lawyer.get(review).json
            self.assertEqual(state["follow_up"]["field"], "parcel")
            self.assertEqual([c["value"] for c in state["form"]["parcel"]["candidates"]], ["24", "42"])
            fields = {key: field["value"] for key, field in state["form"].items()}
            self.assertEqual(fields["village"], "Lotus")
            fields["parcel"] = "42"
            lawyer.post(review, json={"action": "end"})
            saved = lawyer.post(review, json={"action": "save", "fields": fields}).json["saved"]
            content = lawyer.get(f"/api/matter-documents/{saved}").json["document"]["content"]
            self.assertIn("Farm boundary dispute intake", content)
            self.assertIn("Gat or survey number: 42", content)
            self.assertIn("Conflict resolved by lawyer", content)

    def test_end_to_end_asha_rao_lawyer_workspace_scenario(self):
        invoice_text = (
            "FICTIONAL DEMO INVOICE\n"
            "Invoice INV-DEMO-041\n"
            "Issued by Asha Rao to Northstar Studio\n"
            "Invoice date: 12 November 2026\n"
            "Payment due: 30 November 2026\n"
            "Amount: INR 18,000\n"
            "Description: Design services\n"
        ).encode("utf-8")
        lawyer_note = "Checked the payment due date against INV-DEMO-041."

        with tempfile.TemporaryDirectory() as folder, patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        ):
            db_path = Path(folder) / "dti-demo.db"
            app = create_app(db_path=db_path)
            lawyer = app.test_client()
            client = app.test_client()

            # 1. Lawyer signs in and creates Asha Rao's matter (alongside another matter).
            self.assertEqual(lawyer.post("/api/auth/login", json={"password": "demo-only"}).status_code, 200)
            other = lawyer.post("/api/matters", json={"title": "Other unrelated matter"}).json["matter"]
            matter = lawyer.post(
                "/api/matters",
                json={
                    "title": "Asha Rao — unpaid invoice",
                    "client_name": "Asha Rao",
                    "area": "civil",
                    "summary": "Unpaid design invoice INV-DEMO-041.",
                },
            ).json["matter"]

            # 2. Lawyer creates invitation bound to Asha Rao's matter; client uploads invoice.
            invite = lawyer.post("/api/intake/rooms", json={"matter_id": matter["id"]}).json
            room_id = invite["id"]
            lawyer_room = f"/api/intake/rooms/{room_id}"
            guest_room = f"/api/intake/client/{room_id}"
            headers = {"Authorization": f"Bearer {invite['invite']}"}

            self.assertEqual(
                client.post(
                    guest_room,
                    headers=headers,
                    data={"action": "upload", "file": (io.BytesIO(invoice_text), "dti_invoice.txt")},
                ).status_code,
                200,
            )

            def share(text):
                return client.post(
                    guest_room,
                    headers=headers,
                    json={"action": "turn", "consent": True, "text": text, "id": str(uuid4())},
                )

            # 3. Statements 1 & 2 fill four fields; due date stays missing.
            self.assertEqual(share("My name is Asha Rao.").status_code, 200)
            self.assertEqual(
                share("I sent the invoice to Northstar Studio on 12 November 2026 for 18,000 rupees.").status_code,
                200,
            )
            state = lawyer.get(lawyer_room).json
            self.assertEqual(state["matter"]["title"], "Asha Rao — unpaid invoice")
            self.assertEqual(state["form"]["client"]["value"], "Asha Rao")
            self.assertEqual(state["form"]["other_party"]["value"], "Northstar Studio")
            self.assertEqual(state["form"]["amount"]["value"], "18,000 rupees")
            self.assertEqual(state["form"]["sent_date"]["value"], "12 November 2026")
            self.assertEqual(state["form"]["due_date"]["status"], "missing")
            self.assertEqual(state["form"]["due_date"]["value"], "")
            self.assertEqual(state["follow_up"]["field"], "due_date")

            # 4. Statement 3 suggests due date; Statement 4 introduces conflict and clears suggestion.
            self.assertEqual(share("Payment was due on 30 November 2026.").status_code, 200)
            state = lawyer.get(lawyer_room).json
            self.assertEqual(state["form"]["due_date"]["status"], "suggested")
            self.assertEqual(state["form"]["due_date"]["value"], "30 November 2026")

            self.assertEqual(share("Payment was due on 5 December 2026.").status_code, 200)
            state = lawyer.get(lawyer_room).json
            self.assertEqual(state["form"]["due_date"]["status"], "conflicting")
            self.assertEqual(state["form"]["due_date"]["value"], "")
            self.assertEqual([c["turns"] for c in state["form"]["due_date"]["candidates"]], [[3], [4]])

            # 5. Lawyer inspects uploaded invoice via existing document preview.
            upload_id = state["uploads"][0]["document_id"]
            preview = lawyer.get(f"/api/matter-documents/{upload_id}/preview")
            self.assertEqual(preview.status_code, 200)
            self.assertIn("Payment due: 30 November 2026", preview.json["document"]["content"])

            # 6. Lawyer ends call, resolves conflict to 30 November 2026, adds note, and saves.
            self.assertEqual(lawyer.post(lawyer_room, json={"action": "end"}).status_code, 200)
            reviewed_fields = {
                "client": "Asha Rao",
                "other_party": "Northstar Studio",
                "amount": "₹18,000",
                "sent_date": "12 November 2026",
                "due_date": "30 November 2026",
            }
            saved = lawyer.post(
                lawyer_room,
                json={
                    "action": "save",
                    "matter_id": matter["id"],
                    "fields": reviewed_fields,
                    "notes": lawyer_note,
                },
            )
            self.assertEqual(saved.status_code, 200)
            saved_id = saved.json["saved"]

            # 7. Reopen app from SQLite and verify both invoice and saved draft belong only to Asha Rao's matter.
            reopened = create_app(db_path=db_path).test_client()
            self.assertEqual(reopened.post("/api/auth/login", json={"password": "demo-only"}).status_code, 200)
            matter_docs = reopened.get(f"/api/matters/{matter['id']}/documents").json["documents"]
            self.assertEqual(len(matter_docs), 2)
            self.assertEqual(reopened.get(f"/api/matters/{other['id']}/documents").json["documents"], [])

            draft_doc = reopened.get(f"/api/matter-documents/{saved_id}").json["document"]
            for expected in (
                "Client name: Asha Rao",
                "Other party: Northstar Studio",
                "Invoice amount: ₹18,000",
                "Invoice sent on: 12 November 2026",
                "Payment due on: 30 November 2026",
                lawyer_note,
                "dti_invoice.txt",
                "1. My name is Asha Rao.",
                "4. Payment was due on 5 December 2026.",
                "Source references",
            ):
                self.assertIn(expected, draft_doc["content"])

            with reopened.get(f"/api/matter-documents/{upload_id}/download") as original:
                self.assertEqual(original.data, invoice_text)


if __name__ == "__main__":
    unittest.main()
