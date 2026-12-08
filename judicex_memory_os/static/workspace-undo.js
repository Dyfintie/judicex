(() => {
    const launch = document.createElement('button');
    launch.type = 'button';
    launch.textContent = 'Undo changes';
    launch.className = 'quick-switch';
    (document.querySelector('#primaryNav') || document.querySelector('.review-header'))?.append(launch);
    const dialog = document.createElement('dialog');
    dialog.className = 'command-palette';
    dialog.setAttribute('aria-label', 'Recent changes');
    const heading = document.createElement('h2');
    heading.textContent = 'Recent changes';
    const close = document.createElement('button');
    close.textContent = 'Close';
    close.onclick = () => dialog.close();
    const list = document.createElement('div');
    dialog.append(heading, close, list);
    document.body.append(dialog);
    async function load() {
        list.textContent = 'Loading…';
        try {
            const r = await fetch('/api/review-undo');
            if (!r.ok) throw Error('Unable to load undo history.');
            const d = await r.json();
            list.replaceChildren();
            if (!d.items.length) list.textContent = 'No supported changes to undo. Timeline and notebook changes appear here.';
            for (const item of d.items) {
                const row = document.createElement('p');
                row.textContent = item.label + ' · ' + new Date(item.created_at).toLocaleString() + ' ';
                const b = document.createElement('button');
                b.textContent = 'Undo';
                b.onclick = async () => {
                    b.disabled = true;
                    try {
                        const r = await fetch('/api/review-undo/' + encodeURIComponent(item.id), {
                            method: 'POST'
                        });
                        const result = await r.json();
                        if (!r.ok) throw Error(result.error || 'Undo failed.');
                        window.dispatchEvent(new Event('matterchange'));
                        window.dispatchEvent(new Event('refresh-timeline'));
                        await load();
                    } catch (e) {
                        row.append(document.createTextNode(e.message));
                        b.disabled = false;
                    }
                };
                row.append(b);
                list.append(row);
            }
        } catch (e) {
            list.textContent = e.message;
        }
    }
    launch.onclick = () => {
        dialog.showModal();
        load();
    };
    const notice = document.createElement('aside');
    notice.className = 'undo-notice';
    notice.setAttribute('aria-label', 'Saved changes');
    notice.hidden = true;
    const message = document.createElement('span');
    message.setAttribute('role', 'status');
    message.textContent = 'Changes saved. ';
    const review = document.createElement('button');
    review.textContent = 'Undo…';
    review.onclick = () => { notice.hidden = true; launch.click(); };
    const dismiss = document.createElement('button');
    dismiss.textContent = 'Dismiss';
    dismiss.onclick = () => { notice.hidden = true; };
    notice.append(message, review, dismiss);
    document.body.append(notice);
    window.addEventListener('review-saved', () => { notice.hidden = false; });
})();
