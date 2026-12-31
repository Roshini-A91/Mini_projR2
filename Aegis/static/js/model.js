'use strict';
function metricTable(ev) {
  return table(
    ['Metric', 'Before isotonic', 'After isotonic'],
    ['accuracy', 'precision', 'recall', 'f1', 'roc_auc', 'pr_auc', 'brier', 'log_loss', 'ece'].map(
      (k) => [
        { roc_auc: 'ROC AUC', pr_auc: 'PR AUC', ece: 'ECE', f1: 'F1' }[k] || pretty(k),
        fix(ev.before[k], 5),
        fix(ev.after[k], 5),
      ],
    ),
  );
}
function intervalText(a, d = 3) {
  return a ? fix(a.value, d) + `<small>[${a.ci.map((v) => fix(v, d)).join(', ')}]</small>` : '—';
}
async function model(root) {
  info = await api('model-info');
  const ev = info.evaluation,
    m = info.configuration,
    t = info.trust;
  if (!root.isConnected) return;
  if (!ev) {
    root.innerHTML = note('No matching evaluation. Run the training script to rebuild.', 'gold');
    return;
  }
  const a = ev.after,
    b = ev.before,
    bench = ev.benchmark,
    ab = bench.ablation;
  const comp =
    ab.Deployed.auroc == null
      ? 'Too few outcomes to rank correctness.'
      : ab.Deployed.auroc <= ab['C only'].auroc
        ? 'Adding stability and reliability did not improve correctness AUROC over confidence alone.'
        : 'The deployed score ranked correctness higher on this sample. The interval estimates show the uncertainty.';
  const key =
    '<div class="line small"><i class="spot gold"></i> Before <i class="spot blue"></i> After</div>';
  root.innerHTML =
    head(
      'Model & evaluation',
      num(a.n) +
        ' held-out machines · ' +
        (info.source === 'synthetic' ? 'Synthetic data' : 'Uploaded data') +
        ' · ' +
        (info.compact ? 'Compact model' : 'Full model'),
      '<button id="json">' +
        icon('download', 16) +
        'Export metrics</button><button class="primary" id="jump">' +
        icon('reload', 16) +
        'Retrain</button>',
    ) +
    kpis([
      ['Accuracy', pct(a.accuracy, 2), 'check', 'teal'],
      ['ROC AUC', fix(a.roc_auc, 4), 'model'],
      ['Precision', pct(a.precision, 2), 'chip', 'violet'],
      ['Recall', pct(a.recall, 2), 'analyze'],
      ['F1 score', fix(a.f1, 4), 'machine', 'teal'],
      ['ECE', fix(a.ece, 4), 'live', 'gold'],
    ]) +
    `<div class="grid two">${card(
      'ROC curve',
      lineChart('False positive rate versus true positive rate', [
        [b.roc, 'gold'],
        [a.roc, 'blue'],
      ]) + '<small>False positive rate → · True positive rate ↑</small>',
      key,
    )}
     ${card(
       'Probability calibration',
       lineChart('Predicted probability versus observed rate', [
         [b.reliability, 'gold'],
         [a.reliability, 'blue'],
       ]) + '<small>Predicted probability → · Observed failure rate ↑</small>',
       key,
     )}
     ${card('Model metrics', metricTable(ev))}
     <div class="stack">${card(
       'Confusion matrix',
       table(
         ['Actual / predicted', 'Healthy', 'Failure'],
         a.confusion.map((r, i) => [i ? 'Failure' : 'Healthy', ...r.map(num)]),
       ),
     )}${card(
       'Score distribution',
       histogram(
         a.histogram,
         a.histogram.map((_, j) => j * 10 + '%+'),
         [],
       ),
     )}</div>
     ${card(
       'Global TreeSHAP importance',
       '<small>Mean absolute contribution to log-odds</small>' +
         info.importance
           .map((v, i) => [v, i])
           .sort((x, y) => y[0] - x[0])
           .map(([v, i]) => bar(info.features[i].label, v / (Math.max(...info.importance) || 1), fix(v)))
           .join(''),
     )}
     ${card(
       'Training details',
       table(
         ['Setting', 'Value'],
         [
           ['Training / calibration / test', info.counts.map(num).join(' / ')],
           ['Gradient boosting', m.gbdt + ' trees · depth ' + m.gb_depth],
           ['Random forest', m.rf + ' trees · depth ' + m.rf_depth],
           ['SHAP background', m.background],
           ['LIME samples', num(m.lime_samples)],
           ['Trust calibration', t.errors + ' errors / ' + t.sample],
           ['Trust thresholds', fix(t.thresholds.tau_l, 5) + ' / ' + fix(t.thresholds.tau_h, 5)],
           ['Trained', esc(new Date(info.trained_at).toLocaleString())],
           ['scikit-learn', esc(info.versions['scikit-learn'])],
         ],
       ),
     )}
    </div>` +
    card(
      'Performance by machine class',
      table(
        [
          'Class',
          'Count',
          'Accuracy',
          'Precision',
          'Recall',
          'F1',
          'ROC AUC',
          'PR AUC',
          'Brier',
          'Log-loss',
          'ECE',
        ],
        Object.entries(a.classes).map(([c, o]) => [
          esc(c),
          o?.n ?? 0,
          ...[
            'accuracy',
            'precision',
            'recall',
            'f1',
            'roc_auc',
            'pr_auc',
            'brier',
            'log_loss',
            'ece',
          ].map((k) => fix(o?.[k], 4)),
        ]),
      ),
    ) +
    card(
      'Explanation benchmark',
      '<p>' +
        bench.n +
        ' class-balanced held-out machines. Brackets show 95% bootstrap intervals. Counterfactuals are attempted for predicted failures only.</p>' +
        table(
          ['Method', 'Deletion', 'Stability', 'Validity', 'Size', 'Median ms', 'p95 ms'],
          Object.entries(bench.explainers).map(([k, o]) => [
            esc(k),
            ...Object.entries(o).map(([key, z]) => intervalText(z, key.endsWith('ms') ? 1 : 3)),
          ]),
        ) +
        '<small>Maximum absolute SHAP residual · ' +
        bench.max_residual.toExponential(3) +
        '</small>',
    ) +
    card(
      'Trust Score ablation',
      note(comp + ' ' + bench.errors + ' errors in ' + bench.n + ' decisions.', 'gold') +
        table(
          ['Variant', 'Weights (C, S, R)', 'Correctness AUROC', 'AURC'],
          Object.entries(ab).map(([k, o]) => [
            esc(k),
            o.weights.join(' / '),
            intervalText(o.auroc == null ? null : { value: o.auroc, ci: o.auroc_ci }, 4),
            intervalText({ value: o.aurc, ci: o.aurc_ci }, 5),
          ]),
        ) +
        '<p>Higher AUROC and lower area under the risk–coverage curve (AURC) are better.</p>',
    ) +
    card(
      'Routing on the balanced sample',
      table(
        ['Tier', 'Machines', 'Share', 'Accuracy'],
        Object.entries(bench.tiers).map(([k, o]) => [
          tag(k, trustColor(k)),
          o.n,
          intervalText(o.share),
          intervalText(o.accuracy),
        ]),
      ) +
        '<small>The high-tier error target applies on the calibration sample. It does not guarantee the same error rate here.</small>',
    ) +
    `<section class="card" id="retrain"><h2>Retrain locally</h2><p>Upload a labelled CSV with independent machine IDs and a failure column (0 or 1). Include at least 300 rows with 20 or more examples of each label. The current model remains available during training.</p><div class="buttons"><input aria-label="Labelled training file" type="file" id="trainfile" accept=".csv"><button class="primary" id="train">Start training</button><button id="restore" disabled>Restore previous</button></div><div id="training"></div></section>`;
  $('#json').onclick = () =>
    saveFile('evaluation.json', JSON.stringify(ev, null, 2), 'application/json');
  $('#jump').onclick = () => $('#retrain').scrollIntoView();
  let timer,
    alive = true;
  cleanup = () => {
    alive = false;
    clearTimeout(timer);
  };
  async function poll() {
    const s = await api('retrain/status');
    if (!alive) return;
    $('#train').disabled = s.running;
    $('#restore').disabled = s.running || !s.can_restore;
    $('#training').innerHTML =
      `<p>${esc(s.stage)} ${s.running ? s.progress + '%' : ''}</p>` +
      (s.running
        ? `<progress aria-label="Training progress" value="${s.progress}" max="100"></progress>`
        : '') +
      (s.error ? note(s.error, 'red') : '') +
      (s.after && s.before
        ? table(
            ['Metric', 'Previous', 'New'],
            Object.keys(s.before).map((k) => [esc(pretty(k)), fix(s.before[k], 5), fix(s.after[k], 5)]),
          )
        : '');
    if (s.running) timer = setTimeout(poll, 1550);
    else if ((await api('health')).trained_at !== info.trained_at && alive) {
      await navigate();
      $('#retrain')?.scrollIntoView();
    }
  }
  $('#train').onclick = async () => {
    const file = $('#trainfile').files[0];
    if (!file) return toast('Choose a labelled CSV first.');
    if (!confirm('Train on this file and replace the active model after successful evaluation?')) return;
    try {
      await api('retrain', await file.text());
      await poll();
    } catch (e) {
      toast(e.message);
    }
  };
  $('#restore').onclick = async () => {
    if (confirm('Switch to the previous trained model?')) {
      await api('retrain/restore', {});
      toast('Previous model restored');
      await navigate();
    }
  };
  await poll();
}
async function paper(root) {
  const p = await api('paper'),
    ev = info.evaluation,
    b = ev?.benchmark;
  if (!root.isConnected) return;
  const fromTable = (rows) =>
    table(
      rows[0].map(esc),
      rows.slice(1).map((row) => row.map(esc)),
    );
  const [wrong, total, calErr, calN] = p.errors.map(Number);
  const x = p.explainers;
  root.innerHTML =
    head(
      'Conference results',
      'Reported in both manuscripts · Section VIII and Tables IV–VI',
      '<button id="paperprint">' + icon('print', 16) + 'Print results</button>',
    ) +
    `<section class="card paperintro"><div class="line">${tag('Paper reference', 'teal')}<small>${p.assets} simulated assets · Bearing wear, misalignment and imbalance</small></div>
    <h2>Explainable AI for Predictive Maintenance in Industrial IoT</h2>
    <p>The two manuscripts report the same results. Their sensor windows and trained model are unavailable, so the app evaluates a separate dataset. The reference values below are read from the documents.</p></section>` +
    kpis([
      ['Test accuracy', p.accuracy + '%', 'check', 'teal'],
      ['SHAP stability', x[3][1].split(' ')[0], 'analyze'],
      ['LIME stability', x[3][2].split(' ')[0], 'live', 'violet'],
      ['CF validity', p.validity[0] + '%', 'chip', 'teal'],
      ['Trust AUROC', p.ablation[1][2], 'model'],
    ]) +
    card(
      'Paper and local model',
      table(
        ['Measure', 'Paper · reported', 'Local · measured'],
        [
          [
            'Data',
            p.assets + ' assets with repeated windows',
            num(info.counts.reduce((a, b) => a + b)) + ' independent rows',
          ],
          [
            'Accuracy',
            p.accuracy + '% on all test windows',
            pct(ev?.after.accuracy, 2) + ' on ' + num(info.counts[2]) + ' test machines',
          ],
          ...['log_loss', 'brier', 'ece'].map((k) => [
            (k === 'ece' ? 'ECE' : pretty(k)) + ' · before → after',
            p[k].join(' → '),
            fix(ev?.before[k], 5) + ' → ' + fix(ev?.after[k], 5),
          ]),
          ['TreeSHAP stability', x[3][1].split(' ')[0], fix(b?.explainers.TreeSHAP.stability.value, 4)],
          ['LIME stability', x[3][2].split(' ')[0], fix(b?.explainers.LIME.stability.value, 4)],
          [
            'Counterfactual validity',
            p.validity[0] + '%',
            pct(b?.explainers.Counterfactual.validity?.value, 2),
          ],
          ['Trust AUROC · correctness', p.ablation[1][2], fix(b?.ablation.Deployed.auroc, 4)],
        ],
      ) +
        note(
          'Different data, feature sets and evaluation samples prevent a direct performance comparison.',
        ),
    ) +
    card(
      'Explanation comparison · Table V',
      fromTable(x) +
        `<p>Counterfactuals were found for ${p.validity[0]}% of predicted failures (95% CI ${p.validity[1]}–${p.validity[2]}%). The table reports the rounded proportion. Brackets show asset-level bootstrap intervals.</p>`,
    ) +
    card(
      'Trust Score · Table VI',
      fromTable(p.ablation) +
        `<p>The paper reports ${wrong} errors in ${total} balanced test examples (${pct(1 - wrong / total, 2)} correct) and ${calErr} errors in ${calN} calibration examples. These are separate from the all-window accuracy. The fitted weights reduced every variant to confidence alone.</p>
    <p>High / medium / low shares were ${esc(p.tiers[0])}. High-tier accuracy was ${esc(p.tiers[1])}. Added value from stability and class reliability remains unproven.</p>`,
    ) +
    card('Experimental configuration · Table IV', fromTable(p.config)) +
    card(
      'Manuscript check',
      table(
        ['Version', 'Algorithms shown', 'Last reference'],
        [
          ['Original', p.metadata.algorithms, p.metadata.references],
          ['Shortened', p.short_version.algorithms, p.short_version.references],
        ],
      ) +
        '<p>Use the original for the method. Restore the missing search, routing and citation details before submitting the shorter version. Neither file supplies the original machine-level predictions.</p>' +
        '<details><summary>Source documents</summary>' +
        [p.metadata, p.short_version]
          .map((s) => `<p>${esc(s.filename)}</p><small>SHA-256 · ${esc(s.sha256)}</small>`)
          .join('') +
        '</details>',
    );
  $('#paperprint').onclick = () => window.print();
}
