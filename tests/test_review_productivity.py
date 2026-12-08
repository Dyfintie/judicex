import io
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from judicex_memory_os.store import LegalMemoryStore
from judicex_memory_os.web_app import create_app


class ProductivityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "productivity.db"
        self.app = create_app(db_path=self.path)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.mid = self.client.post(
            "/api/matter-review/demo", json={"fictional": True, "showcase": True}
        ).json["matter_id"]
        self.base = "/api/matter-review/" + self.mid + "/"

    def tearDown(self):
        self.tmp.cleanup()

    def test_restore_legacy_backup_initializes_review_tables(self):
        legacy = self.path.with_name("legacy.db")
        with LegalMemoryStore(legacy) as store:
            store.conn.executescript("""
                DROP TABLE review_undo;
                DROP TABLE matter_review_records;
                DROP TABLE matter_events;
            """)
        backup = io.BytesIO()
        with ZipFile(backup, "w") as archive:
            archive.write(legacy, "memory.db")
            archive.writestr("judicex_backup.json", "{}")
        backup.seek(0)
        response = self.client.post("/api/restore", data={"file": (backup, "legacy.zip")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/review-undo").json, {"items": []})
        demo = self.client.post("/api/matter-review/demo", json={"fictional": True, "showcase": True})
        self.assertEqual(demo.status_code, 200)
        timeline = self.client.get(f"/api/matter-review/{demo.json['matter_id']}/timeline")
        self.assertEqual(len(timeline.json["events"]), 3)

    def test_showcase_inbox_resume_export(self):
        profile = self.client.get(self.base + "profile").json["profile"]
        self.assertEqual(profile["name"], "Adv. Mira Sen")
        self.assertTrue(profile["fictional"])
        self.assertEqual(len(self.client.get(self.base + "timeline").json["events"]), 3)
        self.assertEqual(
            len(self.client.get(self.base + "timeline").json["documents"]), 4
        )
        self.assertTrue(
            self.client.get(self.base + "followups").json["items"][0]["content"]
        )
        kinds = {
            i["kind"]
            for i in self.client.get("/api/review-inbox?matter=" + self.mid).json[
                "items"
            ]
        }
        self.assertTrue(
            {
                "Draft approval",
                "Missing evidence",
                "Conflicting evidence",
                "Unconfirmed date",
            }
            <= kinds
        )
        home = self.client.get("/api/workspace-home").json
        self.assertEqual(home["drafts"][0]["review_status"], "pending")
        brief = self.client.get("/matter-review/" + self.mid + "/brief")
        self.assertEqual(brief.status_code, 200)
        self.assertIn(b"Approved draft revisions", brief.data)
        self.assertIn(b"claimed EUR 1200 payment", brief.data)
        second = self.client.post(
            "/api/matter-review/demo", json={"fictional": True, "showcase": True}
        ).json["matter_id"]
        self.assertNotEqual(second, self.mid)
        self.assertEqual(len(self.client.get(self.base + "timeline").json["events"]), 3)

    def test_notebook_source_scope_and_undo_conflicts(self):
        note = self.client.get(self.base + "notebook").json["items"][0]
        path = self.base + "notebook/" + note["id"]
        self.assertEqual(
            self.client.patch(
                path, json={**note, "content": "Updated note"}
            ).status_code,
            200,
        )
        action = self.client.get("/api/review-undo").json["items"][0]
        self.client.patch(
            path, json={**note, "content": "Newer note", "archived": True}
        )
        self.assertEqual(
            self.client.post("/api/review-undo/" + action["id"]).status_code, 409
        )
        latest = self.client.get("/api/review-undo").json["items"][0]
        self.assertEqual(
            self.client.post("/api/review-undo/" + latest["id"]).status_code, 200
        )
        self.assertEqual(
            self.client.post("/api/review-undo/" + action["id"]).status_code, 200
        )
        self.assertEqual(
            self.client.post("/api/review-undo/" + action["id"]).status_code, 404
        )
        restored = self.client.get(self.base + "notebook").json["items"][0]
        self.assertEqual(restored["content"], note["content"])
        other = self.client.post(
            "/api/matter-review/demo", json={"fictional": True}
        ).json["matter_id"]
        self.assertEqual(
            self.client.patch(
                "/api/matter-review/" + other + "/notebook/" + note["id"], json=note
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/matter-review/" + other + "/notebook", json=note
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                self.base + "notebook", json={**note, "quote": "invented excerpt"}
            ).status_code,
            400,
        )
        restarted = create_app(db_path=self.path).test_client()
        self.assertEqual(
            restarted.get(self.base + "notebook").json["items"][0]["content"],
            note["content"],
        )

    def test_timeline_delete_restore_and_create_undo(self):
        event = self.client.get(self.base + "timeline").json["events"][0]
        self.client.delete(self.base + "timeline/" + event["id"])
        action = self.client.get("/api/review-undo").json["items"][0]
        self.assertEqual(
            self.client.post("/api/review-undo/" + action["id"]).status_code, 200
        )
        self.assertEqual(len(self.client.get(self.base + "timeline").json["events"]), 3)
        self.client.post(
            self.base + "timeline",
            json={"title": "Extra event", "event_date": "2026-12-09", "notes": ""},
        )
        action = self.client.get("/api/review-undo").json["items"][0]
        self.assertEqual(
            self.client.post("/api/review-undo/" + action["id"]).status_code, 200
        )
        self.assertEqual(len(self.client.get(self.base + "timeline").json["events"]), 3)

    def test_comparison_scope_and_changed_amount(self):
        docs = self.client.get(self.base + "timeline").json["documents"]
        left = next(d for d in docs if d["title"] == "DEMO invoice 1042")
        right = next(d for d in docs if "corrected" in d["title"])
        result = self.client.post(
            self.base + "compare", json={"left": left["id"], "right": right["id"]}
        )
        self.assertEqual(result.status_code, 200)
        self.assertTrue(
            any("2200" in t["new"] for b in result.json["blocks"] for t in b["tokens"])
        )
        self.assertEqual(
            self.client.post(
                self.base + "compare", json={"left": left["id"], "right": left["id"]}
            ).status_code,
            400,
        )
        other = self.client.post(
            "/api/matter-review/demo", json={"fictional": True}
        ).json["matter_id"]
        self.assertEqual(
            self.client.post(
                "/api/matter-review/" + other + "/compare",
                json={"left": left["id"], "right": right["id"]},
            ).status_code,
            400,
        )

    def test_productivity_routes_require_workspace_auth(self):
        self.app.config["JUDICEX_LOCAL_PASSWORD"] = "fictional-password"
        for path in [
            "/api/workspace-home",
            "/api/review-inbox",
            "/api/review-undo",
            self.base + "notebook",
            self.base + "profile",
        ]:
            self.assertEqual(self.client.get(path).status_code, 401, path)
        self.assertEqual(
            self.client.post(self.base + "compare", json={}).status_code, 401
        )
        self.assertEqual(self.client.post("/api/review-undo/fake").status_code, 401)
        brief = self.client.get("/matter-review/" + self.mid + "/brief")
        self.assertNotIn(b"Approved draft revisions", brief.data)
