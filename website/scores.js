// Hoopslocale Scores section + box score window.
// Reads data/scores.json and data/box/*.json, which fetch_scores.py creates.
(async () => {
  const tabs = document.querySelector('.league-tabs');
  const list = document.getElementById('games');
  const updated = document.getElementById('scores-updated');
  const dialog = document.getElementById('boxscore');
  const body = document.getElementById('bx-body');

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const dayLabel = iso => new Date(iso + 'T00:00:00').toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' });
  const logo = (t, cls = '') => t.logo
    ? `<img class="${cls}" src="${esc(t.logo)}" alt="" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'team-dot ${cls}'}))">`
    : `<span class="team-dot ${cls}"></span>`;

  let data;
  try {
    const res = await fetch(HL.data('data/scores.json'), { cache: 'no-cache' });
    if (!res.ok) throw new Error(res.status);
    data = await res.json();
  } catch {
    list.innerHTML = '<p class="games-empty">Scores are not available right now.</p>';
    return;
  }
  const leagueName = Object.fromEntries(data.leagues.map(l => [l.key, l.name]));

  // ---- Game list ----
  const team = (t, won) => `
    <div class="team${won ? ' won' : ''}">
      ${logo(t)}
      <span class="team-name">${esc(t.name)}</span>
      <span class="team-score">${t.score ?? ''}</span>
    </div>`;

  function show(league) {
    tabs.querySelectorAll('button').forEach(b => b.setAttribute('aria-selected', b.dataset.key === league.key));
    if (!league.games.length) {
      list.innerHTML = `<p class="games-empty">No ${esc(league.name)} games in the last few days.</p>`;
      return;
    }
    const byDay = {};
    league.games.forEach(g => (byDay[g.date] ||= []).push(g));
    list.innerHTML = Object.keys(byDay).sort().reverse().map(day => `
      <div class="game-day">
        <h3>${dayLabel(day)}</h3>
        <div class="game-grid">
          ${byDay[day].map(g => {
            const done = g.status === 'final';
            const hw = done && g.home.score > g.away.score, aw = done && g.away.score > g.home.score;
            const inner = `
              <div class="game-top"><span class="game-status">${esc(g.status_text)}</span><span>${esc(g.round)}</span></div>
              ${team(g.away, aw)}${team(g.home, hw)}
              ${g.box ? '<span class="game-more">Box score &rarr;</span>' : ''}`;
            return g.box
              ? `<button class="game game-${esc(g.status)} game-link" data-box="${esc(g.box)}" aria-label="Box score: ${esc(g.away.name)} at ${esc(g.home.name)}">${inner}</button>`
              : `<article class="game game-${esc(g.status)}">${inner}</article>`;
          }).join('')}
        </div>
      </div>`).join('');
  }

  tabs.innerHTML = data.leagues.map(l =>
    `<button role="tab" data-key="${esc(l.key)}">${esc(l.name)}<span>${l.games.length}</span></button>`).join('');
  tabs.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (b) show(data.leagues.find(l => l.key === b.dataset.key));
  });
  show(data.leagues.find(l => l.games.length) || data.leagues[0]);

  const when = new Date(data.updated);
  updated.textContent = 'Updated ' + when.toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Manila' }) + ' (Manila)';

  // ---- Box score window ----
  const COLS = {
    min: ['MIN', p => p.min],
    pts: ['PTS', p => p.pts],
    reb: ['REB', p => p.reb],
    ast: ['AST', p => p.ast],
    stl: ['STL', p => p.stl],
    blk: ['BLK', p => p.blk],
    tov: ['TO', p => p.tov],
    fg: ['FG', p => p.fga != null ? `${p.fgm}-${p.fga}` : ''],
    '3pt': ['3PT', p => p.tpa != null ? `${p.tpm}-${p.tpa}` : ''],
    ft: ['FT', p => p.fta != null ? `${p.ftm}-${p.fta}` : ''],
    pm: ['+/-', p => p.pm == null ? '' : (p.pm > 0 ? '+' : '') + p.pm],
  };
  const SOURCES = {
    'NBA.com': 'https://www.nba.com',
    'EuroLeague': 'https://www.euroleaguebasketball.net',
    'API-Sports': 'https://api-sports.io',
    'NCAA.com': 'https://www.ncaa.com',
    'B.League': 'https://www.bleague.jp',
  };

  function teamTable(t, box) {
    const cols = box.stats.filter(c => COLS[c]);
    const hasStarters = t.players.some(p => p.starter);
    const played = t.players.filter(p => !p.dnp);
    const dnp = t.players.filter(p => p.dnp);
    // p.pinoy (set by fetch_scores.py): Filipino imports and Filipino-heritage players, shown in bold
    const rowClass = (p, i) => [
      hasStarters && p.starter && !(t.players[i + 1] || {}).starter && 'last-starter',
      p.pinoy && 'bx-pinoy',
    ].filter(Boolean).join(' ');
    const row = (p, i) => `
      <tr class="${rowClass(p, i)}">
        <th scope="row"><span class="bx-name">${esc(p.name)}</span>${p.num || p.pos ? `<span class="bx-meta">${esc([p.num && '#' + p.num, p.pos].filter(Boolean).join(' · '))}</span>` : ''}</th>
        ${cols.map(c => `<td${c === 'pts' ? ' class="bx-pts"' : ''}>${esc(COLS[c][1](p))}</td>`).join('')}
      </tr>`;
    const totals = { ...t.totals, min: '', pm: null };
    return `
      <section class="bx-team">
        <h3>${logo(t, 'bx-logo')}${esc(t.name)}</h3>
        <div class="bx-scroll">
          <table class="bx-table">
            <thead><tr><th scope="col">Player</th>${cols.map(c => `<th scope="col">${COLS[c][0]}</th>`).join('')}</tr></thead>
            <tbody>${played.map(row).join('')}</tbody>
            <tfoot><tr><th scope="row">Team</th>${cols.map(c => `<td${c === 'pts' ? ' class="bx-pts"' : ''}>${esc(COLS[c][1](totals))}</td>`).join('')}</tr></tfoot>
          </table>
        </div>
        ${dnp.length ? `<p class="bx-dnp"><b>Did not play:</b> ${dnp.map(p => p.pinoy ? `<strong class="bx-pinoy">${esc(p.name)}</strong>` : esc(p.name)).join(', ')}</p>` : ''}
      </section>`;
  }

  function render(box) {
    const [away, home] = box.teams;
    const done = box.final;
    const aw = done && away.score > home.score, hw = done && home.score > away.score;
    const lineRow = t => `<tr><th scope="row">${esc(t.code || t.name)}</th>${box.periods.map((_, i) => `<td>${t.periods[i] ?? ''}</td>`).join('')}<td class="bx-pts">${t.score ?? ''}</td></tr>`;
    const src = SOURCES[box.source];
    body.innerHTML = `
      <header class="bx-head">
        <span class="pill">${esc(leagueName[box.league] || box.league_name || '')} · ${esc(box.status_text)}</span>
        <h2 id="bx-title" class="bx-score">
          <span class="bx-side${aw ? ' won' : ''}">${logo(away, 'bx-biglogo')}<span class="bx-team-name">${esc(away.name)}</span><span class="bx-num">${away.score ?? ''}</span></span>
          <span class="bx-at">@</span>
          <span class="bx-side${hw ? ' won' : ''}">${logo(home, 'bx-biglogo')}<span class="bx-team-name">${esc(home.name)}</span><span class="bx-num">${home.score ?? ''}</span></span>
        </h2>
      </header>
      ${box.periods.length ? `
      <div class="bx-scroll bx-lines">
        <table class="bx-table bx-linescore">
          <thead><tr><th scope="col"><span class="sr-only">Team</span></th>${box.periods.map(p => `<th scope="col">${/^\d+$/.test(p) ? 'Q' + p : esc(p)}</th>`).join('')}<th scope="col">T</th></tr></thead>
          <tbody>${lineRow(away)}${lineRow(home)}</tbody>
        </table>
      </div>` : ''}
      ${teamTable(away, box)}
      ${teamTable(home, box)}
      <p class="bx-credit">Stats: ${src ? `<a href="${src}" target="_blank" rel="noopener">${esc(box.source)}</a>` : esc(box.source)}${box.final ? '' : ` · as of ${esc(new Date(box.updated).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Manila' }))} PHT`}.
      Team names and logos are trademarks of their respective owners.</p>`;
  }

  async function openBox(path) {
    body.innerHTML = '<p class="games-empty">Loading box score…</p>';
    dialog.showModal();
    try {
      const res = await fetch(HL.data(path), { cache: 'no-cache' });
      if (!res.ok) throw new Error(res.status);
      render(await res.json());
      dialog.scrollTop = 0;
    } catch {
      body.innerHTML = '<p class="games-empty">This box score is not available right now.</p>';
    }
  }
  window.openBoxScore = openBox; // also used by the Pinoy Imports section

  list.addEventListener('click', e => {
    const btn = e.target.closest('.game-link');
    if (btn) openBox(btn.dataset.box);
  });
  dialog.querySelector('.bx-close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); }); // click outside to close
})();
