(() => {
    const $ = id => document.getElementById(id);
    const node = (tag, value) => {
        const e = document.createElement(tag);
        e.textContent = value;
        return e;
    };
    const api = async (path, body, method) => {
        const r = await fetch(path, {
            method: method || (body ? 'POST' : 'GET'),
            headers: {
                'Content-Type': 'application/json'
            },
            ...(body ? {
                body: JSON.stringify(body)
            } : {})
        });
        const d = await r.json();
        if (!r.ok) throw Error(d.error || 'Request failed');
        if ((body || method === 'DELETE') && path.includes('/notebook')) {
            window.dispatchEvent(new Event('review-saved'));
        }
        return d;
    };
    const url = path => '/api/matter-review/' + encodeURIComponent($('matter').value) + '/' + path;
    const button = (label, fn) => {
        const b = node('button', label);
        b.type = 'button';
        b.onclick = async () => {
            b.disabled = true;
            try {
                await fn();
            } catch (e) {
                $('status').textContent = e.message;
            } finally {
                b.disabled = false;
            }
        };
        return b;
    };
    const form = (fields, submit, label = 'Save') => {
        const f = document.createElement('form');
        for (const [key, title, type = 'text', value = ''] of fields) {
            const l = node('label', title);
            const i = document.createElement(type === 'textarea' ? 'textarea' : 'input');
            if (type !== 'textarea') i.type = type;
            i.name = key;
            i.value = value;
            i.required = true;
            l.append(i);
            f.append(l);
        }
        const b = node('button', label);
        f.append(b);
        f.onsubmit = async e => {
            e.preventDefault();
            b.disabled = true;
            try {
                await submit(Object.fromEntries(new FormData(f)));
            } catch (err) {
                $('status').textContent = err.message;
            } finally {
                b.disabled = false;
            }
        };
        return f;
    };
    let active = 'timeline',
        version = 0;
    const tabs = {};
    const show = async key => {
        active = key;
        const locationState = new URL(location.href);
        locationState.searchParams.set('tab', key);
        if ($('matter').value) locationState.searchParams.set('matter', $('matter').value);
        history.replaceState(null, '', locationState);

        window.dispatchEvent(new CustomEvent("review-tab", {detail:key}));
        const v = ++version;
        $('status').textContent = '';
        $('timelineView').hidden = key !== 'timeline';
        $('featureView').hidden = key === 'timeline';
        for (const b of $('reviewNav').children) b.setAttribute('aria-pressed', String(b.dataset.key === key));
        if (key === 'timeline') {
            window.dispatchEvent(new Event('refresh-timeline'));
            return;
        }
        if (!$('matter').value && !['demo','showcase'].includes(key)) {
            $('featureView').replaceChildren(node('p', 'Select a matter or create a fictional demo first.'));
            return;
        }
        const panel = document.createElement('div');
        $('featureView').replaceChildren(node('p', 'Loading…'));
        try {
            await tabs[key](panel);
            if (v === version) $('featureView').replaceChildren(panel);
        } catch (e) {
            if (v === version) {
                $('featureView').replaceChildren();
                $('status').textContent = e.message;
            }
        }
    };
    const picker = (f, key, items, optional = false) => {
        const old = f.elements[key];
        const select = document.createElement('select');
        select.name = key;
        select.required = !optional;
        select.add(new Option(optional ? 'Unassigned' : 'Choose…', ''));
        for (const item of items) select.add(new Option(item.title || item.label || item.id, item.id));
        old.replaceWith(select);
    };
    const tab = (key, label, render) => {
        tabs[key] = render;
        const b = button(label, () => show(key));
        b.dataset.key = key;
        b.setAttribute('aria-pressed', String(key === 'timeline'));
        $('reviewNav').append(b);
    };
    tab('timeline', 'Timeline', () => {});
    window.reviewSource = async id => {
        try {
            const d = await api(url('sources/' + encodeURIComponent(id)));
            $('sourceTitle').textContent = d.title;
            $('sourceText').textContent = d.content;
            $('sourceDialog').showModal();
        } catch (e) {
            $('status').textContent = e.message;
        }
    };
    $('closeSource').onclick = () => $('sourceDialog').close();
    window.addEventListener('matterchange', () => show(active));
    window.ReviewUI = {
        $,
        node,
        api,
        url,
        button,
        form,
        tab,
        show,
        picker
    };
})();
(() => {
    const {
        node,
        api,
        url,
        button,
        form,
        tab,
        show
    } = window.ReviewUI;
    tab('evidence', 'Evidence map', async p => {
        const d = await api(url('evidence'));
        p.append(node('h2', 'Claims and evidence'), node('p', 'Link a claim to exact source text. Record missing evidence separately.'));
        const f = form([
            ['claim', 'Claim'],
            ['relation', 'Relationship'],
            ['document_id', 'Source document'],
            ['quote', 'Exact source passage', 'textarea']
        ], async data => {
            await api(url('evidence'), data);
            await show('evidence');
        });
        window.ReviewUI.picker(f, 'document_id', d.documents, true);
        window.ReviewUI.picker(f, 'relation', ['supports', 'contradicts', 'missing', 'resolved'].map(id => ({
            id,
            title: id
        })));
        f.elements.quote.required = false;
        p.append(f);
        const grid = node('div', '');
        grid.className = 'review-grid';
        for (const item of d.items) {
            const row = node('article', '');
            row.append(node('h3', item.claim), node('p', item.relation), node('blockquote', item.quote));
            if (item.document_id) row.append(button('Open source', () => window.reviewSource(item.document_id)));
            grid.append(row);
        }
        p.append(grid, node('h3', 'Available sources'));
        for (const doc of d.documents) p.append(button(doc.title, () => window.reviewSource(doc.id)));
        p.append(node('h3', 'Extracted facts'));
        for (const fact of d.facts) {
            const row = node('article', '');
            row.append(node('p', fact.text), button('View source', () => window.reviewSource(fact.document_id)));
            p.append(row);
        }
    });
})();
(() => {
    const {
        $,
        node,
        api,
        url,
        button,
        form,
        tab,
        show
    } = window.ReviewUI;
    tab('citations', 'Citation explorer', async p => {
        const d = await api(url('citations'));
        p.append(node('h2', 'Citation explorer'));
        const f = form([
            ['source_id', 'Imported legal source'],
            ['draft_id', 'Draft (optional)'],
            ['quote', 'Exact quoted passage', 'textarea'],
            ['rationale', 'How this supports the draft', 'textarea']
        ], async data => {
            await api(url('citations'), data);
            await show('citations');
        });
        window.ReviewUI.picker(f, 'source_id', d.sources);
        window.ReviewUI.picker(f, 'draft_id', d.drafts, true);
        p.append(f);
        for (const c of d.items) {
            const row = node('article', '');
            row.append(node('h3', c.source_title), node('blockquote', c.quote), node('p', c.rationale), node('p', 'Draft: ' + (c.draft_id || 'Unassigned')), button('Read legal source', async () => {
                const s = await api(url('legal-sources/' + encodeURIComponent(c.source_id)));
                $('sourceTitle').textContent = s.title;
                $('sourceText').textContent = s.content;
                $('sourceDialog').showModal();
            }));
            p.append(row);
        }
        p.append(node('h3', 'Imported legal sources'));
        for (const s of d.sources) p.append(button(s.title, async () => {
            f.elements.source_id.value = s.id;
            const doc = await api(url('legal-sources/' + encodeURIComponent(s.id)));
            $('sourceTitle').textContent = doc.title;
            $('sourceText').textContent = doc.content;
            $('sourceDialog').showModal();
        }));
        if (!d.sources.length) p.append(node('p', 'Import legal sources in Settings to add citations.'));
        p.append(node('h3', 'Matter drafts'));
        for (const draft of d.drafts) p.append(node('p', draft.title));
    });
})();
(() => {
    const {
        node,
        api,
        url,
        button,
        form,
        tab,
        show
    } = window.ReviewUI;
    tab('drafts', 'Draft review', async p => {
        const d = await api(url('revisions'));
        p.append(node('h2', 'Draft revisions and approval'), node('p', 'Reviewer names are recorded as entered; they are not verified user identities. Approved revisions are retained separately from the original.'));
        const f = form([
            ['draft_id', 'Draft'],
            ['reviewer', 'Prepared by'],
            ['content', 'Proposed revision', 'textarea']
        ], async data => {
            await api(url('revisions'), data);
            await show('drafts');
        }, 'Save revision');
        window.ReviewUI.picker(f, 'draft_id', d.drafts);
        p.append(f);
        for (const draft of d.drafts) p.append(button('Edit ' + draft.title, async () => {
            const detail = await api(url('drafts/' + encodeURIComponent(draft.id)));
            f.elements.draft_id.value = draft.id;
            f.elements.content.value = detail.content;
        }));
        for (const r of d.items) {
            const row = node('article', '');
            row.append(node('h3', r.status + ' · ' + (d.drafts.find(draft => draft.id === r.draft_id)?.title || 'Draft revision')));
            const grid = node('div', '');
            grid.className = 'review-grid';
            const left = node('div', ''),
                right = node('div', '');
            left.append(node('h4', 'Original'));
            right.append(node('h4', 'Proposed'));
            const oldLines = r.original.split('\n'),
                newLines = r.content.split('\n');
            for (let i = 0; i < Math.max(oldLines.length, newLines.length); i++) {
                left.append(node(oldLines[i] !== newLines[i] ? 'del' : 'p', oldLines[i] || ''));
                right.append(node(oldLines[i] !== newLines[i] ? 'ins' : 'p', newLines[i] || ''));
            }
            grid.append(left, right);
            row.append(grid, node('p', r.decision_by ? 'Decision by ' + r.decision_by + ' · ' + r.decided_at : 'Prepared by ' + r.reviewer));
            if (r.status === 'pending') {
                const decision = form([
                    ['reviewer', 'Reviewing lawyer']
                ], async data => {
                    await api(url('revisions/' + r.id + '/decision'), {
                        ...data,
                        decision: 'approved',
                        accepted_lines: Array.from(decision.querySelectorAll('input[type=checkbox]:checked')).map(input => Number(input.value))
                    });
                    await show('drafts');
                }, 'Approve revision');
                for (let i = 0; i < Math.max(oldLines.length, newLines.length); i++) {
                    const label = node('label', 'Keep proposed line ' + (i + 1));
                    const check = document.createElement('input');
                    check.type = 'checkbox';
                    check.value = i;
                    check.checked = true;
                    check.style.width = 'auto';
                    label.prepend(check);
                    decision.append(label);
                }
                decision.append(button('Reject revision', async () => {
                    if (!decision.reportValidity()) return;
                    await api(url('revisions/' + r.id + '/decision'), {
                        reviewer: decision.elements.reviewer.value,
                        decision: 'rejected'
                    });
                    await show('drafts');
                }));
                row.append(decision);
            }
            if (r.status === 'approved') {
                row.append(node('h4', 'Approved text'), node('pre', r.approved_content));
                const download = node('a', 'Download approved draft');
                download.href = url('revisions/' + r.id + '/download');
                row.append(download);
            }
            p.append(row);
        }
    });
})();
(() => {
    const {
        node,
        api,
        url,
        form,
        button,
        tab,
        show
    } = window.ReviewUI;
    tab('changes', 'What changed?', async p => {
        const d = await api(url('changes'));
        p.append(node('h2', 'Changes since last review'), node('p', d.last_reviewed ? 'Last reviewed: ' + d.last_reviewed : 'First review: all current documents and facts are shown.'));
        for (const item of d.items) {
            const row = node('article', '');
            row.append(node('h3', item.change + ' · ' + (item.title || item.text)), node('p', item.source_quote || ''), button('Open source', () => window.reviewSource(item.document_id || item.id)));
            p.append(row);
        }
        for (const id of d.removed) p.append(node('p', 'Removed: ' + id));
        if (!d.items.length && !d.removed.length) p.append(node('p', 'No changes since the last review.'));
        p.append(form([
            ['reviewer', 'Reviewed by']
        ], async data => {
            await api(url('changes'), {
                ...data,
                snapshot: d.snapshot
            });
            await show('changes');
        }, 'Mark this brief reviewed'));
    });
})();
(() => {
    const {
        node,
        api,
        url,
        button,
        form,
        tab,
        show
    } = window.ReviewUI;
    tab('deadlines', 'Deadline radar', async p => {
        const d = await api(url('deadlines'));
        p.append(node('h2', 'Dates requiring deadline review'), node('p', 'Extracted dates are candidates, not calculated legal deadlines. Verify the source and applicable rule before confirming.'));
        if (!d.items.length) p.append(node('p', 'No date candidates found.'));
        for (const item of d.items) {
            const row = node('article', '');
            row.append(node('h3', item.text), node('blockquote', item.source_quote), button('View source', () => window.reviewSource(item.document_id)));
            if (item.confirmed) row.append(node('p', 'Confirmed in timeline'));
            else row.append(form([
                ['title', 'Event title', 'text', item.text.slice(0, 200)],
                ['due_date', 'Confirmed due date', 'date', item.date_value],
                ['reviewer', 'Confirming lawyer']
            ], async data => {
                await api(url('deadlines'), {
                    ...data,
                    fact_id: item.id,
                    confirmed: true
                });
                await show('deadlines');
            }, 'Confirm and add to timeline'));
            p.append(row);
        }
    });
})();
(() => {
    const {
        node,
        api,
        url,
        button,
        form,
        tab,
        show
    } = window.ReviewUI;
    tab('followups', 'Client follow-up', async p => {
        const d = await api(url('followups'));
        p.append(node('h2', 'Review a client follow-up'), node('p', 'Build a message from missing evidence. Saving approves the wording; no message is sent automatically.'));
        const f = form([
            ['content', 'Client message', 'textarea', d.suggestion],
            ['reviewer', 'Reviewing lawyer']
        ], async data => {
            await api(url('followups'), {
                ...data,
                approved: true
            });
            await show('followups');
        }, 'Approve and save');
        p.append(f);
        for (const item of d.items) {
            const row = node('article', '');
            row.append(node('p', item.content), node('p', 'Approved by ' + item.reviewer + ' · ' + item.approved_at), button('Copy approved message', async () => {
                await navigator.clipboard.writeText(item.content);
            }));
            p.append(row);
        }
    });
})();
(() => {
    const {
        node,
        api,
        url,
        button,
        tab
    } = window.ReviewUI;
    tab('health', 'Health check', async p => {
        const d = await api(url('health'));
        p.append(node('h2', d.issues.length + ' review items'), node('p', d.scope));
        for (const issue of d.issues) {
            const row = node('article', '');
            row.append(node('h3', issue.kind), node('p', issue.text));
            if (issue.source) row.append(button('View source', () => window.reviewSource(issue.source)));
            p.append(row);
        }
        if (!d.issues.length) p.append(node('p', 'No issues found by these checks.'));
    });
})();
(() => {
    const {
        $,
        node,
        api,
        url,
        button,
        form,
        tab,
        show
    } = window.ReviewUI;
    tab('voice', 'Voice evidence', async p => {
        const d = await api(url('voice'));
        p.append(node('h2', 'Voice notes and reviewed transcripts'));
        const upload = document.createElement('form');
        const label = node('label', 'Audio recording (up to 20 MB)');
        const input = document.createElement('input');
        input.type = 'file';
        input.accept = 'audio/*';
        input.required = true;
        label.append(input);
        upload.append(label, node('button', 'Transcribe locally'));
        upload.onsubmit = async e => {
            e.preventDefault();
            e.submitter.disabled = true;
            $('status').textContent = 'Transcribing…';
            try {
                const body = new FormData();
                body.append('audio', input.files[0]);
                const r = await fetch(url('voice'), {
                    method: 'POST',
                    body
                });
                const result = await r.json();
                if (!r.ok) throw Error(result.error);
                await show('voice');
            } catch (err) {
                $('status').textContent = err.message;
            } finally {
                e.submitter.disabled = false;
            }
        };
        p.append(upload, form([
            ['title', 'Typed transcript title'],
            ['text', 'Typed fallback (no audio timestamps)', 'textarea']
        ], async data => {
            await api(url('voice/typed'), data);
            await show('voice');
        }, 'Save typed transcript'));
        for (const item of d.items) {
            const row = node('article', '');
            row.append(node('h3', item.title));
            let audio;
            if (!item.typed) {
                audio = document.createElement('audio');
                audio.controls = true;
                audio.src = url('voice/' + item.id + '/audio');
                row.append(audio);
            }
            const fields = item.segments.map((s, i) => ['segment' + i, item.typed ? 'Transcript' : s.start.toFixed(2) + '–' + s.end.toFixed(2) + ' seconds', 'textarea', s.text]);
            fields.push(['reviewer', 'Reviewing lawyer']);
            const f = form(fields, async data => {
                await api(url('voice/' + item.id + '/review'), {
                    reviewer: data.reviewer,
                    segments: item.segments.map((s, i) => ({
                        ...s,
                        text: data['segment' + i]
                    }))
                });
                await show('voice');
            }, 'Save reviewed transcript and extract facts');
            if (audio) item.segments.forEach((s, i) => f.elements['segment' + i].before(button('Play from ' + s.start.toFixed(2) + 's', async () => {
                audio.currentTime = s.start;
                await audio.play();
            })));
            row.append(f);
            if (item.document_id) row.append(button('View evidence transcript', () => window.reviewSource(item.document_id)));
            p.append(row);
        }
    });
})();
(() => {
    const {
        $,
        node,
        api,
        button,
        tab
    } = window.ReviewUI;
    tab('demo', 'Northstar showcase', async p => {
        p.append(node('h2', 'Northstar showcase'), node('p', 'Create a separate fictional matter containing an invoice, a conflicting client email, missing payment evidence, a draft reminder and a typed client statement. Existing matters are not modified.'), button('Create Northstar showcase', async () => {
            const d = await api('/api/matter-review/demo', {
                fictional: true
            });
            $('matter').add(new Option(d.title, d.matter_id));
            $('matter').value = d.matter_id;
            $('matter').dispatchEvent(new Event('change'));
            $('status').textContent = 'Northstar showcase created. Open Timeline or Evidence map to begin.';
        }));
    });
})();
