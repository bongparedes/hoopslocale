// Where the website reads its live data (scores, box scores, Pinoy Imports, Top Performances cards).
//
// On the live site this is GitHub Pages (the "gh-pages" branch of github.com/bongparedes/hoopslocale),
// which the scheduled GitHub job updates several times a day - so score updates never use Netlify credits.
// When testing on this PC (localhost), the files in the website folder are used instead.
(() => {
  const LIVE_DATA = 'https://bongparedes.github.io/hoopslocale/';
  const host = location.hostname;
  const onThisPC = host === 'localhost' || host === '127.0.0.1' || host.startsWith('192.168.') || location.protocol === 'file:';
  const base = onThisPC ? '' : LIVE_DATA;
  window.HL = {
    base,
    // HL.data('data/scores.json') -> full address of a live data file
    data: path => (/^https?:\/\//.test(path || '') ? path : base + String(path || '').replace(/^\//, '')),
  };
})();
