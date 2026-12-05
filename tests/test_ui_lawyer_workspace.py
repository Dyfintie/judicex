import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from judicex_memory_os.web_app import create_app


class LawyerWorkspaceUITests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = patch.dict(
            "os.environ", {"JUDICEX_INTAKE_DEMO": "1", "JUDICEX_LOCAL_PASSWORD": "demo-only"}
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.app = create_app(db_path=Path(self.folder.name) / "ui-lawyer.db")
        self.lawyer = self.app.test_client()
        self.assertEqual(self.lawyer.post("/api/auth/login", json={"password": "demo-only"}).status_code, 200)

    def test_lawyer_intake_exposes_tabbed_review_and_copilot_controls(self):
        with self.lawyer.get("/intake") as page:
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
        for token in (
            'id="lawyer-side-panel"',
            'id="tab-review"',
            'id="tab-copilot"',
            'id="lawyer-pane-review"',
            'id="lawyer-pane-copilot"',
            'id="panel-expand"',
            'id="panel-collapse"',
            'id="panel-reopen"',
            'id="copilot-empty"',
            'id="copilot-log"',
            'id="copilot-form"',
            'id="form"',
            'id="notes"',
            'id="save"',
        ):
            self.assertIn(token, html)

    def test_main_workspace_preserves_monochrome_and_accessibility_hooks(self):
        with self.lawyer.get("/") as page:
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
        for token in (
            "prefers-reduced-motion: reduce",
            'aria-label="Send message"',
            'aria-label="Close sidebar"',
            'id="workspacePanel"',
            'id="artifactPanel"',
        ):
            self.assertIn(token, html)

    def test_lawyer_intake_css_and_js_contain_responsive_panel_rules(self):
        with self.lawyer.get("/static/intake.css") as asset:
            css = asset.get_data(as_text=True)
        for token in (".panel-tabs", ".workspace-grid.is-panel-expanded", ".workspace-grid.is-panel-collapsed", ".is-mobile-collapsed"):
            self.assertIn(token, css)

        with self.lawyer.get("/static/intake.js") as asset:
            script = asset.get_data(as_text=True)
        for token in ("setLawyerPane", "setPanelCollapsed", "Copilot requires a configured"):
            self.assertIn(token, script)


if __name__ == "__main__":
    unittest.main()
