"""Local workspace productivity tools; operations remain matter-scoped."""

import json
from uuid import uuid4
from flask import jsonify, request, render_template
from werkzeug.exceptions import BadRequest, Conflict, NotFound
from .review_features import matter, source, field, payload, records, record, now


def row_snapshot(store, table, key):
    row = store.conn.execute(f"SELECT * FROM {table} WHERE id=?", (key,)).fetchone()
    return dict(row) if row else None


def journal(store, matter_id, table, key, before, label):
    after = row_snapshot(store, table, key)
    if before == after:
        return
    store.conn.execute(
        "INSERT INTO review_undo VALUES (?,?,?,?,?,?,?,?,0)",
        (
            str(uuid4()),
            matter_id,
            table,
            key,
            json.dumps(before, sort_keys=True),
            json.dumps(after, sort_keys=True),
            label,
            now(),
        ),
    )


def inbox_items(store, matter_id=None):
    items = []
    rows = store.conn.execute(
        "SELECT id,title FROM matters" + (" WHERE id=?" if matter_id else ""),
        (matter_id,) if matter_id else (),
    ).fetchall()
    for m in rows:

        def add(kind, text, tab, key):
            items.append(
                dict(
                    matter_id=m["id"],
                    matter_title=m["title"],
                    kind=kind,
                    text=text,
                    tab=tab,
                    id=key,
                )
            )

        for r in records(store, m["id"], "revision"):
            if r["status"] == "pending":
                add(
                    "Draft approval",
                    "Review draft proposed by " + r["reviewer"],
                    "drafts",
                    r["id"],
                )
        evidence = records(store, m["id"], "evidence")
        resolved = {e["claim"] for e in evidence if e["relation"] == "resolved"}
        for e in evidence:
            if (
                e["relation"] in {"missing", "contradicts"}
                and e["claim"] not in resolved
            ):
                add(
                    (
                        "Missing evidence"
                        if e["relation"] == "missing"
                        else "Conflicting evidence"
                    ),
                    e["claim"],
                    "evidence",
                    e["id"],
                )
        dates = store.conn.execute(
            "SELECT id,date_value,text FROM matter_facts WHERE matter_id=? AND (date_value<>'' OR fact_type='deadline')",
            (m["id"],),
        ).fetchall()
        for d in dates:
            if not store.conn.execute(
                "SELECT id FROM matter_events WHERE matter_id=? AND id=?",
                (m["id"], "deadline:" + d["id"]),
            ).fetchone():
                add(
                    "Unconfirmed date",
                    d["date_value"] + " · " + d["text"],
                    "deadlines",
                    d["id"],
                )
    return items


