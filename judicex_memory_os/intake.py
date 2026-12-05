"""Local two-person intake demo and evidence-backed draft suggestions."""

from __future__ import annotations

import io
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from zipfile import BadZipFile

from flask import abort, jsonify, render_template, request

from .intake_extraction import FIELDS
from .intake_workflow import build_langgraph_runner, run_intake


@lru_cache(maxsize=1)
def speech_model():
    from faster_whisper import WhisperModel

    return WhisperModel("base.en", device="cpu", compute_type="int8", local_files_only=True)


def register_intake(app, store, *, use_langgraph=False, rtc_config=None):
    from docx.opc.exceptions import OpcError
    from PIL import UnidentifiedImageError
    from pypdf.errors import PyPdfError

    advance = build_langgraph_runner() if use_langgraph else run_intake
    rooms = {}
    lock = Lock()

    def room_for(room_id, role):
        room = rooms.get(room_id)
        if room is None or room["expires"] <= monotonic():
            abort(404, "Intake room expired or was not found.")
        if role == "client":
            expected = f"Bearer {room['invite']}".encode("ascii")
            provided = request.headers.get("Authorization", "").encode("utf-8")
            if not compare_digest(provided, expected):
                abort(404, "Intake room expired or was not found.")
        return room

    @app.after_request
    def prevent_intake_caching(response):
        path = request.path
        if path in {"/intake", "/intake/client"} or path.startswith("/api/intake/"):
            response.cache_control.no_store = True
        return response

    @app.get("/intake")
    def intake_lawyer():
        return render_template("intake.html", role="lawyer")

    @app.get("/intake/client")
    def intake_client():
        return render_template("intake.html", role="client")

    @app.post("/api/intake/rooms")
    def create_intake_room():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            abort(400, "Choose an existing matter.")
        matter_id = str(payload.get("matter_id", ""))
        with store() as memory:
            if memory.get_matter(matter_id) is None:
                abort(404, "Choose an existing matter.")
        with lock:
            now = monotonic()
            for room_id in [key for key, room in rooms.items() if room["expires"] <= now]:
                del rooms[room_id]
            if len(rooms) >= 30:
                abort(409, "Too many active intake rooms.")
            room_id = token_urlsafe(18)
            invite = token_urlsafe(24)
            rooms[room_id] = {
                "matter_id": matter_id, "invite": invite, "expires": now + 7200,
                "turns": [], "uploads": [], "offer": None, "answer": None,
                "call_attempt": 1, "ended": False, "saved": None,
            }
        return jsonify(id=room_id, invite=invite)

    @app.route("/api/intake/client/<room_id>", methods=["GET", "POST"])
    @app.route("/api/intake/rooms/<room_id>", methods=["GET", "POST"])
    def intake_room(room_id):
        role = "client" if request.path.startswith("/api/intake/client/") else "lawyer"
        with lock:
            room = room_for(room_id, role)
            if request.method == "GET":
                data = {key: room[key] for key in ("offer", "answer", "call_attempt", "ended")}
                data["files"] = [upload["filename"] for upload in room["uploads"]]
                data["rtc_config"] = rtc_config or {}
                if role == "lawyer":
                    review = advance({key: room[key] for key in ("turns", "ended", "saved")})
                    data.update(review, uploads=room["uploads"])
                return jsonify(data)

            payload = request.get_json(silent=True)
            if payload is not None and not isinstance(payload, dict):
                abort(400, "Expected an intake action.")
            payload = payload or {}
            action = payload.get("action") or request.form.get("action")
            signal = "offer" if role == "lawyer" else "answer"
            if action == "end":
                room["ended"] = True
            elif room["ended"] and action != "save":
                abort(409, "This call has ended.")
            elif action == "reconnect":
                attempt = payload.get("call_attempt")
                if type(attempt) is not int or not 1 <= attempt <= room["call_attempt"]:
                    abort(400, "Invalid video call attempt.")
                if attempt == room["call_attempt"]:
                    room.update(call_attempt=attempt + 1, offer=None, answer=None)
                return jsonify(call_attempt=room["call_attempt"])
            elif action == signal:
                if payload.get("call_attempt", 1) != room["call_attempt"]:
                    abort(409, "The video call was restarted. Rejoin with camera and mic.")
                if signal == "answer" and room["offer"] is None:
                    abort(409, "Wait for the lawyer to rejoin the call.")
                description = payload.get("description")
                if not isinstance(description, dict) or description.get("type") != signal:
                    abort(400, "Invalid call signal.")
                sdp = description.get("sdp")
                if not isinstance(sdp, str) or len(sdp) > 60_000:
                    abort(400, "Invalid call description.")
                candidate_types = re.findall(r"^a=candidate:[^\r\n]+?\btyp (\w+)", sdp, re.MULTILINE)
                if (rtc_config or {}).get("iceTransportPolicy") == "relay":
                    if "relay" not in candidate_types:
                        abort(422, "The device could not reach the video relay. Check Tailscale and try joining again.")
                elif not candidate_types:
                    abort(422, "The device found no working video route. Check your connection and try joining again.")
                if room[signal] and room[signal] != description:
                    abort(409, "Select Reconnect video to restart the call.")
                room[signal] = {"type": signal, "sdp": sdp}
            elif action == "upload" and role == "client":
                upload = request.files.get("file")
                filename = Path((upload.filename or "").replace("\\", "/")).name if upload else ""
                suffix = Path(filename).suffix.lower()
                if suffix not in {".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg"}:
                    abort(400, "Choose a PDF, DOCX, TXT, PNG or JPEG file.")
                if len(room["uploads"]) >= 10:
                    abort(409, "This room already has ten uploads.")
                data = upload.stream.read(8 * 1024 * 1024 + 1)
                if not data or len(data) > 8 * 1024 * 1024:
                    abort(400, "Choose a file that contains data and is no larger than 8 MiB.")
                if suffix == ".pdf" and b"%PDF-" not in data[:1024]:
                    abort(422, "This file could not be opened. Check the file and try again.")
                with tempfile.TemporaryDirectory() as tmp, store() as memory:
                    path = Path(tmp) / filename
                    path.write_bytes(data)
                    try:
                        result = memory.add_matter_document_file(
                            room["matter_id"], path, title=path.stem,
                            metadata={"uploaded_filename": filename, "intake_room": room_id},
                        )
                    except (ValueError, PyPdfError, OpcError, BadZipFile, UnidentifiedImageError):
                        abort(422, "This file could not be opened. Check the file and try again.")
                document = result.get("document")
                if not document:
                    abort(409, "The matter could not accept the upload.")
                room["uploads"].append({"filename": filename, "document_id": document["id"]})
            elif action == "turn" and role == "client":
                if payload.get("consent") is not True:
                    abort(400, "Check the consent box before sharing your statement.")
                raw = payload.get("text")
                line = raw.strip() if isinstance(raw, str) else ""
                turn_id = str(payload.get("id", ""))
                if not line or len(line) > 1200 or not re.fullmatch(r"[a-f0-9-]{36}", turn_id):
                    abort(400, "Enter a statement of up to 1,200 characters.")
                if any(turn["id"] == turn_id for turn in room["turns"]):
                    return jsonify(ok=True)
                if len(room["turns"]) >= 80:
                    abort(409, "This room has reached its transcript limit.")
                room["turns"].append({"id": turn_id, "text": line})
            elif action == "save" and role == "lawyer":
                if not room["ended"]:
                    abort(409, "End the call before saving the reviewed intake.")
                fields = payload.get("fields")
                if not isinstance(fields, dict):
                    abort(400, "Send the reviewed intake fields.")
                if any(not isinstance(fields.get(key), str) or len(fields[key]) > 250 for key in FIELDS):
                    abort(400, "Review the values before saving.")
                notes = str(payload.get("notes", "")).strip()
                if len(notes) > 2000:
                    abort(400, "Limit notes to 2,000 characters.")
                if not any(value.strip() for key, value in fields.items() if key in FIELDS) and not notes:
                    abort(400, "Add a reviewed value or note.")
                lines = ["Unpaid invoice intake — lawyer-reviewed draft", ""]
                lines.extend(f"{label}: {fields[key].strip() or 'Pending'}" for key, (label, _, _) in FIELDS.items())
                lines.extend(["", "Lawyer notes", notes or "No notes added.", "", "Uploaded files"])
                lines.extend([upload["filename"] for upload in room["uploads"]] or ["No files uploaded."])
                lines.extend(["", "Client statements"])
                statements = [f"{number}. {turn['text']}" for number, turn in enumerate(room["turns"], 1)]
                lines.extend(statements or ["No statements shared."])
                content = "\n".join(lines)
                with store() as memory:
                    document_id = f"intake-{room_id}"
                    existing = memory.get_matter_document(document_id)
                    if existing is None or existing["content"] != content:
                        result = memory.add_matter_document(
                            room["matter_id"], document_id=document_id,
                            title="Reviewed client intake", kind="draft", content=content,
                            metadata={"intake_room": room_id},
                        )
                        if not result.get("document"):
                            abort(409, "The matter could not save the intake.")
                room["saved"] = document_id
            else:
                abort(400, "Unknown intake action.")
            return jsonify(ok=True, saved=room["saved"]) if action == "save" else jsonify(ok=True)

    @app.post("/api/intake/client/<room_id>/transcribe")
    def transcribe_intake_turn(room_id):
        with lock:
            if room_for(room_id, "client")["ended"]:
                abort(409, "This call has ended.")
        audio = request.files.get("audio")
        if request.form.get("consent") != "yes" or not audio:
            abort(400, "Check the consent box and record your answer.")
        data = audio.stream.read(3 * 1024 * 1024 + 1)
        if not data or len(data) > 3 * 1024 * 1024:
            abort(400, "Record a shorter answer or type your statement.")
        try:
            model = speech_model()
        except Exception as error:
            app.logger.warning("Local speech model unavailable (%s)", type(error).__name__)
            abort(503, "Local transcription is unavailable. Type or paste your answer in the statement box.")
        try:
            segments, _ = model.transcribe(io.BytesIO(data), language="en", vad_filter=True)
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except Exception as error:
            app.logger.warning("Intake audio could not be transcribed (%s)", type(error).__name__)
            abort(400, "We could not transcribe the recording. Type or paste your answer in the statement box.")
        with lock:
            if room_for(room_id, "client")["ended"]:
                abort(409, "This call has ended.")
        return jsonify(text=text)
