import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from judicex_memory_os.web_app import create_app


class IntakeReviewWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.app = create_app(db_path=Path(self.folder.name) / "demo.db")
        self.lawyer = self.app.test_client()
        self.client = self.app.test_client()
        self.assertEqual(self.lawyer.post("/api/auth/login", json={"password": "demo-only"}).status_code, 200)
        self.matter = self.lawyer.post(
            "/api/matters",
            json={"title": "Asha Rao — unpaid invoice", "client_name": "Asha Rao"},
        ).json["matter"]
        invite = self.lawyer.post("/api/intake/rooms", json={"matter_id": self.matter["id"]}).json
        self.room_id = invite["id"]
        self.lawyer_room = f"/api/intake/rooms/{self.room_id}"
        self.guest_room = f"/api/intake/client/{self.room_id}"
        self.headers = {"Authorization": f"Bearer {invite['invite']}"}

    def share(self, text):
        return self.client.post(
            self.guest_room,
            headers=self.headers,
            json={"action": "turn", "consent": True, "text": text, "id": str(uuid4())},
        )

    def test_review_states_for_five_fields_missing_suggested_and_conflicting(self):
        self.assertEqual(self.share("My name is Asha Rao.").status_code, 200)
        self.assertEqual(
            self.share("I sent the invoice to Northstar Studio on 12 November 2026 for 18,000 rupees.").status_code,
            200,
        )

        state = self.lawyer.get(self.lawyer_room).json
        form = state["form"]
        self.assertEqual(set(form.keys()), {"client", "other_party", "amount", "sent_date", "due_date"})
        self.assertEqual(form["client"]["status"], "suggested")
        self.assertEqual(form["client"]["value"], "Asha Rao")
        self.assertEqual(form["client"]["candidates"][0]["turns"], [1])

        self.assertEqual(form["other_party"]["status"], "suggested")
        self.assertEqual(form["other_party"]["value"], "Northstar Studio")
        self.assertEqual(form["other_party"]["candidates"][0]["turns"], [2])

        self.assertEqual(form["amount"]["status"], "suggested")
        self.assertEqual(form["amount"]["value"], "18,000 rupees")

        self.assertEqual(form["sent_date"]["status"], "suggested")
        self.assertEqual(form["sent_date"]["value"], "12 November 2026")

        self.assertEqual(form["due_date"]["status"], "missing")
        self.assertEqual(form["due_date"]["value"], "")
        self.assertEqual(form["due_date"]["question"], "What was the payment due date?")

        self.assertEqual(self.share("Payment was due on 30 November 2026.").status_code, 200)
        suggested_due = self.lawyer.get(self.lawyer_room).json["form"]["due_date"]
        self.assertEqual(suggested_due["status"], "suggested")
        self.assertEqual(suggested_due["value"], "30 November 2026")
        self.assertEqual(suggested_due["candidates"][0]["turns"], [3])

        self.assertEqual(self.share("Payment was due on 5 December 2026.").status_code, 200)
        conflict_due = self.lawyer.get(self.lawyer_room).json["form"]["due_date"]
        self.assertEqual(conflict_due["status"], "conflicting")
        self.assertEqual(conflict_due["value"], "")
        self.assertEqual([c["value"] for c in conflict_due["candidates"]], ["30 November 2026", "5 December 2026"])
        self.assertEqual([c["turns"] for c in conflict_due["candidates"]], [[3], [4]])

    def test_uploaded_invoice_preview_and_access_control(self):
        invoice_bytes = (
            b"FICTIONAL DEMO INVOICE\n"
            b"Invoice INV-DEMO-041\n"
            b"Issued by Asha Rao to Northstar Studio\n"
            b"Payment due: 30 November 2026\n"
            b"Amount: INR 18,000\n"
        )
        uploaded = self.client.post(
            self.guest_room,
            headers=self.headers,
            data={"action": "upload", "file": (io.BytesIO(invoice_bytes), "dti_invoice.txt")},
        )
        self.assertEqual(uploaded.status_code, 200)

        uploads = self.lawyer.get(self.lawyer_room).json["uploads"]
        self.assertEqual(len(uploads), 1)
        doc_id = uploads[0]["document_id"]
        self.assertNotIn("source_path", uploads[0])
        self.assertNotIn("stored_path", uploads[0])

        preview = self.lawyer.get(f"/api/matter-documents/{doc_id}/preview")
        self.assertEqual(preview.status_code, 200)
        self.assertIn("INV-DEMO-041", preview.json["document"]["content"])
        self.assertIn("30 November 2026", preview.json["document"]["content"])

        self.assertEqual(self.client.get(f"/api/matter-documents/{doc_id}/preview").status_code, 401)
        self.assertEqual(self.client.get(f"/api/matter-documents/{doc_id}/download").status_code, 401)
        self.assertEqual(self.client.get(f"/api/matter-documents/{doc_id}/file").status_code, 401)

    def test_review_workspace_markup_and_script_controls(self):
        with self.lawyer.get("/intake") as page:
            html = page.get_data(as_text=True)
        for token in ('id="invoice-preview"', 'id="review-summary"', 'id="form"', 'id="transcript"', 'id="notes"', 'id="save"'):
            self.assertIn(token, html)

        with self.lawyer.get("/static/intake.js") as asset:
            script = asset.get_data(as_text=True)
        for token in ("openUploadPreview", "refreshFieldCardState", "The statements disagree", "Conflicting · resolve below"):
            self.assertIn(token, script)


if __name__ == "__main__":
    unittest.main()
