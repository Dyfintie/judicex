"""Review feature registration; every record is scoped to one matter."""

import json
from datetime import datetime, timezone
from uuid import uuid4
from flask import jsonify, request
from werkzeug.exceptions import BadRequest, NotFound


def now():
    return datetime.now(timezone.utc).isoformat()


def payload():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise BadRequest("Expected a JSON object.")
    return data


def field(data, name, limit=10000, required=True):
    value = data.get(name, "")
    if (
        not isinstance(value, str)
        or len(value) > limit
        or (required and not value.strip())
    ):
        raise BadRequest("Invalid " + name.replace("_", " ") + ".")
    return value.strip()


def matter(store, matter_id):
    if store.get_matter(matter_id) is None:
        raise NotFound("Matter not found.")


def source(store, matter_id, source_id):
    if not isinstance(source_id, str):
        raise BadRequest("Choose a source.")
    row = store.conn.execute(
        "SELECT * FROM matter_documents WHERE id=? AND matter_id=?",
        (source_id, matter_id),
    ).fetchone()
    if row is None:
        raise BadRequest("Source must belong to this matter.")
    return dict(row)


def records(store, matter_id, kind):
    return [
        dict(
            id=r["id"],
            **json.loads(r["payload"]),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
        for r in store.conn.execute(
            "SELECT * FROM matter_review_records WHERE matter_id=? AND kind=? ORDER BY created_at,id",
            (matter_id, kind),
        )
    ]


def record(store, matter_id, kind, record_id):
    return next(
        (r for r in records(store, matter_id, kind) if r["id"] == record_id), None
    )


def save(store, matter_id, kind, data, record_id=None):
    timestamp = now()
    record_id = record_id or str(uuid4())
    store.conn.execute(
        "INSERT INTO matter_review_records VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at",
        (record_id, matter_id, kind, json.dumps(data), timestamp, timestamp),
    )
    store.commit()
    return record_id


def register_features(bp, store_factory):
    pass

    @bp.route("/api/matter-review/<matter_id>/evidence", methods=["GET", "POST"])
    def evidence(matter_id):
        with store_factory() as store:
            matter(store, matter_id)
            if request.method == "POST":
                data = payload()
                claim = field(data, "claim", 1000)
                relation = field(data, "relation", 30)
                if relation not in {"supports", "contradicts", "missing", "resolved"}:
                    raise BadRequest("Invalid evidence relationship.")
                source_id = data.get("document_id", "")
                quote = field(data, "quote", 10000, False)
                if relation in {"supports", "contradicts"}:
                    doc = source(store, matter_id, source_id)
                    if not quote or quote not in doc["content"]:
                        raise BadRequest("Quote must match the selected source text.")
                elif source_id:
                    source(store, matter_id, source_id)
                save(
                    store,
                    matter_id,
                    "evidence",
                    dict(
                        claim=claim,
                        relation=relation,
                        document_id=source_id,
                        quote=quote,
                    ),
                )
            return jsonify(
                items=records(store, matter_id, "evidence"),
                facts=[
                    dict(r)
                    for r in store.conn.execute(
                        "SELECT id,text,document_id,source_quote FROM matter_facts WHERE matter_id=?",
                        (matter_id,),
                    )
                ],
                documents=[
                    dict(r)
                    for r in store.conn.execute(
                        "SELECT id,title FROM matter_documents WHERE matter_id=?",
                        (matter_id,),
                    )
                ],
            )

    @bp.route("/api/matter-review/<matter_id>/citations", methods=["GET", "POST"])
    def citations(matter_id):
        with store_factory() as store:
            matter(store, matter_id)
            if request.method == "POST":
                data = payload()
                source_id = field(data, "source_id", 300)
                doc = store.conn.execute(
                    "SELECT id,title,content,source_ref FROM documents WHERE id=?",
                    (source_id,),
                ).fetchone()
                if doc is None:
                    raise BadRequest("Choose an imported legal source.")
                quote = field(data, "quote")
                rationale = field(data, "rationale")
                draft_id = field(data, "draft_id", 300, False)
                if quote not in doc["content"]:
                    raise BadRequest("Quote must match the legal source.")
                if (
                    draft_id
                    and not store.conn.execute(
                        "SELECT id FROM generated_artifacts WHERE id=? AND matter_id=?",
                        (draft_id, matter_id),
                    ).fetchone()
                ):
                    raise BadRequest("Draft must belong to this matter.")
                save(
                    store,
                    matter_id,
                    "citation",
                    dict(
                        source_id=source_id,
                        quote=quote,
                        rationale=rationale,
                        draft_id=draft_id,
                        source_title=doc["title"],
                        source_ref=doc["source_ref"],
                    ),
                )
            return jsonify(
                items=records(store, matter_id, "citation"),
                sources=[
                    dict(r)
                    for r in store.conn.execute(
                        "SELECT id,title FROM documents ORDER BY title LIMIT 200"
                    )
                ],
                drafts=store.list_generated_artifacts(matter_id=matter_id),
            )

    @bp.get("/api/matter-review/<matter_id>/legal-sources/<source_id>")
    def legal_source(matter_id, source_id):
        with store_factory() as store:
            matter(store, matter_id)
            row = store.conn.execute(
                "SELECT id,title,content,source_ref FROM documents WHERE id=?",
                (source_id,),
            ).fetchone()
            if row is None:
                raise NotFound("Legal source not found.")
            return jsonify(dict(row))

    @bp.route("/api/matter-review/<matter_id>/revisions", methods=["GET", "POST"])
    def revisions(matter_id):
        with store_factory() as store:
            matter(store, matter_id)
            if request.method == "POST":
                data = payload()
                draft_id = field(data, "draft_id", 300)
                draft = store.get_generated_artifact(draft_id)
                if not draft or draft["matter_id"] != matter_id:
                    raise BadRequest("Choose a draft in this matter.")
                content = field(data, "content", 100000)
                reviewer = field(data, "reviewer", 200)
                save(
                    store,
                    matter_id,
                    "revision",
                    dict(
                        draft_id=draft_id,
                        content=content,
                        original=draft["content"],
                        reviewer=reviewer,
                        status="pending",
                    ),
                )
            return jsonify(
                items=records(store, matter_id, "revision"),
                drafts=store.list_generated_artifacts(matter_id=matter_id),
            )

    @bp.post("/api/matter-review/<matter_id>/revisions/<revision_id>/decision")
    def decide_revision(matter_id, revision_id):
        with store_factory() as store:
            matter(store, matter_id)
            store.conn.execute("BEGIN IMMEDIATE")
            revision = record(store, matter_id, "revision", revision_id)
            if not revision:
                raise NotFound("Revision not found.")
            if revision["status"] != "pending":
                raise BadRequest("This revision already has a decision.")
            data = payload()
            decision = field(data, "decision", 20)
            reviewer = field(data, "reviewer", 200)
            if decision not in {"approved", "rejected"}:
                raise BadRequest("Choose approve or reject.")
            if decision == "approved":
                old_lines = revision["original"].split("\n")
                new_lines = revision["content"].split("\n")
                accepted = data.get(
                    "accepted_lines", list(range(max(len(old_lines), len(new_lines))))
                )
                if not isinstance(accepted, list) or any(
                    type(i) is not int
                    or i < 0
                    or i >= max(len(old_lines), len(new_lines))
                    for i in accepted
                ):
                    raise BadRequest("Invalid edit selection.")
                result = []
                for i in range(max(len(old_lines), len(new_lines))):
                    lines = new_lines if i in accepted else old_lines
                    if i < len(lines):
                        result.append(lines[i])
                revision["approved_content"] = "\n".join(result)
                revision["accepted_lines"] = accepted
            revision.update(status=decision, decision_by=reviewer, decided_at=now())
            for key in ["id", "created_at", "updated_at"]:
                revision.pop(key, None)
            save(store, matter_id, "revision", revision, revision_id)
            return jsonify(status=decision)

    @bp.get("/api/matter-review/<matter_id>/drafts/<draft_id>")
    def review_draft(matter_id, draft_id):
        with store_factory() as store:
            matter(store, matter_id)
            draft = store.get_generated_artifact(draft_id)
            if not draft or draft["matter_id"] != matter_id:
                raise NotFound("Draft not found.")
            return jsonify(draft)

    @bp.route("/api/matter-review/<matter_id>/changes", methods=["GET", "POST"])
    def changes(matter_id):
        import hashlib

        with store_factory() as store:
            matter(store, matter_id)
            if request.method == "POST":
                store.conn.execute("BEGIN IMMEDIATE")
            documents = [
                dict(r)
                for r in store.conn.execute(
                    "SELECT id,title,content FROM matter_documents WHERE matter_id=?",
                    (matter_id,),
                )
            ]
            facts = [
                dict(r)
                for r in store.conn.execute(
                    "SELECT id,text,source_quote,document_id FROM matter_facts WHERE matter_id=?",
                    (matter_id,),
                )
            ]
            current = {
                r["id"]: hashlib.sha256(
                    json.dumps(r, sort_keys=True).encode()
                ).hexdigest()
                for r in documents + facts
            }
            previous = records(store, matter_id, "checkpoint")
            baseline = previous[-1]["snapshot"] if previous else {}
            items = [
                dict(r, change="added" if r["id"] not in baseline else "updated")
                for r in documents + facts
                if current[r["id"]] != baseline.get(r["id"])
            ]
            # Only a snapshot actually shown by GET may be acknowledged.
            if request.method == "POST":
                data = payload()
                snapshot = data.get("snapshot")
                if not isinstance(snapshot, dict) or snapshot != current:
                    raise BadRequest(
                        "Matter changed since this brief loaded. Refresh before marking reviewed."
                    )
                save(
                    store,
                    matter_id,
                    "checkpoint",
                    dict(snapshot=current, reviewer=field(data, "reviewer", 200)),
                )
            for item in items:
                item.pop("content", None)
            return jsonify(
                items=items,
                removed=[key for key in baseline if key not in current],
                snapshot=current,
                last_reviewed=previous[-1]["created_at"] if previous else None,
            )

    @bp.route("/api/matter-review/<matter_id>/deadlines", methods=["GET", "POST"])
    def deadlines(matter_id):
        from datetime import date

        with store_factory() as store:
            matter(store, matter_id)
            if request.method == "POST":
                data = payload()
                reviewer = field(data, "reviewer", 200)
                if data.get("confirmed") is not True:
                    raise BadRequest("Lawyer confirmation is required.")
                fact = store.conn.execute(
                    "SELECT * FROM matter_facts WHERE id=? AND matter_id=?",
                    (field(data, "fact_id", 500), matter_id),
                ).fetchone()
                if not fact:
                    raise BadRequest("Choose a date from this matter.")
                try:
                    due = date.fromisoformat(field(data, "due_date", 10)).isoformat()
                except ValueError:
                    raise BadRequest("Enter a valid deadline date.")
                title = field(data, "title", 200)
                # A deterministic event ID makes repeated confirmation harmless.
                event_id = "deadline:" + fact["id"]
                timestamp = now()
                store.conn.execute(
                    "INSERT OR IGNORE INTO matter_events VALUES (?,?,?,?,?,?,?,?)",
                    (
                        event_id,
                        matter_id,
                        due,
                        title,
                        "Confirmed by "
                        + reviewer
                        + " at "
                        + timestamp
                        + "\nSource: "
                        + fact["source_quote"],
                        fact["document_id"],
                        timestamp,
                        timestamp,
                    ),
                )
                store.commit()
            confirmed = {
                r["id"].removeprefix("deadline:")
                for r in store.conn.execute(
                    "SELECT id FROM matter_events WHERE matter_id=? AND id LIKE 'deadline:%'",
                    (matter_id,),
                )
            }
            candidates = [
                dict(r)
                for r in store.conn.execute(
                    "SELECT id,date_value,text,source_quote,document_id FROM matter_facts WHERE matter_id=? AND (date_value<>'' OR fact_type='deadline')",
                    (matter_id,),
                )
            ]
            return jsonify(
                items=[dict(r, confirmed=r["id"] in confirmed) for r in candidates]
            )

    @bp.route("/api/matter-review/<matter_id>/followups", methods=["GET", "POST"])
    def followups(matter_id):
        with store_factory() as store:
            matter(store, matter_id)
            missing = [
                r
                for r in records(store, matter_id, "evidence")
                if r["relation"] == "missing"
            ]
            suggestion = (
                "Please provide the following information or documents:\n"
                + "\n".join("- " + r["claim"] for r in missing)
            )
            if request.method == "POST":
                data = payload()
                content = field(data, "content")
                reviewer = field(data, "reviewer", 200)
                if data.get("approved") is not True:
                    raise BadRequest(
                        "Review approval is required before saving the client message."
                    )
                save(
                    store,
                    matter_id,
                    "followup",
                    dict(
                        content=content,
                        reviewer=reviewer,
                        approved_at=now(),
                        missing_ids=[r["id"] for r in missing],
                    ),
                )
            return jsonify(
                suggestion=suggestion if missing else "",
                items=records(store, matter_id, "followup"),
            )

    @bp.get("/api/matter-review/<matter_id>/health")
    def health(matter_id):
        with store_factory() as store:
            matter(store, matter_id)
            evidence = records(store, matter_id, "evidence")
            resolved = {r["claim"] for r in evidence if r["relation"] == "resolved"}
            issues = []
            for e in evidence:
                if e.get("document_id"):
                    doc = store.conn.execute(
                        "SELECT content FROM matter_documents WHERE id=? AND matter_id=?",
                        (e["document_id"], matter_id),
                    ).fetchone()
                    if doc is None or (
                        e.get("quote") and e["quote"] not in doc["content"]
                    ):
                        issues.append(
                            dict(
                                kind="source changed or removed",
                                text=e["claim"],
                                source=e["document_id"] if doc else "",
                            )
                        )
                if e["claim"] in resolved:
                    continue
                if e["relation"] in {"missing", "contradicts"}:
                    issues.append(
                        dict(
                            kind=e["relation"], text=e["claim"], source=e["document_id"]
                        )
                    )
                if e["relation"] == "supports" and not e["quote"]:
                    issues.append(dict(kind="uncited claim", text=e["claim"]))
            supported = {e["claim"] for e in evidence if e["relation"] == "supports"}
            for claim in {e["claim"] for e in evidence} - supported - resolved:
                issues.append(dict(kind="claim without support", text=claim))
            for r in records(store, matter_id, "revision"):
                if r["status"] == "pending":
                    issues.append(dict(kind="pending draft review", text=r["draft_id"]))
            cited = {r["draft_id"] for r in records(store, matter_id, "citation")}
            for d in store.list_generated_artifacts(matter_id=matter_id):
                if d["id"] not in cited:
                    issues.append(
                        dict(kind="draft without reviewed citations", text=d["title"])
                    )
            m = store.get_matter(matter_id)
            for name in ["client_name", "summary"]:
                if not m.get(name):
                    issues.append(
                        dict(kind="missing matter field", text=name.replace("_", " "))
                    )
            count = store.conn.execute(
                "SELECT COUNT(*) FROM matter_documents WHERE matter_id=?", (matter_id,)
            ).fetchone()[0]
            if not count:
                issues.append(
                    dict(kind="missing documents", text="No source documents uploaded.")
                )
            return jsonify(
                issues=issues,
                documents=count,
                scope="Checks cover recorded claims, citations, revisions and matter fields. They do not establish legal completeness.",
            )

    @bp.route("/api/matter-review/<matter_id>/voice", methods=["GET", "POST"])
    def voice(matter_id):
        import io

        with store_factory() as store:
            matter(store, matter_id)
            if request.method == "POST":
                upload = request.files.get("audio")
                if upload is None:
                    raise BadRequest("Choose an audio recording.")
                audio = upload.read(20 * 1024 * 1024 + 1)
                if not audio or len(audio) > 20 * 1024 * 1024:
                    raise BadRequest("Audio must be between 1 byte and 20 MB.")
                from .intake import speech_model

                try:
                    model = speech_model()
                except Exception:
                    return (
                        jsonify(
                            error="Local Whisper model is unavailable. Install the intake dependencies and local model, or use a typed transcript."
                        ),
                        503,
                    )
                try:
                    chunks, _ = model.transcribe(
                        io.BytesIO(audio), language="en", vad_filter=True
                    )
                    segments = [
                        dict(
                            start=float(s.start), end=float(s.end), text=s.text.strip()
                        )
                        for s in chunks
                    ]
                except Exception:
                    raise BadRequest(
                        "The recording could not be decoded or transcribed."
                    )
                if not segments:
                    raise BadRequest("No speech found in the recording.")
                from pathlib import Path

                folder = Path(store.db_path).parent / "review_audio"
                folder.mkdir(exist_ok=True)
                audio_id = str(uuid4())
                path = folder / (audio_id + ".audio")
                path.write_bytes(audio)
                try:
                    voice_id = save(
                        store,
                        matter_id,
                        "voice",
                        dict(
                            title=(upload.filename or "Voice note")[:200],
                            segments=segments,
                            original_segments=segments,
                            audio_file=path.name,
                            audio_mimetype=(
                                upload.mimetype
                                if upload.mimetype.startswith("audio/")
                                else "application/octet-stream"
                            ),
                            reviewed=False,
                        ),
                    )
                except Exception:
                    path.unlink(missing_ok=True)
                    raise
                return jsonify(id=voice_id)
            items = records(store, matter_id, "voice")
            for item in items:
                item.pop("audio_file", None)
            return jsonify(items=items)

    @bp.post("/api/matter-review/<matter_id>/voice/typed")
    def typed_voice(matter_id):
        with store_factory() as store:
            matter(store, matter_id)
            data = payload()
            text = field(data, "text", 50000)
            return jsonify(
                id=save(
                    store,
                    matter_id,
                    "voice",
                    dict(
                        title=field(data, "title", 200),
                        segments=[dict(start=0, end=0, text=text)],
                        original_segments=[],
                        reviewed=False,
                        typed=True,
                    ),
                )
            )

    @bp.post("/api/matter-review/<matter_id>/voice/<voice_id>/review")
    def review_voice(matter_id, voice_id):
        with store_factory() as store:
            matter(store, matter_id)
            item = record(store, matter_id, "voice", voice_id)
            if not item:
                raise NotFound("Voice note not found.")
            data = payload()
            reviewer = field(data, "reviewer", 200)
            segments = data.get("segments")
            if not isinstance(segments, list) or len(segments) != len(item["segments"]):
                raise BadRequest("Keep the original segment boundaries.")
            corrected = []
            for original, changed in zip(item["segments"], segments):
                if not isinstance(changed, dict):
                    raise BadRequest("Invalid transcript segment.")
                corrected.append(
                    dict(
                        start=original["start"],
                        end=original["end"],
                        text=field(changed, "text", 10000),
                    )
                )
            content = "\n".join(
                (
                    "[%0.2f–%0.2f] " % (s["start"], s["end"])
                    if not item.get("typed")
                    else ""
                )
                + s["text"]
                for s in corrected
            )
            result = store.add_matter_document(
                matter_id,
                title=item["title"] + " — reviewed transcript",
                kind="transcript",
                content=content,
                metadata={
                    "voice_id": voice_id,
                    "segments": corrected,
                    "reviewer": reviewer,
                    "typed": item.get("typed", False),
                },
            )
            if not item.get("typed"):
                for fact in result["facts"]:
                    quote = (fact.get("source_quote") or "").strip()
                    segment = next(
                        (
                            s
                            for s in corrected
                            if quote and (quote in s["text"] or s["text"] in quote)
                        ),
                        None,
                    )
                    if segment:
                        metadata = dict(
                            fact.get("metadata") or {},
                            voice_id=voice_id,
                            start=segment["start"],
                            end=segment["end"],
                        )
                        store.conn.execute(
                            "UPDATE matter_facts SET metadata_json=? WHERE id=? AND matter_id=?",
                            (json.dumps(metadata), fact["id"], matter_id),
                        )
                store.commit()
            item.update(
                segments=corrected,
                reviewed=True,
                reviewer=reviewer,
                document_id=result["document"]["id"],
            )
            for key in ["id", "created_at", "updated_at"]:
                item.pop(key, None)
            save(store, matter_id, "voice", item, voice_id)
            return jsonify(document_id=result["document"]["id"], facts=result["facts"])

    @bp.get("/api/matter-review/<matter_id>/voice/<voice_id>/audio")
    def voice_audio(matter_id, voice_id):
        from flask import send_file
        from pathlib import Path

        with store_factory() as store:
            matter(store, matter_id)
            item = record(store, matter_id, "voice", voice_id)
            if not item or not item.get("audio_file"):
                raise NotFound("Audio not available.")
            return send_file(
                Path(store.db_path).resolve().parent
                / "review_audio"
                / item["audio_file"],
                mimetype=item.get("audio_mimetype", "application/octet-stream"),
                conditional=True,
            )

    @bp.post("/api/matter-review/demo")
    def demo():
        data = payload()
        if data.get("fictional") is not True:
            raise BadRequest("Confirm fictional demo creation.")
        with store_factory() as store:
            store.conn.execute(
                "INSERT OR IGNORE INTO documents(id,title,kind,area,source_type,source_ref,content,metadata_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    "review-demo-source",
                    "DEMO · Fictional payment guidance (not legal authority)",
                    "demo",
                    "demo",
                    "fictional",
                    "demo://fictional-payment-guidance",
                    "This fictional guidance is for demonstrations only. A payment reminder should identify the invoice and request evidence of any disputed payment.",
                    json.dumps({"fictional": True}),
                    now(),
                ),
            )
            store.commit()
            matter_id = "demo:" + str(uuid4())
            store.create_matter(
                "DEMO · Northstar unpaid invoice",
                client_name="Fictional Northstar Studio",
                summary="Fictional invoice dispute for team rehearsal. No real client data.",
                matter_id=matter_id,
                metadata={"fictional": True},
            )
            invoice = store.add_matter_document(
                matter_id,
                title="DEMO invoice 1042",
                kind="invoice",
                content="FICTIONAL DEMO ONLY. Invoice 1042 issued on 2026-11-01. Northstar Studio billed Example Retail EUR 2400. Payment due on 2026-12-01. No payment has been received.",
            )["document"]
            email = store.add_matter_document(
                matter_id,
                title="DEMO client email",
                kind="email",
                content="FICTIONAL DEMO ONLY. Email dated 2026-12-02. The client says: We paid EUR 1200 on 2026-11-28. Please check your records.",
            )["document"]
            store.create_generated_artifact(
                title="DEMO payment reminder",
                matter_id=matter_id,
                format="txt",
                content="Dear Example Retail,\nOur records show invoice 1042 for EUR 2400 remains unpaid.\nPlease provide payment confirmation.\nFictional draft for review only.",
            )
            save(
                store,
                matter_id,
                "evidence",
                dict(
                    claim="Invoice 1042 remains unpaid",
                    relation="supports",
                    document_id=invoice["id"],
                    quote="No payment has been received.",
                ),
            )
            save(
                store,
                matter_id,
                "evidence",
                dict(
                    claim="Invoice 1042 remains unpaid",
                    relation="contradicts",
                    document_id=email["id"],
                    quote="We paid EUR 1200 on 2026-11-28.",
                ),
            )
            save(
                store,
                matter_id,
                "evidence",
                dict(
                    claim="Bank receipt for the claimed EUR 1200 payment",
                    relation="missing",
                    document_id="",
                    quote="",
                ),
            )
            save(
                store,
                matter_id,
                "voice",
                dict(
                    title="DEMO typed client statement",
                    typed=True,
                    segments=[
                        dict(
                            start=0,
                            end=0,
                            text="The invoice was due on 2026-12-01. Please request the bank receipt.",
                        )
                    ],
                    original_segments=[],
                    reviewed=False,
                ),
            )
            if data.get("showcase") is True:
                from .showcase import populate_showcase
                populate_showcase(store, matter_id, invoice, email)
            return jsonify(matter_id=matter_id, title=store.get_matter(matter_id)["title"])

    @bp.get("/api/matter-review/<matter_id>/revisions/<revision_id>/download")
    def download_revision(matter_id, revision_id):
        from flask import Response

        with store_factory() as store:
            matter(store, matter_id)
            item = record(store, matter_id, "revision", revision_id)
            if not item or item["status"] != "approved":
                raise NotFound("Approved revision not found.")
            return Response(
                item["approved_content"],
                mimetype="text/plain",
                headers={
                    "Content-Disposition": 'attachment; filename="approved-draft.txt"'
                },
            )
