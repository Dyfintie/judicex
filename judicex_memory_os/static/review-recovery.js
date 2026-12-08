(() => {
    let active = 'timeline';

    function remember() {
        const mid = document.getElementById('matter').value;
        if (!mid) return;
        try {
            localStorage.setItem('judicex.activeMatter', mid);
            localStorage.setItem('judicex.reviewTab.' + mid, active);
            let recent = JSON.parse(localStorage.getItem('judicex.recentMatters') || '[]');
            if (!Array.isArray(recent)) recent = [];
            recent = [{
                id: mid,
                tab: active,
                at: new Date().toISOString()
            }, ...recent.filter(m => m.id !== mid)].slice(0, 8);
            localStorage.setItem('judicex.recentMatters', JSON.stringify(recent));
        } catch (e) {}
    }
    window.addEventListener('review-tab', e => {
        active = e.detail;
        remember();
    });
    window.addEventListener('matterchange', remember);
    window.addEventListener('review-ready', () => {
        const query = new URLSearchParams(location.search);
        let tab = query.get('tab');
        if (!tab) {
            try {
                tab = localStorage.getItem('judicex.reviewTab.' + document.getElementById('matter').value);
            } catch (e) {}
        }
        if (tab && document.querySelector('[data-key="' + CSS.escape(tab) + '"]')) window.ReviewUI.show(tab);
        remember();
    });
})();
