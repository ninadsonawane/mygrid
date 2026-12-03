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
const params = new URLSearchParams(location.search);
const savedMode = params.has('runs');
let leftName = 'ACOPF', scenarioList = [];
const reference = () => data.models[leftName];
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
  const stages = fields.map(() => `<th class="stage-start" scope="col">${savedMode?'Run A':'ACOPF'}</th><th class="model-col" scope="col">${savedMode?'Run B':escapeHtml(model)}</th>`).join('');
  const common = shared.map(field => `<th rowspan="2" scope="col">${field}</th>`).join('');
  $(id).innerHTML = `<table aria-label="${({busTable:'Bus comparison', genTable:'Generator capability', lineTable:'Branch comparison'})[id]}">
    <thead><tr><th scope="col" rowspan="2">${identity}</th>${pairHeader}${common}</tr><tr>${stages}</tr></thead>
    <tbody>${rows.join('')}</tbody></table>`;
}

function pair(x, y, key, digits = 3, style = () => '') {
  return `<td class="stage-start ${style(x)}">${number(x[key], digits)}</td><td class="${style(y)}">${number(y[key], digits)}</td>`;
}
function interval(lo, hi) { return `${number(lo)} … ${number(hi)}`; }

const maxSearchRows = 8;
const rankMetrics = {
  bus: {vm:'Vm (pu)', va:'Angle (°)', pg:'Pg (MW)', qg:'Qg (MVAr)', p_residual:'Signed rP (MW)', q_residual:'Signed rQ (MVAr)', pd:'Demand P (MW)', qd:'Demand Q (MVAr)', vmin:'Vmin (pu)', vmax:'Vmax (pu)'},
  gen: {pg:'Pg (MW)', qg:'Qg (MVAr)', vm:'Terminal V (pu)', va:'Terminal angle (°)', p_excess:'P excess (MW)', q_excess:'Q excess (MVAr)', p_up:'P headroom ↑ (MW)', p_down:'P headroom ↓ (MW)', q_up:'Q headroom ↑ (MVAr)', q_down:'Q headroom ↓ (MVAr)', pmin:'Pmin (MW)', pmax:'Pmax (MW)', qmin:'Qmin (MVAr)', qmax:'Qmax (MVAr)'},
  line: {pf:'From P (MW)', qf:'From Q (MVAr)', pt:'To P (MW)', qt:'To Q (MVAr)', thermal_excess:'Thermal excess (MVA)', rate:'Rate A (MVA)'}
};
const rankedLabels = new Map();

function setupRank(prefix, render) {
  const bar = $(prefix+'Search').closest('.lookup');
  function select(suffix, title, choices) {
    const label = document.createElement('label');
    label.textContent = title;
    label.className = 'rank-control';
    const input = document.createElement('select');
    input.id = prefix+suffix;
    input.replaceChildren(...choices.map(([value, text]) => new Option(text, value)));
    label.append(input);
    bar.insertBefore(label, $(prefix+'Count'));
    input.onchange = update;
    return input;
  }
  const order = select('Order','Show', [['search','Search matches'],['extremes','Minimum and maximum'],['low','Lowest 8'],['high','Highest 8']]);
  const metric = select('Metric','Rank by', Object.entries(rankMetrics[prefix]));
  const side = select('Side','Values', [['a',savedMode?'Run A':'ACOPF'],['b',savedMode?'Run B':'Selected model'],['delta','Signed B − A'],['abs','Absolute |B − A|']]);
  side.value = 'b';
  function update() {
    metric.parentElement.hidden = side.parentElement.hidden = order.value === 'search';
    if (data) render();
  }
  update();
}

function metricValue(prefix, key, row, state) {
  if (prefix === 'gen') {
    if (key === 'vm' || key === 'va') return state.buses[row.bus_index][key];
    if (key === 'p_up') return row.pmax - row.pg;
    if (key === 'p_down') return row.pg - row.pmin;
  }
  return row[key];
}

