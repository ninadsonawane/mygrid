const $ = id => document.getElementById(id);
const api = '/api/lab';
const fmt = v => Number(v).toLocaleString(undefined, {maximumFractionDigits: 3});
const esc = v => String(v).replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
let scenarios = [], fields, caseData, selected, devices = [], pending = [], working = false, epoch = 0;
let rules = [], draft = null, previewVersion = 0, currentDevice = null;
async function request(path, options) {
  const r = await fetch(api + path, options);
  const body = await r.json();
  if (!r.ok) throw Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail));
  return body;
}
const jsonPost = body => ({method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
function action(fn) {
  return async (...args) => { try { $('status').textContent = ''; await fn(...args); } catch (e) { $('status').textContent = e.message; } };
}
function link(path, name, title) {
  return '<a href="' + api + path + '" download="' + name + '">' + title + '</a>';
}
function locked(on) {
  working = on;
  $('editor').inert=on;
  for (const id of ['demo','import','scenario','save']) $(id).disabled = on;
  for (const b of $('methods').children) b.disabled = on || dirty();
}
function dirty() { return Boolean(pending.length || rules.length); }
function plan() { return {rules, changes:pending}; }
function selectOptions() {
  $('scenario').replaceChildren(...scenarios.map(s => new Option('#' + s.id + ' ' + s.name, s.id)));
}
async function refresh(id) {
  scenarios = await request('/scenarios');
  selectOptions();
  if (scenarios.length) await openScenario(id || scenarios.at(-1).id);
  await history();
}
async function openScenario(id) {
  const seq = ++epoch;
  // A previous scenario's controls must never accept edits during the switch.
  $('editor').hidden = $('simulate').hidden = true;
  let c;
  try {
    c = await request('/scenarios/' + id + '/input');
  } catch (error) {
    if (seq !== epoch) return;
    if (selected) {
      $('scenario').value = String(selected.id);
      $('editor').hidden = $('simulate').hidden = false;
    }
    throw error;
  }
  if (seq !== epoch) return;
  selected = scenarios.find(s => s.id === Number(id));
  caseData = c;
  $('scenario').value = id;
  $('scenario').disabled = false;
  $('editor').hidden = $('simulate').hidden = false;
  $('metrics').innerHTML = [[c.bus.length,'Buses'],[c.gen.length,'Generators'],[c.branch.length,'Branches'],
    [fmt(selected.demand.pd),'Net demand · MW'],[fmt(selected.demand.qd),'Net demand · MVAr']].map(([v,k]) =>
      '<div><small>'+k+'</small><strong>'+v+'</strong></div>').join('');
  const root = '/scenarios/'+id;
  const lineage = [];
  for (let node=selected; node; node=scenarios.find(s=>s.id===node.parent))
    lineage.unshift({id:node.id, name:node.name, changes:node.history});
  $('provenance').innerHTML = '<details><summary>Scenario inputs and edit history</summary><pre>'+esc(JSON.stringify(lineage,null,2))+
    '\nSHA-256 '+esc(selected.digest)+'</pre><div class="links">'+link(root+'/input','case300x2-'+id+'.json','Download input JSON')+
    link(root+'/graph','case300x2-'+id+'.pyg.json','Download GridSFM graph')+'</div></details>';
  const busLabels = c.bus_ids.map(s=>s.replace(':bus:',':'));
  const byBus = new Map(c.bus.map((r,i)=>[r[0],busLabels[i]]));
  devices = [];
  function add(kind, row, eid, title, alias='') { devices.push({kind,row,eid,title,keys:[eid,title,alias].map(v=>v.toLowerCase())}); }
  c.bus.forEach((r,i)=>{
    add('bus',i,c.bus_ids[i],'Bus '+busLabels[i],busLabels[i]);
    if(r[2] || r[3]) add('load',i,c.bus_ids[i],'Load '+busLabels[i],busLabels[i]);
  });
  c.gen.forEach((r,i)=>add('gen',i,c.gen_ids[i],'G'+(i+1)+' · '+byBus.get(r[0]),'G'+(i+1)));
  c.branch.forEach((r,i)=>add('branch',i,c.branch_ids[i],(r[8] || r[9] ? 'Transformer ' : 'Line ')+(i+1)+' · '+byBus.get(r[0])+' → '+byBus.get(r[1]),'branch '+(i+1)));
  $('search').value = $('name').value = '';
  $('device').replaceChildren(); $('progress').textContent='';
  const areas=[...new Set(c.bus.map(row=>row[6]))].sort((a,b)=>a-b);
  $('ruleArea').replaceChildren(...areas.map(n=>new Option('Area '+n,n)));
  $('ruleForm').reset(); $('diffSearch').value=''; $('diffPanel').open=false;
  currentDevice=null; rules=[]; pending=[]; updateRuleFields(); matches(); await preview();
}
function matches() {
  const query=$('search').value.trim().toLowerCase();
  $('matches').replaceChildren();
  if (!query) return;
  const exact=devices.filter(d=>d.keys.includes(query));
  const found=exact.length ? exact : devices.filter(d=>d.keys.some(k=>k.includes(query)));
  const tip=document.createElement('p');
  tip.className='muted';
  tip.textContent=found.length>10 ? 'First 10 of '+found.length+' matches' : found.length+' matches';
  $('matches').append(tip);
  for(const d of found.slice(0,10)) {
    const b=document.createElement('button'); b.textContent=d.title+' · '+d.eid; b.onclick=()=>device(d); $('matches').append(b);
  }
}
function device(d) {
  currentDevice=d;
  const form=document.createElement('form');
  const title=document.createElement('h3'); title.textContent=d.title;
  const grid=document.createElement('div'); grid.className='field-grid';
  const edits=[];
  for(const kind of d.kind==='gen' ? ['gen','cost'] : d.kind==='bus' ? ['bus','load'] : [d.kind]) {
    const matrix={load:'bus',cost:'gencost'}[kind] || kind;
    for(const [field,col] of Object.entries(fields[kind])) {
      const previous=pending.find(c=>c.kind===kind && c.field===field && c.equipment===d.eid);
      const base=caseData[matrix][d.row][col];
      const grouped=draft?.changes.find(c=>c.kind===kind && c.field===field && c.equipment===d.eid);
      const label=document.createElement('label'); label.textContent=field;
      const input=document.createElement('input'); input.type='number'; input.step='any'; input.required=true;
      const initial=previous?.value ?? grouped?.after ?? base;
      input.value=initial; label.append(input); grid.append(label);
      edits.push({input,initial,base,kind,field,equipment:d.eid});
    }
  }
  const queue=document.createElement('button'); queue.textContent='Apply to draft';
  form.append(title,grid,queue);
  form.onsubmit=e=>{e.preventDefault(); for(const {input,initial,base,...change} of edits) {
    if(input.valueAsNumber===initial) continue;
    pending=pending.filter(p=>!(p.kind===change.kind && p.field===change.field && p.equipment===change.equipment));
    if(rules.length || input.valueAsNumber!==base) pending.push({...change,value:input.valueAsNumber});
  } preview();};
  $('device').replaceChildren(form);
}
function draftButtons() {
  $('save').disabled=$('script').disabled=working || !draft;
  for(const b of $('methods').children) b.disabled=working || dirty();
}

function showPending() {
  function entry(text, items, i) {
    const li=document.createElement('li');
    const remove=document.createElement('button');
    remove.type='button'; remove.textContent='Remove'; remove.setAttribute('aria-label','Remove '+text);
    remove.onclick=()=>{items.splice(i,1); preview();};
    li.append(text+' ',remove); return li;
  }
  const list=document.createElement('ol');
  rules.forEach((r,i)=>{
    const scope=r.buses?.join(', ') ?? (r.area===undefined?'Whole network':'Area '+r.area);
    const change=r.operation==='percent' ? (r.value>0?'+':'')+r.value+'%' : '= '+r.value;
    const matched=draft?.history[i]?.matched;
    list.append(entry(scope+' · '+r.kind+' · '+r.field+' '+change+(matched===undefined?'':' · '+matched+' matched'),rules,i));
  });
  pending.forEach((c,i)=>list.append(entry(c.equipment+' · '+c.field+' = '+c.value,pending,i)));
  $('pending').replaceChildren(list);
  if(rules.length && pending.length) {
    const note=document.createElement('small');
    note.textContent='Individual equipment values apply after all group edits.';
    $('pending').append(note);
  }
}

function showDiff() {
  $('diffPanel').hidden=!draft;
  if (!draft) return;
  const q=$('diffSearch').value.trim().toLowerCase();
  const rows=draft.changes.filter(c=>(c.equipment+' '+c.field).toLowerCase().includes(q));
  const count=draft.changes.length;
  $('diffCount').textContent=count+' changed '+(count===1?'field':'fields')+' · inspect before and after';
  $('diff').innerHTML=rows.length ? '<table><thead><tr><th>Equipment</th><th>Field</th><th>Before</th><th>After</th></tr></thead><tbody>'+
    rows.slice(0,12).map(c=>'<tr><td>'+esc(c.equipment)+'</td><td>'+esc(c.field)+'</td><td>'+esc(c.before)+'</td><td>'+esc(c.after)+'</td></tr>').join('')+
    '</tbody></table>'+(rows.length>12?'Showing 12 of '+rows.length+' matches.':'') : 'No matching changes.';
}

async function preview() {
  const seq=++previewVersion, sid=selected.id;
  draft=null; draftButtons(); showPending(); showDiff();
  $('device').inert=dirty();
  if (!dirty()) {
    $('preview').textContent=''; if(currentDevice) device(currentDevice); return;
  }
  $('preview').textContent='Checking draft…';
  try {
    const result=await request('/scenarios/'+sid+'/preview',jsonPost(plan()));
    if(seq!==previewVersion || selected.id!==sid) return;
    draft=result;
    $('preview').textContent='Net demand P  '+fmt(selected.demand.pd)+' → '+fmt(draft.demand.pd)+' MW   ·   Q  '+
      fmt(selected.demand.qd)+' → '+fmt(draft.demand.qd)+' MVAr';
  } catch(error) {
    if(seq!==previewVersion || selected.id!==sid) return;
    $('preview').textContent=error.message;
  }
  $('device').inert=false;
  showPending(); showDiff(); draftButtons();
  if(currentDevice) device(currentDevice);
}

function updateRuleControls() {
  const scope=$('ruleScope').value;
  $('areaLabel').hidden=scope!=='area'; $('busesLabel').hidden=scope!=='buses';
  $('ruleBuses').required=scope==='buses';
  $('branchScope').hidden=scope==='all' || $('ruleKind').value!=='branch';
  const both=$('ruleField').value==='Pd and Qd';
  $('ruleOp').options[1].disabled=both;
  if(both) $('ruleOp').value='percent';
  const percent=$('ruleOp').value==='percent';
  $('valueLabel').textContent=percent?'Change (%)':'New '+$('ruleField').value;
  if(percent) $('ruleValue').min='-100'; else $('ruleValue').removeAttribute('min');
}
function updateRuleFields() {
  const kind=$('ruleKind').value;
  const loadNames={'Pd (MW)':'Active P only (MW)','Qd (MVAr)':'Reactive Q only (MVAr)'};
  const options=Object.keys(fields[kind]).map(f=>new Option(kind==='load'?loadNames[f]:f,f));
  if(kind==='load') options.unshift(new Option('Both P and Q','Pd and Qd'));
  $('ruleField').replaceChildren(...options); updateRuleControls();
}
async function history() {
  const runs=await request('/runs');
  const list=$('history');
  if(!runs.length) {list.textContent='Run a saved scenario to start a comparison.'; return;}
  list.innerHTML=runs.map(r=>{
    const d=r.details, s=d.stats;
    const verdict=s ? ((d.converged===null?'Prediction':d.converged?'Converged':'Did not converge')+' · AC check '+(s.feasible?'passed':'failed')) : r.status;
    return '<details><summary><b>#'+r.id+' '+esc(r.method)+'</b> · '+esc(r.name)+' · '+esc(verdict)+'</summary><pre>'+
      esc(JSON.stringify(d,null,2))+'</pre>'+link('/runs/'+r.id,'run-'+r.id+'.json','Download state and diagnostics')+'</details>';
  }).join('');
  const current=runs.find(r=>r.status==='running' && r.scenario===selected?.id);
  if(current) $('progress').textContent=current.method+' · '+(current.details.trace?.at(-1)?.stage || 'Starting');
}
$('demo').onclick=action(async()=>refresh((await request('/demo',{method:'POST'})).id));
$('import').onchange=action(async()=>{
  const file=$('import').files[0]; if(!file)return;
  const form=new FormData(); form.append('file', file); const r=await request('/import',{method:'POST',body:form});
  $('import').value=''; await refresh(r.id);
});
$('scenario').onchange=action(()=>openScenario(Number($('scenario').value)));
$('search').oninput=()=>{currentDevice=null; matches(); $('device').replaceChildren();};
$('diffSearch').oninput=showDiff;
$('ruleKind').onchange=updateRuleFields;
for(const id of ['ruleScope','ruleOp','ruleField']) $(id).onchange=updateRuleControls;
$('ruleForm').onsubmit=e=>{
  e.preventDefault();
  const rule={kind:$('ruleKind').value,field:$('ruleField').value,operation:$('ruleOp').value,value:$('ruleValue').valueAsNumber};
  if($('ruleScope').value==='area') rule.area=Number($('ruleArea').value);
  if($('ruleScope').value==='buses') rule.buses=$('ruleBuses').value.trim().split(/[\s,]+/).filter(Boolean);
  rules.push(rule); preview();
};
$('ten').onclick=()=>{
  rules.push({kind:'load',field:'Pd and Qd',operation:'percent',value:10});
  if(!$('name').value.trim()) $('name').value=selected.name+' +10% demand'; preview();
};
$('script').onclick=action(async()=>{
  const response=await fetch(api+'/scenarios/'+selected.id+'/script',jsonPost({...plan(),name:$('name').value.trim() || selected.name+' experiment'}));
  if(!response.ok) throw Error('Could not download the experiment script.');
  const url=URL.createObjectURL(await response.blob()), anchor=document.createElement('a');
  anchor.href=url; anchor.download='case300x2_experiment.py'; anchor.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
});
$('save').onclick=action(async()=>{
  const name=$('name').value.trim();
  if(!name || !draft) throw Error('Enter a scenario name and a valid change.');
  locked(true);
  try {
    const s=await request('/scenarios/'+selected.id+'/edit',jsonPost({name,...plan()}));
    await refresh(s.id); $('status').textContent='Saved scenario #'+s.id+' '+s.name;
  } finally {locked(false);draftButtons();}
});
$('methods').onclick=action(async e=>{
  const method=e.target.dataset.method; if(!method || working || dirty()) return;
  locked(true); $('progress').textContent='Starting '+method+'…';
  const timer=setInterval(()=>history().catch(()=>{}),1700);
  try {
    const r=await request('/scenarios/'+selected.id+'/run/'+method,{method:'POST'});
    clearInterval(timer); await history();
    $('progress').textContent=r.status==='saved' ? 'Saved #'+r.id+' · '+method+' · full AC check '+(r.details.stats.feasible?'passed':'failed') : 'Run failed · '+r.details.error;
  } finally {clearInterval(timer);locked(false);draftButtons();}
});
action(async()=>{fields=await request('/fields'); await refresh();})();
