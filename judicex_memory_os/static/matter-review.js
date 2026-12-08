(() => {
    const el = id => document.getElementById(id);
    let editing = null,
        generation = 0;
    const text = (tag, value) => {
        const node = document.createElement(tag);
        node.textContent = value;
        return node;
    };
    async function api(url, options = {}) {
        const response = await fetch(url, {
            ...options,
            headers: {
                'Content-Type': 'application/json'
            }
        });
        const body = await response.json();
        if (!response.ok) throw Error(body.error || 'Request failed');
        if (options.method && options.method !== 'GET' && url.includes('/timeline')) {
            window.dispatchEvent(new Event('review-saved'));
        }
        return body;
    }
    const endpoint = () => '/api/matter-review/' + encodeURIComponent(el('matter').value) + '/timeline';

    function clear() {
        editing = null;
        el('eventForm').reset();
        el('formTitle').textContent = 'Add event';
    }
    async function load() {
        const version = ++generation;
        el('eventForm').hidden = false;
        clear();
        el('status').textContent = 'Loading…';
        try {
            const data = await api(endpoint());
            if (version !== generation) return;
            el('source').replaceChildren(new Option('No document source', ''));
            data.documents.forEach(doc => el('source').add(new Option(doc.title, doc.id)));
            el('events').replaceChildren();
            el('dates').replaceChildren();
            for (const event of data.events) {
                const row = document.createElement('article');
                row.append(text('h3', event.event_date + ' · ' + event.title), text('p', event.notes));
                if (event.document_id) {
                    const link = text('a', event.source_title);
                    link.href = '#';
                    link.onclick = e => {
                        e.preventDefault();
                        window.reviewSource(event.document_id);
                    };
                    row.append(link);
                }
                const edit = text('button', 'Edit');
                edit.onclick = () => {
                    editing = event.id;
                    el('date').value = event.event_date;
                    el('title').value = event.title;
                    el('notes').value = event.notes;
                    el('source').value = event.document_id || '';
                    el('formTitle').textContent = 'Edit event';
                    el('date').focus();
                };
                row.append(edit);
                const remove = text('button', 'Delete');
                remove.onclick = async () => {
                    if (!confirm('Delete this timeline event?')) return;
                    try {
                        await api(endpoint() + '/' + event.id, {
                            method: 'DELETE'
                        });
                        await load();
                    } catch (e) {
                        el('status').textContent = e.message;
                    }
                };
                row.append(remove);
                el('events').append(row);
            }
            if (!data.events.length) el('events').append(text('p', 'No timeline events yet.'));
            for (const fact of data.extracted_dates) {
                const row = document.createElement('article');
                row.append(text('h3', fact.date_value), text('p', fact.source_quote || fact.text));
                const add = text('button', 'Review as event');
                add.onclick = () => {
                    clear();
                    el('date').value = fact.date_value;
                    el('title').value = fact.text.slice(0, 200);
                    el('source').value = fact.document_id;
                    el('notes').value = fact.source_quote;
                    el('date').focus();
                };
                row.append(add);
                el('dates').append(row);
            }
            el('status').textContent = '';
        } catch (e) {
            if (version === generation) el('status').textContent = e.message;
        }
    }
    window.addEventListener('refresh-timeline', () => {
        if (el('matter').value) load();
    });
    el('cancel').onclick = clear;
    el('matter').onchange = () => {
        load();
        window.dispatchEvent(new Event('matterchange'));
    };
    el('eventForm').onsubmit = async event => {
        event.preventDefault();
        const button = event.submitter;
        button.disabled = true;
        try {
            await api(endpoint() + (editing ? '/' + editing : ''), {
                method: editing ? 'PATCH' : 'POST',
                body: JSON.stringify({
                    event_date: el('date').value,
                    title: el('title').value,
                    notes: el('notes').value,
                    document_id: el('source').value
                })
            });
            await load();
        } catch (e) {
            el('status').textContent = e.message;
        } finally {
            button.disabled = false;
        }
    };
    function awaitReady() {
        load();
        window.dispatchEvent(new Event('review-ready'));
        const query = new URLSearchParams(location.search);
        const tab = query.get('tab');
        if (tab && document.querySelector(`[data-key="${CSS.escape(tab)}"]`)) window.ReviewUI.show(tab);
        if (query.get('source')) window.reviewSource(query.get('source'));
    }
    api('/api/state').then(data => {
        data.matters.forEach(m => el('matter').add(new Option(m.title, m.id)));
        if (data.matters.length) {
            let requested = new URLSearchParams(location.search).get('matter');
            if (!requested) { try { requested = localStorage.getItem('judicex.activeMatter'); } catch (_) {} }
            if (data.matters.some(m => m.id === requested)) el('matter').value = requested;
            awaitReady();
        }
        else {
            el('eventForm').hidden = true;
            el('status').textContent = 'Create a matter in the workspace first.';
            const tab = new URLSearchParams(location.search).get('tab');
            if (['demo', 'showcase'].includes(tab)) window.ReviewUI.show(tab);
        }
    }).catch(e => el('status').textContent = e.message);
})();