function rankedRows(prefix, matches) {
  const key = $(prefix+'Metric').value, side = $(prefix+'Side').value, order = $(prefix+'Order').value;
  const collection = {bus:'buses', gen:'generators', line:'branches'}[prefix];
  const a = reference(), b = prediction();
  const ranked = [];
  for (const row of matches) {
    const left = a[collection][prefix === 'bus' ? row.index : row.row-1];
    const x = metricValue(prefix,key,left,a), y = metricValue(prefix,key,row,b);
    let value;
    if (side === 'a') value = x;
    else if (side === 'b') value = y;
    else if (Number.isFinite(x) && Number.isFinite(y)) value = side === 'delta' ? y-x : Math.abs(y-x);
    if (Number.isFinite(value)) ranked.push({row,value});
  }
  ranked.sort((l,r) => order === 'high' ? r.value-l.value : l.value-r.value);
  const status = $(prefix+'Count'), n = ranked.length;
  if (!n) {
    status.textContent = matches.length ? 'No numeric values for this selection.' : 'No matches.';
    $(prefix+'Table').replaceChildren();
    return [];
  }
  const selected = order === 'extremes' ? [ranked[0]] : ranked.slice(0,maxSearchRows);
  if (order === 'extremes' && ranked[0].value !== ranked[n-1].value) {
    selected.push(ranked.find(e => e.value === ranked[n-1].value));
  }
  const skipped = matches.length-n;
  status.textContent = `Ranked ${n} of ${matches.length} matches${skipped ? ' · '+skipped+' without a numeric value' : ''}`;
  const captions = new Map();
  for (const {row,value} of selected) {
    let caption = rankMetrics[prefix][key];
    if (order === 'extremes') {
      const tied = ranked.filter(e=>e.value===value).length;
      caption = selected.length === 1 ? 'Min = max' : value === ranked[0].value ? 'Min' : 'Max';
      if (tied > 1) caption += ' ('+tied+' tied)';
    }
    captions.set(row, caption+' · '+Number(value.toPrecision(7)).toLocaleString('en-US',{maximumSignificantDigits:7}));
  }
  rankedLabels.set(prefix,captions);
  return selected.map(e=>e.row);
}

function rankLabel(prefix,row) {
  const label = rankedLabels.get(prefix)?.get(row);
  return label ? '<small class="rank-value">'+escapeHtml(label)+'</small>' : '';
}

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
  rankedLabels.delete(prefix);
  if ($(prefix+'Order').value !== 'search') return rankedRows(prefix, query ? matches : records);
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
    return `<tr class="${y.index === active ? 'active' : ''}"><th scope="row"><button data-bus="${y.index}">${escapeHtml(y.bus)}</button>${rankLabel('bus',y)}</th>
      ${pair(x, y, 'vm', 5, v => limit(v.v_bad))}${pair(x, y, 'va')}${pair(x, y, 'pg')}${pair(x, y, 'qg')}
      ${pair(x, y, 'p_residual', 3, v => outsideBalance(v.p_residual))}${pair(x, y, 'q_residual', 3, v => outsideBalance(v.q_residual))}
      ${savedMode ? ['pd','qd','vmin','vmax'].map(k=>pair(x,y,k)).join('') : `<td>${number(y.pd)}</td><td>${number(y.qd)}</td><td>${interval(y.vmin, y.vmax)}</td>`}</tr>`;
  });
  comparisonTable('busTable', 'Bus', ['Vm (pu)', 'Angle (°)', 'Pg (MW)', 'Qg (MVAr)', 'Signed rP (MW)', 'Signed rQ (MVAr)',
    ...(savedMode?['Demand P (MW)','Demand Q (MVAr)','Vmin (pu)','Vmax (pu)']:[])],
    savedMode?[]:['Demand P (MW)', 'Demand Q (MVAr)', 'Vm limits (pu)'], busRows);
}

function renderGenTable() {
  const a = reference(), b = prediction();
  const generators = lookupRows('gen', b.generators, g => [`G${g.row}`, g.bus, g.equipment || ''], (l, r) =>
    r.p_excess + r.q_excess - l.p_excess - l.q_excess || l.row - r.row
  );
  if (!generators.length) return;
  const generatorRows = generators.map(y => {
    const x = a.generators[y.row - 1];
    const terminalA = a.buses[x.bus_index], terminalB = b.buses[y.bus_index];
    const headroom = g => ({pUp: g.pmax - g.pg, pDown: g.pg - g.pmin, qUp: g.q_up, qDown: g.q_down});
    const hA = headroom(x), hB = headroom(y);
    const margins = ['pUp', 'pDown', 'qUp', 'qDown'].map(k => pair(hA, hB, k, 3, v => limit(v[k] < -.001))).join('');
    return `<tr><th scope="row"><button data-bus="${y.bus_index}" data-generator="${y.row - 1}">G${y.row} / ${escapeHtml(y.bus)}</button>${rankLabel('gen',y)}</th>
      ${pair(x, y, 'pg', 3, g => limit(g.p_bad))}${pair(x, y, 'qg', 3, g => limit(g.q_bad))}
      ${pair(terminalA, terminalB, 'vm', 5, v => limit(v.v_bad))}${pair(terminalA, terminalB, 'va')}
      ${pair(x, y, 'p_excess', 3, g => limit(g.p_bad))}${pair(x, y, 'q_excess', 3, g => limit(g.q_bad))}
      ${margins}${savedMode?['pmin','pmax','qmin','qmax'].map(k=>pair(x,y,k)).join(''):`<td>${interval(y.pmin, y.pmax)}</td><td>${interval(y.qmin, y.qmax)}</td>`}</tr>`;
  });
  comparisonTable('genTable', 'Unit / bus', ['Pg (MW)', 'Qg (MVAr)', 'Terminal V (pu)', 'Angle (°)',
    'P excess (MW)', 'Q excess (MVAr)', 'P headroom ↑ (MW)', 'P headroom ↓ (MW)', 'Q headroom ↑ (MVAr)', 'Q headroom ↓ (MVAr)',
    ...(savedMode?['Pmin (MW)','Pmax (MW)','Qmin (MVAr)','Qmax (MVAr)']:[])],
    savedMode?[]:['P limits (MW)', 'Q limits (MVAr)'], generatorRows);
}

