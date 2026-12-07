import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from judicex_memory_os.web_app import create_app


class IntakeDraftPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.db_path = Path(self.folder.name) / "demo.db"
        self.app = create_app(db_path=self.db_path)
        self.lawyer = self.app.test_client()
        self.client = self.app.test_client()
        self.assertEqual(self.lawyer.post("/api/auth/login", json={"password": "demo-only"}).status_code, 200)
        self.matter = self.lawyer.post(
            "/api/matters",
            json={"title": "Asha Rao — unpaid invoice", "client_name": "Asha Rao"},
        ).json["matter"]
        self.other_matter = self.lawyer.post(
            "/api/matters",
            json={"title": "Unrelated matter", "client_name": "Other"},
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

    def test_approved_draft_saves_source_references_notes_and_persists_across_reopen(self):
        invoice_bytes = b"FICTIONAL DEMO INVOICE\nInvoice INV-DEMO-041\nPayment due: 30 November 2026\n"
        self.assertEqual(
            self.client.post(
                self.guest_room,
                headers=self.headers,
                data={"action": "upload", "file": (io.BytesIO(invoice_bytes), "dti_invoice.txt")},
            ).status_code,
            200,
        )
        for line in (
            "My name is Asha Rao.",
            "I sent the invoice to Northstar Studio on 12 November 2026 for 18,000 rupees.",
            "Payment was due on 30 November 2026.",
            "Payment was due on 5 December 2026.",
        ):
            self.assertEqual(self.share(line).status_code, 200)

        self.assertEqual(self.lawyer.post(self.lawyer_room, json={"action": "end"}).status_code, 200)
        fields = {
            "client": "Asha Rao",
            "other_party": "Northstar Studio",
            "amount": "₹18,000",
            "sent_date": "12 November 2026",
            "due_date": "30 November 2026",
        }
        note = "Checked the payment due date against INV-DEMO-041."
        saved = self.lawyer.post(
            self.lawyer_room,
            json={"action": "save", "matter_id": self.matter["id"], "fields": fields, "notes": note},
        )
        self.assertEqual(saved.status_code, 200)
        doc_id = saved.json["saved"]

        # Re-open a fresh Flask app against the same SQLite database to confirm persistence.
        reopened_app = create_app(db_path=self.db_path)
        reopened = reopened_app.test_client()
        self.assertEqual(reopened.post("/api/auth/login", json={"password": "demo-only"}).status_code, 200)

        docs = reopened.get(f"/api/matters/{self.matter['id']}/documents").json["documents"]
        self.assertEqual(len(docs), 2)
        other_docs = reopened.get(f"/api/matters/{self.other_matter['id']}/documents").json["documents"]
        self.assertEqual(other_docs, [])

        saved_doc = reopened.get(f"/api/matter-documents/{doc_id}").json["document"]
        content = saved_doc["content"]
        for expected in (
            "Client name: Asha Rao",
            "Other party: Northstar Studio",
            "Invoice amount: ₹18,000",
            "Invoice sent on: 12 November 2026",
            "Payment due on: 30 November 2026",
            note,
            "dti_invoice.txt",
            "1. My name is Asha Rao.",
            "4. Payment was due on 5 December 2026.",
            "Source references",
            "Conflict resolved by lawyer as “30 November 2026”",
            "Corrected by lawyer to “₹18,000”",
        ):
            self.assertIn(expected, content)

        self.assertEqual(saved_doc["metadata"]["reviewed_fields"]["due_date"], "30 November 2026")
        self.assertEqual(saved_doc["metadata"]["unresolved_fields"], [])
        self.assertEqual(saved_doc["metadata"]["lawyer_notes"], note)
        self.assertEqual(saved_doc["metadata"]["uploaded_files"], ["dti_invoice.txt"])

        # Original uploaded invoice remains unmodified.
        upload_doc = next(d for d in docs if d["id"] != doc_id)
        with reopened.get(f"/api/matter-documents/{upload_doc['id']}/download") as original:
            self.assertEqual(original.data, invoice_bytes)

    def test_unresolved_fields_persist_as_pending_and_repeated_saves_update_versions(self):
        self.assertEqual(self.share("My name is Asha Rao.").status_code, 200)
        self.assertEqual(self.lawyer.post(self.lawyer_room, json={"action": "end"}).status_code, 200)

        fields = {"client": "Asha Rao", "other_party": "", "amount": "", "sent_date": "", "due_date": ""}
        first = self.lawyer.post(self.lawyer_room, json={"action": "save", "fields": fields, "notes": "Initial check"})
        self.assertEqual(first.status_code, 200)
        doc_id = first.json["saved"]

        # Identical repeat save should not create extra documents or extra versions.
        repeat = self.lawyer.post(self.lawyer_room, json={"action": "save", "fields": fields, "notes": "Initial check"})
        self.assertEqual(repeat.status_code, 200)
        self.assertEqual(repeat.json["saved"], doc_id)
        self.assertEqual(len(self.lawyer.get(f"/api/matters/{self.matter['id']}/documents").json["documents"]), 1)
        self.assertEqual(len(self.lawyer.get(f"/api/matter-documents/{doc_id}/versions").json["versions"]), 1)

        # Updating notes re-saves the same document and appends a version.
        updated = self.lawyer.post(
            self.lawyer_room,
            json={"action": "save", "fields": fields, "notes": "Checked the payment due date against INV-DEMO-041."},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(len(self.lawyer.get(f"/api/matters/{self.matter['id']}/documents").json["documents"]), 1)
        self.assertEqual(len(self.lawyer.get(f"/api/matter-documents/{doc_id}/versions").json["versions"]), 2)
        doc = self.lawyer.get(f"/api/matter-documents/{doc_id}").json["document"]
        self.assertIn("Payment due on: Pending", doc["content"])
        self.assertEqual(doc["metadata"]["unresolved_fields"], ["other_party", "amount", "sent_date", "due_date"])

    def test_cleared_suggestion_retains_its_sources_in_the_saved_draft(self):
        for _ in range(2):
            self.assertEqual(self.share("My name is Asha Rao.").status_code, 200)
        self.lawyer.post(self.lawyer_room, json={"action": "end"})
        fields = dict.fromkeys(("client", "other_party", "amount", "sent_date", "due_date"), "")
        saved = self.lawyer.post(self.lawyer_room, json={
            "action": "save", "fields": fields, "notes": "Confirm the name at the next meeting.",
        })
        self.assertEqual(saved.status_code, 200)
        doc = self.lawyer.get(f"/api/matter-documents/{saved.json['saved']}").json["document"]
        summary = "Unresolved (Pending) — unconfirmed suggestion “Asha Rao” from statements 1, 2"
        self.assertIn(f"Client name: {summary}", doc["content"])
        self.assertEqual(doc["metadata"]["source_references"]["client"]["summary"], summary)

    def test_saved_draft_only_calls_checked_suggestions_confirmed(self):
        self.assertEqual(self.share("My name is Asha Rao.").status_code, 200)
        self.assertEqual(self.share("I sent the invoice to Northstar Studio.").status_code, 200)
        self.lawyer.post(self.lawyer_room, json={"action": "end"})
        fields = {"client": "Asha Rao", "other_party": "Northstar Studio", "amount": "", "sent_date": "", "due_date": ""}
        saved = self.lawyer.post(self.lawyer_room, json={
            "action": "save", "fields": fields, "checked": ["client", "not_a_field"], "notes": "",
        })
        self.assertEqual(saved.status_code, 200)
        with self.lawyer.get(f"/api/matter-documents/{saved.json['saved']}/download") as download:
            self.assertEqual(download.headers["Content-Type"], "text/plain; charset=utf-8")
            content = download.get_data(as_text=True)
        self.assertIn("Client name: Confirmed suggestion from statement 1", content)
        self.assertIn("Other party: Suggestion kept, not marked checked, from statement 2", content)
        references = self.lawyer.get(
            f"/api/matter-documents/{saved.json['saved']}"
        ).json["document"]["metadata"]["source_references"]
        self.assertTrue(references["client"]["checked"])
        self.assertFalse(references["other_party"]["checked"])
        for bad in ("client", [1], {"client": True}):
            response = self.lawyer.post(self.lawyer_room, json={"action": "save", "fields": fields, "checked": bad})
            self.assertEqual(response.status_code, 400)

    def test_save_validation_authorization_and_error_handling(self):
        self.assertEqual(self.share("My name is Asha Rao.").status_code, 200)
        fields = {"client": "Asha Rao", "other_party": "", "amount": "", "sent_date": "", "due_date": ""}

        # Cannot save before consultation ends.
        self.assertEqual(self.lawyer.post(self.lawyer_room, json={"action": "save", "fields": fields}).status_code, 409)
        self.assertEqual(self.lawyer.post(self.lawyer_room, json={"action": "end"}).status_code, 200)

        # Client invite cannot perform lawyer save (or hit lawyer endpoint).
        self.assertEqual(
            self.client.post(self.guest_room, headers=self.headers, json={"action": "save", "fields": fields}).status_code,
            400,
        )
        self.assertEqual(
            self.app.test_client().post(self.lawyer_room, json={"action": "save", "fields": fields}).status_code,
            401,
        )

        # Mismatched matter ID, invalid notes type, and empty draft are rejected.
        self.assertEqual(
            self.lawyer.post(
                self.lawyer_room,
                json={"action": "save", "matter_id": self.other_matter["id"], "fields": fields},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.lawyer.post(
                self.lawyer_room,
                json={"action": "save", "fields": fields, "notes": 123},
            ).status_code,
            400,
        )
        null_notes = self.lawyer.post(
            self.lawyer_room,
            json={"action": "save", "fields": fields, "notes": None},
        )
        self.assertEqual(null_notes.status_code, 200)
        saved_null_doc = self.lawyer.get(f"/api/matter-documents/{null_notes.json['saved']}").json["document"]
        self.assertIn("Lawyer notes\nNo notes added.", saved_null_doc["content"])
        blank_fields = {key: "" for key in fields}
        self.assertEqual(
            self.lawyer.post(self.lawyer_room, json={"action": "save", "fields": blank_fields, "notes": ""}).status_code,
            400,
        )

        # Deleted matter fails cleanly without reporting saved.
        ephemeral = self.lawyer.post("/api/matters", json={"title": "Ephemeral matter"}).json["matter"]
        ephemeral_invite = self.lawyer.post("/api/intake/rooms", json={"matter_id": ephemeral["id"]}).json
        ephemeral_room = f"/api/intake/rooms/{ephemeral_invite['id']}"
        self.assertEqual(self.lawyer.post(ephemeral_room, json={"action": "end"}).status_code, 200)
        self.assertEqual(self.lawyer.delete(f"/api/matters/{ephemeral['id']}").status_code, 200)
        deleted_save = self.lawyer.post(ephemeral_room, json={"action": "save", "fields": fields})
        self.assertEqual(deleted_save.status_code, 409)
        self.assertIsNone(self.lawyer.get(ephemeral_room).json["saved"])


if __name__ == "__main__":
    unittest.main()
