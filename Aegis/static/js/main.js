'use strict';
const views = { overview, analyze, import: importData, live, model, paper, docs };
$('#nav').innerHTML = Object.entries(names)
  .map(
    ([key, label], i) =>
      (i === 0 ? '<small>Workspace</small>' : i === 4 ? '<small>Research</small>' : '') +
      `<a href="#${key}" data-view="${key}">${icon(key)}${label}${key === 'live' ? '<i class="dot"></i>' : ''}</a>`,
  )
  .join('');
function theme(dark) {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  $('#theme').innerHTML =
    icon(dark ? 'sun' : 'moon') + (dark ? 'Light mode' : 'Dark mode') + '<i class="switch"></i>';
}
theme(
  localStorage.theme ? localStorage.theme === 'dark' : matchMedia('(prefers-color-scheme:dark)').matches,
);
$('#theme').onclick = () => {
  theme(document.documentElement.dataset.theme !== 'dark');
  localStorage.theme = document.documentElement.dataset.theme;
};
function sidebar(show) {
  document.body.classList.toggle('expanded', show);
  $('#menu').setAttribute('aria-expanded', show);
}
$('#menu').innerHTML = icon('menu');
$('#menu').onclick = () => sidebar(!document.body.classList.contains('expanded'));
$('#shade').onclick = () => sidebar(false);
$('#nav').onclick = () => sidebar(false);
$('#search').innerHTML = icon('search', 17) + '<span>Search machines</span><kbd>/</kbd>';
$('#alerts').innerHTML = icon('bell', 20);
$('#close').onclick = () => $('#modal').close();
$('#modal').onclick = (e) => {
  if (e.target === $('#modal') && e.offsetX < 0) $('#modal').close();
};
$('#search').onclick = async () => {
  const f = await api('fleet');
  modal(
    'Find a machine',
    '<input id="term" aria-label="Machine name" placeholder="Search by machine ID"><div id="matches"></div>',
  );
  $('#term').focus();
  function update() {
    const rows = f.machines
      .filter((x) => x.machine_id.toLowerCase().includes($('#term').value.trim().toLowerCase()))
      .slice(0, 30);
    $('#matches').innerHTML = rows.length
      ? rows
          .map(
            (r, i) =>
              `<button data-pick="${i}">${esc(r.machine_id)} ${tag(pct(r.prob), riskColor(r.risk_level))}</button>`,
          )
          .join('')
      : '<p>No matching machines.</p>';
    $$('[data-pick]').forEach((b) => (b.onclick = () => loadReading(rows[b.dataset.pick])));
  }
  $('#term').oninput = update;
  update();
};
$('#alerts').onclick = async () => modal('Recent alerts', alertFeed((await api('fleet')).alerts));
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') sidebar(false);
  if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(e.target.tagName) && !$('#modal').open) {
    e.preventDefault();
    $('#search').click();
  }
});
window.addEventListener('unhandledrejection', (e) => toast(e.reason?.message || 'Request failed.'));
async function navigate() {
  const token = ++renderIdx;
  clearTimeout(toastTimer);
  $('#toast').classList.remove('show');
  cleanup();
  cleanup = () => {};
  sidebar(false);
  const hash = location.hash.slice(1);
  current = Object.hasOwn(views, hash) ? hash : 'overview';
  document.title = names[current] + ' · Aegis';
  $('#location').textContent = names[current];
  $$('[data-view]').forEach((a) =>
    a.dataset.view === current
      ? a.setAttribute('aria-current', 'page')
      : a.removeAttribute('aria-current'),
  );
  const root = document.createElement('div');
  root.className = 'view ' + current;
  root.innerHTML = '<div class="skeleton"></div>';
  $('#main').replaceChildren(root);
  window.scrollTo(0, 0);
  try {
    if (!info || (await api('health')).trained_at !== info.trained_at) info = await api('model-info');
    if (token !== renderIdx) return;
    $('#source').textContent =
      (info.source === 'synthetic' ? 'Synthetic data' : 'Uploaded data') + ' · Local';
    $('#foot').textContent =
      (info.source === 'synthetic'
        ? 'Trained on synthetic data. Metrics describe this simulation only. '
        : 'Trained on locally supplied data. ') + 'Decision support only. No field validation.';
    await views[current](root);
  } catch (e) {
    root.innerHTML = note(e.message, 'red') + '<button id="retry">Retry</button>';
    root.querySelector('#retry').onclick = navigate;
  }
}
window.addEventListener('hashchange', navigate);
navigate();
