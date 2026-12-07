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
        raise BadRequest('Expected a JSON object.')
    return data


def field(data, name, limit=10000, required=True):
    value = data.get(name, '')
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise BadRequest('Invalid ' + name.replace('_', ' ') + '.')
    return value.strip()


def matter(store, matter_id):
    if store.get_matter(matter_id) is None:
        raise NotFound('Matter not found.')


def source(store, matter_id, source_id):
    if not isinstance(source_id, str):
        raise BadRequest('Choose a source.')
    row = store.conn.execute('SELECT * FROM matter_documents WHERE id=? AND matter_id=?', (source_id,matter_id)).fetchone()
    if row is None:
        raise BadRequest('Source must belong to this matter.')
    return dict(row)


def records(store, matter_id, kind):
    return [dict(id=r['id'], **json.loads(r['payload']), created_at=r['created_at'], updated_at=r['updated_at']) for r in store.conn.execute('SELECT * FROM matter_review_records WHERE matter_id=? AND kind=? ORDER BY created_at,id', (matter_id,kind))]


def record(store, matter_id, kind, record_id):
    return next((r for r in records(store,matter_id,kind) if r['id']==record_id), None)


def save(store, matter_id, kind, data, record_id=None):
    timestamp = now()
    record_id = record_id or str(uuid4())
    store.conn.execute('INSERT INTO matter_review_records VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at', (record_id,matter_id,kind,json.dumps(data),timestamp,timestamp))
    store.commit()
    return record_id


def register_features(bp, store_factory):
    pass

    @bp.route('/api/matter-review/<matter_id>/evidence', methods=['GET','POST'])
    def evidence(matter_id):
        with store_factory() as store:
            matter(store,matter_id)
            if request.method=='POST':
                data=payload()
                claim=field(data,'claim',1000)
                relation=field(data,'relation',30)
                if relation not in {'supports','contradicts','missing','resolved'}:
                    raise BadRequest('Invalid evidence relationship.')
                source_id=data.get('document_id','')
                quote=field(data,'quote',10000,False)
                if relation in {'supports','contradicts'}:
                    doc=source(store,matter_id,source_id)
                    if not quote or quote not in doc['content']:
                        raise BadRequest('Quote must match the selected source text.')
                elif source_id:
                    source(store,matter_id,source_id)
                save(store,matter_id,'evidence',dict(claim=claim,relation=relation,document_id=source_id,quote=quote))
            return jsonify(items=records(store,matter_id,'evidence'),facts=[dict(r) for r in store.conn.execute('SELECT id,text,document_id,source_quote FROM matter_facts WHERE matter_id=?',(matter_id,))],documents=[dict(r) for r in store.conn.execute('SELECT id,title FROM matter_documents WHERE matter_id=?',(matter_id,))])
