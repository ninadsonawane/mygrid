/* Both SVGs use one layout and one camera. Gestures only change the viewport and glyph scale. */
const mapIds = ['refMap', 'modelMap'];
let camera = NetworkCamera.reset(), painted = camera, frame = 0, drag = null;
let positions = new Map();

function svgNode(tag, attrs, text) {
  const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
  if (text !== undefined) element.textContent = text;
  return element;
}
function entity(kind, index, label) {
  return svgNode('g', {'data-kind': kind, 'data-index': index, tabindex: 0, role: 'button', 'aria-label': label});
}
function layout() {
  const points = new Map();
  if ($('view').value === 'local') {
    const neighbors = new Set();
    for (const e of reference().branches) {
      if (!e.active) continue;
      if (e.f === active && e.t !== active) neighbors.add(e.t);
      if (e.t === active && e.f !== active) neighbors.add(e.f);
    }
    points.set(active, [300, 180]);
    [...neighbors].forEach((id, i) => {
      const angle = 2 * Math.PI * i / neighbors.size - Math.PI / 2;
      points.set(id, [300 + 213 * Math.cos(angle), 180 + 115 * Math.sin(angle)]);
    });
  } else {
    const xs = data.positions.map(p => p[0]), ys = data.positions.map(p => p[1]);
    const left = Math.min(...xs), top = Math.min(...ys);
    const w = Math.max(...xs) - left || 1, h = Math.max(...ys) - top || 1;
    data.positions.forEach(([x, y], i) => points.set(i, [30 + (x - left) / w * 540, 25 + (y - top) / h * 305]));
  }
  return points;
}
function drawMaps() {
  positions = layout();
  drawMap($('refMap'), reference());
  drawMap($('modelMap'), prediction());
  scheduleCamera();
}
function drawMap(svg, stage) {
  const scene = document.createDocumentFragment();
  const local = $('view').value === 'local';
  const parallels = new Map();
  for (const e of stage.branches) {
    if (!e.active || !positions.has(e.f) || !positions.has(e.t)) continue;
    const key = [Math.min(e.f, e.t), Math.max(e.f, e.t)].join('/');
    if (!parallels.has(key)) parallels.set(key, []);
    parallels.get(key).push(e);
  }
  for (const circuits of parallels.values()) {
    circuits.forEach((e, k) => {
      const [x1, y1] = positions.get(e.f), [x2, y2] = positions.get(e.t);
      const dx = x2 - x1, dy = y2 - y1, length = Math.hypot(dx, dy) || 1;
      const offset = (k - (circuits.length - 1) / 2) * (local ? 66 : 10) * (e.f <= e.t ? 1 : -1);
      const cx = (x1 + x2) / 2 - dy / length * offset, cy = (y1 + y2) / 2 + dx / length * offset;
      const d = `M${x1} ${y1} Q${cx} ${cy} ${x2} ${y2}`;
      const group = entity('branch', e.row - 1, `Branch ${e.row}, ${e.from_bus} to ${e.to_bus}`);
      group.append(svgNode('path', {d, fill: 'none', stroke: 'transparent', 'stroke-width': local ? 12 : 6, 'vector-effect': 'non-scaling-stroke'}));
      group.append(svgNode('path', {d, class: 'mark', fill: 'none', stroke: e.bad ? '#ff9e97' : '#668495',
        'stroke-width': local ? 2 : 1, 'vector-effect': 'non-scaling-stroke'}));
      scene.append(group);
    });
  }
  const generators = new Map();
  for (const g of stage.generators) {
    if (!g.active) continue;
    if (!generators.has(g.bus_index)) generators.set(g.bus_index, []);
    generators.get(g.bus_index).push(g);
  }
  for (const [index, [x, y]] of positions) {
    const bus = stage.buses[index], units = generators.get(index) || [];
    const anchor = svgNode('g', {transform: `translate(${x} ${y})`});
    const glyph = svgNode('g', {class: 'glyph'});
    const bad = bus.v_bad || units.some(g => g.p_bad || g.q_bad);
    const imbalance = outsideBalance(bus.p_residual) || outsideBalance(bus.q_residual);
    const color = bad ? '#ff9e97' : imbalance ? '#f4c875' : '#82d7bf';
    units.forEach((g, k) => {
      const gx = 18 + k * 17, gy = -17, stroke = g.p_bad || g.q_bad ? '#ff9e97' : '#82d7bf';
      const group = entity('generator', g.row - 1, `Generator G${g.row} at ${bus.bus}`);
      group.append(svgNode('line', {x1: 0, y1: 0, x2: gx, y2: gy, stroke, 'pointer-events': 'none'}));
      group.append(svgNode('circle', {cx: gx, cy: gy, r: 10, fill: 'transparent'}));
      group.append(svgNode('circle', {class: 'mark', cx: gx, cy: gy, r: 7.5, fill: '#13212a', stroke, 'stroke-width': 1.6}));
      group.append(svgNode('text', {x: gx, y: gy + 3.2, fill: stroke, 'font-size': 9, 'text-anchor': 'middle', 'pointer-events': 'none'}, 'G'));
      glyph.append(group);
    });
    if (bus.pd !== 0 || bus.qd !== 0) {
      const group = entity('load', index, 'Load at ' + bus.bus);
      group.append(svgNode('line', {x1: 0, y1: 0, x2: -16, y2: -16, stroke: '#c6a4ea', 'pointer-events': 'none'}));
      group.append(svgNode('circle', {cx: -16, cy: -17, r: 10, fill: 'transparent'}));
      group.append(svgNode('path', {class: 'mark', d: 'M-23 -21h14l-7 13Z', fill: '#c6a4ea'}));
      glyph.append(group);
    }
    const group = entity('bus', index, 'Bus ' + bus.bus);
    group.append(svgNode('circle', {r: 9, fill: 'transparent'}));
    group.append(svgNode('circle', {class: 'mark', r: 5.5, fill: color, stroke: index === active ? '#8cc5ff' : '#13212a', 'stroke-width': 1.5}));
    glyph.append(group);
    anchor.append(glyph);
    scene.append(anchor);
  }
  svg.replaceChildren(scene);
}

