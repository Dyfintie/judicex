import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from judicex_memory_os.web_app import create_app


class ResponsiveAndAccessibilityUITests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.app = create_app(db_path=Path(self.folder.name) / "ui-responsive.db")
        self.lawyer = self.app.test_client()
        self.client = self.app.test_client()
        self.assertEqual(self.lawyer.post("/api/auth/login", json={"password": "demo-only"}).status_code, 200)

    def test_both_roles_render_semantic_landmarks_and_no_inline_color_redesign(self):
        for role, client in (("lawyer", self.lawyer), ("client", self.client)):
            path = "/intake" if role == "lawyer" else "/intake/client"
            with client.get(path) as res:
                self.assertEqual(res.status_code, 200)
                html = res.get_data(as_text=True)
            self.assertIn(f'data-role="{role}"', html)
            self.assertIn('aria-label="Video call"', html)
            self.assertIn('aria-label="Call controls"', html)
            self.assertIn('aria-labelledby="transcript-heading"', html)

    def test_monochrome_css_and_breakpoints_cover_tablet_and_mobile(self):
        with self.lawyer.get("/static/intake.css") as res:
            css = res.get_data(as_text=True)
        for token in (
            "--background: #f5f5f5;",
            "--primary: #181818;",
            "@media (max-width: 960px)",
            "@media (max-width: 760px)",
            "env(safe-area-inset-bottom",
            "@media (prefers-reduced-motion: reduce)",
            ".notes:not([open]) > :not(summary)",
        ):
            self.assertIn(token, css)

    def test_client_upload_and_lawyer_review_integration_preserved(self):
        matter = self.lawyer.post("/api/matters", json={"title": "Asha Rao — unpaid invoice"}).json["matter"]
        room = self.lawyer.post("/api/intake/rooms", json={"matter_id": matter["id"]}).json
        headers = {"Authorization": f"Bearer {room['invite']}"}
        upload = self.client.post(
            f"/api/intake/client/{room['id']}",
            headers=headers,
            data={"action": "upload", "file": (io.BytesIO(b"Invoice INV-DEMO-041"), "dti_invoice.txt")},
        )
        self.assertEqual(upload.status_code, 200)
        state = self.lawyer.get(f"/api/intake/rooms/{room['id']}").json
        self.assertEqual(state["uploads"][0]["filename"], "dti_invoice.txt")


if __name__ == "__main__":
    unittest.main()
