'use strict';
function plot(label, w, h, body, cls = 'chart') {
  return `<svg class="${cls}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(label)}">${body}</svg>`;
}
function spark(values, color = 'blue') {
  const mn = Math.min(...values),
    span = Math.max(...values) - mn || 1;
  const pts = values
    .map((v, i) =>
      [(i * 96) / Math.max(1, values.length - 1) + 2, 24 - (21 * (v - mn)) / span].join(','),
    )
    .join(' ');
  return plot(
    'Recent readings',
    100,
    28,
    `<polygon points="2,27 ${pts} 98,27" fill="var(--${color})" opacity=".1"/><polyline points="${pts}" stroke="var(--${color})" stroke-width="1.7" fill="none" stroke-linejoin="round"/>`,
    'spark',
  );
}
function histogram(values, labels, colors) {
  const w = 430,
    h = 195,
    step = 390 / values.length,
    m = Math.max(4, Math.ceil(Math.max(...values) / 4) * 4);
  let s = '';
  for (let i = 0; i <= 4; i++) {
    let y = 158 - i * 35;
    s += `<path d="M30 ${y}h395" stroke="var(--line)" stroke-dasharray="4 4"/><text x="21" y="${y + 4}" text-anchor="end">${num((m * i) / 4)}</text>`;
  }
  values.forEach((v, i) => {
    const x = 30 + step * (i + 0.5),
      width = Math.min(48, step * 0.66),
      height = (140 * v) / m;
    s += `<rect class="grow" x="${x - width / 2}" y="${158 - height}" width="${width}" height="${height}" rx="5" fill="var(--${colors[i] || 'blue'})"><title>${esc(labels[i])} · ${num(v)}</title></rect><text x="${x}" y="${150 - height}" class="value" text-anchor="middle">${num(v)}</text><text x="${x}" y="181" text-anchor="middle">${esc(labels[i])}</text>`;
  });
  return plot('Histogram. ' + labels.map((l, i) => l + ' ' + values[i]).join(', '), w, h, s);
}
function donut(f) {
  let a = 0,
    s = '<circle cx="76" cy="76" r="61" fill="none" stroke="var(--line)" stroke-width="18"/>';
  for (const [k, v] of Object.entries(f.tiers)) {
    if (!v) continue;
    let len = (100 * v) / f.count;
    s += `<circle cx="76" cy="76" r="61" fill="none" pathLength="100" stroke="var(--${trustColor(k)})" stroke-width="18" stroke-dasharray="${Math.max(len * 0.5, len - 0.45)} 101" stroke-dashoffset="${-a}" transform="rotate(-90 76 76)"/>`;
    a += len;
  }
  return `<div class="donut">${plot('Trust tier counts', 152, 152, s + `<text x="76" y="78" class="large" text-anchor="middle">${num(f.count)}</text><text x="76" y="97" text-anchor="middle">Machines</text>`)}<div>${Object.entries(
    f.tiers,
  )
    .map(
      ([k, v]) =>
        `<div class="legend"><i style="background:var(--${trustColor(k)})"></i>${k}<b>${v}</b></div>`,
    )
    .join('')}</div></div>`;
}
function meter(x, color = 'blue', markers = []) {
  return `<div class="meter"><div class="grow" style="width:${100 * (x ?? 0)}%;background:var(--${color})"></div>${markers
    .filter((m) => m != null)
    .map((m) => `<i style="left:${m * 100}%"></i>`)
    .join('')}</div>`;
}
function bar(label, value, text, color = 'blue') {
  return `<div class="bar"><div class="row"><span>${esc(label)}</span><b>${esc(text)}</b></div>${meter(value, color)}</div>`;
}
function lineChart(label, series, kind = 'unit') {
  let s = '';
  const w = 480,
    height = 220;
  for (let i = 0; i <= 4; i++) {
    const y = 185 - i * 41;
    s += `<path d="M42 ${y}h420" stroke="var(--line)" stroke-dasharray="4 4"/><text x="34" y="${y + 4}" text-anchor="end">${i * 25}%</text>`;
  }
  if (kind === 'time') {
    const n = series[0][0].length;
    const count = Math.min(5, n);
    for (let j = 0; j < count; j++) {
      const idx = Math.round(((n - 1) * j) / Math.max(1, count - 1));
      s += `<text x="${42 + (420 * idx) / Math.max(1, n - 1)}" y="209" text-anchor="middle">${idx + 1}</text>`;
    }
  } else {
    for (let i = 0; i <= 4; i++)
      s += `<text x="${42 + 105 * i}" y="209" text-anchor="middle">${i * 25}%</text>`;
  }
  if (kind === 'unit') s += '<path d="M42 185L462 21" stroke="var(--muted)" stroke-dasharray="4 5"/>';
  if (kind === 'time') s += '<path d="M42 103h420" stroke="var(--orange)" stroke-dasharray="5 5"/>';
  series.forEach(([pairs, color]) => {
    let pts = pairs.map(([x, y]) => [42 + x * 420, 185 - y * 164].join(',')).join(' ');
    if (kind === 'time')
      s += `<polygon points="42,185 ${pts} 462,185" fill="var(--blue)" opacity=".09"/>`;
    s += `<polyline points="${pts}" fill="none" stroke="var(--${color})" stroke-width="2.7" stroke-linejoin="round"/>`;
    if (pairs.length < 60)
      s += pairs
        .map(
          ([x, y]) =>
            `<circle cx="${42 + x * 420}" cy="${185 - y * 164}" r="3.5" fill="var(--${color})"><title>${pct(y, 2)}</title></circle>`,
        )
        .join('');
  });
  return plot(label, w, height, s);
}
function gauge(p, color) {
  const parts = [
    [0, 0.25, 'green'],
    [0.25, 0.5, 'gold'],
    [0.5, 0.8, 'orange'],
    [0.8, 1, 'red'],
  ];
  let s = parts
    .map(
      ([a, b, c]) =>
        `<path d="M18 116A100 100 0 0 1 218 116" fill="none" stroke="var(--${c})" stroke-width="14" pathLength="100" stroke-dasharray="${(b - a) * 100 - 0.6} 101" stroke-dashoffset="${-100 * a}"/>`,
    )
    .join('');
  s += `<g class="needle" style="--angle:${p * 180}deg"><path d="M4 116l29-6v12z" fill="var(--ink)" stroke="var(--paper)" stroke-width="2"/></g><text x="118" y="99" class="large" text-anchor="middle">${pct(p, 2)}</text><text x="118" y="120" text-anchor="middle">Failure probability</text>`;
  return plot('Failure probability ' + pct(p, 2), 236, 134, s, 'gauge');
}
function signed(weights) {
  const max = Math.max(...weights.map((x) => Math.abs(x.value))) || 1;
  return weights
    .map(
      ({ feature: k, value: v }) =>
        `<div class="signed"><span>${esc(feature(k))}</span><div><i class="grow" style="width:${(50 * Math.abs(v)) / max}%;${v < 0 ? 'right' : 'left'}:50%;background:var(--${v < 0 ? 'teal' : 'orange'})"></i></div><b>${v > 0 ? '+' : ''}${fix(v, 4)}</b></div>`,
    )
    .join('');
}
