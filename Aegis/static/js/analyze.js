'use strict';
function analyze(root) {
  const features = info.features;
  root.innerHTML =
    head(
      'Analyze a machine',
      'Estimate failure risk, inspect the evidence and explore possible changes.',
      '<button id="print" disabled>' + icon('print', 16) + 'Print report</button>',
    ) +
    `<div class="grid analysis"><section class="card inputs"><h2>Sensor readings</h2>
     <div class="samples">${['healthy', 'borderline', 'high'].map((k, i) => `<button data-example="${k}"><i class="spot ${['green', 'gold', 'red'][i]}"></i>${['Healthy', 'Borderline', 'High risk'][i]}</button>`).join('')}</div>
     <form id="analysisform"><div class="formgrid"><label>Machine ID<input name="machine_id" maxlength="80" placeholder="Optional"></label>
     <label>Machine type<select name="machine_type">${['L', 'M', 'H'].map((c) => `<option value="${c}">Class ${c}</option>`).join('')}</select></label>
     ${features
       .slice(1)
       .map(
         (f) =>
           `<label>${esc(f.label)}${f.optional ? ' *' : ''}<span class="unit"><input type="number" name="${esc(f.name)}" min="${f.min}" max="${f.max}" step="any" placeholder="${f.min}–${f.max}" ${f.optional ? '' : 'required'}><span>${esc(f.unit)}</span></span></label>`,
       )
       .join('')}</div>
     <small>* Optional readings use training medians when available.</small>
     <label class="checkbox"><input type="checkbox" id="save"> Save this reading to fleet</label>
     <button class="primary wide" id="run">${icon('analyze')}Run analysis</button>
     <p class="error" id="formerror" role="alert"></p></form></section>
     <div id="output" aria-live="polite"></div></div>
     <div id="explain" class="grid split"></div>`;
  const form = $('#analysisform');
  let seq = 0,
    timer,
    sim = 0;
  cleanup = () => {
    clearTimeout(timer);
    seq++;
    sim++;
  };
  function fill(sample, key) {
    for (const k of ['machine_id', ...features.map((f) => f.name)])
      form.elements[k].value = sample[k] ?? '';
    $$('[data-example]').forEach((b) => b.classList.toggle('selected', b.dataset.example === key));
  }
  function blank() {
    $('#output').innerHTML =
      `<section class="card empty"><img src="/static/motor.svg" alt=""><h2>Ready for analysis</h2><p>Choose an example or enter readings, then run the analysis to see risk and trust scores.</p></section>`;
    $('#explain').innerHTML = '';
    $('#print').disabled = true;
  }
  form.oninput = (e) => {
    if (e.target.id !== 'save') {
      $$('[data-example]').forEach((b) => b.classList.remove('selected'));
      blank();
      seq++;
      sim++;
      $('#run').disabled = false;
    }
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const id = ++seq;
    sim++;
    clearTimeout(timer);
    const row = Object.fromEntries(new FormData(form));
    features
      .slice(1)
      .forEach((f) => (row[f.name] === '' ? delete row[f.name] : (row[f.name] = Number(row[f.name]))));
    const save = $('#save').checked;
    $('#run').disabled = true;
    $('#formerror').textContent = '';
    $('#print').disabled = true;
    $('#output').innerHTML = '<div class="skeleton"></div>';
    $('#explain').innerHTML = '';
    try {
      const r = await api('predict' + (save ? '?save=1' : ''), row);
      if (id !== seq) return;
      if (save) {
        toast('Saved ' + r.machine_id);
        form.elements.machine_id.value = r.machine_id;
        $('#save').checked = false;
      }
      display(r);
    } catch (err) {
      if (id === seq) {
        blank();
        $('#formerror').textContent = err.message;
      }
    } finally {
      if (id === seq) $('#run').disabled = false;
    }
  };
  function display(r) {
    const p = r.prediction.failure_probability,
      t = r.trust,
      th = t.thresholds;
    const title = r.machine_id || 'Single reading';
    $('#print').disabled = false;
    $('#output').innerHTML =
      `<div class="card"><div class="row cap"><h2>${esc(title)}</h2><small>${fix(r.latency_ms, 0)} ms · ${esc(timeOf(r.timestamp))}</small></div>
      <div class="decision"><div>${gauge(p)}${tag(pretty(r.prediction.risk_level) + ' risk', riskColor(r.prediction.risk_level))}<p>${esc(r.prediction.label)}</p></div>
      <div class="trust"><div class="row"><h3>Trust Score</h3>${tag(t.tier_label, trustColor(t.tier))}</div><strong>${pct(t.score)}</strong>${meter(t.score, 'blue', [th.tau_l, th.tau_h])}
      <div class="row"><small>τ low ${fix(th.tau_l)}</small><small>τ high ${fix(th.tau_h)}</small></div>
      <p>Estimated correctness <b>${pct(t.estimated_probability_correct)}</b></p><small>Calibration estimate. Individual predictions can still be wrong.</small></div></div>
      <div class="component">${Object.entries(t.components)
        .map(([k, v]) => bar(pretty(k), v, pct(v), 'teal'))
        .join('')}</div>
      <div class="recommend"><div class="line">${icon('check')}<b>${esc(t.action)}</b></div><p>${esc(r.recommendation)}</p><small>Decision support only. No work order is sent.</small></div>
      ${r.warnings.map((s) => note(s, 'gold')).join('')}</div>`;
    const exp = r.explanations;
    $('#explain').innerHTML =
      card(
        'Explanation',
        `<div class="tabs">${['TreeSHAP', 'LIME', 'Counterfactual', 'Compare'].map((s, i) => `<button data-tab="${i}">${s}</button>`).join('')}</div><div id="method"></div><div class="printonly" id="printmethods"></div>`,
      ) +
      card(
        'What-if analysis',
        `<div class="row"><strong id="newrisk">${pct(p, 2)}</strong><span id="delta">Original risk</span></div><small>Move a slider to rescore a hypothetical reading.</small>
        ${features
          .filter((f) => f.actionable)
          .map(
            (
              f,
            ) => `<label class="slider"><span class="row">${esc(f.label)} <output>${fix(r.input[f.name], 2)} ${esc(f.unit)}</output></span>
          <input type="range" name="${esc(f.name)}" aria-label="What-if ${esc(f.label)}" min="${f.min}" max="${f.max}" value="${r.input[f.name]}" step="any"></label>`,
          )
          .join('')}<p id="simwarn"></p>`,
        '<button id="resetsim" class="link">Reset</button>',
      );
    const sh = exp.shap,
      lm = exp.lime,
      cf = exp.counterfactual;
    const methods = [
      `<p>Contributions to the ensemble log-odds before calibration.</p>${signed(sh.contributions)}<small>Base ${fix(sh.base)} · Output ${fix(sh.output)} · Residual ${sh.residual.toExponential(2)}</small>`,
      `<p>Local weights for the calibrated probability. R² = ${fix(lm.r2)}</p>${signed(lm.weights)}<small>Weights describe a local approximation. They need not sum to the prediction.</small>`,
      cf
        ? `${
            cf.valid
              ? `<h3>${pct(cf.before, 2)} → ${pct(cf.after, 2)} risk</h3>${table(
                  ['Sensor', 'From', 'To', 'Change'],
                  cf.edits.map((a) => [
                    esc(feature(a.feature)),
                    fix(a.from, 2),
                    fix(a.to, 2),
                    fix(a.change, 2),
                  ]),
                )}`
              : ''
          }<p><b>Work order</b></p><p>${esc(cf.work_order)}</p>${note('Model suggestions do not establish physical feasibility or safety.', 'gold')}`
        : '<p>No counterfactual needed. This reading is below the failure threshold.</p>',
      `<p>Top-five Jaccard agreement <b>${pct(exp.agreement)}</b></p>${table(
        ['Feature', 'TreeSHAP', 'LIME'],
        sh.contributions.map((o) => [
          esc(feature(o.feature)),
          fix(o.value, 4),
          fix(lm.weights.find((i) => i.feature === o.feature).value, 4),
        ]),
      )}<small>Compare rankings. The two methods use different scales.</small>`,
    ];
    function select(i) {
      $$('[data-tab]').forEach((b, j) => b.setAttribute('aria-pressed', i === j));
      $('#method').innerHTML =
        methods[i] +
        (i < 2
          ? '<div class="line small"><i class="spot teal"></i> Negative <i class="spot orange"></i> Positive</div>'
          : '');
    }
    $$('[data-tab]').forEach((b, i) => (b.onclick = () => select(i)));
    select(0);
    $('#printmethods').innerHTML = ['TreeSHAP', 'LIME', 'Counterfactual', 'Compare']
      .map((s, i) => '<h3>' + s + '</h3>' + methods[i])
      .join('');
    $('#print').onclick = () => window.print();
    const changed = { ...r.input };
    function update() {
      const n = ++sim;
      clearTimeout(timer);
      $('#delta').textContent = 'Calculating…';
      timer = setTimeout(async () => {
        try {
          const q = await api('predict?methods=none', changed);
          if (n !== sim) return;
          const risk = q.prediction.failure_probability;
          $('#newrisk').textContent = pct(risk, 2);
          $('#delta').textContent = (risk > p ? '+' : '') + fix((risk - p) * 100, 2) + ' pp';
          $('#simwarn').textContent = q.warnings.join(' ');
        } catch (e) {
          if (n === sim) $('#delta').textContent = e.message;
        }
      }, 300);
    }
    const inputs = $$('.slider input');
    inputs.forEach(
      (el) =>
        (el.oninput = () => {
          changed[el.name] = +el.value;
          el.parentNode.querySelector('output').textContent =
            fix(+el.value, 2) + ' ' + features.find((f) => f.name === el.name).unit;
          update();
        }),
    );
    $('#resetsim').onclick = () => {
      inputs.forEach((el) => {
        el.value = r.input[el.name];
        el.oninput();
      });
    };
  }
  $$('[data-example]').forEach(
    (b) =>
      (b.onclick = () => {
        fill(info.samples[b.dataset.example], b.dataset.example);
        $('#save').checked = false;
        form.requestSubmit();
      }),
  );
  if (nextReading) {
    fill(nextReading);
    nextReading = null;
    form.requestSubmit();
  } else {
    fill(info.samples.high, 'high');
    blank();
  }
}
