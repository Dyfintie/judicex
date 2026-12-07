"""Client transcript consent and validation, with no speech-model downloads."""

import io
from unittest.mock import patch
from uuid import uuid4

from judicex_client_portal_test_support import ClientPortalCase


class ClientPortalConsentTests(ClientPortalCase):
    def test_explicit_consent_allows_client_statement(self):
        response = self.share("My name is Asha Rao.", consent=True)
        self.assert_success(response)
        turns = self.lawyer_state()["turns"]
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0]["text"], "My name is Asha Rao.")

    def test_false_consent_rejects_client_statement(self):
        response = self.share(consent=False)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.lawyer_state()["turns"], [])

    def test_omitted_consent_rejects_statement(self):
        response = self.guest.post(
            self.guest_url(), headers=self.headers,
            json={"action": "turn", "text": "Fictional client", "id": str(uuid4())},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.lawyer_state()["turns"], [])

    def test_truthy_values_are_not_explicit_boolean_consent(self):
        for value in ("true", "yes", 1, [], {}, None):
            with self.subTest(consent=value):
                self.assertEqual(self.share(consent=value).status_code, 400)
        self.assertEqual(self.lawyer_state()["turns"], [])

    def test_rejected_statement_can_be_resubmitted_with_consent(self):
        turn_id = str(uuid4())
        self.assertEqual(self.share(consent=False, turn_id=turn_id).status_code, 400)
        self.assert_success(self.share(consent=True, turn_id=turn_id))
        self.assertEqual(len(self.lawyer_state()["turns"]), 1)

    def test_duplicate_statement_identifier_is_idempotent(self):
        turn_id = str(uuid4())
        self.assert_success(self.share(turn_id=turn_id))
        self.assert_success(self.share(turn_id=turn_id))
        self.assertEqual(len(self.lawyer_state()["turns"]), 1)

    def test_invalid_statement_does_not_change_review_state(self):
        for text in ("", "   ", None, 123, {"text": "invalid"}, "x" * 1201):
            with self.subTest(text_type=type(text).__name__, text_length=len(str(text))):
                self.assertEqual(self.share(text).status_code, 400)
        self.assertEqual(self.lawyer_state()["turns"], [])

    def test_statement_at_length_limit_is_accepted(self):
        statement = "a" * 1200
        self.assert_success(self.share(statement))
        self.assertEqual(self.lawyer_state()["turns"][0]["text"], statement)

    def test_client_statement_whitespace_is_trimmed(self):
        self.assert_success(self.share("  My name is Asha Rao.  "))
        self.assertEqual(self.lawyer_state()["turns"][0]["text"], "My name is Asha Rao.")

    def test_invalid_turn_identifier_is_rejected(self):
        for turn_id in ("", "invalid", "z" * 36, "a" * 35):
            with self.subTest(turn_id=turn_id):
                self.assertEqual(self.share(turn_id=turn_id).status_code, 400)
        self.assertEqual(self.lawyer_state()["turns"], [])

    def test_guest_without_invite_cannot_submit_even_with_consent(self):
        self.assertEqual(self.share(headers={}).status_code, 404)
        self.assertEqual(self.lawyer_state()["turns"], [])

    def test_ended_session_rejects_new_statement(self):
        self.end_room()
        self.assertEqual(self.share().status_code, 409)
        self.assertEqual(self.lawyer_state()["turns"], [])

    def test_transcription_without_consent_does_not_load_model(self):
        with patch("judicex_memory_os.intake.speech_model") as model:
            response = self.guest.post(
                self.guest_url() + "/transcribe", headers=self.headers,
                data={"consent": "no", "audio": (io.BytesIO(b"demo"), "turn.webm")},
            )
            self.assertEqual(response.status_code, 400)
            model.assert_not_called()

    def test_transcription_without_audio_does_not_load_model(self):
        with patch("judicex_memory_os.intake.speech_model") as model:
            response = self.guest.post(
                self.guest_url() + "/transcribe", headers=self.headers,
                data={"consent": "yes"},
            )
            self.assertEqual(response.status_code, 400)
            model.assert_not_called()

    def test_transcription_requires_invitation_before_loading_model(self):
        with patch("judicex_memory_os.intake.speech_model") as model:
            response = self.guest.post(
                self.guest_url() + "/transcribe",
                data={"consent": "yes", "audio": (io.BytesIO(b"demo"), "turn.webm")},
            )
            self.assertEqual(response.status_code, 404)
            model.assert_not_called()

    def test_transcription_rejects_empty_and_oversize_audio(self):
        with patch("judicex_memory_os.intake.speech_model") as model:
            for content in (b"", b"x" * (3 * 1024 * 1024 + 1)):
                with self.subTest(size=len(content)):
                    response = self.guest.post(
                        self.guest_url() + "/transcribe", headers=self.headers,
                        data={"consent": "yes", "audio": (io.BytesIO(content), "turn.webm")},
                    )
                    self.addCleanup(response.request.input_stream.close)
                    self.assertEqual(response.status_code, 400)
            model.assert_not_called()

    def test_unavailable_speech_model_returns_recoverable_error(self):
        with patch("judicex_memory_os.intake.speech_model", side_effect=ImportError):
            response = self.guest.post(
                self.guest_url() + "/transcribe", headers=self.headers,
                data={"consent": "yes", "audio": (io.BytesIO(b"demo"), "turn.webm")},
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.lawyer_state()["turns"], [])
