"""Invitation, guest isolation, and local authorization regression coverage."""

from unittest.mock import patch

from judicex_client_portal_test_support import ClientPortalCase


class ClientPortalInvitationTests(ClientPortalCase):
    def test_invitation_contains_distinct_nonempty_credentials(self):
        self.assertIsInstance(self.invitation["id"], str)
        self.assertIsInstance(self.invitation["invite"], str)
        self.assertTrue(self.invitation["id"])
        self.assertTrue(self.invitation["invite"])
        self.assertNotEqual(self.invitation["id"], self.invitation["invite"])

    def test_new_invitation_does_not_reuse_credentials(self):
        second = self.create_invitation(self.matter_id)
        self.assertNotEqual(second["id"], self.room_id)
        self.assertNotEqual(second["invite"], self.invitation["invite"])
        self.assertEqual(self.guest_state(second["id"], self.invite_headers(second))["files"], [])

    def test_valid_invitation_opens_client_state(self):
        state = self.guest_state()
        self.assertEqual(state["files"], [])
        self.assertFalse(state["ended"])

    def test_guest_page_is_available_without_lawyer_login(self):
        response = self.assert_success(self.guest.get("/intake/client"))
        self.assertIn(b'data-role="client"', response.data)
        self.assertIn(b'id="upload"', response.data)
        self.assertIn(b'id="consent"', response.data)
        self.assertNotIn(b'id="create"', response.data)

    def test_lawyer_can_open_invitation_management_page(self):
        response = self.assert_success(self.lawyer.get("/intake"))
        self.assertIn(b'data-role="lawyer"', response.data)
        self.assertIn(b'id="create"', response.data)
        self.assertNotIn(b'id="upload"', response.data)

    def test_missing_token_is_rejected(self):
        self.assertEqual(self.guest.get(self.guest_url()).status_code, 404)

    def test_invalid_authorization_formats_are_rejected(self):
        token = self.invitation["invite"]
        for value in ("", token, "Basic " + token, "Bearer wrong-token"):
            with self.subTest(value=value):
                response = self.guest.get(
                    self.guest_url(), headers={"Authorization": value}
                )
                self.assertEqual(response.status_code, 404)

    def test_unknown_room_does_not_accept_valid_token(self):
        response = self.guest.get(self.guest_url("missing-room"), headers=self.headers)
        self.assertEqual(response.status_code, 404)

    def test_token_cannot_be_reused_for_different_room(self):
        second = self.create_invitation(self.matter_id)
        response = self.guest.get(self.guest_url(second["id"]), headers=self.headers)
        self.assertEqual(response.status_code, 404)

    def test_invitation_token_does_not_grant_lawyer_access(self):
        for path in (
            self.lawyer_url(),
            "/api/matters",
            f"/api/matters/{self.matter_id}/documents",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.guest.get(path, headers=self.headers).status_code, 401)

    def test_unauthenticated_guest_cannot_create_invitation(self):
        response = self.guest.post(
            "/api/intake/rooms", json={"matter_id": self.matter_id}, headers=self.headers
        )
        self.assertEqual(response.status_code, 401)

    def test_lawyer_cannot_create_invite_for_missing_matter(self):
        response = self.lawyer.post(
            "/api/intake/rooms", json={"matter_id": "nonexistent-matter"}
        )
        self.assertEqual(response.status_code, 404)

    def test_lawyer_cannot_create_invite_from_non_object_json(self):
        for payload in ([], "not a matter", 1):
            with self.subTest(payload=payload):
                response = self.lawyer.post("/api/intake/rooms", json=payload)
                self.assertEqual(response.status_code, 400)

    def test_guest_state_does_not_disclose_lawyer_review_fields(self):
        self.assert_success(self.share())
        state = self.guest_state()
        for private_key in ("turns", "form", "saved", "invite", "matter_id"):
            self.assertNotIn(private_key, state)
        self.assertEqual(len(self.lawyer_state()["turns"]), 1)

    def test_expired_room_rejects_guest_and_lawyer(self):
        with patch("judicex_memory_os.intake.monotonic", return_value=100.0):
            invitation = self.create_invitation(self.matter_id)
        headers = self.invite_headers(invitation)
        with patch("judicex_memory_os.intake.monotonic", return_value=7301.0):
            guest = self.guest.get(self.guest_url(invitation["id"]), headers=headers)
            lawyer = self.lawyer.get(self.lawyer_url(invitation["id"]))
        self.assertEqual(guest.status_code, 404)
        self.assertEqual(lawyer.status_code, 404)

    def test_ended_room_is_reported_to_guest(self):
        self.end_room()
        self.assertTrue(self.guest_state()["ended"])
        self.assertTrue(self.lawyer_state()["ended"])

    def test_guest_cannot_save_lawyer_review(self):
        self.end_room()
        response = self.guest.post(
            self.guest_url(), headers=self.headers, json={"action": "save", "fields": {}}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(self.lawyer_state()["saved"])
