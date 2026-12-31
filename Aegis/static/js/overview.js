'use strict';
function alertFeed(alerts) {
  return alerts.length
    ? alerts
        .map(
          (a) =>
            `<div class="feed"><span class="token ${riskColor(a.risk_level)}">${icon('warning', 16)}</span><div><b>${esc(a.machine_id)}</b> · ${pct(a.prob)} risk<small>${a.top_driver ? esc(feature(a.top_driver)) : 'Driver not calculated'}</small></div><small>${esc(timeOf(a.ts))}</small></div>`,
        )
        .join('')
    : '<p>No alerts recorded.</p>';
}
async function overview(root) {
  const f = await api('fleet');
  const sources = f.sources,
    demo = sources.demo,
    loading = f.demo_status === 'loading';
  const metrics = info.metrics,
    counts = [0, 0, 0, 0];
  f.machines.forEach((r) => counts[['low', 'moderate', 'high', 'critical'].indexOf(r.risk_level)]++);
  root.innerHTML = `<section class="hero"><div><span class="eyebrow">Predictive maintenance</span>
    <h1>Fleet overview</h1>
    <p>${f.count ? `${f.at_risk} of ${f.count} machines are at risk. ${f.critical} are in the critical range.` : 'Add sensor readings to assess your machines.'}</p>
    <div class="buttons"><a class="btn primary" href="#analyze">${icon('analyze')}Analyze machine</a><a class="btn" href="#import">${icon('import', 16)} Import CSV</a></div></div>
    <img src="/static/motor.svg" alt="" class="motor">
    <svg class="pulse" viewBox="0 0 440 75" aria-hidden="true"><path d="M0 41h45l7-8 10 16 9-11 8 3h23l9-29 12 56 9-27h24l5-7 6 7h114l12-15 9 21 12-8 9 2h24l8-34 11 65 10-31h60"/></svg>
  </section>
  ${kpis([
    ['Machines', num(f.count), 'machine'],
    ['At risk', num(f.at_risk), 'warning', 'orange'],
    ['Critical', num(f.critical), 'critical', 'red'],
    ['Average risk', pct(f.average_risk), 'analyze', 'violet'],
    ['Auto-schedule', f.count ? pct(f.tiers.High / f.count) : '—', 'check', 'teal'],
    ['Model AUC', fix(metrics?.roc_auc), 'model', 'blue'],
  ])}
  ${f.tiers.Unscored ? note(num(f.tiers.Unscored) + ' machines have risk scores only. Calculate full details in Import data to assign trust tiers.') : ''}
  <div class="grid charts">
  ${card('Risk distribution', `<small>Machines by failure probability</small><div id="hist"></div>`, '<select id="bins" aria-label="Risk histogram grouping"><option>Risk level</option><option>10% bins</option></select>')}
  ${card('Trust tiers', '<small>Routing by prediction trust</small>' + donut(f))}
  ${card(
    'Risk by class',
    '<small>Average failure probability</small><div class="classbars">' +
      Object.entries(f.classes)
        .map(([c, o]) => bar('Class ' + c + '  ·  ' + o.count, o.average, pct(o.average), 'blue'))
        .join('') +
      '</div>',
  )}
  </div>
  <div class="grid split">${card('Needs attention', '<div id="attention"></div>', '<button class="link" id="showall">View all ' + icon('arrow', 16) + '</button>', 'attention')}
  ${card('Recent alerts', alertFeed(f.alerts.slice(0, 4)), '<button class="link" id="allalerts">View all</button>')}</div>
  <div class="card demo row"><div class="line">${icon('info')}<div><b>${loading ? 'Loading demo…' : demo ? 'Synthetic demo fleet' : 'Demo data'}</b><small>${esc(f.demo_message || 'Simulated readings for software evaluation. No field validation.')}</small></div></div>
   <div class="buttons"><button id="reload" ${loading ? 'disabled' : ''}>${icon('reload', 16)}${demo ? 'Reload' : 'Load demo'}</button>${demo ? '<button id="clear">Clear demo</button>' : ''}</div></div>
   ${f.older_model_count ? note(f.older_model_count + ' machines have readings from an earlier model. Reanalyze them before comparison.', 'gold') : ''}`;
  const hist = () => {
    $('#hist').innerHTML = $('#bins').selectedIndex
      ? histogram(
          f.histogram,
          Array.from({ length: 10 }, (_, i) => i * 10 + '%+'),
          [],
        )
      : histogram(counts, ['Low', 'Moderate', 'High', 'Critical'], ['teal', 'gold', 'orange', 'red']);
  };
  if (!root.isConnected) return;
  hist();
  $('#bins').onchange = hist;
  let all = false,
    limit = 60;
  function list() {
    const arr = all ? f.machines.slice(0, limit) : f.machines.filter((r) => r.prob >= 0.5).slice(0, 5);
    $('#attention').innerHTML = arr.length
      ? table(
          ['Machine', 'Risk', 'Top driver', 'Trend', 'Trust', ''],
          arr.map((r) => [
            `<b>${esc(r.machine_id)}</b><small>Class ${esc(r.machine_type)}</small>`,
            tag(pct(r.prob), riskColor(r.risk_level)),
            r.top_driver ? esc(feature(r.top_driver)) : '—',
            spark(r.sparkline, riskColor(r.risk_level)),
            tag(r.tier || 'Unscored', trustColor(r.tier)),
            `<button class="iconbtn openmachine" aria-label="Analyze ${esc(r.machine_id)}">${icon('next', 16)}</button>`,
          ]),
        )
      : '<p>No machines above the alert threshold.</p>';
    if (all && limit < f.count) {
      $('#attention').insertAdjacentHTML(
        'beforeend',
        '<p><button class="link" id="moreFleet">Show more machines</button></p>',
      );
      $('#moreFleet').onclick = () => {
        limit += 60;
        list();
      };
    }
    $$('.openmachine').forEach((b, i) => (b.onclick = () => loadReading(arr[i])));
    $('.attention h2').textContent = all ? 'All machines' : 'Needs attention';
    $('#showall').innerHTML = (all ? 'At risk' : 'View all') + icon('arrow', 16);
  }
  list();
  $('#showall').onclick = () => {
    all = !all;
    list();
  };
  $('#allalerts').onclick = () => $('#alerts').click();
  $('#alerts').classList.toggle('has', !!f.alerts.length);
  $('#reload').onclick = async () => {
    await api('demo/load', {});
    navigate();
  };
  if ($('#clear'))
    $('#clear').onclick = async () => {
      if (confirm('Remove demo readings only?')) {
        await api('fleet?source=demo', undefined, 'DELETE');
        navigate();
      }
    };
  if (loading) {
    const t = setTimeout(navigate, 1800);
    cleanup = () => clearTimeout(t);
  }
  animateKpis();
}
function animateKpis() {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const start = performance.now();
  $$('.kpi strong').forEach((el) => {
    const s = el.textContent,
      v = parseFloat(s.replaceAll(',', ''));
    if (!isFinite(v)) return;
    const decimals = (s.split('.')[1] || '').replace('%', '').length;
    function frame(now) {
      const t = Math.max(0, Math.min(1, (now - start) / 530));
      el.textContent =
        t === 1 ? s : fix(v * (1 - (1 - t) ** 3), decimals) + (s.endsWith('%') ? '%' : '');
      if (t < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  });
}
