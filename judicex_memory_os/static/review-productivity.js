(() => {
    const {
        node,
        api,
        url,
        button,
        tab,
        picker,
        form,
        show
    } = window.ReviewUI;
    tab('reader', 'Evidence reader', async panel => {
        panel.append(node('h2', 'Draft and evidence'), node('p', 'Read a draft alongside its documents or linked legal citations.'));
        const [drafts, timeline, citations] = await Promise.all([api(url('revisions')), api(url('timeline')), api(url('citations'))]);
        const columns = node('div', '');
        columns.className = 'reader-columns';
        const left = node('section', ''),
            right = node('section', '');
        columns.append(left, right);
        panel.append(columns);
        const draftLabel = node('label', 'Draft'),
            draftSelect = document.createElement('select');
        draftSelect.setAttribute("aria-label", "Draft");
        draftLabel.append(draftSelect);
        left.append(draftLabel);
        const text = node('pre', 'Select a draft to begin.');
        left.append(text);
        draftSelect.add(new Option('Choose draft', ''));
        for (const d of drafts.drafts) draftSelect.add(new Option(d.title, d.id));
        const sourceLabel = node('label', 'Source document'),
            sourceSelect = document.createElement('select');
        sourceSelect.setAttribute("aria-label", "Source document");
        sourceLabel.append(sourceSelect);
        right.append(sourceLabel);
        sourceSelect.add(new Option('Choose document', ''));
        for (const d of timeline.documents) sourceSelect.add(new Option(d.title, d.id));
        const sourceTitle = node('h3', 'Source'),
            passage = node('pre', 'Choose a document or click a linked citation.');
        right.append(sourceTitle, passage);
        let sourceVersion = 0,
            draftVersion = 0;
        async function openSource(path, quote = '') {
            const version = ++sourceVersion;
            const d = await api(url(path));
            if (version !== sourceVersion) return;
            sourceTitle.textContent = d.title;
            passage.replaceChildren();
            const index = quote ? d.content.indexOf(quote) : -1;
            if (index < 0) passage.textContent = d.content;
            else {
                passage.append(document.createTextNode(d.content.slice(0, index)), node('mark', quote), document.createTextNode(d.content.slice(index + quote.length)));
                passage.querySelector('mark').scrollIntoView({
                    block: 'nearest'
                });
            }
        }
        sourceSelect.onchange = () => {
            if (sourceSelect.value) openSource('sources/' + encodeURIComponent(sourceSelect.value)).catch(e => window.ReviewUI.$('status').textContent = e.message);
        };
        const links = node('div', '');
        left.append(links);
        draftSelect.onchange = async () => {
            const version = ++draftVersion;
            links.replaceChildren();
            text.textContent = '';
            if (!draftSelect.value) return;
            try {
                const d = await api(url('drafts/' + encodeURIComponent(draftSelect.value)));
                if (version !== draftVersion) return;
                text.textContent = d.content;
                for (const c of citations.items.filter(c => c.draft_id === d.id)) links.append(button('Citation · ' + c.source_title, () => openSource('legal-sources/' + encodeURIComponent(c.source_id), c.quote)));
                if (!links.childElementCount) links.append(node('p', 'No legal citations linked to this draft yet.'));
            } catch (e) {
                window.ReviewUI.$('status').textContent = e.message;
            }
        };
    });
})();
(() => {
    const {
        node,
        api,
        url,
        button,
        tab,
        form,
        picker,
        show
    } = window.ReviewUI;
    tab('notebook', 'Notebook', async panel => {
        panel.append(node('h2', 'Matter notebook'), node('p', 'Workspace notes and source excerpts. Notes stay in this local matter.'));
        const [notes, timeline] = await Promise.all([api(url('notebook')), api(url('timeline'))]);
        let editing = null;
        const f = form([
            ['title', 'Title'],
            ['content', 'Note or question', 'textarea'],
            ['document_id', 'Source document'],
            ['quote', 'Exact source excerpt', 'textarea']
        ], async data => {
            await api(url('notebook' + (editing ? '/' + encodeURIComponent(editing.id) : '')), {
                ...data,
                pinned: editing?.pinned || false,
                archived: editing?.archived || false
            }, editing ? 'PATCH' : 'POST');
            await show('notebook');
        });
        picker(f, 'document_id', timeline.documents, true);
        f.elements.quote.required = false;
        panel.append(f);
        const archived = node('details', '');
        archived.append(node('summary', 'Archived notes'));
        panel.append(archived);
        for (const n of notes.items.sort((a, b) => Number(b.pinned) - Number(a.pinned))) {
            const row = node('article', '');
            row.append(node('h3', (n.pinned ? 'Pinned · ' : '') + n.title), node('p', n.content));
            if (n.quote) row.append(node('blockquote', n.quote));
            if (n.document_id) row.append(button('Open source', () => window.reviewSource(n.document_id)));
            row.append(button('Edit note', () => {
                    editing = n;
                    for (const key of ['title', 'content', 'document_id', 'quote']) f.elements[key].value = n[key] || '';
                    f.elements.title.focus();
                }),
                button(n.pinned ? 'Unpin' : 'Pin', async () => {
                    await api(url('notebook/' + n.id), {
                        ...n,
                        pinned: !n.pinned
                    }, 'PATCH');
                    await show('notebook');
                }),
                button(n.archived ? 'Restore note' : 'Archive note', async () => {
                    await api(url('notebook/' + n.id), {
                        ...n,
                        archived: !n.archived
                    }, 'PATCH');
                    await show('notebook');
                }));
            (n.archived ? archived : panel).append(row);
        }
    });
})();
(() => {
    const {
        node,
        api,
        url,
        tab,
        form,
        picker
    } = window.ReviewUI;
    tab('compare', 'Compare documents', async panel => {
        panel.append(node('h2', 'Compare document versions'), node('p', 'Choose two uploaded versions. Changes include dates, amounts, and wording; this is a textual comparison.'));
        const timeline = await api(url('timeline'));
        const output = node('div', '');
        const f = form([
            ['left', 'Earlier document'],
            ['right', 'Later document']
        ], async data => {
            const result = await api(url('compare'), data);
            output.replaceChildren(node('h3', result.left + ' → ' + result.right));
            if (result.blocks.every(b => b.kind === 'equal')) output.append(node('p', 'The document text is identical.'));
            for (const block of result.blocks) {
                const row = node('div', '');
                row.className = 'reader-columns';
                const old = node('pre', ''),
                    next = node('pre', '');
                if (block.tokens.length) {
                    for (const t of block.tokens) {
                        old.append(node(t.kind === 'equal' ? 'span' : 'del', t.old));
                        next.append(node(t.kind === 'equal' ? 'span' : 'ins', t.new));
                    }
                } else {
                    old.append(node(block.kind === 'equal' ? 'span' : 'del', block.old));
                    next.append(node(block.kind === 'equal' ? 'span' : 'ins', block.new));
                }
                row.append(old, next);
                output.append(row);
            }
        }, 'Compare documents');
        picker(f, 'left', timeline.documents);
        picker(f, 'right', timeline.documents);
        panel.append(f, output);
    });
})();
(() => {
    const {
        node,
        api,
        tab,
        show,
        button
    } = window.ReviewUI;
    tab('inbox', 'Review inbox', async panel => {
        panel.append(node('h2', 'Review inbox'));
        const filter = document.createElement('select');
        filter.setAttribute('aria-label', 'Inbox scope');
        filter.add(new Option('This matter', 'matter'));
        filter.add(new Option('All matters', 'all'));
        panel.append(filter);
        const list = node('div', '');
        panel.append(list);
        let version = 0;
        async function load() {
            const current = ++version;
            const d = await api('/api/review-inbox' + (filter.value === 'matter' ? '?matter=' + encodeURIComponent(window.ReviewUI.$('matter').value) : ''));
            if (current !== version) return;
            list.replaceChildren();
            if (!d.items.length) list.append(node('p', 'No pending items in this scope.'));
            for (const item of d.items) {
                const row = node('article', '');
                row.append(node('h3', item.kind), node('p', item.matter_title + ' · ' + item.text));
                const link = node('a', 'Review item');
                link.href = '/matter-review?matter=' + encodeURIComponent(item.matter_id) + '&tab=' + item.tab;
                row.append(link);
                list.append(row);
            }
        }
        filter.onchange = () => load().catch(e => window.ReviewUI.$('status').textContent = e.message);
        await load();
    });
})();
(() => {
    const {
        node,
        tab
    } = window.ReviewUI;
    tab('export', 'Export brief', async panel => {
        panel.append(node('h2', 'Export case brief'), node('p', 'Create a print-ready snapshot of the chronology, evidence, citations, unresolved reviews, and approved drafts.'));
        const link = node('a', 'Open brief · print or save PDF');
        link.href = '/matter-review/' + encodeURIComponent(window.ReviewUI.$('matter').value) + '/brief';
        link.target = '_blank';
        link.rel = 'noopener';
        panel.append(link);
    });
})();
(() => {
    const {
        node,
        api,
        button,
        tab
    } = window.ReviewUI;
    tab('showcase', 'Mira Sen profile', async panel => {
        panel.append(node('h2', 'Meet Mira Sen'), node('p', 'Adv. Mira Sen · Cedar & Finch Demo Chambers · mira.sen@example.test'), node('p', 'Fictional local profile, not a separate login. The sample includes an invoice dispute, corrected invoice, agreement, sources, chronology, notes, and draft reviews.'));
        panel.append(button('Load Mira Sen showcase', async () => {
            const d = await api('/api/matter-review/demo', {
                fictional: true,
                showcase: true
            });
            location.href = '/matter-review?matter=' + encodeURIComponent(d.matter_id) + '&tab=presentation';
        }));
    });
    const badge = node('p', '');
    badge.className = 'demo-profile-badge';
    badge.hidden = true;
    document.querySelector('.review-title').after(badge);
    let version = 0;
    async function load() {
        const v = ++version;
        const mid = window.ReviewUI.$('matter').value;
        if (!mid) {
            badge.hidden = true;
            return;
        }
        try {
            const d = await api('/api/matter-review/' + encodeURIComponent(mid) + '/profile');
            if (v !== version) return;
            badge.hidden = !d.profile;
            badge.textContent = d.profile ? 'FICTIONAL SHOWCASE · ' + d.profile.name + ' · ' + d.profile.firm : '';
        } catch (e) {
            badge.hidden = true;
        }
    }
    window.addEventListener('matterchange', load);
    window.addEventListener('review-ready', load);
})();
(() => {
    const {
        node,
        api,
        tab,
        button,
        show
    } = window.ReviewUI;
    const steps = [
        ['timeline', '1 · Introduce the case', 'Mira Sen is reviewing a fictional invoice dispute. Walk through the three source-linked events.'],
        ['evidence', '2 · Explain the conflict', 'The invoice says unpaid; the email claims a part-payment. Open both sources and identify the missing receipt.'],
        ['compare', '3 · Compare the invoices', 'Choose the original invoice and corrected version. Show the changed amount and due date.'],
        ['reader', '4 · Follow a citation', 'Select the payment reminder and open its fictional guidance citation beside the draft.'],
        ['notebook', '5 · Plan the follow-up', 'Show the pinned client questions. Add a note, then demonstrate Undo changes.'],
        ['drafts', '6 · Demonstrate approval', 'Review the pending revision and approve or reject it as the demo reviewer.'],
        ['inbox', '7 · Review outstanding work', 'Show the remaining evidence conflicts and unconfirmed dates.'],
        ['export', '8 · Share the case brief', 'Open the printable brief and choose Save as PDF. This ends the walkthrough.']
    ];
    const bar = node('section', '');
    bar.className = 'presentation-bar';
    bar.hidden = true;
    bar.setAttribute('aria-label', 'Presentation controls');
    document.querySelector('.review-title').after(bar);
    let index = 0,
        presenting = false,
        mid = '';

    function render() {
        bar.replaceChildren(node('h2', steps[index][1]), node('p', steps[index][2]));
        const prev = button('Previous', async () => {
            index--;
            render();
            await show(steps[index][0]);
        });
        prev.disabled = index === 0;
        const next = button(index === steps.length - 1 ? 'Finish walkthrough' : 'Next step', async () => {
            if (index === steps.length - 1) {
                presenting = false;
                bar.hidden = true;
                await show('presentation');
                return;
            }
            index++;
            render();
            await show(steps[index][0]);
        });
        bar.append(prev, next, button('Exit presentation', () => {
            presenting = false;
            bar.hidden = true;
        }));
    }
    tab('presentation', 'Presentation', async panel => {
        panel.append(node('h2', 'Guided showcase'), node('p', 'An eight-step walkthrough of the fictional Mira Sen matter. Use Next step to move between the real tools.'));
        const d = await api(window.ReviewUI.url('profile'));
        if (!d.profile?.fictional) {
            panel.append(node('p', 'Load the fictional Mira Sen profile before starting a presentation.'), button('Open Mira Sen profile', () => show('showcase')));
            return;
        }
        panel.append(button('Start walkthrough', async () => {
                mid = window.ReviewUI.$('matter').value;
                index = 0;
                presenting = true;
                bar.hidden = false;
                render();
                await show(steps[0][0]);
            }),
            button('Reset with a fresh demo copy', async () => {
                const d = await api('/api/matter-review/demo', {
                    fictional: true,
                    showcase: true
                });
                location.href = '/matter-review?matter=' + encodeURIComponent(d.matter_id) + '&tab=presentation';
            }), node('p', 'Reset creates a fresh populated copy. Your previous rehearsal remains available.'));
    });
    window.addEventListener('matterchange', () => {
        if (presenting && window.ReviewUI.$('matter').value !== mid) {
            presenting = false;
            bar.hidden = true;
        }
    });
})();
