/* Native entrance animations: no framework dependency or streaming-text observer. */
(() => {
  const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
  const running = new Set();
  function enter(element, delay = 0) {
    if (preference.matches || !element.animate || !element.getClientRects().length) return;
    const animation = element.animate(
      [{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'translateY(0)' }],
      { duration: 220, delay, easing: 'cubic-bezier(.22,1,.36,1)' }
    );
    running.add(animation);
    const release = () => running.delete(animation);
    animation.addEventListener('finish', release, { once: true });
    animation.addEventListener('cancel', release, { once: true });
  }
  preference.addEventListener('change', () => {
    if (preference.matches) for (const animation of running) animation.cancel();
  });
  const content = document.getElementById('pageContent');
  if (content) {
    new MutationObserver(() => {
      // Cancel animations on replaced views so rapid navigation remains immediate.
      for (const animation of running) if (!animation.effect?.target?.isConnected) animation.cancel();
      const cards = content.querySelectorAll(':scope > div > section, :scope > div > .grid > button');
      if (cards.length) cards.forEach((card, index) => enter(card, Math.min(index, 5) * 25));
      else enter(content);
    }).observe(content, { childList: true });
  }
  const messages = document.getElementById('messageList');
  if (messages) new MutationObserver(records => {
    for (const record of records) for (const node of record.addedNodes) {
      if (node.nodeType === Node.ELEMENT_NODE) enter(node);
    }
  }).observe(messages, { childList: true });
})();
