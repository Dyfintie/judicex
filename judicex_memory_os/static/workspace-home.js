(async () => {
    const node = (tag, text) => {
        const e = document.createElement(tag);
        e.textContent = text;
        return e;
    };
    const link = (label, mid, tab = 'timeline') => {
        const a = node('a', label);
        a.href = '/matter-review?matter=' + encodeURIComponent(mid) + '&tab=' + tab;
        return a;
    };
    const formatRecentDate = value => {
        if ((typeof value !== "number" && typeof value !== "string") || value === "") return "recently";
        const date = new Date(value);
        return Number.isNaN(date.getTime()) ? 'recently' : date.toLocaleString();
    };
    try {
        const r = await fetch('/api/workspace-home');
        if (!r.ok) throw Error('Unable to load workspace.');
        const d = await r.json();
        let recent = [];
        try {
            recent = JSON.parse(localStorage.getItem('judicex.recentMatters') || '[]');
            if (!Array.isArray(recent)) recent = [];
        } catch (e) {}
        let count = 0;
        for (const visit of recent) {
            const m = d.matters.find(m => m.id === visit.id);
            if (!m) continue;
            const row = node('article', '');
            row.append(link(m.title, m.id, visit.tab || 'timeline'), node('p', 'Last opened ' + formatRecentDate(visit.at)));
            document.getElementById('recent').append(row);
            count++;
        }
        if (!count) document.getElementById('recent').append(node('p', 'Open a matter to start your recent-work list.'));
        for (const m of d.matters) {
            const row = node('article', '');
            row.append(link(m.title, m.id), node('p', m.client_name + ' · ' + m.summary));
            document.getElementById('homeMatters').append(row);
        }
        if (!d.matters.length) document.getElementById('homeMatters').append(node('p', 'No matters yet. Open the Northstar showcase or create a matter from the sidebar.'));
        for (const item of d.pending.slice(0, 20)) {
            const row = node('article', '');
            row.append(link(item.kind + ' · ' + item.matter_title, item.matter_id, item.tab), node('p', item.text));
            document.getElementById('homeInbox').append(row);
        }
        if (!d.pending.length) document.getElementById('homeInbox').append(node('p', 'No pending reviews.'));
        for (const draft of d.drafts.filter(d => d.review_status !== 'approved')) {
            const row = node('article', '');
            row.append(link(draft.title, draft.matter_id, 'drafts'), node('p', draft.review_status));
            document.getElementById('homeDrafts').append(row);
        }
    } catch (e) {
        document.getElementById('homeStatus').textContent = e.message;
    }
})();
