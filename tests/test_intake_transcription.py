import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from judicex_memory_os.web_app import create_app


class _Segment:
    def __init__(self, text):
        self.text = text


class _FakeModel:
    def __init__(self, segments=None, error=None):
        self.segments = segments or []
        self.error = error

    def transcribe(self, stream, language, vad_filter, **decode_options):
        if self.error:
            raise self.error
        return [_Segment(text) for text in self.segments], {}


class IntakeTranscriptionTests(unittest.TestCase):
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
        self.lawyer.post("/api/auth/login", json={"password": "demo-only"})
        matter_id = self.lawyer.post("/api/matters", json={"title": "Demo"}).json["matter"]["id"]
        invitation = self.lawyer.post("/api/intake/rooms", json={"matter_id": matter_id}).json
        self.room = invitation["id"]
        self.headers = {"Authorization": f"Bearer {invitation['invite']}"}
        self.guest_room = f"/api/intake/client/{self.room}"
        self.lawyer_room = f"/api/intake/rooms/{self.room}"
        self.transcribe = f"{self.guest_room}/transcribe"

    def post_audio(self, data=b"fake audio", consent="yes", filename="turn.webm"):
        payload = {}
        if consent is not None:
            payload["consent"] = consent
        if data is not None:
            payload["audio"] = (io.BytesIO(data), filename)
        return self.client.post(self.guest_room + "/transcribe", headers=self.headers, data=payload)

    def share(self, text):
        return self.client.post(
            self.guest_room,
            headers=self.headers,
            json={"action": "turn", "consent": True, "text": text, "id": str(uuid4())},
        )

    def test_transcribe_requires_consent_and_audio(self):
        self.assertEqual(self.post_audio(consent=None).status_code, 400)
        self.assertEqual(self.post_audio(data=None).status_code, 400)

    @patch("judicex_memory_os.intake.speech_model")
    def test_transcribe_joins_local_segments(self, model):
        model.return_value = _FakeModel(
            ["My name is Asha Rao.", " I sent the invoice to Northstar Studio."]
        )
        response = self.post_audio()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json["text"],
            "My name is Asha Rao. I sent the invoice to Northstar Studio.",
        )
        model.assert_called_once_with()

    @patch("judicex_memory_os.intake.speech_model")
    def test_transcribe_rejects_oversized_audio(self, model):
        response = self.post_audio(data=b"x" * (3 * 1024 * 1024 + 1))
        self.addCleanup(response.request.input_stream.close)
        self.assertEqual(response.status_code, 400)
        model.assert_not_called()

    @patch("judicex_memory_os.intake.speech_model")
    def test_transcribe_decode_failure_offers_typed_fallback(self, model):
        model.return_value = _FakeModel(error=RuntimeError("decoder failed"))
        response = self.post_audio()
        self.assertEqual(response.status_code, 400)
        self.assertIn("Type or paste your answer in the statement box.", response.get_data(as_text=True))

    @patch("judicex_memory_os.intake.speech_model")
    def test_transcribe_unavailable_falls_back_to_typed_statement(self, model):
        model.side_effect = ImportError("faster-whisper is not installed")
        response = self.post_audio()
        self.assertEqual(response.status_code, 503)
        self.assertIn("Type or paste your answer in the statement box.", response.get_data(as_text=True))

        self.assertEqual(self.share("My name is Asha Rao.").status_code, 200)
        form = self.lawyer.get(self.lawyer_room).json["form"]
        self.assertEqual(form["client"]["value"], "Asha Rao")

    def test_transcribe_rejects_ended_room(self):
        self.lawyer.post(self.lawyer_room, json={"action": "end"})
        self.assertEqual(self.post_audio().status_code, 409)

    @patch("judicex_memory_os.intake.speech_model")
    def test_ending_call_during_transcription_discards_result(self, model):
        def finish_call(stream, language, vad_filter, **decode_options):
            self.lawyer.post(self.lawyer_room, json={"action": "end"})
            return [_Segment("Call already ended.")], {}

        model.return_value.transcribe.side_effect = finish_call
        self.assertEqual(self.post_audio().status_code, 409)

    def test_client_page_exposes_manual_entry_fallback(self):
        page = self.client.get("/intake/client")
        self.assertEqual(page.status_code, 200)
        body = page.get_data(as_text=True)
        self.assertIn('id="turn"', body)
        self.assertIn('id="record"', body)
        self.assertIn("Type your answer below", body)


if __name__ == "__main__":
    unittest.main()