function renderLineTable() {
  if (!savedMode) return;
  const matches = lookupRows('line', prediction().branches, e=>[e.equipment,'line '+e.row,'branch '+e.row,e.from_bus,e.to_bus]);
  if (!matches.length) return;
  const keys=['pf','qf','pt','qt','thermal_excess'];
  const rows=matches.map(y=>{
    const x=reference().branches[y.row-1];
    return `<tr><th scope="row"><button data-bus="${y.f}" data-branch="${y.row-1}">${escapeHtml(y.equipment)} · ${escapeHtml(y.from_bus)} → ${escapeHtml(y.to_bus)}</button>${rankLabel('line',y)}</th>
      ${keys.map(k=>pair(x,y,k)).join('')}<td>${x.rate===null?'Unrated':number(x.rate)}</td><td>${y.rate===null?'Unrated':number(y.rate)}</td></tr>`;
  });
  comparisonTable('lineTable','Branch',['From P (MW)','From Q (MVAr)','To P (MW)','To Q (MVAr)','Thermal excess (MVA)','Rate A (MVA)'],[],rows);
}

function renderComparison() {
  $('modelTitle').textContent = model;
  $('modelMap').setAttribute('aria-label', model + ' network');
  renderBusTable();
  renderGenTable();
  renderLineTable();
  drawMaps();
  inspect(pinned);
}

function renderProfile() {
  const key=$('quantity').value;
  const delta=prediction().buses.map((b,i)=>({i,bus:b.bus,value:b[key]-reference().buses[i][key]}));
  const max=Math.max(...delta.map(d=>Math.abs(d.value)));
  const points=delta.map((d,i)=>[4+892*i/(delta.length-1),75-69*d.value/(max || 1)].join(',')).join(' ');
  const chart=$('profile');
  chart.replaceChildren(svgNode('line',{x1:0,x2:900,y1:75,y2:75,stroke:'#627482'}),
    svgNode('polyline',{points,fill:'none',stroke:'#82d7bf','stroke-width':1.5,'vector-effect':'non-scaling-stroke'}));
  const description='Run B minus Run A across '+delta.length+' buses in source order. Symmetric range ±'+number(max,5);
  chart.setAttribute('aria-label',description); $('extent').textContent=description;
  $('largest').replaceChildren(...delta.filter(d=>d.value!==0).sort((a,b)=>Math.abs(b.value)-Math.abs(a.value)).slice(0,5).map(d=>{
    const button=document.createElement('button'); button.textContent=d.bus+' '+(d.value>0?'+':'')+number(d.value,5);
    button.onclick=()=>{ $('busSearch').value=d.bus; chooseBus(d.i,{kind:'bus',index:d.i}); $('diagrams').scrollIntoView(); };
    return button;
  }));
  if(max===0) $('largest').textContent='Identical at every bus';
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
  if (!response.ok) throw Error((await response.json()).detail || 'HTTP ' + response.status);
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
  for (const control of savedMode?['bus','view']:['model', 'bus', 'view']) $(control).disabled = true;
  if (!savedMode) $('model').replaceChildren();
  $('bus').replaceChildren();
  try {
    const right = $('model').value;
    const incoming = await fetchJson(savedMode ? '/api/lab/compare?left='+encodeURIComponent(id)+'&right='+encodeURIComponent(right) : '/api/research/' + encodeURIComponent(id));
    if (request !== loadSequence) return;
    data = incoming;
    if (savedMode) {
      [leftName,model]=Object.keys(data.models);
      $('refTitle').textContent=leftName; $('refMap').setAttribute('aria-label', leftName+' network');
      $('linePanel').hidden=$('runDetails').hidden=$('profiles').hidden=false;
      $('lineSearch').value='';
      renderRunMetadata();
      renderProfile();
      history.replaceState(null,'','/research?runs=1&left='+id+'&right='+right);
    } else {
    const models = Object.keys(data.models).filter(name => name !== 'ACOPF');
    if (!models.length) throw Error('This network has no saved frozen models.');
    $('model').replaceChildren(...models.map(name => new Option(name, name)));
    model = $('model').value;
    }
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
      for (const control of savedMode?['bus','view']:['model','bus','view']) $(control).disabled = true;
      $('busy').hidden = false;
      $('busy').textContent = 'Could not load this research network. ' + error.message;
    }
  }
}

