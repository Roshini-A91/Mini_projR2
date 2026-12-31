'use strict';
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const esc = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const fix = (n, d = 3) => (n == null ? '—' : Number(n).toFixed(d));
const pct = (n, d = 1) =>
  n == null
    ? '—'
    : fix(n * 100, (n > 0 && n < 0.001) || (n < 1 && n > 0.999) ? Math.max(d, 2) : d) + '%';
const num = (n) => Number(n).toLocaleString('en-US');
const pretty = (s) =>
  String(s)
    .replaceAll('_', ' ')
    .replace(/^./, (v) => v.toUpperCase());
const timeOf = (t) => new Date(t).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
const paths = {
  overview: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  analyze: 'M22 12h-4l-3 8L9 4l-3 8H2',
  import: 'M4 15v5h16v-5 M12 16V3m-5 5 5-5 5 5',
  live: 'M3 4h18v13H3z M8 21h8m-4-4v4 M6 11h3l2-4 3 7 2-3h2',
  model: 'M3 3v18h18M8 16v-5m5 5V5m5 11V8',
  paper: 'M5 3h10l5 5v13H5z M14 3v6h6M9 13h7m-7 4h5',
  docs: 'M7 7l-5 5 5 5m10-10 5 5-5 5M14 3l-4 18',
  moon: 'M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z',
  sun: 'M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  bell: 'M5 10a7 7 0 0 1 14 0v5l2 3H3l2-3zM10 21h4',
  menu: 'M3 6h18M3 12h18M3 18h18',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  next: 'M9 6l6 6-6 6',
  reload: 'M20 10a8 8 0 1 0 0 5M20 4v6h-6',
  machine: 'M3 3h18v7H3zM3 14h18v7H3zM7 6.5h1M7 17.5h1',
  warning: 'M12 3 2 21h20L12 3Zm0 6v5m0 3v.3',
  critical: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v6m0 3v.4',
  check: 'M12 2 3 6v6q0 6 9 10 9-4 9-10V6ZM8 12l3 3 5-6',
  download: 'M4 16v5h16v-5M12 3v13m-5-5 5 5 5-5',
  print: 'M6 9V3h12v6M6 17H3V9h18v8h-3m-12-3h12v7H6z',
  copy: 'M9 9h12v12H9ZM15 6V3H3v12h3',
  play: 'M6 3v18l14-9Z',
  pause: 'M7 5v14M17 5v14',
  info: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-9v.4',
  chip: 'M5 5h14v14H5ZM9 9h6v6H9ZM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
};
const icon = (name, size = 19) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
let info,
  current,
  cleanup = () => {},
  nextReading = null,
  toastTimer,
  renderIdx = 0;
const feature = (k) => info.features.find((f) => f.name === k)?.label || pretty(k);
const names = {
  overview: 'Overview',
  analyze: 'Analyze',
  import: 'Import data',
  live: 'Live monitor',
  model: 'Model & evaluation',
  paper: 'Conference results',
  docs: 'Connect & API',
};
function toast(message) {
  clearTimeout(toastTimer);
  $('#toast').textContent = message;
  $('#toast').classList.add('show');
  toastTimer = setTimeout(() => $('#toast').classList.remove('show'), 4200);
}
async function api(path, body, method) {
  const csv = typeof body === 'string';
  const res = await fetch('/api/' + path, {
    method: method || (body === undefined ? 'GET' : 'POST'),
    headers: { 'Content-Type': csv ? 'text/csv' : 'application/json' },
    body: csv ? body : JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw Error(data.error || res.statusText);
  return data;
}
function modal(title, body) {
  $('#modaltitle').textContent = title;
  $('#panel').innerHTML = body;
  $('#modal').showModal();
}
function head(title, sub, actions = '') {
  return `<div class="pagehead row"><div><h1>${esc(title)}</h1><p>${esc(sub)}</p></div><div class="buttons">${actions}</div></div>`;
}
function card(title, body, action = '', cls = '') {
  return `<section class="card ${cls}"><div class="row cap"><h2>${esc(title)}</h2>${action}</div>${body}</section>`;
}
function table(labels, rows, cls = '') {
  return `<div class="scroll"><table class="${cls}"><thead><tr>${labels.map((l) => `<th>${l}</th>`).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function tag(text, color = 'blue') {
  return `<span class="tag ${color}">${esc(text)}</span>`;
}
const riskColor = (r) =>
  ({ low: 'green', moderate: 'gold', high: 'orange', critical: 'red' })[r] || 'gray';
const trustColor = (t) => ({ High: 'teal', Medium: 'gold', Low: 'red' })[t] || 'gray';
function note(text, kind = 'blue') {
  return `<div class="notice ${kind}">${icon('info', 17)}<span>${esc(text)}</span></div>`;
}
function kpis(items) {
  return `<div class="kpis" style="--n:${items.length}">${items.map(([label, value, symbol, color = 'blue']) => `<div class="card kpi"><div class="line"><span class="token ${color}">${icon(symbol, 17)}</span>${esc(label)}</div><strong>${esc(value)}</strong></div>`).join('')}</div>`;
}
function loadReading(row) {
  nextReading = {
    machine_id: row.machine_id || '',
    ...Object.fromEntries(info.features.map((f) => [f.name, row[f.name]])),
  };
  $('#modal').close();
  if (current === 'analyze') navigate();
  else location.hash = 'analyze';
}
function saveFile(name, text, type) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast('Copied to clipboard');
  } catch {
    modal('Copy text', `<textarea aria-label="Text to copy" readonly>${esc(text)}</textarea>`);
    $('#panel textarea').select();
  }
}
