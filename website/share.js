// Share buttons on column pages (made by build_pages.py).
// - "Share" appears only where the device has its own share menu (most phones).
// - "Copy link" copies the column's address and says "Copied!".
// - "Viber" is hidden on computers, where the Viber link usually does nothing.
document.addEventListener('DOMContentLoaded', () => {
  const touch = window.matchMedia('(pointer: coarse)').matches;
  document.querySelectorAll('.share-bar').forEach(bar => {
    const url = bar.dataset.url, title = bar.dataset.title;

    const native = bar.querySelector('.share-native');
    if (navigator.share && touch) {
      native.hidden = false;
      native.addEventListener('click', () => navigator.share({ title, url }).catch(() => {}));
    }

    if (!touch) bar.querySelector('.share-viber')?.remove();

    // Facebook and X open in a small window instead of replacing the column
    bar.querySelectorAll('a[target="_blank"]').forEach(a => a.addEventListener('click', e => {
      const w = window.open(a.href, 'share', 'width=620,height=560,noopener');
      if (w) e.preventDefault();
    }));

    const copy = bar.querySelector('.share-copy');
    copy.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(url);
      } catch {
        const box = Object.assign(document.createElement('textarea'), { value: url });
        document.body.appendChild(box); box.select(); document.execCommand('copy'); box.remove();
      }
      const old = copy.textContent;
      copy.textContent = 'Copied!';
      setTimeout(() => { copy.textContent = old; }, 1800);
    });
  });
});
