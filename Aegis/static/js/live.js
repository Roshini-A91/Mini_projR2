'use strict';
function snippets() {
  const url = location.origin + '/api/ingest',
    row = { machine_id: 'PUMP-01', ...info.samples.healthy };
  return (
    `<p>Send a snapshot to the local server. Replace the example values with measured readings.</p>` +
    codeBox(
      'curl · PowerShell 7.3+',
      `curl.exe -X POST "${url}" -H "Content-Type: application/json" --data-raw '${JSON.stringify(row)}'`,
    ) +
    codeBox(
      'Python · standard library',
      `import json, urllib.request
reading = ${JSON.stringify(row, null, 2)}
req = urllib.request.Request("${url}",
    data=json.dumps(reading).encode("utf-8"),
    headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req) as response:
    print(json.load(response))`,
    )
  );
}
async function live(root) {
  const f = await api('fleet');
  if (!root.isConnected) return;
  root.innerHTML =
    head(
      'Live monitor',
      'Stream simulated telemetry or watch a saved machine.',
      '<button id="connect">' + icon('docs') + 'Connect a machine</button>',
    ) +
    `<div class="card row toolbar"><div class="buttons"><label>Source<select id="watch"><option value="">Simulator</option>${f.machines.map((m) => `<option>${esc(m.machine_id)}</option>`).join('')}</select></label>
    <label id="scenelabel">Scenario<select id="scene"><option>Healthy</option><option selected>Degrading</option><option>Failing</option></select></label></div>
    <div class="buttons"><button id="reset">${icon('reload', 16)}Reset</button><button class="primary" id="start">${icon('play', 16)}Start</button></div></div>
    <div id="ticker"></div><div class="grid split">${card('Failure risk', '<div id="trend"></div>', '<span id="running"></span>')}${card('Event log', '<div id="events"></div>')}</div><div id="tiles" class="grid sensors"></div>` +
    note(
      'The simulator stores its readings under a separate machine ID. Reset clears the current chart and leaves saved history intact.',
    );
  let list = [],
    timer,
    playing = false,
    seq = 0,
    i = 0,
    session,
    events = [];
  function sample() {
    const scene = $('#scene').selectedIndex;
    const d = scene === 0 ? 0.1 : Math.min(1, i / (scene === 1 ? 28 : 7));
    const a = 300 + 0.5 * Math.sin(i / 3);
    return {
      machine_id: session,
      machine_type: 'M',
      air_temperature: a,
      process_temperature: a + 9 + 4 * d,
      rotational_speed: Math.round(1600 - 290 * d + 32 * Math.sin(i)),
      torque: 35 + 25 * d + 2 * Math.cos(i),
      tool_wear: 65 + 182 * d,
      vibration: 2.6 + 3.8 * d + 0.2 * Math.sin(i),
      operating_hours: 12000 + i / 60,
    };
  }
  function draw() {
    const last = list.at(-1);
    $('#running').innerHTML = playing
      ? '<span class="line"><i class="dot"></i> Streaming</span>'
      : tag('Paused', 'gray');
    $('#start').innerHTML = playing ? icon('pause', 16) + 'Pause' : icon('play', 16) + 'Start';
    $('#trend').innerHTML =
      (last
        ? `<div class="row"><strong>${pct(last.prob, 2)}</strong>${tag(last.machine_id)}</div>`
        : '<p>Start monitoring to plot new readings.</p>') +
      lineChart(
        'Risk over recent readings',
        [[list.map((r, j) => [j / Math.max(1, list.length - 1), r.prob]), 'blue']],
        'time',
      ) +
      '<small>Reading number · dashed line marks the decision threshold</small>';
    $('#events').innerHTML = events.length
      ? events
          .map(
            (r) =>
              `<div class="feed">${tag(pct(r.prob), riskColor(r.risk_level))}<div>${esc(pretty(r.risk_level))} risk<small>${r.tier ? esc(r.tier) + ' trust' : 'Trust not calculated'}</small></div><small>${esc(new Date(r.ts).toLocaleTimeString())}</small></div>`,
          )
          .join('')
      : '<p>Updates appear here after you start monitoring.</p>';
    $('#tiles').innerHTML = info.features
      .slice(1)
      .map(
        (f) =>
          `<section class="card sensor"><small>${esc(f.label)}</small><b>${last ? fix(last[f.name], f.name === 'rotational_speed' ? 0 : 2) : '—'} ${esc(f.unit)}</b>${
            list.length
              ? spark(
                  list.map((r) => r[f.name]),
                  'teal',
                )
              : ''
          }</section>`,
      )
      .join('');
    const alerts = events.filter((r) => r.prob >= 0.5);
    $('#ticker').innerHTML = alerts.length
      ? `<div class="ticker"><div>${alerts.map((r) => esc(timeOf(r.ts) + '  ·  ' + r.machine_id + '  ·  ' + pct(r.prob) + ' failure risk')).join('　　　　')}</div></div>`
      : '';
  }
  function stop() {
    seq++;
    playing = false;
    clearTimeout(timer);
  }
  function reset() {
    stop();
    i = 0;
    session = 'SIM-' + Date.now().toString().slice(-9);
    list = [];
    events = [];
    draw();
  }
  async function next() {
    const n = seq;
    try {
      const mid = $('#watch').value;
      const prev = list.at(-1);
      if (mid) {
        const r = await api('machines/' + encodeURIComponent(mid) + '/history');
        if (n !== seq) return;
        list = r.history.slice(-36);
      } else {
        const r = await api('ingest?source=simulation', sample());
        if (n !== seq) return;
        i++;
        list = [
          ...list,
          {
            ...r.input,
            machine_id: session,
            ts: r.timestamp,
            prob: r.prediction.failure_probability,
            risk_level: r.prediction.risk_level,
            tier: r.trust.tier,
          },
        ].slice(-36);
      }
      const last = list.at(-1);
      if (last && last.ts !== prev?.ts) {
        events = [last, ...events].slice(0, 6);
        if (last.prob >= 0.5 && (!prev || prev.risk_level !== last.risk_level))
          toast(last.machine_id + ' · ' + pct(last.prob) + ' failure risk');
      }
      draw();
      timer = setTimeout(next, 1800);
    } catch (e) {
      if (n === seq) {
        stop();
        draw();
        toast(e.message);
      }
    }
  }
  $('#watch').onchange = () => {
    $('#scenelabel').hidden = !!$('#watch').value;
    reset();
  };
  $('#start').onclick = () => {
    if (playing) stop();
    else {
      playing = true;
      next();
    }
    draw();
  };
  $('#scene').onchange = reset;
  $('#reset').onclick = reset;
  $('#connect').onclick = () => {
    modal('Connect a machine', snippets());
    bindCopy();
  };
  reset();
  cleanup = stop;
}
