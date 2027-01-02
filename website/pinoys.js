// Player sections, all updated after every score run by fetch_scores.py:
//   NBA Pinoys: Filipino-heritage NBA players (data/nba_pinoys.json, from pinoys.py)
//   Pinoys in Europe & Mexico: ACB, BBL, ABA League, LNBP... (data/abroad.json, from pinoys.py)
//   Pinoy Asian Imports: Filipino Asian-quota imports in the KBL, B.Premier and B.One (data/pinoys.json, from pinoys.py)
//   Pinoy's in US NCAA: Filipino-heritage players in US college basketball (data/college.json, from ncaa.py)
// options.tabs = false: one grid for everyone instead of a tab per league
// options.group = p => [key, tab label]: tabs by something other than league (US NCAA: by division)
async function playerSection(sectionId, file, options = {}) {
  const section = document.getElementById(sectionId);
  if (!section) return;
  const tabs = section.querySelector('.pinoy-tabs');
  const grid = section.querySelector('.pinoy-grid');
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const day = iso => new Date(iso + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
  const shot = (m, a) => a == null ? '' : `${m}-${a}`;

  let data;
  try {
    const res = await fetch(HL.data(file), { cache: 'no-cache' });
    if (!res.ok) throw new Error(res.status);
    data = await res.json();
  } catch {
    section.hidden = true;
    return;
  }

  const gameText = g => `${g.result ? g.result + ' ' : ''}${esc(g.score)} ${g.where} ${esc(g.opponent)}`;
  // Games outside the player's main league (e.g. Champions League) say which competition they were in
  const comp = (g, p) => g.league && g.league !== p.league && g.league_name ? ` · ${esc(g.league_name)}` : '';

  // Plus/minus, only for players whose league has it: +5, -3, 0
  const signed = (v, digits = 0) => `${v > 0 ? '+' : ''}${Number(v).toFixed(digits)}`;
  const num = v => v == null ? '-' : Number(v).toFixed(1);

  function avgBlock(a) {
    if (!a) return '';
    const games = `${a.gp} game${a.gp === 1 ? '' : 's'}`;
    // Say where the numbers come from: typed-in season stats, tracked games, or both
    const title = a.base
      ? `Per game · ${games} this season`
      : `Per game · ${games} since ${day(a.since)}`;
    const note = a.base && a.base.official
      ? `<p class="pinoy-avg-note">Official ${esc(a.base.source)} stats${a.tracked_gp ? ` + ${a.tracked_gp} game${a.tracked_gp === 1 ? '' : 's'} tracked since` : ''}</p>`
      : a.base
      ? `<p class="pinoy-avg-note">Includes ${a.base.gp} game${a.base.gp === 1 ? '' : 's'} to ${day(a.base.as_of)}${a.base.source ? ` (${esc(a.base.source)} stats)` : ''}${a.tracked_gp ? ` + ${a.tracked_gp} tracked since` : ''}</p>`
      : '';
    // KBL plus/minus is typed in from kbl.or.kr: say so when newer games aren't in it yet
    const pmNote = a.pm != null && a.pm_to && a.last_date > a.pm_to
      ? `<p class="pinoy-avg-note">+/- through ${day(a.pm_to)}</p>` : '';
    return `
      <div class="pinoy-avg">
        <p class="pinoy-avg-title">${title}</p>
        <div class="pinoy-avg-main">
          <div><b>${num(a.pts)}</b><span>PPG</span></div>
          <div><b>${num(a.reb)}</b><span>RPG</span></div>
          <div><b>${num(a.ast)}</b><span>APG</span></div>
          <div><b>${num(a.min)}</b><span>MPG</span></div>
        </div>
        <div class="pinoy-avg-pct${a.pm == null ? '' : ' has-pm'}">
          <span><b>${num(a.fg_pct)}</b> FG%</span>
          <span><b>${num(a.tp_pct)}</b> 3P%</span>
          <span><b>${num(a.ft_pct)}</b> FT%</span>
          ${a.pm == null ? '' : `<span><b>${signed(a.pm, 1)}</b> +/-</span>`}
        </div>
        ${note}${pmNote}
      </div>`;
  }

  // "Not in LG Sakers' last 3 box scores (Nov 11–15)": the feed only lists players who played
  function missedNote(m) {
    if (!m) return '';
    const when = m.from === m.to ? day(m.to) : `${day(m.from)}–${day(m.to)}`;
    const games = m.count === 1 ? 'latest game' : `last ${m.count} games`;
    const owner = /s$/i.test(m.team) ? `${m.team}'` : `${m.team}'s`; // "Seoul Knights'" / "Kyoto's"
    return `<p class="pinoy-missed">Not in the box score of ${esc(owner)} ${games} we tracked (${when}). Likely sat out or injured.</p>`;
  }

  const head = (p, logo, teamLine) => {
    const bio = [p.position, p.height].filter(Boolean).join(' · ');
    return `<header class="pinoy-head">${logo}<div><h3>${esc(p.name)}</h3>${bio ? `<span class="pinoy-bio">${esc(bio)}</span>` : ''}<span>${teamLine}</span></div></header>`;
  };

  function playerCard(p) {
    const logo = p.team_logo ? `<img src="${esc(p.team_logo)}" alt="" loading="lazy" onerror="this.remove()">` : '<span class="team-dot"></span>';
    const teamLine = p.team ? `${esc(p.team)} · ${esc(p.league_name)}` : esc(p.league_name);
    if (!p.last) {
      // No tracked games: show typed-in season averages if there are any
      // averages_only: leagues without box scores in our feeds (B.One)
      const wait = p.averages_only ? (p.averages ? '' : '<p class="pinoy-wait">No season stats yet.</p>')
        : p.missed ? '' : `<p class="pinoy-wait">${p.averages ? 'No games tracked yet since then.' : 'No games tracked yet. Their next game shows up here.'}</p>`;
      return `<article class="pinoy${p.averages ? '' : ' pinoy-none'}">
        ${head(p, logo, teamLine)}
        ${avgBlock(p.averages)}
        ${missedNote(p.missed)}
        ${wait}
      </article>`;
    }
    const g = p.last;
    const recent = data.games.filter(x => x.player === p.name).slice(1, 4);
    const statBlock = g.dnp
      ? '<p class="pinoy-wait">Did not play</p>'
      : `<div class="pinoy-big">
          <div><strong>${g.pts ?? '-'}</strong><span>PTS</span></div>
          <div><strong>${g.reb ?? '-'}</strong><span>REB</span></div>
          <div><strong>${g.ast ?? '-'}</strong><span>AST</span></div>
        </div>
        <div class="pinoy-small${g.pm == null ? '' : ' has-pm'}">
          <span><b>${esc(g.min) || '-'}</b> MIN</span>
          <span><b>${shot(g.fgm, g.fga) || '-'}</b> FG</span>
          <span><b>${shot(g.tpm, g.tpa) || '-'}</b> 3PT</span>
          <span><b>${shot(g.ftm, g.fta) || '-'}</b> FT</span>
          ${g.pm == null ? '' : `<span><b>${signed(g.pm)}</b> +/-</span>`}
        </div>`;
    const gameLine = g.box
      ? `<button class="pinoy-game" data-box="${esc(g.box)}">${day(g.date)} · ${gameText(g)}${comp(g, p)} <span>Box score &rarr;</span></button>`
      : `<p class="pinoy-game">${day(g.date)} · ${gameText(g)}${comp(g, p)}</p>`;
    return `<article class="pinoy">
      ${head(p, logo, teamLine)}
      ${avgBlock(p.averages)}
      ${missedNote(p.missed)}
      <p class="pinoy-label">${p.missed ? 'Last game played' : 'Latest game'}</p>
      ${gameLine}
      ${statBlock}
      ${recent.length ? `<ul class="pinoy-recent">${recent.map(r => `
        <li>${r.box ? `<button data-box="${esc(r.box)}">` : '<span>'}
          <span>${day(r.date)} ${r.where} ${esc(r.opponent)}${comp(r, p)}</span>
          <b>${r.dnp ? 'DNP' : `${r.pts ?? 0} PTS · ${r.reb ?? 0} REB · ${r.ast ?? 0} AST${r.pm == null ? '' : `<small>${signed(r.pm)} +/-</small>`}`}</b>
        ${r.box ? '</button>' : '</span>'}</li>`).join('')}</ul>` : ''}
    </article>`;
  }

  const group = options.group || (p => [p.league, p.league_name]);
  const groupKey = p => group(p)[0];

  function show(league) {
    tabs.querySelectorAll('button').forEach(b => b.setAttribute('aria-selected', b.dataset.league === league));
    const players = data.players.filter(p => league === '*' || groupKey(p) === league)
      .sort((a, b) => (b.last?.date || '').localeCompare(a.last?.date || '') || a.name.localeCompare(b.name));
    grid.innerHTML = players.map(playerCard).join('');
  }

  const leagues = [...new Map(data.players.map(group)).entries()];
  if (options.group) leagues.sort((a, b) => a[0].localeCompare(b[0]));
  tabs.innerHTML = leagues.map(([key, name]) =>
    `<button role="tab" data-league="${esc(key)}">${esc(name)}<span>${data.players.filter(p => groupKey(p) === key).length}</span></button>`).join('');
  tabs.addEventListener('click', e => { const b = e.target.closest('button'); if (b) show(b.dataset.league); });
  grid.addEventListener('click', e => {
    const b = e.target.closest('[data-box]');
    if (b && window.openBoxScore) window.openBoxScore(b.dataset.box);
  });
  if (leagues.length < 2 || options.tabs === false) tabs.style.display = 'none'; // one grid: no need for tabs
  show(options.tabs === false ? '*' : leagues[0][0]);
  section.hidden = false;
}

playerSection('nba-pinoys', 'data/nba_pinoys.json');
playerSection('abroad', 'data/abroad.json', { tabs: false });
playerSection('pinoys', 'data/pinoys.json');
// US NCAA: a tab per division (league_name is 'NCAA D1', 'NCAA D2' or 'NCAA D3')
const DIVISIONS = { d1: 'Division I', d2: 'Division II', d3: 'Division III' };
playerSection('college', 'data/college.json', {
  group: p => {
    const d = ((p.league_name || '').match(/D[123]/i) || ['D1'])[0].toLowerCase();
    return [d, DIVISIONS[d]];
  },
});
