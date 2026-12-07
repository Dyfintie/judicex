import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from judicex_memory_os.web_app import create_app


class ClientConsultationUITests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.app = create_app(db_path=Path(self.folder.name) / "ui-client.db")
        self.client = self.app.test_client()

    def test_client_portal_exposes_steps_upload_progress_retry_and_transcript_controls(self):
        with self.client.get("/intake/client") as page:
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
        for token in (
            'id="client-steps"',
            'id="step-upload"',
            'id="step-call"',
            'id="step-share"',
            'id="stage-badge"',
            'id="self-media-state"',
            'id="selected-file-info"',
            'id="upload-progress-wrap"',
            'id="upload-progress"',
            'id="upload-retry"',
            'id="upload-feedback"',
            'id="transcript-panel"',
            'id="transcript-toggle"',
            'id="captions-jump"',
        ):
            self.assertIn(token, html)

    def test_client_css_and_js_include_smart_autoscroll_and_tablet_mobile_rules(self):
        with self.client.get("/static/intake.css") as asset:
            css = asset.get_data(as_text=True)
        for token in ("@media (max-width: 960px)", ".client-steps", ".upload-progress", ".captions-jump", ".caption-speaker"):
            self.assertIn(token, css)

        with self.client.get("/static/intake.js") as asset:
            script = asset.get_data(as_text=True)
        for token in ("uploadFileWithProgress", "transcriptAutoFollow", "updateClientSteps", "setStageBadge"):
            self.assertIn(token, script)

    def test_video_call_join_error_messages_and_button_recovery(self):
        with self.client.get("/intake/client") as page:
            html = page.get_data(as_text=True)
        self.assertIn("intake.js?v=live-review-2", html)

        with self.client.get("/static/intake.js") as asset:
            script = asset.get_data(as_text=True)
        for token in (
            "mediaJoinErrorMessage",
            "NotAllowedError",
            "NotFoundError",
            "NotReadableError",
            "!ended && !peer && attempt === callAttempt",
        ):
            self.assertIn(token, script)


if __name__ == "__main__":
    unittest.main()
