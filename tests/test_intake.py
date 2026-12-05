import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from judicex_memory_os.web_app import create_app


class IntakeTests(unittest.TestCase):
    def test_guest_upload_and_reviewed_intake(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        ):
            app = create_app(db_path=Path(folder) / "demo.db")
            lawyer, client = app.test_client(), app.test_client()
            lawyer.post("/api/auth/login", json={"password": "demo-only"})
            matter_id = lawyer.post("/api/matters", json={"title": "Demo"}).json["matter"]["id"]
            invitation = lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
            lawyer_room = f"/api/intake/rooms/{invitation['id']}"
            guest_room = f"/api/intake/client/{invitation['id']}"
            headers = {"Authorization": f"Bearer {invitation['invite']}"}

            self.assertEqual(client.get(lawyer_room, headers=headers).status_code, 401)
            self.assertEqual(client.get(guest_room).status_code, 404)
            upload = client.post(guest_room, headers=headers, data={
                "action": "upload", "file": (io.BytesIO(b"Fictional invoice"), "invoice.txt"),
            })
            self.assertEqual(upload.status_code, 200)

            with patch("judicex_memory_os.intake.speech_model", side_effect=ImportError):
                fallback = client.post(f"{guest_room}/transcribe", headers=headers, data={
                    "consent": "yes", "audio": (io.BytesIO(b"demo audio"), "turn"),
                })
            self.assertEqual(fallback.status_code, 503)
            self.assertIn(b"Type or paste your answer in the statement box.", fallback.data)

            def share(text, consent=True, turn_id=None):
                return client.post(guest_room, headers=headers, json={
                    "action": "turn", "consent": consent, "text": text, "id": turn_id or str(uuid4()),
                })

            self.assertEqual(share("My name is Asha Rao.", consent=False).status_code, 400)
            turn_id = str(uuid4())
            self.assertEqual(share("My name is Asha Rao.", turn_id=turn_id).status_code, 200)
            self.assertEqual(share("My name is Asha Rao.", turn_id=turn_id).status_code, 200)
            initial = lawyer.get(lawyer_room).json
            self.assertEqual(len(initial["turns"]), 1)
            self.assertEqual(initial["form"]["client"]["value"], "Asha Rao")
            self.assertTrue(initial["form"]["due_date"]["question"])
            self.assertEqual(initial["follow_up"]["field"], "other_party")

            for line in (
                "Payment was due on 30 November 2026.",
                "Payment was due on November 30th, 2026.",
                "Payment was due on 5 December 2026.",
            ):
                self.assertEqual(share(line).status_code, 200)
            state = lawyer.get(lawyer_room).json
            self.assertEqual(state["follow_up"]["field"], "due_date")
            self.assertEqual(state["follow_up"]["status"], "conflicting")
            form = state["form"]
            self.assertEqual(form["due_date"]["value"], "")
            self.assertEqual([c["turn"] for c in form["due_date"]["candidates"]], [2, 4])

            self.assertEqual(share("They already paid 5,000 rupees.").status_code, 200)
            form = lawyer.get(lawyer_room).json["form"]
            self.assertEqual(form["amount"]["status"], "missing")
            self.assertEqual(form["amount"]["hints"][0]["turn"], 5)
            fields = {key: item["value"] for key, item in form.items()}
            fields["due_date"] = "30 November 2026"
            reviewed = {"action": "save", "fields": fields}
            self.assertEqual(lawyer.post(lawyer_room, json=reviewed).status_code, 409)
            self.assertEqual(lawyer.post(lawyer_room, json={"action": "end"}).status_code, 200)
            saved = lawyer.post(lawyer_room, json=reviewed)
            self.assertEqual(saved.status_code, 200)
            self.assertEqual(lawyer.get(lawyer_room).json["phase"], "saved")
            self.assertEqual(lawyer.post(lawyer_room, json=reviewed).json, saved.json)
            with lawyer.get(f"/api/matter-documents/{saved.json['saved']}/download") as downloaded:
                self.assertIn(b"Payment due on: 30 November 2026", downloaded.data)
                self.assertIn(b"Invoice amount: Pending", downloaded.data)
                self.assertIn(b"Lawyer notes\nNo notes added.", downloaded.data)
                self.assertIn(b"Uploaded files\ninvoice.txt", downloaded.data)
                self.assertIn(b"Client statements\n1. My name is Asha Rao.", downloaded.data)
            docs = lawyer.get(f"/api/matters/{matter_id}/documents").json["documents"]
            self.assertEqual(len(docs), 2)
