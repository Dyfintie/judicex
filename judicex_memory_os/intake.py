"""Local two-person intake demo and evidence-backed draft suggestions."""

from __future__ import annotations

import io
import json
import os
import re
import tempfile
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from threading import BoundedSemaphore, Condition, Lock, Thread, Timer
from time import monotonic, time
from urllib.parse import urlsplit
from zipfile import BadZipFile

from flask import Response, abort, jsonify, render_template, request, session
from flask_sock import Sock
from simple_websocket import ConnectionClosed
from werkzeug.exceptions import NotFound

from .intake_agent import make_intake_agent
from .intake_deepgram import DeepgramStream
from .intake_extraction import INTAKE_PROFILES
from .intake_whatsapp import send_intake_report, whatsapp_recipient
from .intake_workflow import build_langgraph_runner, run_intake


_speech_model_lock = Lock()
CAPTION_DRAIN_SECONDS = 25


def speech_model():
    # Both participants can send their first clip together. Load the model once.
    with _speech_model_lock:
        return _load_speech_model()


@lru_cache(maxsize=1)
def _load_speech_model():
    from faster_whisper import WhisperModel

    model = os.getenv("JUDICEX_INTAKE_WHISPER_MODEL", "small.en")
    options = {"device": "cpu", "compute_type": "int8", "local_files_only": True, "cpu_threads": 4, "num_workers": 2}
    try:
        return WhisperModel(model, **options)
    except Exception:
        if model == "base.en":
            raise
        return WhisperModel("base.en", **options)


def _build_source_references(form, reviewed_fields, unresolved_fields, field_spec, checked_fields=None):
    """Build per-field source reference summaries and structured metadata for saved drafts.

    ``checked_fields`` lists the fields the lawyer marked Checked. When it is given, a suggestion the
    lawyer kept without checking is labelled as such instead of "Confirmed". ``None`` keeps the
    older behaviour for callers that do not send check state.
    """
    lines = []
    references = {}
    for key, (label, _, _) in field_spec.items():
        final_value = reviewed_fields[key]
        extracted = form[key]
        candidates = extracted.get("candidates", [])
        hints = extracted.get("hints", [])
        status_kind = extracted.get("status", "missing")
        if key in unresolved_fields:
            if status_kind == "conflicting" and candidates:
                cand_desc = "; ".join(
                    f"“{c['value']}” (statement {', '.join(str(t) for t in c['turns'])})"
                    for c in candidates
                )
                summary = f"Unresolved (Pending) — conflicting candidates: {cand_desc}"
            elif status_kind == "suggested" and candidates:
                candidate = candidates[0]
                turns = candidate["turns"]
                noun = "statement" if len(turns) == 1 else "statements"
                sources = ", ".join(map(str, turns))
                summary = f"Unresolved (Pending) — unconfirmed suggestion “{candidate['value']}” from {noun} {sources}"
            elif hints:
                hint_desc = "; ".join(f"statement {h['turn']}: {h['text']}" for h in hints)
                summary = f"Unresolved (Pending) — {hint_desc}"
            else:
                summary = "Unresolved (Pending) — no matching client statement"
        elif status_kind == "suggested" and candidates:
            cand = candidates[0]
            turns_str = ", ".join(str(t) for t in cand["turns"])
            noun = "statement" if len(cand["turns"]) == 1 else "statements"
            if final_value == cand["value"] and checked_fields is not None and key not in checked_fields:
                summary = f"Suggestion kept, not marked checked, from {noun} {turns_str} (“{cand['quote']}”)"
            elif final_value == cand["value"]:
                summary = f"Confirmed suggestion from {noun} {turns_str} (“{cand['quote']}”)"
            else:
                summary = f"Corrected by lawyer to “{final_value}” (extracted “{cand['value']}” from {noun} {turns_str})"
        elif status_kind == "conflicting" and candidates:
            cand_desc = "; ".join(
                f"“{c['value']}” (statement {', '.join(str(t) for t in c['turns'])})"
                for c in candidates
            )
            summary = f"Conflict resolved by lawyer as “{final_value}” (candidates: {cand_desc})"
        else:
            summary = f"Entered manually by lawyer as “{final_value}” (no extracted candidate)"
        lines.append(f"{label}: {summary}")
        references[key] = {
            "label": label,
            "final_value": final_value,
            "extracted_status": status_kind,
            "candidates": candidates,
            "hints": hints,
            "summary": summary,
            **({"checked": key in checked_fields} if checked_fields is not None else {}),
        }
    return lines, references


