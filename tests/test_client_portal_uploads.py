"""End-to-end invoice delivery and upload rejection tests for the client portal."""

import hashlib
from pathlib import Path

from judicex_client_portal_test_support import ClientPortalCase, INVOICE_BYTES


class ClientPortalUploadTests(ClientPortalCase):
    def test_uploaded_invoice_appears_in_both_room_views(self):
        self.assert_success(self.upload())
        self.assertIn("invoice.txt", self.guest_state()["files"])
        self.assertIn("invoice.txt", self.lawyer_state()["files"])

    def test_lawyer_can_find_invoice_in_correct_matter(self):
        self.assert_success(self.upload())
        documents = self.documents()
        self.assertEqual(len(documents), 1)
        detail = self.document_detail(documents[0]["id"])
        self.assertEqual(detail["matter_id"], self.matter_id)
        self.assertIn("INV-2026-042", detail["content"])
        self.assertEqual(detail["metadata"]["uploaded_filename"], "invoice.txt")
        self.assertEqual(detail["metadata"]["intake_room"], self.room_id)

    def test_lawyer_can_retrieve_original_invoice_bytes(self):
        self.assert_success(self.upload())
        document_id = self.documents()[0]["id"]
        response = self.assert_success(
            self.lawyer.get(f"/api/matter-documents/{document_id}/file")
        )
        try:
            self.assertEqual(response.data, INVOICE_BYTES)
        finally:
            response.close()

    def test_invoice_metadata_contains_matching_binary_hash(self):
        self.assert_success(self.upload())
        metadata = self.document_detail(self.documents()[0]["id"])["metadata"]
        self.assertEqual(metadata["binary_sha256"], hashlib.sha256(INVOICE_BYTES).hexdigest())
        self.assertEqual(metadata["original_filename"], "invoice.txt")
        stored_file = Path(metadata["stored_path"])
        self.assertTrue(stored_file.is_file())
        self.assertEqual(stored_file.read_bytes(), INVOICE_BYTES)

    def test_upload_does_not_leak_into_another_matter(self):
        second_matter = self.create_matter("Unrelated fictional matter")
        second = self.create_invitation(second_matter)
        self.assert_success(self.upload())
        self.assertEqual(self.documents(second_matter), [])
        self.assertEqual(self.lawyer_state(second["id"])["files"], [])
        self.assertEqual(self.guest_state(second["id"], self.invite_headers(second))["files"], [])

    def test_guest_cannot_read_lawyer_document_endpoint(self):
        self.assert_success(self.upload())
        document_id = self.documents()[0]["id"]
        for suffix in ("", "/file"):
            with self.subTest(suffix=suffix):
                response = self.guest.get(
                    f"/api/matter-documents/{document_id}{suffix}", headers=self.headers
                )
                self.assertEqual(response.status_code, 401)

    def test_upload_without_invite_has_no_side_effects(self):
        self.assertEqual(self.upload(headers={}).status_code, 404)
        self.assertEqual(self.documents(), [])
        self.assertEqual(self.lawyer_state()["files"], [])

    def test_upload_with_wrong_invitation_has_no_side_effects(self):
        response = self.upload(headers={"Authorization": "Bearer invalid"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.documents(), [])
        self.assertEqual(self.lawyer_state()["files"], [])

    def test_upload_to_different_room_with_wrong_token_is_rejected(self):
        second_matter = self.create_matter("Other client")
        second = self.create_invitation(second_matter)
        response = self.upload(room_id=second["id"])
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.documents(second_matter), [])
        self.assertEqual(self.lawyer_state(second["id"])["files"], [])

    def test_missing_file_is_rejected(self):
        response = self.guest.post(
            self.guest_url(), headers=self.headers, data={"action": "upload"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.documents(), [])

    def test_unsupported_extensions_are_rejected(self):
        for name in ("invoice.exe", "invoice.html", "invoice.svg", "invoice", "invoice.txt.js"):
            with self.subTest(filename=name):
                self.assertEqual(self.upload(name).status_code, 400)
        self.assertEqual(self.documents(), [])
        self.assertEqual(self.guest_state()["files"], [])

    def test_empty_file_is_rejected(self):
        self.assertEqual(self.upload(content=b"").status_code, 400)
        self.assertEqual(self.documents(), [])
        self.assertEqual(self.lawyer_state()["files"], [])

    def test_oversize_file_is_rejected(self):
        content = b"x" * (8 * 1024 * 1024 + 1)
        response = self.upload(content=content)
        self.addCleanup(response.request.input_stream.close)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.documents(), [])
        self.assertEqual(self.lawyer_state()["files"], [])

    def test_uppercase_text_extension_is_accepted(self):
        self.assert_success(self.upload("INVOICE.TXT"))
        self.assertEqual(self.lawyer_state()["files"], ["INVOICE.TXT"])

    def test_path_components_are_removed_from_uploaded_filename(self):
        self.assert_success(self.upload("../../invoice.txt"))
        self.assertEqual(self.lawyer_state()["files"], ["invoice.txt"])
        metadata = self.document_detail(self.documents()[0]["id"])["metadata"]
        self.assertEqual(metadata["uploaded_filename"], "invoice.txt")
        self.assertTrue(
            Path(metadata["stored_path"]).resolve().is_relative_to(self.db_path.parent.resolve())
        )

    def test_ended_room_cannot_accept_new_upload(self):
        self.end_room()
        self.assertEqual(self.upload().status_code, 409)
        self.assertEqual(self.documents(), [])

    def test_previous_upload_stays_visible_after_room_ends(self):
        self.assert_success(self.upload())
        self.end_room()
        self.assertIn("invoice.txt", self.lawyer_state()["files"])
        self.assertEqual(len(self.documents()), 1)

    def test_room_upload_limit_preserves_prior_documents(self):
        for index in range(10):
            self.assert_success(self.upload(f"invoice-{index}.txt", f"Invoice {index}".encode()))
        self.assertEqual(self.upload("overflow.txt").status_code, 409)
        self.assertEqual(len(self.lawyer_state()["files"]), 10)
        self.assertEqual(len(self.documents()), 10)
        self.assertNotIn("overflow.txt", self.lawyer_state()["files"])

    def test_rejected_upload_does_not_prevent_later_valid_upload(self):
        self.assertEqual(self.upload("invalid.exe").status_code, 400)
        self.assert_success(self.upload())
        self.assertEqual(self.lawyer_state()["files"], ["invoice.txt"])
        self.assertEqual(len(self.documents()), 1)
