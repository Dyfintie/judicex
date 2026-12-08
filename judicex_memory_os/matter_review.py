"""Matter review routes and persistent, source-linked chronology."""

from datetime import date, datetime, timezone
from uuid import uuid4
from flask import Blueprint, jsonify, render_template, request
from werkzeug.exceptions import BadRequest, NotFound
import json
from .review_productivity import journal, row_snapshot, register_productivity


def register_matter_review(app, store_factory):
    with store_factory() as store:
        store.conn.execute("""CREATE TABLE IF NOT EXISTS matter_events (
            id TEXT PRIMARY KEY, matter_id TEXT NOT NULL REFERENCES matters(id) ON DELETE CASCADE,
            event_date TEXT NOT NULL, title TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
            document_id TEXT REFERENCES matter_documents(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        store.conn.execute(
            "CREATE INDEX IF NOT EXISTS matter_events_order ON matter_events(matter_id, event_date, id)"
        )
        store.conn.execute(
            """CREATE TABLE IF NOT EXISTS matter_review_records (
            id TEXT PRIMARY KEY, matter_id TEXT NOT NULL REFERENCES matters(id) ON DELETE CASCADE,
            kind TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"""
        )
        store.conn.execute(
            "CREATE INDEX IF NOT EXISTS review_records_matter ON matter_review_records(matter_id,kind)"
        )
        store.commit()
    bp = Blueprint("matter_review", __name__)

    @bp.get("/matter-review")
    def page():
        return render_template("matter-review.html")

    @bp.route("/api/matter-review/<matter_id>/timeline", methods=["GET", "POST"])
    @bp.route(
        "/api/matter-review/<matter_id>/timeline/<event_id>",
        methods=["PATCH", "DELETE"],
    )
    def timeline(matter_id, event_id=None):
        with store_factory() as store:
            if store.get_matter(matter_id) is None:
                return jsonify(error="Matter not found."), 404
            if (
                event_id
                and not store.conn.execute(
                    "SELECT id FROM matter_events WHERE id=? AND matter_id=?",
                    (event_id, matter_id),
                ).fetchone()
            ):
                return jsonify(error="Event not found."), 404
            before = row_snapshot(store, "matter_events", event_id) if event_id else None
            if request.method == "DELETE":
                store.conn.execute(
                    "DELETE FROM matter_events WHERE id=? AND matter_id=?",
                    (event_id, matter_id),
                )
                journal(store, matter_id, "matter_events", event_id, before, "Delete timeline event")
                store.commit()
                return jsonify(status="deleted")
            if request.method in {"POST", "PATCH"}:
                payload = request.get_json(silent=True)
                if not isinstance(payload, dict):
                    return jsonify(error="Expected an event object."), 400
                try:
                    event_date = date.fromisoformat(
                        str(payload.get("event_date", ""))
                    ).isoformat()
                    title = str(payload.get("title", "")).strip()
                    notes = str(payload.get("notes", "")).strip()
                    if not title or len(title) > 200 or len(notes) > 10000:
                        raise ValueError("Invalid event text.")
                except ValueError:
                    return (
                        jsonify(
                            error="Enter a valid date and a title of 1–200 characters; notes may contain up to 10,000 characters."
                        ),
                        400,
                    )
                source = payload.get("document_id")
                if source == "":
                    source = None
                if source is not None and not isinstance(source, str):
                    return jsonify(error="Invalid source."), 400
                if (
                    source
                    and not store.conn.execute(
                        "SELECT id FROM matter_documents WHERE id=? AND matter_id=?",
                        (source, matter_id),
                    ).fetchone()
                ):
                    return (
                        jsonify(error="Choose a document belonging to this matter."),
                        400,
                    )
                now = datetime.now(timezone.utc).isoformat()
                if event_id:
                    store.conn.execute(
                        "UPDATE matter_events SET event_date=?,title=?,notes=?,document_id=?,updated_at=? WHERE id=? AND matter_id=?",
                        (event_date, title, notes, source, now, event_id, matter_id),
                    )
                else:
                    event_id = str(uuid4())
                    store.conn.execute(
                        "INSERT INTO matter_events VALUES (?,?,?,?,?,?,?,?)",
                        (
                            event_id,
                            matter_id,
                            event_date,
                            title,
                            notes,
                            source,
                            now,
                            now,
                        ),
                    )
                journal(store, matter_id, "matter_events", event_id, before, "Edit timeline event" if before else "Add timeline event")
                store.commit()
            events = [
                dict(row)
                for row in store.conn.execute(
                    "SELECT e.*, d.title AS source_title FROM matter_events e LEFT JOIN matter_documents d ON d.id=e.document_id WHERE e.matter_id=? ORDER BY e.event_date,e.id",
                    (matter_id,),
                )
            ]
            documents = [
                dict(row)
                for row in store.conn.execute(
                    "SELECT id,title FROM matter_documents WHERE matter_id=? ORDER BY title",
                    (matter_id,),
                )
            ]
            dates = [
                dict(row)
                for row in store.conn.execute(
                    "SELECT id,date_value,text,source_quote,document_id FROM matter_facts WHERE matter_id=? AND date_value<>'' ORDER BY date_value",
                    (matter_id,),
                )
            ]
            return jsonify(events=events, documents=documents, extracted_dates=dates)

    @bp.get("/api/matter-review/<matter_id>/sources/<document_id>")
    def source(matter_id, document_id):
        with store_factory() as store:
            row = store.conn.execute(
                "SELECT id,title,content FROM matter_documents WHERE id=? AND matter_id=?",
                (document_id, matter_id),
            ).fetchone()
            if row is None:
                return jsonify(error="Source not found."), 404
            return jsonify(dict(row))

    @bp.errorhandler(BadRequest)
    def bad_request(error):
        return jsonify(error=error.description), 400

    @bp.errorhandler(NotFound)
    def not_found(error):
        return jsonify(error=error.description), 404

    from .review_features import register_features

    register_features(bp, store_factory)
    register_productivity(bp, store_factory)
    app.register_blueprint(bp)
