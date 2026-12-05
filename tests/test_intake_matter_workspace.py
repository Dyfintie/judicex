import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from judicex_memory_os.web_app import create_app


class IntakeMatterWorkspaceTests(unittest.TestCase):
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
        login = self.lawyer.post("/api/auth/login", json={"password": "demo-only"})
        self.assertEqual(login.status_code, 200)

    def test_matter_listing_creation_and_validation(self):
        initial = self.lawyer.get("/api/state")
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.json["matters"], [])

        invalid = self.lawyer.post("/api/matters", json={"title": "   ", "client_name": "Asha Rao"})
        self.assertEqual(invalid.status_code, 400)

        created = self.lawyer.post(
            "/api/matters",
            json={
                "title": "Asha Rao — unpaid invoice",
                "client_name": "Asha Rao",
                "area": "civil",
                "summary": "Unpaid invoice to Northstar Studio.",
            },
        )
        self.assertEqual(created.status_code, 200)
        matter = created.json["matter"]
        self.assertEqual(matter["title"], "Asha Rao — unpaid invoice")
        self.assertEqual(matter["client_name"], "Asha Rao")

        listed = self.lawyer.get("/api/state").json["matters"]
        self.assertEqual([item["id"] for item in listed], [matter["id"]])

    def test_room_creation_validates_matter_and_binds_lawyer_view(self):
        self.assertEqual(self.lawyer.post("/api/intake/rooms", json={}).status_code, 400)
        self.assertEqual(self.lawyer.post("/api/intake/rooms", json={"matter_id": "   "}).status_code, 400)
        self.assertEqual(self.lawyer.post("/api/intake/rooms", json={"matter_id": None}).status_code, 400)
        self.assertEqual(self.lawyer.post("/api/intake/rooms", json={"matter_id": "matter:missing"}).status_code, 404)

        first = self.lawyer.post("/api/matters", json={"title": "Other matter", "client_name": "B"}).json["matter"]
        second = self.lawyer.post(
            "/api/matters",
            json={"title": "Asha Rao — unpaid invoice", "client_name": "Asha Rao", "area": "civil"},
        ).json["matter"]

        invite = self.lawyer.post("/api/intake/rooms", json={"matter_id": second["id"]})
        self.assertEqual(invite.status_code, 200)
        room = invite.json
        lawyer_state = self.lawyer.get(f"/api/intake/rooms/{room['id']}")
        self.assertEqual(lawyer_state.status_code, 200)
        self.assertEqual(lawyer_state.json["matter"]["id"], second["id"])
        self.assertEqual(lawyer_state.json["matter"]["title"], "Asha Rao — unpaid invoice")

        guest_state = self.client.get(
            f"/api/intake/client/{room['id']}",
            headers={"Authorization": f"Bearer {room['invite']}"},
        )
        self.assertEqual(guest_state.status_code, 200)
        self.assertNotIn("matter", guest_state.json)

        upload = self.client.post(
            f"/api/intake/client/{room['id']}",
            headers={"Authorization": f"Bearer {room['invite']}"},
            data={"action": "upload", "file": (io.BytesIO(b"Invoice INV-DEMO-041"), "dti_invoice.txt")},
        )
        self.assertEqual(upload.status_code, 200)
        self.assertEqual(len(self.lawyer.get(f"/api/matters/{second['id']}/documents").json["documents"]), 1)
        self.assertEqual(len(self.lawyer.get(f"/api/matters/{first['id']}/documents").json["documents"]), 0)

    def test_upload_rejects_deleted_matter_without_orphaning_file(self):
        matter = self.lawyer.post("/api/matters", json={"title": "Temporary matter"}).json["matter"]
        room = self.lawyer.post("/api/intake/rooms", json={"matter_id": matter["id"]}).json
        self.assertEqual(self.lawyer.delete(f"/api/matters/{matter['id']}").status_code, 200)

        upload = self.client.post(
            f"/api/intake/client/{room['id']}",
            headers={"Authorization": f"Bearer {room['invite']}"},
            data={"action": "upload", "file": (io.BytesIO(b"Invoice"), "dti_invoice.txt")},
        )
        self.assertEqual(upload.status_code, 409)
        files_dir = self.db_path.parent / f"{self.db_path.stem}_files"
        self.assertFalse(files_dir.exists() and any(files_dir.rglob("*")))

    def test_lawyer_page_includes_inline_matter_controls(self):
        html = self.lawyer.get("/intake").get_data(as_text=True)
        for token in ('id="matter"', 'id="new-matter-toggle"', 'id="new-matter-form"', 'id="selected-matter-card"', 'id="matter-empty"'):
            self.assertIn(token, html)


if __name__ == "__main__":
    unittest.main()
