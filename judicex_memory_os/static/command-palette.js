(() => {
    const dialog = document.createElement('dialog');
    dialog.className = 'command-palette';
    dialog.setAttribute('aria-label', 'Jump to a tool or matter');
    const label = document.createElement('label');
    label.textContent = 'Jump to a tool or matter';
    const input = document.createElement('input');
    input.type = 'search';
    input.placeholder = 'Search matters, documents, or actions…';
    label.append(input);
    const close = document.createElement('button');
    close.textContent = 'Close';
    close.type = 'button';
    close.onclick = () => dialog.close();
    const results = document.createElement('div');
    results.className = 'command-results';
    results.setAttribute('aria-live', 'polite');
    dialog.append(label, close, results);
    document.body.append(dialog);
    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.textContent = 'Quick switch · Ctrl K';
    trigger.className = 'quick-switch';
    const host = document.querySelector('#primaryNav') || document.querySelector('.review-header');
    host?.append(trigger);
    let entries = [],
        generation = 0;

    function render() {
        const matches = entries.filter(e => e.label.toLowerCase().includes(input.value.toLowerCase())).slice(0, 30);
        results.replaceChildren();
        for (const entry of matches) {
            const link = document.createElement('a');
            link.textContent = entry.label;
            link.href = entry.href;
            results.append(link);
        }
        if (!matches.length) results.textContent = 'No matching tools, matters, or documents.';
    }
    async function open() {
        const version = ++generation;
        if (!dialog.open) dialog.showModal();
        input.value = '';
        input.focus();
        entries = [{
                label: 'Workspace home',
                href: '/workspace-home'
            }, {
                label: 'Chat',
                href: '/'
            }, {
                label: 'Settings',
                href: '/settings'
            }, {
                label: 'Create a matter',
                href: '/matters'
            },
            ...[
                ['timeline', 'Timeline'],
                ['drafts', 'Draft review'],
                ['evidence', 'Evidence map'],
                ['demo', 'Northstar showcase'],
                ['inbox', 'Review inbox'],
                ['notebook', 'Matter notebook']
            ]
            .map(([tab, label]) => ({
                label,
                href: '/matter-review?tab=' + tab
            }))
        ];
        render();
        try {
            const response = await fetch('/api/state');
            if (!response.ok) throw Error('Could not load matters.');
            const data = await response.json();
            if (version !== generation) return;
            for (const m of data.matters || []) entries.push({
                label: 'Matter · ' + m.title,
                href: '/matter-review?matter=' + encodeURIComponent(m.id)
            });
            render();
            const mid = document.querySelector('#matter')?.value || new URL(document.querySelector('#matterReviewLink')?.href || location.href).searchParams.get('matter');
            if (mid) {
                const r = await fetch('/api/matter-review/' + encodeURIComponent(mid) + '/timeline');
                if (r.ok) {
                    const d = await r.json();
                    if (version !== generation) return;
                    for (const doc of d.documents) entries.push({
                        label: 'Document · ' + doc.title,
                        href: '/matter-review?matter=' + encodeURIComponent(mid) + '&source=' + encodeURIComponent(doc.id)
                    });
                    render();
                }
            }
        } catch (error) {
            const message = document.createElement('p');
            message.textContent = error.message;
            results.append(message);
        }
    }
    trigger.onclick = open;
    document.addEventListener('keydown', e => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
            e.preventDefault();
            open();
        }
        if (dialog.open && e.key === 'ArrowDown' && document.activeElement === input) {
            e.preventDefault();
            results.querySelector('a')?.focus();
        }
        if (dialog.open && e.key === 'Enter' && document.activeElement === input) {
            e.preventDefault();
            results.querySelector('a')?.click();
        }
    });
})();