def register_productivity(bp, store_factory):
    with store_factory() as store:
        store.conn.execute(
            """CREATE TABLE IF NOT EXISTS review_undo (
          id TEXT PRIMARY KEY, matter_id TEXT NOT NULL REFERENCES matters(id) ON DELETE CASCADE,
          table_name TEXT NOT NULL, entity_id TEXT NOT NULL, before_json TEXT NOT NULL,
          after_json TEXT NOT NULL, label TEXT NOT NULL, created_at TEXT NOT NULL, consumed INTEGER NOT NULL)"""
        )
        store.commit()

    @bp.get("/api/review-undo")
    def undo_list():
        with store_factory() as store:
            rows = store.conn.execute(
                "SELECT id,matter_id,label,created_at FROM review_undo WHERE consumed=0 ORDER BY created_at DESC LIMIT 20"
            ).fetchall()
            return jsonify(items=[dict(r) for r in rows])

    @bp.post("/api/review-undo/<undo_id>")
    def undo(undo_id):
        with store_factory() as store:
            store.conn.execute("BEGIN IMMEDIATE")
            action = store.conn.execute(
                "SELECT * FROM review_undo WHERE id=? AND consumed=0", (undo_id,)
            ).fetchone()
            if not action:
                raise NotFound("Undo action not available.")
            matter(store, action["matter_id"])
            table = action["table_name"]
            if table not in {"matter_events", "matter_review_records"}:
                raise BadRequest("Unsupported undo action.")
            before, after = json.loads(action["before_json"]), json.loads(
                action["after_json"]
            )
            current = row_snapshot(store, table, action["entity_id"])
            if current != after:
                raise Conflict(
                    "This item changed again. Undo the newer action first, or review the current item."
                )
            if before and table == "matter_events" and before.get("document_id"):
                source(store, action["matter_id"], before["document_id"])
            if before:
                columns = list(before)
                store.conn.execute(
                    f"INSERT OR REPLACE INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                    tuple(before[c] for c in columns),
                )
            else:
                store.conn.execute(
                    f"DELETE FROM {table} WHERE id=? AND matter_id=?",
                    (action["entity_id"], action["matter_id"]),
                )
            store.conn.execute(
                "UPDATE review_undo SET consumed=1 WHERE id=?", (undo_id,)
            )
            store.commit()
            return jsonify(status="restored", matter_id=action["matter_id"])

    @bp.errorhandler(Conflict)
    def conflict(error):
        return jsonify(error=error.description), 409

    @bp.route("/api/matter-review/<matter_id>/notebook", methods=["GET", "POST"])
    @bp.route(
        "/api/matter-review/<matter_id>/notebook/<note_id>", methods=["PATCH", "DELETE"]
    )
    def notebook(matter_id, note_id=None):
        with store_factory() as store:
            matter(store, matter_id)
            if request.method != "GET":
                store.conn.execute("BEGIN IMMEDIATE")
                previous = (
                    record(store, matter_id, "note", note_id) if note_id else None
                )
                if note_id and not previous:
                    raise NotFound("Note not found.")
                key = note_id or str(uuid4())
                before = row_snapshot(store, "matter_review_records", key)
                if request.method == "DELETE":
                    store.conn.execute(
                        "DELETE FROM matter_review_records WHERE id=? AND matter_id=?",
                        (key, matter_id),
                    )
                else:
                    data = payload()
                    title = field(data, "title", 200)
                    content = field(data, "content", 20000)
                    doc_id = field(data, "document_id", 300, False)
                    quote = field(data, "quote", 10000, False)
                    if quote and not doc_id:
                        raise BadRequest("Choose a source for this excerpt.")
                    if doc_id:
                        doc = source(store, matter_id, doc_id)
                        if quote and quote not in doc["content"]:
                            raise BadRequest("Excerpt must match the source.")
                    value = dict(
                        title=title,
                        content=content,
                        document_id=doc_id,
                        quote=quote,
                        pinned=data.get("pinned") is True,
                        archived=data.get("archived") is True,
                    )
                    timestamp = now()
                    store.conn.execute(
                        "INSERT INTO matter_review_records VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at",
                        (
                            key,
                            matter_id,
                            "note",
                            json.dumps(value),
                            timestamp,
                            timestamp,
                        ),
                    )
                journal(
                    store,
                    matter_id,
                    "matter_review_records",
                    key,
                    before,
                    (
                        "Delete note"
                        if request.method == "DELETE"
                        else "Edit or archive note" if previous else "Add note"
                    ),
                )
                store.commit()
            return jsonify(items=records(store, matter_id, "note"))

    @bp.post("/api/matter-review/<matter_id>/compare")
    def compare_documents(matter_id):
        import difflib
        import re

        with store_factory() as store:
            matter(store, matter_id)
            data = payload()
            left = source(store, matter_id, field(data, "left", 300))
            right = source(store, matter_id, field(data, "right", 300))
            if left["id"] == right["id"]:
                raise BadRequest("Choose two different documents.")
            if max(len(left["content"]), len(right["content"])) > 100000:
                raise BadRequest(
                    "Comparison supports documents up to 100,000 characters each."
                )
            # Compare lines first, then word-level changes inside replaced blocks.
            a, b = left["content"].splitlines(), right["content"].splitlines()
            blocks = []
            for tag, i, j, k, l in difflib.SequenceMatcher(
                None, a, b, autojunk=False
            ).get_opcodes():
                old, new = "\n".join(a[i:j]), "\n".join(b[k:l])
                tokens = []
                if tag == "replace":
                    x, y = re.findall(r"\s+|[^\s]+", old), re.findall(
                        r"\s+|[^\s]+", new
                    )
                    for change, ai, aj, bi, bj in difflib.SequenceMatcher(
                        None, x, y
                    ).get_opcodes():
                        tokens.append(
                            dict(
                                kind=change,
                                old="".join(x[ai:aj]),
                                new="".join(y[bi:bj]),
                            )
                        )
                blocks.append(dict(kind=tag, old=old, new=new, tokens=tokens))
            return jsonify(left=left["title"], right=right["title"], blocks=blocks)

    @bp.get("/api/review-inbox")
    def review_inbox():
        mid = request.args.get("matter")
        with store_factory() as store:
            if mid:
                matter(store, mid)
            return jsonify(items=inbox_items(store, mid))

    @bp.get("/workspace-home")
    def workspace_home():
        return render_template("workspace-home.html")

    @bp.get("/api/workspace-home")
    def workspace_home_data():
        with store_factory() as store:
            matters = [
                dict(r)
                for r in store.conn.execute(
                    "SELECT id,title,client_name,summary FROM matters ORDER BY updated_at DESC"
                )
            ]
            pending = inbox_items(store)
            drafts = [
                dict(r)
                for r in store.conn.execute(
                    "SELECT id,matter_id,title,created_at FROM generated_artifacts WHERE matter_id IS NOT NULL ORDER BY created_at DESC LIMIT 50"
                )
            ]
            for draft in drafts:
                decisions = [
                    r
                    for r in records(store, draft["matter_id"], "revision")
                    if r.get("draft_id") == draft["id"]
                ]
                draft["review_status"] = (
                    "pending"
                    if any(r["status"] == "pending" for r in decisions)
                    else (
                        "approved"
                        if any(r["status"] == "approved" for r in decisions)
                        else "not reviewed"
                    )
                )
            return jsonify(matters=matters, pending=pending, drafts=drafts)

    @bp.get("/matter-review/<matter_id>/brief")
    def case_brief(matter_id):
        with store_factory() as store:
            matter(store, matter_id)
            events = [
                dict(r)
                for r in store.conn.execute(
                    "SELECT * FROM matter_events WHERE matter_id=? ORDER BY event_date,id",
                    (matter_id,),
                )
            ]
            documents = [
                dict(r)
                for r in store.conn.execute(
                    "SELECT id,title FROM matter_documents WHERE matter_id=?",
                    (matter_id,),
                )
            ]
            approved = [
                r
                for r in records(store, matter_id, "revision")
                if r["status"] == "approved"
            ]
            return render_template(
                "case-brief.html",
                matter=store.get_matter(matter_id),
                events=events,
                documents=documents,
                evidence=records(store, matter_id, "evidence"),
                citations=records(store, matter_id, "citation"),
                issues=inbox_items(store, matter_id),
                approved=approved,
                exported_at=now(),
            )

    @bp.get("/api/matter-review/<matter_id>/profile")
    def showcase_profile(matter_id):
        with store_factory() as store:
            matter(store, matter_id)
            profiles = records(store, matter_id, "profile")
            return jsonify(profile=profiles[0] if profiles else None)
