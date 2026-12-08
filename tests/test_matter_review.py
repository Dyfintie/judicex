import io
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
from judicex_memory_os.web_app import create_app
from judicex_memory_os.store import LegalMemoryStore


class MatterReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "review.db"
        self.app = create_app(db_path=self.db)
        self.client = self.app.test_client()
        self.app.config["TESTING"] = True
        self.mid = self.client.post(
            "/api/matter-review/demo", json={"fictional": True}
        ).json["matter_id"]
        self.base = "/api/matter-review/" + self.mid + "/"
        self.other = self.client.post(
            "/api/matter-review/demo", json={"fictional": True}
        ).json["matter_id"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_features_and_sources(self):
        for feature in [
            "timeline",
            "evidence",
            "citations",
            "revisions",
            "changes",
            "deadlines",
            "followups",
            "health",
            "voice",
        ]:
            with self.subTest(feature=feature):
                self.assertEqual(self.client.get(self.base + feature).status_code, 200)
        doc = self.client.get(self.base + "timeline").json["documents"][0]["id"]
        self.assertEqual(self.client.get(self.base + "sources/" + doc).status_code, 200)
        self.assertEqual(
            self.client.get(
                "/api/matter-review/" + self.other + "/sources/" + doc
            ).status_code,
            404,
        )
        data = {
            "event_date": "2026-12-08",
            "title": "Hearing",
            "notes": "Fictional",
            "document_id": doc,
        }
        self.assertEqual(
            self.client.post(self.base + "timeline", json=data).status_code, 200
        )
        events = self.client.get(self.base + "timeline").json["events"]
        event = events[0]["id"]
        self.assertEqual(
            self.client.patch(
                self.base + "timeline/" + event, json={**data, "title": "Updated"}
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.delete(
                "/api/matter-review/" + self.other + "/timeline/" + event
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(self.base + "timeline/" + event).status_code, 200
        )
        self.assertEqual(
            self.client.post(
                self.base + "timeline", json={**data, "event_date": "bad"}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                self.base + "timeline", json={**data, "document_id": []}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                self.base + "evidence",
                json={
                    "claim": "Bad quote",
                    "relation": "supports",
                    "document_id": doc,
                    "quote": "fabricated passage",
                },
            ).status_code,
            400,
        )

    def test_revision_and_changes(self):
        draft = self.client.get(self.base + "revisions").json["drafts"][0]["id"]
        r = self.client.post(
            self.base + "revisions",
            json={
                "draft_id": draft,
                "reviewer": "Demo lawyer",
                "content": "Revised fictional draft",
            },
        )
        self.assertEqual(r.status_code, 200)
        revision = r.json["items"][0]["id"]
        path = self.base + "revisions/" + revision + "/decision"
        self.assertEqual(
            self.client.post(
                path, json={"reviewer": "Reviewer", "decision": "approved"}
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                path, json={"reviewer": "Reviewer", "decision": "rejected"}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get(
                self.base + "revisions/" + revision + "/download"
            ).data.decode(),
            "Revised fictional draft",
        )
        brief = self.client.get(self.base + "changes").json
        self.assertTrue(brief["items"])
        self.assertEqual(
            self.client.post(
                self.base + "changes",
                json={"reviewer": "Reviewer", "snapshot": brief["snapshot"]},
            ).status_code,
            200,
        )
        self.assertEqual(self.client.get(self.base + "changes").json["items"], [])
        with LegalMemoryStore(self.db) as store:
            store.add_matter_document(
                self.mid, title="New email", content="A new fictional event."
            )
        self.assertEqual(
            self.client.post(
                self.base + "changes",
                json={"reviewer": "Reviewer", "snapshot": brief["snapshot"]},
            ).status_code,
            400,
        )

    def test_deadline_followup_health(self):
        with LegalMemoryStore(self.db) as store:
            doc = store.conn.execute(
                "SELECT id FROM matter_documents WHERE matter_id=?", (self.mid,)
            ).fetchone()[0]
            store.conn.execute(
                "INSERT INTO matter_facts(id,matter_id,document_id,fact_type,label,text,date_value,source_quote,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    "test-date",
                    self.mid,
                    doc,
                    "date",
                    "Due",
                    "Invoice due",
                    "2026-12-01",
                    "Payment due on 2026-12-01.",
                    "2026-12-01",
                ),
            )
            store.commit()
        data = {
            "fact_id": "test-date",
            "due_date": "2026-12-01",
            "title": "Invoice due",
            "reviewer": "Lawyer",
        }
        self.assertEqual(
            self.client.post(self.base + "deadlines", json=data).status_code, 400
        )
        for _ in range(2):
            self.assertEqual(
                self.client.post(
                    self.base + "deadlines", json={**data, "confirmed": True}
                ).status_code,
                200,
            )
        self.assertEqual(len(self.client.get(self.base + "timeline").json["events"]), 1)
        suggestion = self.client.get(self.base + "followups").json["suggestion"]
        self.assertIn("Bank receipt", suggestion)
        self.assertEqual(
            self.client.post(
                self.base + "followups",
                json={"content": suggestion, "reviewer": "Lawyer", "approved": True},
            ).status_code,
            200,
        )
        self.assertTrue(self.client.get(self.base + "health").json["issues"])

    def test_citation_quote_validation(self):
        with LegalMemoryStore(self.db) as store:
            store.conn.execute(
                "INSERT INTO documents(id,title,kind,area,content,created_at) VALUES ('legal-demo','Fictional source','demo','demo','This is a fictional source passage.','2026-12-08')"
            )
            store.commit()
        data = {
            "source_id": "legal-demo",
            "quote": "fictional source passage",
            "rationale": "Demo explanation",
            "draft_id": "",
        }
        self.assertEqual(
            self.client.post(self.base + "citations", json=data).status_code, 200
        )
        self.assertEqual(
            self.client.post(
                self.base + "citations", json={**data, "quote": "absent"}
            ).status_code,
            400,
        )

    def test_voice_review_and_model_errors(self):
        fake = SimpleNamespace(
            transcribe=lambda *a, **kw: (
                [SimpleNamespace(start=1, end=3, text=" Invoice due on 2026-12-01. ")],
                None,
            )
        )
        with patch("judicex_memory_os.intake.speech_model", return_value=fake):
            r = self.client.post(
                self.base + "voice",
                data={"audio": (io.BytesIO(b"fake audio"), "sample.wav")},
            )
        self.assertEqual(r.status_code, 200)
        voice = r.json["id"]
        r = self.client.post(
            self.base + "voice/" + voice + "/review",
            json={
                "reviewer": "Lawyer",
                "segments": [
                    {"start": 999, "end": 1000, "text": "Invoice due on 2026-12-02."}
                ],
            },
        )
        self.assertEqual(r.status_code, 200)
        item = next(
            v
            for v in self.client.get(self.base + "voice").json["items"]
            if v["id"] == voice
        )
        self.assertEqual(item["segments"][0]["start"], 1)
        self.assertEqual(
            item["original_segments"][0]["text"], "Invoice due on 2026-12-01."
        )
        audio_response = self.client.get(self.base + "voice/" + voice + "/audio")
        self.assertEqual(audio_response.status_code, 200)
        audio_response.close()
        with patch(
            "judicex_memory_os.intake.speech_model", side_effect=RuntimeError("missing")
        ):
            self.assertEqual(
                self.client.post(
                    self.base + "voice", data={"audio": (io.BytesIO(b"audio"), "x.wav")}
                ).status_code,
                503,
            )

    def test_auth(self):
        self.app.config["JUDICEX_LOCAL_PASSWORD"] = "fictional-password"
        self.assertEqual(self.client.get(self.base + "timeline").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/matter-review/demo", json={"fictional": True}
            ).status_code,
            401,
        )
