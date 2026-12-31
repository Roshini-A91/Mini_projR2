'use strict';
function codeBox(label, code) {
  return `<div class="code"><div class="row"><b>${esc(label)}</b><button class="copy">${icon('copy', 15)}Copy</button></div><pre>${esc(code)}</pre></div>`;
}
function bindCopy() {
  $$('.copy').forEach(
    (b) => (b.onclick = () => copyText(b.closest('.code').querySelector('pre').textContent)),
  );
}
function docs(root) {
  const routes = [
    ['GET', 'health', 'Service and model status'],
    ['GET', 'model-info', 'Model, metrics, features and examples'],
    ['GET', 'evaluation', 'Matching held-out results'],
    ['GET', 'paper', 'Extracted manuscript values'],
    ['POST', 'columns', 'JSON header array'],
    ['GET', 'template.csv', 'Example sensor data'],
    [
      'POST',
      'predict?methods=shap,lime,counterfactual',
      'One reading. Use methods=none to omit explanations. Append &save=1 to store.',
    ],
    ['POST', 'explain', 'Explanations and trust only'],
    [
      'POST',
      'import-csv?save=1',
      'UTF-8 text/csv up to 25,000 rows per request. Omit save to preview risk only.',
    ],
    [
      'POST',
      'import-details',
      'Compute exact trust and drivers with trained_at and rows containing input plus optional reading_id.',
    ],
    ['POST', 'batch-predict?save=1&source=upload', 'Array of 1 to 500 readings. Omit save to preview.'],
    ['POST', 'ingest', 'One reading or array. Machine ID required.'],
    ['GET', 'fleet', 'Latest reading for every machine'],
    ['GET', 'machines/{id}/history', 'Most recent 200 readings'],
    ['POST', 'demo/load', 'Reload synthetic history'],
    [
      'DELETE',
      'fleet?source=demo',
      'Clear only the selected source. Also accepts upload, ingest, manual, simulation and all.',
    ],
    ['POST', 'retrain', 'Send labelled CSV as text/csv'],
    ['GET', 'retrain/status', 'Training progress and backup availability'],
    ['POST', 'retrain/restore', 'Restore previous model'],
  ];
  root.innerHTML =
    head('Connect & API', 'Local REST interface · ' + location.origin) +
    note(
      'The server listens on this computer only. Use a local collector to submit sensor readings. This app does not control equipment.',
    ) +
    card('Send a reading', snippets()) +
    card(
      'Sensor contract',
      table(
        ['JSON field', 'Type or range', 'Unit', 'Required'],
        info.features.map((f, i) => [
          esc(f.name),
          i ? f.min + ' – ' + num(f.max) : 'L / M / H',
          esc(f.unit) || '—',
          f.optional ? 'No' : 'Yes',
        ]),
      ) +
        '<p>Use JSON numbers for measurements. Supply an optional ISO 8601 timestamp. Times without an offset are treated as UTC.</p>',
    ) +
    card(
      'Endpoint reference',
      table(
        ['Method', 'Address', 'Purpose', ''],
        routes.map(([verb, path, description], i) => [
          tag(verb, verb === 'DELETE' ? 'red' : verb === 'POST' ? 'teal' : 'blue'),
          '<code>/api/' + esc(path) + '</code>',
          esc(description),
          `<button data-url="${i}" aria-label="Copy ${esc(path)} URL">${icon('copy', 16)} Copy</button>`,
        ]),
      ),
    );
  bindCopy();
  $$('[data-url]').forEach(
    (b) => (b.onclick = () => copyText(location.origin + '/api/' + routes[b.dataset.url][1])),
  );
}