function inspectorContent(stage, item) {
  let title;
  const fields = [];
  function field(label, value, unit, style = '', digits = 3) {
    fields.push([label, typeof value === 'number' ? number(value, digits) : value, unit, style]);
  }
  if (item.kind === 'branch') {
    const e = stage.branches[item.index];
    title = `Branch #${e.row} · ${e.from_bus} → ${e.to_bus}`;
    field('Rating', e.rate ?? 'Unrated', e.rate === null ? '' : 'MVA');
    if (e.rate !== null) {
      const loading = 100 * Math.max(Math.hypot(e.pf, e.qf), Math.hypot(e.pt, e.qt)) / e.rate;
      field('Maximum end loading', loading, '%', limit(e.thermal_excess > .001));
    }
    field('From end P', e.pf, 'MW'); field('From end Q', e.qf, 'MVAr');
    field('To end P', e.pt, 'MW'); field('To end Q', e.qt, 'MVAr');
    field('Resistance', e.r, 'pu', '', 6); field('Reactance', e.x, 'pu', '', 6);
    field('Admittance magnitude', e.admittance, 'pu'); field('Tap', e.tap, ''); field('Phase shift', e.shift, '°');
  } else {
    const g = item.kind === 'generator' ? stage.generators[item.index] : null;
    const b = stage.buses[g ? g.bus_index : item.index];
    title = g ? `Generator G${g.row} · ${b.bus}` : (item.kind === 'load' ? 'Load · ' : 'Bus ') + b.bus;
    field('Terminal V', b.vm, 'pu', limit(b.v_bad), 5); field('Angle', b.va, '°');
    if (g) {
      field('Pg', g.pg, 'MW', limit(g.p_bad)); field('Qg', g.qg, 'MVAr', limit(g.q_bad));
      field('P limits', interval(g.pmin, g.pmax), 'MW'); field('Q limits', interval(g.qmin, g.qmax), 'MVAr');
      field('P excess', g.p_excess, 'MW', limit(g.p_bad)); field('Q excess', g.q_excess, 'MVAr', limit(g.q_bad));
      field('Q headroom ↑', g.q_up, 'MVAr', limit(g.q_up < -.001)); field('Q headroom ↓', g.q_down, 'MVAr', limit(g.q_down < -.001));
    } else {
      field('Demand P', b.pd, 'MW'); field('Demand Q', b.qd, 'MVAr');
      if (item.kind === 'bus') {
        field('Total Pg', b.pg, 'MW'); field('Total Qg', b.qg, 'MVAr');
        field('Signed rP', b.p_residual, 'MW', outsideBalance(b.p_residual));
        field('Signed rQ', b.q_residual, 'MVAr', outsideBalance(b.q_residual));
        field('Outgoing branch Q', b.outgoing_q, 'MVAr'); field('Shunt consumption', b.shunt_q, 'MVAr');
        field('V limits', interval(b.vmin, b.vmax), 'pu'); field('Nominal voltage', b.kv, 'kV');
      }
    }
  }
  const values = fields.map(([name, value, unit, style]) =>
    `<div><dt>${escapeHtml(name)}</dt><dd class="${style}">${escapeHtml(value)} ${unit}</dd></div>`).join('');
  return `<strong>${escapeHtml(title)}</strong><dl>${values}</dl>`;
}
function inspect(item) {
  pinned = item;
  $('clearInspect').hidden = !item;
  for (const [mapId, panelId, stage] of [['refMap', 'refInspect', reference()], ['modelMap', 'modelInspect', prediction()]]) {
    const panel = $(panelId);
    panel.hidden = !item;
    panel.innerHTML = item ? inspectorContent(stage, item) : '';
    const svg = $(mapId);
    svg.querySelector('.selected')?.classList.remove('selected');
    if (item) svg.querySelector(`[data-kind="${item.kind}"][data-index="${item.index}"]`)?.classList.add('selected');
  }
}
function scheduleCamera() {
  if (!frame) frame = requestAnimationFrame(paintCamera);
}
function paintCamera() {
  frame = 0;
  const z = 600 / camera.w;
  for (const id of mapIds) {
    const svg = $(id);
    svg.setAttribute('viewBox', [camera.x, camera.y, camera.w, camera.h].join(' '));
    const pixelsPerUnit = Math.min(svg.clientWidth / camera.w, svg.clientHeight / camera.h);
    if (!pixelsPerUnit) continue;
    const size = $('view').value === 'local' ? 1 : Math.min(1, .27 * Math.sqrt(z));
    svg.style.setProperty('--glyph-scale', size / pixelsPerUnit);
  }
  $('zoomLevel').textContent = Math.round(z * 100) + '%';
  painted = camera;
}
function setCamera(next) { camera = next; scheduleCamera(); }
function zoomBy(factor, point) { setCamera(NetworkCamera.zoom(camera, factor, point)); }
function focusBus() {
  const [x, y] = positions.get(active) || layout().get(active);
  const w = $('view').value === 'local' ? 240 : 50;
  setCamera({x: x - w / 2, y: y - w * .3, w, h: w * .6});
}
function cursorPosition(svg, event) {
  const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(svg.getScreenCTM().inverse());
  // Several wheel events can arrive before the next paint. Keep each anchor in
  // the pending viewport even though getScreenCTM() still describes the painted one.
  return NetworkCamera.reproject(point, painted, camera);
}
function setupGesture(svg) {
  svg.addEventListener('dblclick', event => {
    event.preventDefault();
    zoomBy(1.8, cursorPosition(svg, event));
  });
  svg.addEventListener('wheel', event => {
    if (!data || drag) return;
    event.preventDefault();
    const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? svg.clientHeight : 1;
    zoomBy(Math.exp(-event.deltaY * unit * .002), cursorPosition(svg, event));
  }, {passive: false});
  svg.addEventListener('pointerdown', event => {
    if (event.button !== 0 || !event.isPrimary || !data || drag) return;
    drag = {svg, id: event.pointerId, x: event.clientX, y: event.clientY, start: camera,
      scale: Math.min(svg.clientWidth / camera.w, svg.clientHeight / camera.h),
      target: event.target.closest('[data-kind]'), moved: false};
    svg.setPointerCapture(event.pointerId);
  });
  svg.addEventListener('pointermove', event => {
    if (drag?.svg !== svg || drag.id !== event.pointerId) return;
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (Math.hypot(dx, dy) > 4) drag.moved = true;
    if (drag.moved) {
      svg.classList.add('dragging');
      setCamera(NetworkCamera.pan(drag.start, dx / drag.scale, dy / drag.scale));
    }
  });
  function release(event) {
    if (drag?.svg !== svg || drag.id !== event.pointerId) return;
    const {moved, target} = drag;
    drag = null;
    svg.classList.remove('dragging');
    if (event.type === 'pointerup' && !moved && target?.isConnected) activate(target);
  }
  for (const name of ['pointerup', 'pointercancel', 'lostpointercapture']) svg.addEventListener(name, release);
  function activate(target) {
    const item = {kind: target.dataset.kind, index: Number(target.dataset.index)};
    if (item.kind === 'bus' && item.index !== active) {
      const restoreFocus = document.activeElement === target;
      chooseBus(item.index, item);
      if (restoreFocus) svg.querySelector('.selected')?.focus({preventScroll: true});
    } else inspect(item);
  }
  svg.addEventListener('click', event => {
    const target = event.target.closest('[data-kind]');
    if (event.detail === 0 && target) activate(target);
  });
  svg.addEventListener('keydown', event => {
    const target = event.target.closest('[data-kind]');
    if (target && (event.key === 'Enter' || event.key === ' ')) activate(target);
    else if (event.key === '+' || event.key === '=') zoomBy(1.5);
    else if (event.key === '-') zoomBy(1 / 1.5);
    else if (event.key === '0') setCamera(NetworkCamera.reset());
    else return;
    event.preventDefault();
  });
}
function setupMaps() {
  const panel = $('diagrams'), button = $('expandMaps');
  const expanded = () => document.fullscreenElement === panel || panel.classList.contains('expanded');
  function updateFullscreen() {
    button.textContent = expanded() ? 'Exit fullscreen' : 'Fullscreen';
    button.setAttribute('aria-pressed', String(expanded()));
    scheduleCamera();
  }
  button.onclick = async () => {
    if (document.fullscreenElement === panel) await document.exitFullscreen();
    else if (panel.classList.contains('expanded')) panel.classList.remove('expanded');
    else {
      try { await panel.requestFullscreen(); }
      catch { panel.classList.add('expanded'); }
    }
    updateFullscreen();
  };
  document.addEventListener('fullscreenchange', updateFullscreen);
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    if (panel.classList.contains('expanded')) {
      panel.classList.remove('expanded');
      updateFullscreen();
      button.focus();
    } else if (pinned && !document.fullscreenElement) inspect(null);
  });
  $('clearInspect').onclick = () => { inspect(null); $('refMap').focus({preventScroll: true}); };
  $('zoomIn').onclick = () => zoomBy(1.5);
  $('zoomOut').onclick = () => zoomBy(1 / 1.5);
  $('zoomBus').onclick = focusBus;
  $('zoomReset').onclick = () => setCamera(NetworkCamera.reset());
  const observer = new ResizeObserver(scheduleCamera);
  for (const id of mapIds) { setupGesture($(id)); observer.observe($(id)); }
}