def _draft_report(room, form, fields, notes, *, reviewed, checked=None):
    title, field_spec = INTAKE_PROFILES[room["profile"]]
    unresolved = [key for key in field_spec if not fields[key].strip()]
    values = {key: fields[key].strip() or "Pending" for key in field_spec}
    source_lines, references = _build_source_references(form, values, unresolved, field_spec, checked)
    label = "lawyer-reviewed draft" if reviewed else "fictional call-end draft for lawyer review"
    lines = [f"{title} intake — {label}", ""]
    if not reviewed:
        lines.extend([f"Matter: {room['matter']['title']}", "Confirm suggestions against the transcript and evidence.", ""])
        for index, key in enumerate(field_spec):
            if key not in unresolved and form[key]["status"] == "suggested" and values[key] == form[key]["value"]:
                source_lines[index] = source_lines[index].replace("Confirmed suggestion", "Suggested", 1)
    lines.extend(f"{field_spec[key][0]}: {value}" for key, value in values.items())
    uploads = [upload["filename"] for upload in room["uploads"]]
    lines.extend(["", "Lawyer notes", notes or "No notes added.", "", "Uploaded files", *(uploads or ["No files uploaded."])])
    live = any(turn.get("caption") for turn in room["turns"])
    statements = [
        f"{number}. " + (f"{turn.get('speaker', 'client').capitalize()}: " if live else "") + turn["text"]
        for number, turn in enumerate(room["turns"], 1)
    ]
    lines.extend(["", "Consultation transcript" if live else "Client statements", *(statements or ["No statements shared."])])
    lines.extend(["", "Source references", *source_lines])
    return "\n".join(lines), {
        "reviewed_fields": values, "unresolved_fields": unresolved, "lawyer_notes": notes,
        "uploaded_files": uploads, "source_references": references,
    }