$('dataset').onchange = loadNetwork;
$('model').onchange = savedMode ? loadNetwork : () => { model = $('model').value; renderComparison(); };
$('bus').onchange = () => {
  const index = Number($('bus').value);
  $('busSearch').value = $('genSearch').value = reference().buses[index].bus;
  chooseBus(index);
};
$('busSearch').oninput = renderBusTable;
$('genSearch').oninput = renderGenTable;
$('lineSearch').oninput = renderLineTable;
$('quantity').onchange = renderProfile;
$('view').onchange = () => { pinned = null; setCamera(NetworkCamera.reset()); drawMaps(); inspect(null); };
for (const id of ['busTable', 'genTable', 'lineTable']) {
  $(id).addEventListener('click', event => {
    const button = event.target.closest('button[data-bus]');
    if (!button) return;
    const index = Number(button.dataset.bus);
    const item = button.hasAttribute('data-branch') ? {kind:'branch',index:Number(button.dataset.branch)} : button.hasAttribute('data-generator') ?
      {kind: 'generator', index: Number(button.dataset.generator)} : {kind: 'bus', index};
    chooseBus(index, item);
    $('diagrams').scrollIntoView({block: 'start'});
    $('clearInspect').focus({preventScroll: true});
  });
}
setupMaps();
setupRank('bus', renderBusTable);
setupRank('gen', renderGenTable);
setupRank('line', renderLineTable);
function renderRunMetadata() {
  $('runMetadata').innerHTML=data.runs.map((r,i)=>{
    const d=r.details, s=scenarioList.find(x=>x.id===r.scenario);
    const changes=[];
    for(let node=s; node; node=scenarioList.find(o=>o.id===node.parent)) changes.unshift({scenario:node.name,edits:node.history});
    const outcome=d.converged===null?'Frozen prediction':d.converged?'Solver converged':'Solver did not converge';
    return `<section><h3>Run ${i?'B':'A'} · ${escapeHtml(r.method)}</h3><p>${escapeHtml(r.name)} · ${escapeHtml(d.engine)}<br>
      ${outcome} · AC check ${d.stats.feasible?'passed':'failed'}<br>Net demand ${number(s.demand.pd)} MW / ${number(s.demand.qd)} MVAr<br>
      Generation cost ${number(d.stats.generation_cost)} / h · elapsed ${number(d.seconds,2)} s</p>
      <details><summary>Inputs, edits and execution trace</summary><pre>${escapeHtml(JSON.stringify({changes, ...d},null,2))}</pre></details>
      <a href="/api/lab/scenarios/${r.scenario}/input" download="case-${r.scenario}.json">Case JSON</a> ·
      ${r.method==='GridSFM'?`<a href="/api/lab/runs/${r.id}/graph" download="run-${r.id}.pyg.json">Model input graph</a> · `:''}
      <a href="/api/lab/runs/${r.id}" download="run-${r.id}.json">Output</a></section>`;
  }).join('');
}
(async () => {
  try {
    if(savedMode){
      document.title='Saved-run explorer · mygrid';
      $('pageTitle').textContent='Saved-run explorer';
      $('modeLink').href='/research'; $('modeLink').textContent='Archived studies';
      $('leftLabel').textContent='Run A'; $('rightLabel').textContent='Run B';
      const [all, scenarios]=await Promise.all([fetchJson('/api/lab/runs'),fetchJson('/api/lab/scenarios')]);
      scenarioList=scenarios;
      const runs=all.filter(r=>r.status==='saved');
      if(runs.length<2){$('busy').textContent='Save two runs in the workbench to open a comparison.';return;}
      for(const id of ['dataset','model']){
        $(id).replaceChildren(...runs.map(r=>new Option('#'+r.id+' '+r.method+' · '+r.name,r.id)));
        $(id).disabled=false;
      }
      const valid=(key,fallback)=>runs.find(r=>String(r.id)===params.get(key))?.id ?? fallback;
      $('dataset').value=valid('left',runs[1].id);
      $('model').value=valid('right',runs[0].id);
      await loadNetwork();return;
    }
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
