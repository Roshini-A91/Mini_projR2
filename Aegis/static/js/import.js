'use strict';

// Keep the most recent results in this tab so opening Analyze does not force a re-import.
let lastImport = null;
function importData(root) {
  root.innerHTML =
    head(
      'Import data',
      'Score all readings together. View the evidence for any machine.',
      '<a class="btn" href="/api/template.csv">' + icon('download', 16) + 'CSV template</a>',
    ) +
    `<div class="grid two">${card(
      'Sensor readings',
      `<label id="drop" class="drop">${icon('import', 28)}<b>Drop a CSV or choose a file</b>
      <small id="filename">Comma-separated, UTF-8</small><input id="file" type="file" accept=".csv,text/csv"></label>
      <label>Or paste CSV<textarea id="paste" placeholder="Type,Air temperature [K],Process temperature [K],RPM,Torque [Nm],Tool wear [min]"></textarea></label>`,
      '<button class="link" id="samplecsv">Try sample</button>',
    )}
      ${card(
        'Column mapping',
        `<div id="mapping"><p>Choose a file or paste readings to preview the column mapping.</p></div>
        <label class="checkbox"><input type="checkbox" id="persist"> Save valid readings to fleet</label>
        <button id="score" class="primary wide" disabled>Score readings</button>
        <progress aria-label="Import progress" id="progress" hidden></progress>
        <small id="count" role="status"></small>`,
      )}</div>
      <div id="results"></div>`;
  let source = null,
    worker,
    timer,
    active = true,
    rev = 0,
    busy = false,
    batch,
    visible = [];
  let detailsBusy = false,
    detailFailed = false,
    allDetails = false,
    sort = 'row',
    order = 1,
    filter = 'all',
    page = 0;
  const collator = new Intl.Collator('en', { numeric: true });
  cleanup = () => {
    active = false;
    worker?.terminate();
    clearTimeout(timer);
  };
  function reset() {
    clearTimeout(timer);
    worker?.terminate();
    rev++;
    lastImport = null;
    source = null;
    batch = null;
    visible = [];
    detailFailed = false;
    allDetails = false;
    $('#score').disabled = true;
    $('#score').textContent = 'Score readings';
    $('#results').innerHTML = '';
    $('#count').textContent = '';
    $('#progress').hidden = true;
  }
  function error(message) {
    $('#mapping').innerHTML = note(message, 'red');
    $('#score').disabled = true;
  }
  function preview(file) {
    if (!file || busy || !active) return;
    reset();
    const requestId = rev,
      start = performance.now();
    if (typeof file !== 'string') {
      $('#paste').value = '';
      $('#filename').textContent = file.name;
    } else $('#filename').textContent = 'Comma-separated, UTF-8';
    $('#mapping').innerHTML = '<p>Reading columns…</p>';
    worker = new Worker('/static/js/csv-worker.js');
    worker.onerror = () => {
      if (active && rev === requestId) error('Could not read this file. Try a UTF-8 CSV.');
    };
    worker.onmessage = async ({ data }) => {
      if (!active || rev !== requestId) return;
      worker.terminate();
      if (data.error) return error(data.error);
      try {
        const report = await api('columns', { columns: data.headers });
        if (!active || rev !== requestId) return;
        source = data;
        source.previewMs = performance.now() - start;
        $('#mapping').innerHTML =
          table(
            ['CSV header', 'Mapped field'],
            Object.entries(report.matched).map(([h, k]) => [esc(h), esc(feature(k))]),
          ) +
          (report.ignored.length ? note('Ignored · ' + report.ignored.join(', ')) : '') +
          (report.imputed.length ? note('Will be imputed · ' + report.imputed.join(', '), 'gold') : '') +
          (report.missing.length ? note('Missing · ' + report.missing.join(', '), 'red') : '') +
          '<p>' +
          num(data.count) +
          ' readings</p>';
        $('#score').disabled = !!report.missing.length;
      } catch (e) {
        if (active && rev === requestId) error(e.message);
      }
    };
    worker.postMessage(file);
  }
  $('#paste').oninput = () => {
    $('#file').value = '';
    reset();
    $('#mapping').innerHTML = '<p>Paste CSV readings with a header row.</p>';
    $('#filename').textContent = 'Comma-separated, UTF-8';
    timer = setTimeout(() => preview($('#paste').value), 150);
  };
  $('#samplecsv').onclick = async () => {
    reset();
    const id = rev;
    const text = await (await fetch('/api/template.csv')).text();
    if (!active || rev !== id) return;
    $('#paste').value = text;
    $('#file').value = '';
    preview(text);
  };
  $('#file').onchange = (e) => preview(e.target.files[0]);
  $('#drop').ondragover = (e) => e.preventDefault();
  $('#drop').ondrop = (e) => {
    e.preventDefault();
    preview(e.dataTransfer.files[0]);
  };
  $('#score').onclick = async () => {
    if (!source || busy) return;
    const save = $('#persist').checked,
      started = performance.now();
    const controls = $$('#score,#paste,#samplecsv,#file,#persist');
    rev++;
    busy = true;
    lastImport = null;
    detailFailed = false;
    allDetails = false;
    controls.forEach((b) => (b.disabled = true));
    $('#score').textContent = 'Scoring…';
    $('#results').innerHTML = '';
    batch = {
      rows: [],
      saved: save,
      details: 0,
      filename: $('#filename').textContent,
      version: null,
      complete: false,
    };
    const progress = $('#progress');
    progress.hidden = false;
    progress.removeAttribute('value');
    progress.max = source.count;
    page = 0;
    filter = 'all';
    sort = 'row';
    order = 1;
    try {
      for (const chunk of source.chunks) {
        if (!active) return;
        $('#count').textContent = 'Scoring ' + num(source.count) + ' readings…';
        const headers = { 'Content-Type': 'text/csv' };
        if (batch.version) headers['X-Aegis-Model'] = batch.version;
        const response = await fetch('/api/import-csv?save=' + Number(save), {
          method: 'POST',
          headers,
          body: chunk,
        });
        const data = await response.json();
        if (!active) return;
        if (!response.ok) throw Error(data.error || 'Import failed.');
        batch.version = data.trained_at;
        const offset = batch.rows.length;
        for (const r of data.results) {
          r.row += offset;
          batch.rows.push(r);
        }
        progress.value = batch.rows.length;
      }
      batch.complete = true;
    } catch (e) {
      batch.error = e.message;
    } finally {
      if (active) {
        busy = false;
        controls.forEach((b) => (b.disabled = false));
        $('#score').textContent = 'Score readings';
        progress.hidden = true;
        batch.valid = batch.rows.filter((r) => r.ok);
        batch.atRisk = batch.valid.filter((r) => r.probability >= 0.5).length;
        if (batch.rows.length) {
          lastImport = batch;
          paint();
          batch.ms = performance.now() - started + source.previewMs;
        }
        showSummary();
        if (save && batch.valid.length) {
          $('#score').disabled = true;
          $('#score').textContent = 'Saved to fleet';
        }
      }
    }
  };
  function showSummary() {
    const n = batch.rows.length;
    $('#count').textContent = batch.complete
      ? num(n) +
        ' rows processed in ' +
        fix(batch.ms / 1000, 2) +
        ' s' +
        (batch.saved ? ' · ' + num(batch.valid.length) + ' saved' : '')
      : (n ? 'Partial import. ' + num(n) + ' rows processed. ' : '') + (batch.error || '');
  }
  function original(r) {
    const input = { ...r.input, machine_id: r.machine_id };
    for (const k of r.imputed) delete input[k];
    return input;
  }
  function detailState() {
    const count = $('#detailCount'),
      button = $('#full');
    if (!count || !batch) return;
    const n = batch.valid.length,
      left = n - batch.details;
    count.textContent = detailFailed
      ? 'Details paused. ' + batch.detailError
      : 'Trust and top drivers · ' +
        num(batch.details) +
        ' of ' +
        num(n) +
        (left ? (allDetails ? ' · Calculating all rows' : ' · Visible rows load first') : ' · Complete');
    button.hidden = left === 0;
    button.textContent = allDetails
      ? 'Pause full analysis'
      : detailFailed
        ? 'Retry details'
        : 'Calculate all details';
  }
  // Give priority to the current page. Secondary calculations never change the risk.
  async function fillDetails() {
    if (!active || !batch || detailsBusy || detailFailed || busy) return;
    const id = rev;
    const items = visible.filter((r) => r.ok && r.trust == null).slice(0, 3);
    if (!items.length && allDetails) {
      while (batch.cursor < batch.valid.length && items.length < 5) {
        const r = batch.valid[batch.cursor++];
        if (r.trust == null) items.push(r);
      }
    }
    if (!items.length) {
      detailState();
      return;
    }
    detailsBusy = true;
    try {
      const data = await api('import-details', {
        trained_at: batch.version,
        rows: items.map((r) => ({ input: original(r), reading_id: r.reading_id })),
      });
      if (!active || id !== rev) return;
      items.forEach((r, i) => {
        Object.assign(r, data.results[i]);
        batch.details++;
        const cell = $('[data-detail="' + r.row + '"]');
        if (cell) {
          cell.textContent = pct(r.trust);
          cell.nextElementSibling.textContent = r.tier;
          cell.nextElementSibling.nextElementSibling.textContent = feature(r.top_driver);
        }
      });
    } catch (e) {
      if (active && id === rev) {
        detailFailed = true;
        batch.detailError = e.message;
        allDetails = false;
        batch.cursor = 0;
      }
    } finally {
      detailsBusy = false;
      if (active && batch && !busy) {
        detailState();
        if (!detailFailed) setTimeout(fillDetails, 0);
      }
    }
  }
  function paint() {
    const results = batch.rows,
      valid = batch.valid;
    let arr = results.filter(
      (r) => filter === 'all' || (filter === 'invalid' ? !r.ok : r.risk_level === filter),
    );
    if (sort === 'row') {
      if (order < 0) arr.reverse();
    } else {
      const numeric = ['probability', 'trust'].includes(sort);
      arr.sort((a, b) => {
        if (a[sort] == null || b[sort] == null) return Number(a[sort] == null) - Number(b[sort] == null);
        return order * (numeric ? a[sort] - b[sort] : collator.compare(a[sort], b[sort]));
      });
    }
    visible = arr.slice(page * 12, page * 12 + 12);
    batch.cursor ??= 0;
    batch.view = { page, filter, sort, order };
    const names = {
      row: 'Row',
      machine_id: 'Machine ID',
      probability: 'Risk',
      trust: 'Trust',
      tier: 'Tier',
      top_driver: 'Top driver',
    };
    $('#results').innerHTML =
      kpis([
        ['Rows', num(results.length), 'machine'],
        ['Valid', num(valid.length), 'check', 'teal'],
        ['Errors', num(results.length - valid.length), 'warning', 'orange'],
        ['At risk', num(batch.atRisk), 'critical', 'red'],
      ]) +
      card(
        'Scored readings',
        `<div class="row detailStatus"><small id="detailCount" role="status"></small><button class="link" id="full"></button></div>
        <div class="scroll"><table><thead><tr>
        ${Object.entries(names)
          .map(
            ([k, name]) =>
              `<th><button class="link" data-sort="${k}">${name} ${k === sort ? (order > 0 ? '↑' : '↓') : ''}</button></th>`,
          )
          .join('')}
        <th>Notes</th><th></th></tr></thead><tbody>
        ${visible
          .map(
            (r, i) => `<tr>
          <td>${r.row}</td><td>${esc(r.machine_id || '—')}</td>
          <td>${r.ok ? tag(pct(r.probability, 2), riskColor(r.risk_level)) : '—'}</td>
          <td data-detail="${r.row}">${pct(r.trust)}</td><td>${esc(r.tier || '—')}</td>
          <td>${r.top_driver ? esc(feature(r.top_driver)) : '—'}</td>
          <td>${esc(r.ok ? r.warnings.join(' ') : r.error)}</td>
          <td>${r.ok ? `<button class="link" data-read="${i}">Analyze</button>` : ''}</td>
        </tr>`,
          )
          .join('')}</tbody></table></div>
        <div class="row pager"><button id="prev" ${page ? '' : 'disabled'}>Previous</button>${page + 1} / ${Math.max(1, Math.ceil(arr.length / 12))}<button id="next" ${arr.length > 12 * (page + 1) ? '' : 'disabled'}>Next</button></div>
        <small>Risk scores are ready for every valid row. A dash means trust hasn’t been calculated. Exports include completed details.</small>`,
        `<div class="buttons"><select aria-label="Filter results" id="filter">${['all', 'low', 'moderate', 'high', 'critical', 'invalid'].map((s) => `<option value="${s}" ${s === filter ? 'selected' : ''}>${pretty(s)}</option>`).join('')}</select><button id="export">Export CSV</button></div>`,
      );
    $('#filter').onchange = (e) => {
      filter = e.target.value;
      page = 0;
      paint();
    };
    $('#prev').onclick = () => {
      page--;
      paint();
    };
    $('#next').onclick = () => {
      page++;
      paint();
    };
    $$('[data-sort]').forEach(
      (b) =>
        (b.onclick = () => {
          order = b.dataset.sort === sort ? -order : 1;
          sort = b.dataset.sort;
          page = 0;
          paint();
        }),
    );
    $$('[data-read]').forEach((b) => (b.onclick = () => loadReading(original(visible[b.dataset.read]))));
    $('#full').onclick = () => {
      if (!allDetails) batch.cursor = 0;
      allDetails = !allDetails;
      detailFailed = false;
      detailState();
      fillDetails();
    };
    $('#export').onclick = () => {
      const keys = [
        'row',
        'machine_id',
        'probability',
        'trust',
        'tier',
        'risk_level',
        'top_driver',
        'imputed',
        'warnings',
        'error',
        'details_status',
      ];
      const csvCell = (v) =>
        '"' +
        String(v ?? '')
          .replace(/^[=+@-]/, "'$&")
          .replaceAll('"', '""') +
        '"';
      saveFile(
        'aegis-results.csv',
        [
          keys.join(','),
          ...arr.map((r) =>
            keys
              .map((k) =>
                csvCell(
                  k === 'details_status'
                    ? !r.ok
                      ? 'invalid'
                      : r.trust == null
                        ? 'not calculated'
                        : 'complete'
                    : r[k],
                ),
              )
              .join(','),
          ),
        ].join('\r\n'),
        'text/csv',
      );
    };
    detailState();
    setTimeout(fillDetails, 50);
  }
  if (lastImport && lastImport.version === info.trained_at) {
    batch = lastImport;
    ({ page, filter, sort, order } = batch.view);
    $('#filename').textContent = batch.filename;
    $('#mapping').innerHTML =
      '<p>Your most recent results are below. Choose another file to start a new import.</p><button id="forget">Clear results</button>';
    $('#forget').onclick = () => {
      reset();
      importData(root);
    };
    showSummary();
    paint();
  } else lastImport = null;
}
