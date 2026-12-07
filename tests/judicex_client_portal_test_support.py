"""Shared fixtures for the client portal regression tests.

Every test uses a fresh database, independent browser sessions, and fictional
invoice data. No production database, external model, or network is needed.
"""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from judicex_memory_os.web_app import create_app


PASSWORD = "fictional-client-portal-test-password"
INVOICE_BYTES = (
    b"Fictional invoice INV-2026-042\n"
    b"Supplier: Example Design Studio\n"
    b"Customer: Example Retail Ltd\n"
    b"Amount: INR 25000\n"
    b"Issued: 2026-10-01\n"
    b"Due: 2026-11-01\n"
    b"Status: unpaid\n"
)


class ClientPortalCase(unittest.TestCase):
    """Create a lawyer, a separate guest, and an isolated matter."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="judicex-portal-test-")
        self.addCleanup(folder.cleanup)
        self.db_path = Path(folder.name) / "portal.db"
        env = patch.dict(
            "os.environ",
            {
                "JUDICEX_INTAKE_DEMO": "1",
                "JUDICEX_LOCAL_PASSWORD": PASSWORD,
                "JUDICEX_LOCAL_PASSWORD_HASH": "",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.app = create_app(db_path=self.db_path)
        self.app.config.update(TESTING=True)
        self.lawyer = self.app.test_client()
        self.guest = self.app.test_client()
        self.assert_success(
            self.lawyer.post("/api/auth/login", json={"password": PASSWORD})
        )
        self.matter_id = self.create_matter("Fictional unpaid invoice")
        self.invitation = self.create_invitation(self.matter_id)
        self.room_id = self.invitation["id"]
        self.headers = self.invite_headers(self.invitation)

    def assert_success(self, response):
        self.assertTrue(
            200 <= response.status_code < 300,
            f"HTTP {response.status_code}: {response.get_data(as_text=True)[:500]}",
        )
        return response

    def create_matter(self, title):
        response = self.assert_success(
            self.lawyer.post("/api/matters", json={"title": title})
        )
        return response.get_json()["matter"]["id"]

    def create_invitation(self, matter_id):
        response = self.assert_success(
            self.lawyer.post("/api/intake/rooms", json={"matter_id": matter_id})
        )
        return response.get_json()

    @staticmethod
    def invite_headers(invitation):
        return {"Authorization": f"Bearer {invitation['invite']}"}

    def guest_url(self, room_id=None):
        return f"/api/intake/client/{room_id or self.room_id}"

    def lawyer_url(self, room_id=None):
        return f"/api/intake/rooms/{room_id or self.room_id}"

    def guest_state(self, room_id=None, headers=None):
        return self.assert_success(
            self.guest.get(
                self.guest_url(room_id),
                headers=self.headers if headers is None else headers,
            )
        ).get_json()

    def lawyer_state(self, room_id=None):
        return self.assert_success(
            self.lawyer.get(self.lawyer_url(room_id))
        ).get_json()

    def documents(self, matter_id=None):
        response = self.assert_success(
            self.lawyer.get(f"/api/matters/{matter_id or self.matter_id}/documents")
        )
        return response.get_json()["documents"]

    def document_detail(self, document_id):
        response = self.assert_success(
            self.lawyer.get(f"/api/matter-documents/{document_id}")
        )
        return response.get_json()["document"]

    def upload(self, filename="invoice.txt", content=INVOICE_BYTES, *,
               headers=None, room_id=None, consent="yes"):
        return self.guest.post(
            self.guest_url(room_id),
            headers=self.headers if headers is None else headers,
            data={
                "action": "upload",
                "consent": consent,
                "file": (io.BytesIO(content), filename),
            },
            content_type="multipart/form-data",
        )

    def share(self, text="My name is Asha Rao.", *, consent=True,
              turn_id=None, headers=None, room_id=None):
        return self.guest.post(
            self.guest_url(room_id),
            headers=self.headers if headers is None else headers,
            json={
                "action": "turn",
                "consent": consent,
                "text": text,
                "id": turn_id if turn_id is not None else str(uuid4()),
            },
        )

    def end_room(self):
        return self.assert_success(
            self.lawyer.post(self.lawyer_url(), json={"action": "end"})
        )