def register_intake(app, store, *, use_langgraph=False, rtc_config=None, attachment_text=None):
    from docx.opc.exceptions import OpcError
    from PIL import UnidentifiedImageError
    from pypdf.errors import PyPdfError

    advance = build_langgraph_runner() if use_langgraph else run_intake
    agent = make_intake_agent()
    agent_pool = ThreadPoolExecutor(max_workers=2) if agent else None
    deepgram_key = os.getenv("DEEPGRAM_API_KEY", "").strip()
    whatsapp_to = whatsapp_recipient(os.getenv("JUDICEX_INTAKE_WHATSAPP_TO", "").strip())
    whatsapp_pool = ThreadPoolExecutor(max_workers=2) if whatsapp_to else None
    rooms = {}
    lock = Lock()
    room_changed = Condition(lock)
    socket_slots = BoundedSemaphore(6)
    app.config["SOCK_SERVER_OPTIONS"] = {"ping_interval": 20, "max_message_size": 2048}
    sock = Sock(app)

    def notify_room(room):
        room["state_revision"] += 1
        room_changed.notify_all()

    def deliver_report(room, content):
        try:
            result = send_intake_report(whatsapp_to, room["id"], content)
        except Exception as error:
            app.logger.warning("Intake WhatsApp report failed (%s)", type(error).__name__)
            result = "unknown"
        with lock:
            room["whatsapp_status"] = result
            notify_room(room)

    def close_caption_streams(room):
        for stream in room["deepgram_streams"].values():
            Thread(target=stream.close, daemon=True).start()
        room["deepgram_streams"].clear()
        room["deepgram_finishing"].clear()
        room["caption_interim"].clear()
        room["caption_packet_ids"].clear()

    def finish_call(room):
        room.update(ended=True, closing_at=None)
        close_caption_streams(room)
        notify_room(room)
        draft = room.pop("whatsapp_draft", None)
        if draft is None:
            return
        form = advance(review_state(room))["form"]
        fields = {key: field["value"] for key, field in form.items()}
        fields.update(draft["fields"])
        content, _ = _draft_report(room, form, fields, draft["notes"], reviewed=False)
        room["whatsapp_status"] = "sending"
        whatsapp_pool.submit(deliver_report, room, content)

    def finish_after_deadline(room):
        with lock:
            if room["closing_at"]:
                finish_call(room)

    def mark_captions_finished(room, role):
        room["caption_finished"].add(role)
        if len(room["caption_finished"]) == 2 and not room["agent_running"]:
            finish_call(room)

    def room_for(room_id, role, *, authorization=None):
        room = rooms.get(room_id)
        if room is None or room["expires"] <= monotonic():
            abort(404, "Intake room expired or was not found.")
        if role == "client":
            expected = f"Bearer {room['invite']}".encode("ascii")
            provided = request.headers.get("Authorization", "") if authorization is None else authorization
            if not compare_digest(provided.encode("utf-8"), expected):
                abort(404, "Intake room expired or was not found.")
        if room["closing_at"] and monotonic() >= room["closing_at"]:
            finish_call(room)
        return room

    def review_state(room):
        return {key: room[key] for key in ("turns", "ended", "saved", "agent_candidates", "agent_questions", "profile")}

    def run_agent(room):
        while True:
            with lock:
                full_review = room["agent_review"] == "queued"
                if (room["saved"] or room["expires"] <= monotonic()
                        or not all(room["caption_consent"].values())
                        or (not full_review and room["agent_revision"] == len(room["turns"]))):
                    room["agent_running"] = False
                    if room["closing_at"] and len(room["caption_finished"]) == 2:
                        finish_call(room)
                    return
                consent_revision = room["consent_revision"]
                if full_review:
                    room["agent_review"] = "running"
                    streams = [
                        stream for role, stream in room["deepgram_streams"].items()
                        if role not in room["deepgram_finishing"]
                    ]
                    notify_room(room)

            if full_review:
                # Ask both streams to settle any buffered words without ending the call.
                completions = []
                deadline = monotonic() + 1.25
                for stream in streams:
                    try:
                        completions.append(stream.finalize())
                    except Exception:
                        pass  # The finalized transcript is still available after a stream disconnects.
                for completion in completions:
                    completion.wait(max(0, deadline - monotonic()))

            with lock:
                if consent_revision != room["consent_revision"] or room["saved"]:
                    continue
                snapshot = {**review_state(room), "turns": room["turns"][:]}
                revision = len(snapshot["turns"])
                room["agent_revision"] = revision
                if not revision:
                    room["agent_review"] = "waiting"
                    room["agent_status"] = "idle"
                    notify_room(room)
                    continue
                start = 0 if full_review else max(0, revision - 24)
                window = [
                    {"number": number, "speaker": turn.get("speaker", "client"), "text": turn["text"]}
                    for number, turn in enumerate(snapshot["turns"][start:], start + 1)
                ]

            try:
                candidates, questions = agent.review(window, advance(snapshot)["follow_ups"], snapshot["profile"])
            except Exception as error:
                app.logger.warning("Intake model pass failed (%s)", type(error).__name__)
                with lock:
                    if consent_revision == room["consent_revision"] and not room["saved"]:
                        room["agent_status"] = "unavailable"
                        if full_review:
                            room["agent_review"] = "unavailable"
                        notify_room(room)
                continue
            with lock:
                if consent_revision == room["consent_revision"] and not room["saved"]:
                    room["agent_candidates"] = list({
                        (item["field"], item["turn"], item["value"]): item
                        for item in room["agent_candidates"] + candidates
                    }.values())
                    room["agent_questions"] = questions
                    room["agent_status"] = "ready"
                    if full_review:
                        room["agent_review"] = "ready"
                        room["agent_reviewed_turns"] = revision
                    notify_room(room)

    def queue_agent(room):
        if (agent_pool and not room["agent_running"] and all(room["caption_consent"].values())
                and (room["agent_review"] == "queued" or room["agent_revision"] < len(room["turns"]))):
            room["agent_running"] = True
            room["agent_status"] = "updating"
            agent_pool.submit(run_agent, room)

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
        profile = payload.get("profile", "invoice")
        if not isinstance(profile, str) or profile not in INTAKE_PROFILES:
            abort(400, "Choose an intake type.")
        raw_matter_id = payload.get("matter_id")
        matter_id = raw_matter_id.strip() if isinstance(raw_matter_id, str) else ""
        if not matter_id:
            abort(400, "Choose an existing matter.")
        with store() as memory:
            matter = memory.get_matter(matter_id)
        if matter is None:
            abort(404, "Choose an existing matter.")
        matter_info = {key: matter[key] for key in ("id", "title", "client_name", "area", "status", "summary")}
        with lock:
            now = monotonic()
            for room_id in [key for key, room in rooms.items() if room["expires"] <= now]:
                close_caption_streams(rooms.pop(room_id))
            if len(rooms) >= 30:
                abort(409, "Too many active intake rooms.")
            room_id = token_urlsafe(18)
            invite = token_urlsafe(24)
            rooms[room_id] = {
                "id": room_id, "matter_id": matter_id, "matter": matter_info, "profile": profile,
                "invite": invite, "expires": now + 7200, "whatsapp_status": "",
                "turns": [], "uploads": [], "upload_fingerprints": set(), "offer": None, "answer": None,
                "call_attempt": 1, "ended": False, "saved": None,
                "state_revision": 0,
                "caption_consent": {"lawyer": False, "client": False}, "consent_revision": 0,
                "caption_jobs": set(), "caption_pending": deque(), "closing_at": None, "caption_finished": set(),
                "deepgram_streams": {}, "deepgram_finishing": set(), "caption_interim": {}, "caption_packet_ids": {},
                "agent_candidates": [], "agent_questions": {}, "agent_running": False,
                "agent_revision": 0, "agent_status": "idle" if agent else "local",
                "agent_review": "", "agent_reviewed_turns": 0,
                "copilot": [], "copilot_busy": False, "file_text": {},
            }
        return jsonify(id=room_id, invite=invite)

    def can_send_whatsapp(room, role):
        return (
            role == "lawyer" and bool(whatsapp_to) and room["profile"] == "land"
            and session.get("judicex_authenticated") is True
        )

    def room_snapshot(room, role):
        data = {key: room[key] for key in ("offer", "answer", "call_attempt", "ended", "profile")}
        data["files"] = [upload["filename"] for upload in room["uploads"]]
        data["rtc_config"] = rtc_config or {}
        data["captions"] = [turn for turn in room["turns"] if turn.get("caption")]
        data["caption_consent"] = room["caption_consent"]
        data["caption_provider"] = "deepgram" if deepgram_key else "local"
        data["caption_cloud"] = bool(deepgram_key)
        data["caption_interim"] = room["caption_interim"]
        data["ending"] = room["closing_at"] is not None
        data["agent_configured"] = agent is not None
        if role == "lawyer":
            uploads = [
                {**upload, "text_status": room["file_text"].get(upload["document_id"], {}).get(
                    "status", upload["text_status"]
                )}
                for upload in room["uploads"]
            ]
            data.update(
                advance(review_state(room)), uploads=uploads,
                agent_status=room["agent_status"], matter=room["matter"],
                agent_review=room["agent_review"], agent_reviewed_turns=room["agent_reviewed_turns"],
                field_order=list(INTAKE_PROFILES[room["profile"]][1]),
                whatsapp_enabled=can_send_whatsapp(room, role),
                whatsapp_status=room["whatsapp_status"],
            )
        data["state_revision"] = room["state_revision"]
        return data

    def intake_events(ws, room_id):
        try:
            origin = urlsplit(request.headers.get("Origin", ""))
        except ValueError:
            return
        if origin.scheme not in {"http", "https"} or origin.netloc.lower() != request.host.lower():
            return
        if not socket_slots.acquire(blocking=False):
            return
        try:
            role = "client" if request.path.startswith("/api/intake/client/") else "lawyer"
            key = ws.receive(timeout=5) if role == "client" else None
            if role == "client" and (not isinstance(key, str) or not key):
                return
            authorization = f"Bearer {key}" if role == "client" else None
            revision = -1
            while ws.connected:
                if ws.receive(timeout=0) is not None:
                    return
                with room_changed:
                    room = room_for(room_id, role, authorization=authorization)
                    if room["state_revision"] == revision:
                        idle = min(1, room["expires"] - monotonic())
                        if room["closing_at"]:
                            idle = min(idle, room["closing_at"] - monotonic())
                        room_changed.wait(timeout=max(0, idle))
                        continue
                    revision = room["state_revision"]
                    message = app.json.dumps(room_snapshot(room, role))
                    ended = room["ended"]
                ws.send(message)
                if ended:
                    return
        except (ConnectionClosed, NotFound):
            return
        finally:
            socket_slots.release()

    sock.route("/api/intake/client/<room_id>/events", endpoint="client_intake_events")(intake_events)
    sock.route("/api/intake/rooms/<room_id>/events", endpoint="lawyer_intake_events")(intake_events)

    @app.route("/api/intake/client/<room_id>", methods=["GET", "POST"])
    @app.route("/api/intake/rooms/<room_id>", methods=["GET", "POST"])
    def intake_room(room_id):
        role = "client" if request.path.startswith("/api/intake/client/") else "lawyer"
        with lock:
            room = room_for(room_id, role)
            if request.method == "GET":
                return jsonify(room_snapshot(room, role))

            payload = request.get_json(silent=True)
            if payload is not None and not isinstance(payload, dict):
                abort(400, "Expected an intake action.")
            payload = payload or {}
            action = payload.get("action") or request.form.get("action")
            signal = "offer" if role == "lawyer" else "answer"
            if action == "end":
                draft = payload.get("whatsapp_draft")
                if draft is not None:
                    if not can_send_whatsapp(room, role):
                        abort(403, "WhatsApp delivery is unavailable for this consultation.")
                    if room["whatsapp_status"]:
                        return jsonify(ok=True)
                    if room["ended"] or room["closing_at"]:
                        abort(409, "Choose WhatsApp delivery before ending the call.")
                    fields = draft.get("fields") if isinstance(draft, dict) else None
                    notes = draft.get("notes", "") if isinstance(draft, dict) else None
                    field_spec = INTAKE_PROFILES[room["profile"]][1]
                    if not isinstance(fields, dict) or any(
                        key not in field_spec or not isinstance(value, str) or len(value) > 250
                        for key, value in fields.items()
                    ) or not isinstance(notes, str) or len(notes) > 2000:
                        abort(400, "Review the fields and notes before ending the call.")
                    room["whatsapp_draft"] = {"fields": fields, "notes": notes.strip()}
                    room["whatsapp_status"] = "waiting"
                if not room["ended"] and all(room["caption_consent"].values()) and room["answer"]:
                    if room["closing_at"] is None:
                        room["closing_at"] = monotonic() + CAPTION_DRAIN_SECONDS
                        if draft is not None:
                            timer = Timer(CAPTION_DRAIN_SECONDS, finish_after_deadline, (room,))
                            timer.daemon = True
                            timer.start()
                else:
                    finish_call(room)
            elif room["ended"] and action != "save":
                abort(409, "This call has ended.")
            elif action == "caption_consent":
                if type(payload.get("enabled")) is not bool or room["closing_at"]:
                    abort(409, "Live transcription consent cannot be changed right now.")
                if room["caption_consent"][role] != payload["enabled"]:
                    room["caption_consent"][role] = payload["enabled"]
                    room["consent_revision"] += 1
                    room["agent_review"] = ""
                    room["agent_status"] = "idle" if agent else "local"
                    close_caption_streams(room)
                    queue_agent(room)
            elif action == "agent_review" and role == "lawyer":
                if not agent:
                    abort(503, "Configure an intake model to review the transcript.")
                if room["closing_at"] or not all(room["caption_consent"].values()):
                    abort(409, "Both participants must consent to live transcription.")
                if not (room["turns"] or room["caption_interim"]):
                    abort(409, "Wait until the transcript has some speech to review.")
                if room["agent_review"] not in {"queued", "running"}:
                    room["agent_review"] = "queued"
                    queue_agent(room)
            elif action == "caption_finished":
                if room["closing_at"]:
                    stream = room["deepgram_streams"].get(role)
                    if stream:
                        if role not in room["deepgram_finishing"]:
                            room["deepgram_finishing"].add(role)
                            Thread(target=stream.finish, daemon=True).start()
                    else:
                        mark_captions_finished(room, role)
            elif action == "reconnect":
                if room["closing_at"]:
                    abort(409, "The call is ending.")
                attempt = payload.get("call_attempt")
                if type(attempt) is not int or not 1 <= attempt <= room["call_attempt"]:
                    abort(400, "Invalid video call attempt.")
                if attempt == room["call_attempt"]:
                    room.update(call_attempt=attempt + 1, offer=None, answer=None)
                    close_caption_streams(room)
                    notify_room(room)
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
                data = upload.stream.read(8 * 1024 * 1024 + 1)
                if not data or len(data) > 8 * 1024 * 1024:
                    abort(400, "Choose a file that contains data and is no larger than 8 MiB.")
                fingerprint = (filename, sha256(data).digest())
                if fingerprint in room["upload_fingerprints"]:
                    return jsonify(ok=True)
                if len(room["uploads"]) >= 10:
                    abort(409, "This room already has ten uploads.")
                if suffix == ".pdf" and b"%PDF-" not in data[:1024]:
                    abort(422, "This file could not be opened. Check the file and try again.")
                with tempfile.TemporaryDirectory() as tmp, store() as memory:
                    if memory.get_matter(room["matter_id"]) is None:
                        abort(409, "The matter could not accept the upload.")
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
                extraction = document.get("metadata", {}).get("text_extraction")
                text_status = "needs_ocr" if extraction in {"no_extractable_text", "not_applicable_without_ocr"} else "ready"
                room["uploads"].append({"filename": filename, "document_id": document["id"], "text_status": text_status})
                room["upload_fingerprints"].add(fingerprint)
            elif action == "turn" and role == "client":
                if payload.get("consent") is not True:
                    abort(400, "Check the consent box before sharing your statement.")
                raw = payload.get("text")
                line = raw.strip() if isinstance(raw, str) else ""
                turn_id = str(payload.get("id", ""))
                if not line or len(line) > 1200 or not re.fullmatch(r"[a-f0-9-]{36}", turn_id):
                    abort(400, "Enter a statement of up to 1,200 characters.")
                if any(turn.get("id") == turn_id for turn in room["turns"]):
                    return jsonify(ok=True)
                if sum(not turn.get("caption") for turn in room["turns"]) >= 80:
                    abort(409, "This room has reached its transcript limit.")
                room["turns"].append({"id": turn_id, "text": line})
            elif action == "save" and role == "lawyer":
                if not room["ended"]:
                    abort(409, "End the call before saving the reviewed intake.")
                requested_matter = payload.get("matter_id")
                if requested_matter is not None and str(requested_matter).strip() != room["matter_id"]:
                    abort(400, "Selected matter does not match this consultation room.")
                _, field_spec = INTAKE_PROFILES[room["profile"]]
                fields = payload.get("fields")
                if not isinstance(fields, dict):
                    abort(400, "Send the reviewed intake fields.")
                if any(not isinstance(fields.get(key), str) or len(fields[key]) > 250 for key in field_spec):
                    abort(400, "Review the values before saving.")
                raw_notes = payload.get("notes", "")
                if raw_notes is not None and not isinstance(raw_notes, str):
                    abort(400, "Review the lawyer notes before saving.")
                notes = (raw_notes or "").strip()
                if len(notes) > 2000:
                    abort(400, "Limit notes to 2,000 characters.")
                if not any(value.strip() for key, value in fields.items() if key in field_spec) and not notes:
                    abort(400, "Add a reviewed value or note.")
                checked = payload.get("checked")
                if checked is not None and (
                    not isinstance(checked, list) or any(not isinstance(key, str) for key in checked)
                ):
                    abort(400, "Send the checked fields as a list of field names.")
                checked = None if checked is None else {key for key in checked if key in field_spec}
                review_form = advance(review_state(room))["form"]
                content, metadata = _draft_report(room, review_form, fields, notes, reviewed=True, checked=checked)
                with store() as memory:
                    if memory.get_matter(room["matter_id"]) is None:
                        abort(409, "The matter could not save the intake.")
                    document_id = f"intake-{room_id}"
                    if any(upload["document_id"] == document_id for upload in room["uploads"]):
                        abort(409, "The matter could not save the intake.")
                    existing = memory.get_matter_document(document_id)
                    if existing is not None and existing["matter_id"] != room["matter_id"]:
                        abort(409, "The matter could not save the intake.")
                    if existing is None or existing["content"] != content:
                        result = memory.add_matter_document(
                            room["matter_id"], document_id=document_id,
                            title="Reviewed client intake", kind="draft", content=content,
                            metadata={"intake_room": room_id, **metadata},
                        )
                        if not result.get("document"):
                            abort(409, "The matter could not save the intake.")
                room["saved"] = document_id
            else:
                abort(400, "Unknown intake action.")
            notify_room(room)
            return jsonify(ok=True, saved=room["saved"]) if action == "save" else jsonify(ok=True)

    @app.post("/api/intake/rooms/<room_id>/copilot")
    def intake_copilot(room_id):
        payload = request.get_json(silent=True)
        query = payload.get("query") if isinstance(payload, dict) else None
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 1000:
            abort(400, "Enter a Copilot question of up to 1,000 characters.")
        query = query.strip()
        with lock:
            room = room_for(room_id, "lawyer")
            if agent is None:
                abort(503, "Configure an intake model to use Copilot.")
            if room["copilot_busy"]:
                abort(409, "Copilot is already answering a question in this room.")
            room["copilot_busy"] = True
            uploads = room["uploads"][:]
            consent_revision = room["consent_revision"]
            consented = all(room["caption_consent"].values())
            turns = room["turns"][:] if consented else []
            history = room["copilot"][-4:] if consented else []
            snapshot = {**review_state(room), "turns": room["turns"][:]}

        def copilot_events():
            try:
                yield {"type": "progress", "message": "Reading the intake draft"}
                docs = []
                source_map = {}
                with store() as memory:
                    for index, upload in enumerate(uploads, 1):
                        doc_id = upload["document_id"]
                        document = memory.get_matter_document(doc_id)
                        if not document or document["matter_id"] != room["matter_id"]:
                            continue
                        cached = room["file_text"].get(doc_id)
                        if cached is None or cached["version"] != document.get("updated_at"):
                            action = "Extracting text from" if upload["text_status"] == "needs_ocr" else "Reading"
                            yield {"type": "progress", "message": f"{action} {upload['filename']}"}
                            text, status = attachment_text(document) if attachment_text else (document["content"], "ready")
                            cached = {"text": text, "status": status, "version": document.get("updated_at")}
                            with lock:
                                room["file_text"][doc_id] = cached
                                notify_room(room)
                        elif cached["status"] != "unreadable":
                            yield {"type": "progress", "message": f"Using extracted text from {upload['filename']}"}
                        if cached["status"] == "unreadable":
                            yield {"type": "progress", "message": f"No readable text in {upload['filename']}"}
                        source_id = f"D{index}"
                        docs.append({
                            "id": source_id, "filename": upload["filename"],
                            "text": cached["text"][:6500], "status": cached["status"],
                            "excerpt_only": len(cached["text"]) > 6500,
                        })
                        source_map[source_id] = {"id": source_id, "label": upload["filename"], "document_id": doc_id}
                with lock:
                    window, prior = (turns, history) if consent_revision == room["consent_revision"] else ([], [])
                transcript = []
                for index, turn in enumerate(window, 1):
                    if index > len(window) - 24:
                        source_id = f"T{index}"
                        transcript.append({"id": source_id, "speaker": turn.get("speaker", "client"), "text": turn["text"]})
                        source_map[source_id] = {"id": source_id, "label": f"Transcript {index}", "turn": index}
                submitted = payload.get("fields")
                submitted = submitted if isinstance(submitted, dict) else {}
                fields = {}
                for key, field in advance(snapshot)["form"].items():
                    entered = submitted.get(key)
                    fields[field["label"]] = {
                        "status": field["status"],
                        "suggested": field["value"] if window else "",
                        "current": entered[:250] if isinstance(entered, str) else "",
                    }
                yield {"type": "progress", "message": f"Waiting for the model · {len(transcript)} transcript lines, {len(docs)} files"}
                if streaming:
                    answer = ""
                    with closing(agent.stream_answer(query, fields, transcript, docs, prior)) as chunks:
                        for chunk in chunks:
                            if not answer:
                                chunk = chunk.lstrip()
                                if not chunk:
                                    continue
                                yield {"type": "progress", "message": "Writing the answer"}
                            chunk = chunk[:6000 - len(answer)]
                            answer += chunk
                            yield {"type": "delta", "text": chunk}
                            if len(answer) >= 6000:
                                break
                    answer = answer.rstrip()
                    if not answer:
                        raise ValueError("The model returned an empty answer.")
                    ids = re.findall(r"\[([DT]\d+)\]", answer)
                else:
                    answer, ids = agent.ask(query, fields, transcript, docs, prior)
                sources = [
                    source_map[key] for key in dict.fromkeys(x for x in ids if isinstance(x, str)) if key in source_map
                ] if isinstance(ids, list) else []
                with lock:
                    room["copilot"] = (room["copilot"] + [{"question": query, "answer": answer}])[-4:]
                yield {"type": "result", "answer": answer, "sources": sources}
            except Exception as error:
                app.logger.warning("Intake Copilot request failed (%s)", type(error).__name__)
                yield {"type": "error", "message": "Copilot could not finish the answer. Check the proxy and try again."}

        streaming = request.accept_mimetypes.best == "application/x-ndjson"

        def release_copilot():
            with lock:
                room["copilot_busy"] = False

        if streaming:
            def stream():
                with closing(copilot_events()) as events:
                    for event in events:
                        yield json.dumps(event, ensure_ascii=False) + "\n"

            response = Response(stream(), mimetype="application/x-ndjson")
            response.headers["X-Accel-Buffering"] = "no"
            response.call_on_close(release_copilot)
            return response

        try:
            for event in copilot_events():
                if event["type"] == "result":
                    return jsonify(answer=event["answer"], sources=event["sources"])
                if event["type"] == "error":
                    abort(502, event["message"])
        finally:
            release_copilot()

    def send_stream_audio(room, role, pcm, rate, consent_revision, attempt):
        def still_current():
            return (not room["ended"] and room["expires"] > monotonic()
                    and room["consent_revision"] == consent_revision and room["call_attempt"] == attempt)

        def receive(text, final):
            with lock:
                if room["deepgram_streams"].get(role) is not stream or not still_current():
                    return
                if final:
                    room["caption_interim"].pop(role, None)
                    if text:
                        room["turns"].append({"speaker": role, "text": text, "caption": True, "received_at": time()})
                        queue_agent(room)
                elif text:
                    room["caption_interim"][role] = text
                notify_room(room)

        def disconnected():
            with lock:
                if room["deepgram_streams"].get(role) is not stream:
                    return
                room["deepgram_streams"].pop(role)
                room["caption_interim"].pop(role, None)
                if role in room["deepgram_finishing"] and room["closing_at"]:
                    room["deepgram_finishing"].discard(role)
                    mark_captions_finished(room, role)
                notify_room(room)

        with lock:
            stream = room["deepgram_streams"].get(role)
            old_stream = stream if stream and stream.rate != rate else None
            if old_stream:
                room["deepgram_streams"].pop(role)
                stream = None
        try:
            if old_stream:
                old_stream.close()
            if stream is None:
                stream = DeepgramStream(deepgram_key, rate, receive, disconnected)
                with lock:
                    open_stream = still_current()
                    if open_stream:
                        room["deepgram_streams"][role] = stream
                        stream.start()
                if not open_stream:
                    stream.close()
                    return
            stream.send(pcm)
        except Exception as error:
            app.logger.warning("Deepgram live captions unavailable (%s)", type(error).__name__)
            with lock:
                if stream is not None and room["deepgram_streams"].get(role) is stream:
                    room["deepgram_streams"].pop(role)
                    room["caption_interim"].pop(role, None)
                    notify_room(room)
            if stream:
                stream.close()
            abort(503, "Live transcription is reconnecting.")

    @app.post("/api/intake/client/<room_id>/caption")
    @app.post("/api/intake/rooms/<room_id>/caption")
    def caption_intake(room_id):
        role = "client" if request.path.startswith("/api/intake/client/") else "lawyer"
        streaming = request.args.get("stream") == "1"
        packet_id = request.args.get("packet", "") if streaming else ""
        if packet_id and not re.fullmatch(r"[a-f0-9-]{36}", packet_id):
            abort(400, "Invalid transcription packet ID.")
        with lock:
            room = room_for(room_id, role)
            if (room["ended"] or not all(room["caption_consent"].values()) or not room["answer"]
                    or role in room["caption_finished"] or role in room["deepgram_finishing"]):
                abort(409, "Live transcription is paused.")
            if streaming and not deepgram_key:
                abort(409, "Switching to local transcription.")
            if packet_id and room["caption_packet_ids"].get(role) == packet_id:
                return jsonify(ok=True)
            if role in room["caption_jobs"]:
                abort(429, "The previous audio segment is still processing.")
            room["caption_jobs"].add(role)
            consent_revision = room["consent_revision"]
            attempt = room["call_attempt"]
            if not streaming:
                pending = {"ready": False, "turn": None, "consent_revision": consent_revision, "received_at": time()}
                room["caption_pending"].append(pending)
        try:
            data = request.stream.read(1_550_001)
            if request.mimetype != "audio/wav" or not 44 < len(data) <= 1_550_000:
                abort(400, "Send a short WAV audio segment.")
            try:
                with wave.open(io.BytesIO(data), "rb") as audio:
                    rate, frames = audio.getframerate(), audio.getnframes()
                    if (audio.getnchannels() != 1 or audio.getsampwidth() != 2
                            or not 8000 <= rate <= 96000 or frames > 8 * rate):
                        abort(400, "Send mono audio of up to eight seconds.")
                    if streaming:
                        if not 0 < frames <= rate:
                            abort(400, "Send a streaming packet of up to one second.")
                        pcm = audio.readframes(frames)
                        if len(pcm) != frames * 2:
                            abort(400, "Send a complete audio packet.")
            except (wave.Error, EOFError):
                abort(400, "The audio segment could not be opened.")
            if streaming:
                send_stream_audio(room, role, pcm, rate, consent_revision, attempt)
                if packet_id:
                    with lock:
                        if consent_revision == room["consent_revision"] and attempt == room["call_attempt"]:
                            room["caption_packet_ids"][role] = packet_id
                return jsonify(ok=True)
            text = transcribe_audio(data, live=True)
            with lock:
                room = room_for(room_id, role)
                if (text and not room["ended"] and consent_revision == room["consent_revision"]
                        and attempt == room["call_attempt"]):
                    pending["turn"] = {
                        "speaker": role, "text": text, "caption": True, "received_at": pending["received_at"],
                    }
                    pending["overlap"] = request.args.get("overlap") == "1"
            return jsonify(ok=True)
        finally:
            with lock:
                room["caption_jobs"].discard(role)
                if not streaming:
                    pending["ready"] = True
                while room["caption_pending"] and room["caption_pending"][0]["ready"]:
                    segment = room["caption_pending"].popleft()
                    turn = segment["turn"]
                    if turn and segment["consent_revision"] == room["consent_revision"]:
                        if segment["overlap"]:
                            previous = next((line["text"] for line in reversed(room["turns"])
                                             if line.get("speaker") == turn["speaker"]), "")
                            turn["text"] = trim_caption_overlap(previous, turn["text"])
                        if turn["text"]:
                            room["turns"].append(turn)
                queue_agent(room)
                if not streaming:
                    notify_room(room)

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
        text = transcribe_audio(data)
        with lock:
            if room_for(room_id, "client")["ended"]:
                abort(409, "This call has ended.")
        return jsonify(text=text)

    def transcribe_audio(data, *, live=False):
        try:
            model = speech_model()
        except Exception as error:
            app.logger.warning("Local speech model unavailable (%s)", type(error).__name__)
            abort(503, "Local transcription is unavailable. Type or paste your answer in the statement box.")
        try:
            segments, _ = model.transcribe(
                io.BytesIO(data), language="en", beam_size=1 if live else 5, vad_filter=True,
                vad_parameters={"threshold": 0.35, "min_silence_duration_ms": 420, "speech_pad_ms": 400},
                condition_on_previous_text=False,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()
        except Exception as error:
            app.logger.warning("Intake audio could not be transcribed (%s)", type(error).__name__)
            abort(400, "We could not transcribe the recording. Type or paste your answer in the statement box.")


def trim_caption_overlap(previous, current):
    first = re.findall(r"\w+", previous.casefold())
    prefix = list(re.finditer(r"\w+", current, re.UNICODE))
    second = [word.group().casefold() for word in prefix]
    for length in range(min(5, len(first), len(second)), 0, -1):
        if first[-length:] == second[:length]:
            return current[prefix[length - 1].end():].lstrip(" ,.!?;:—-")
    return current
