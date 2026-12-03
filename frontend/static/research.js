/* The snapshot API uses the original MATPOWER bus indexes and generator rows in every stage. */
const $ = id => document.getElementById(id);
const escapeHtml = value => String(value).replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[c]);
const formats = new Map();
function number(value, digits = 3) {
  if (!formats.has(digits)) {
    formats.set(digits, new Intl.NumberFormat('en-US', {
      minimumFractionDigits: digits, maximumFractionDigits: digits
    }));
  }
  return formats.get(digits).format(value);
}
const outsideBalance = value => Math.abs(value) > .001 ? 'imbalance' : '';
const limit = bad => bad ? 'limit' : '';
let data, model, active = 0, pinned = null;
const reference = () => data.models.ACOPF;
const prediction = () => data.models[model];

function renderOverview() {
  const headings = ['Stage', 'Max |rP| (MW)', 'Max |rQ| (MVAr)', 'Imbalanced buses (P / Q)',
    'Generator violations (P / Q)', 'Voltage / branch violations', 'Full AC check'];
  const rows = Object.entries(data.models).map(([name, result]) => {
    const s = result.stats;
    return `<tr><th scope="row">${escapeHtml(name)}</th><td>${number(s.max_p)}</td><td>${number(s.max_q)}</td>
      <td>${s.p_buses} / ${s.q_buses}</td><td>${s.pg_violations} / ${s.qg_violations}</td>
      <td>${s.v_violations} / ${s.branch_violations}</td><td class="${s.feasible ? 'ok' : ''}">${s.feasible ? 'PASS' : 'FAIL'}</td></tr>`;
  });
  $('overview').innerHTML = `<table aria-label="Whole-network results"><thead><tr>${headings.map(h => `<th scope="col">${h}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table>`;
}

// Each state-dependent quantity occupies two adjacent columns with the same units.
function comparisonTable(id, identity, fields, shared, rows) {
  const pairHeader = fields.map(field => `<th scope="colgroup" colspan="2">${field}</th>`).join('');
  const stages = fields.map(() => `<th class="stage-start" scope="col">ACOPF</th><th class="model-col" scope="col">${escapeHtml(model)}</th>`).join('');
  const common = shared.map(field => `<th rowspan="2" scope="col">${field}</th>`).join('');
  $(id).innerHTML = `<table aria-label="${id === 'busTable' ? 'Bus comparison' : 'Generator capability'}">
    <thead><tr><th scope="col" rowspan="2">${identity}</th>${pairHeader}${common}</tr><tr>${stages}</tr></thead>
    <tbody>${rows.join('')}</tbody></table>`;
}

function pair(x, y, key, digits = 3, style = () => '') {
  return `<td class="stage-start ${style(x)}">${number(x[key], digits)}</td><td class="${style(y)}">${number(y[key], digits)}</td>`;
}
function interval(lo, hi) { return `${number(lo)} … ${number(hi)}`; }

const maxSearchRows = 8;

function lookupRows(prefix, records, identifiers, compare) {
  const query = $(prefix + 'Search').value.trim().toLowerCase();
  const exact = [], partial = [];
  if (query) {
    for (const record of records) {
      const keys = identifiers(record).map(key => String(key).toLowerCase());
      if (keys.includes(query)) exact.push(record);
      else if (keys.some(key => key.includes(query))) partial.push(record);
    }
  }
  // An exact ID such as G1 should resolve directly even when G10 and G11 exist.
  // Keep every exact terminal-bus match since several units can share that bus.
  const matches = exact.length ? exact : partial;
  if (compare) matches.sort(compare);
  let status = '';
  if (query) {
    if (!matches.length) status = 'No matches.';
    else if (matches.length > maxSearchRows) status = `Showing ${maxSearchRows} of ${matches.length} matches. Refine your search.`;
    else status = `${matches.length} ${matches.length === 1 ? 'match' : 'matches'}`;
  }
  $(prefix + 'Count').textContent = status;
  if (!matches.length) $(prefix + 'Table').replaceChildren();
  return matches.slice(0, maxSearchRows);
}

function renderBusTable() {
  const a = reference(), b = prediction();
  const buses = lookupRows('bus', b.buses, bus => [bus.bus]);
  if (!buses.length) return;
  const busRows = buses.map(y => {
    const x = a.buses[y.index];
    return `<tr class="${y.index === active ? 'active' : ''}"><th scope="row"><button data-bus="${y.index}">${escapeHtml(y.bus)}</button></th>
      ${pair(x, y, 'vm', 5, v => limit(v.v_bad))}${pair(x, y, 'va')}${pair(x, y, 'pg')}${pair(x, y, 'qg')}
      ${pair(x, y, 'p_residual', 3, v => outsideBalance(v.p_residual))}${pair(x, y, 'q_residual', 3, v => outsideBalance(v.q_residual))}
      <td>${number(y.pd)}</td><td>${number(y.qd)}</td><td>${interval(y.vmin, y.vmax)}</td></tr>`;
  });
  comparisonTable('busTable', 'Bus', ['Vm (pu)', 'Angle (°)', 'Pg (MW)', 'Qg (MVAr)', 'Signed rP (MW)', 'Signed rQ (MVAr)'],
    ['Demand P (MW)', 'Demand Q (MVAr)', 'Vm limits (pu)'], busRows);
}

function renderGenTable() {
  const a = reference(), b = prediction();
  const generators = lookupRows('gen', b.generators, g => [`G${g.row}`, g.bus], (l, r) =>
    r.p_excess + r.q_excess - l.p_excess - l.q_excess || l.row - r.row
  );
  if (!generators.length) return;
  const generatorRows = generators.map(y => {
    const x = a.generators[y.row - 1];
    const terminalA = a.buses[x.bus_index], terminalB = b.buses[y.bus_index];
    const headroom = g => ({pUp: g.pmax - g.pg, pDown: g.pg - g.pmin, qUp: g.q_up, qDown: g.q_down});
    const hA = headroom(x), hB = headroom(y);
    const margins = ['pUp', 'pDown', 'qUp', 'qDown'].map(k => pair(hA, hB, k, 3, v => limit(v[k] < -.001))).join('');
    return `<tr><th scope="row"><button data-bus="${y.bus_index}" data-generator="${y.row - 1}">G${y.row} / ${escapeHtml(y.bus)}</button></th>
      ${pair(x, y, 'pg', 3, g => limit(g.p_bad))}${pair(x, y, 'qg', 3, g => limit(g.q_bad))}
      ${pair(terminalA, terminalB, 'vm', 5, v => limit(v.v_bad))}${pair(terminalA, terminalB, 'va')}
      ${pair(x, y, 'p_excess', 3, g => limit(g.p_bad))}${pair(x, y, 'q_excess', 3, g => limit(g.q_bad))}
      ${margins}<td>${interval(y.pmin, y.pmax)}</td><td>${interval(y.qmin, y.qmax)}</td></tr>`;
  });
  comparisonTable('genTable', 'Unit / bus', ['Pg (MW)', 'Qg (MVAr)', 'Terminal V (pu)', 'Angle (°)',
    'P excess (MW)', 'Q excess (MVAr)', 'P headroom ↑ (MW)', 'P headroom ↓ (MW)', 'Q headroom ↑ (MVAr)', 'Q headroom ↓ (MVAr)'],
    ['P limits (MW)', 'Q limits (MVAr)'], generatorRows);
}

function renderComparison() {
  $('modelTitle').textContent = model;
  $('modelMap').setAttribute('aria-label', model + ' network');
  renderBusTable();
  renderGenTable();
  drawMaps();
  inspect(pinned);
}

function chooseBus(index, item = null) {
  active = index;
  pinned = item;
  $('bus').value = String(index);
  if ($('view').value === 'local') setCamera(NetworkCamera.reset());
  else focusBus();
  renderComparison();
  $('busTable').scrollTop = 0;
}

let loadSequence = 0;
async function fetchJson(path) {
  const response = await fetch(path);
  if (!response.ok) throw Error('HTTP ' + response.status);
  return response.json();
}

async function loadNetwork() {
  const request = ++loadSequence;
  const id = $('dataset').value;
  data = null;
  pinned = null;
  $('results').hidden = true;
  $('busy').hidden = false;
  $('busy').textContent = 'Loading saved research data…';
  for (const control of ['model', 'bus', 'view']) $(control).disabled = true;
  $('model').replaceChildren();
  $('bus').replaceChildren();
  try {
    const incoming = await fetchJson('/api/research/' + encodeURIComponent(id));
    if (request !== loadSequence) return;
    data = incoming;
    const models = Object.keys(data.models).filter(name => name !== 'ACOPF');
    if (!models.length) throw Error('This network has no saved frozen models.');
    $('model').replaceChildren(...models.map(name => new Option(name, name)));
    model = $('model').value;
    const buses = reference().buses;
    $('bus').replaceChildren(...buses.map(b => new Option(b.bus, String(b.index))));
    const initial = buses.find(b => b.bus === data.hotspots?.[0]?.bus) ||
      prediction().buses.reduce((a, b) => Math.abs(a.q_residual) >= Math.abs(b.q_residual) ? a : b);
    active = initial.index;
    $('bus').value = String(active);
    $('busSearch').value = '';
    $('genSearch').value = '';
    $('busSearch').placeholder = `e.g. ${initial.bus}`;
    $('genSearch').placeholder = `e.g. G1 or ${buses[0].bus}`;
    setCamera(NetworkCamera.reset());
    for (const control of ['model', 'bus', 'view']) $(control).disabled = false;
    $('results').hidden = false;
    $('busy').hidden = true;
    renderOverview();
    renderComparison();
    $('busTable').scrollTop = 0;
  } catch (error) {
    if (request === loadSequence) {
      data = null;
      $('results').hidden = true;
      for (const control of ['model', 'bus', 'view']) $(control).disabled = true;
      $('busy').hidden = false;
      $('busy').textContent = 'Could not load this research network. ' + error.message;
    }
  }
}

$('dataset').onchange = loadNetwork;
$('model').onchange = () => { model = $('model').value; renderComparison(); };
$('bus').onchange = () => {
  const index = Number($('bus').value);
  $('busSearch').value = $('genSearch').value = reference().buses[index].bus;
  chooseBus(index);
};
$('busSearch').oninput = renderBusTable;
$('genSearch').oninput = renderGenTable;
$('view').onchange = () => { pinned = null; setCamera(NetworkCamera.reset()); drawMaps(); inspect(null); };
for (const id of ['busTable', 'genTable']) {
  $(id).addEventListener('click', event => {
    const button = event.target.closest('button[data-bus]');
    if (!button) return;
    const index = Number(button.dataset.bus);
    const item = button.hasAttribute('data-generator') ?
      {kind: 'generator', index: Number(button.dataset.generator)} : {kind: 'bus', index};
    chooseBus(index, item);
    $('diagrams').scrollIntoView({block: 'start'});
    $('clearInspect').focus({preventScroll: true});
  });
}
setupMaps();
(async () => {
  try {
    const cases = await fetchJson('/api/research/cases');
    if (!cases.length) {
      $('busy').textContent = 'Research cases are not installed. Follow the research data setup in README.md.';
      return;
    }
    $('dataset').replaceChildren(...cases.map(c => new Option(c.title, c.id)));
    $('dataset').value = cases.find(c => c.id === 'case300x2')?.id ?? cases[0].id;
    $('dataset').disabled = false;
    await loadNetwork();
  } catch (error) {
    $('busy').textContent = 'Could not load the research catalog. ' + error.message;
  }
})();
