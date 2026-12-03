/* Native SVG diagrams: common camera, electrical annotations, matched inspectors. */
function mapPositions(r){
  const local=$('view').value==='local',ids=local?[...neighborhood()]:r.buses.map(b=>b.index),pos={};
  if(local){
    pos[active]=[300,175];const others=ids.filter(i=>i!==active);
    others.forEach((i,k)=>{const a=2*Math.PI*k/others.length-Math.PI/2;pos[i]=[300+220*Math.cos(a),175+115*Math.sin(a)]});
  }else{
    const xs=data.positions.map(p=>p[0]),ys=data.positions.map(p=>p[1]);
    const xmin=Math.min(...xs),xmax=Math.max(...xs),ymin=Math.min(...ys),ymax=Math.max(...ys);
    data.positions.forEach((p,i)=>pos[i]=[30+(p[0]-xmin)/(xmax-xmin||1)*540,25+(p[1]-ymin)/(ymax-ymin||1)*305]);
  }
  return {local,ids,pos};
}
function applyCamera(){
  for(const id of ['refMap','modelMap'])$(id).setAttribute('viewBox',`${camera.x} ${camera.y} ${camera.w} ${camera.h}`);
  $('zoomLevel').textContent=Math.round(600/camera.w*100)+'%';
}
function drawMaps(){if(!data||!model)return;draw('refMap',ref());draw('modelMap',pred());}
function changeZoom(factor,anchor){camera=NetworkCamera.zoom(camera,factor,anchor);drawMaps();}
function mapPoint(svg,event,matrix){const p=svg.createSVGPoint();p.x=event.clientX;p.y=event.clientY;return p.matrixTransform(matrix||svg.getScreenCTM().inverse());}
function showInspection(item){
  if(!data)return;
  for(const [id,r] of [['refInspect',ref()],['modelInspect',pred()]]){
    let html='';const value=(label,v,unit,bad=false)=>`<span class="${bad?'bad':''}">${label}: <b>${num(v,3)}</b> ${unit}</span>`;
    if(item.kind==='branch'){
      const e=r.branches[item.index],loading=e.rate===null?null:100*Math.max(Math.hypot(e.pf,e.qf),Math.hypot(e.pt,e.qt))/e.rate;
      html=`<strong>Branch #${e.row}: ${esc(e.from_bus)} → ${esc(e.to_bus)}</strong><div class="values">${e.rate===null?'<span>Rating: <b>Unrated</b> (no thermal limit)</span>':value('Rating',e.rate,'MVA')+value('Maximum end loading',loading,'%',e.thermal_excess>.001)}</div><div class="values">${value('Pf',e.pf,'MW')}${value('Qf',e.qf,'MVAr')}${value('Pt',e.pt,'MW')}${value('Qt',e.qt,'MVAr')}</div><div class="values">${value('R',e.r,'pu')}${value('X',e.x,'pu')}${value('Tap',e.tap,'')}${value('Shift',e.shift,'°')}</div><div>|Z| ${num(e.z,6)} pu · |y| ${num(e.admittance,3)} pu</div>`;
    }else{
      const g=item.kind==='generator'?r.generators[item.index]:null;
      const b=r.buses[g?g.bus_index:item.index];
      html=`<strong>${item.kind==='generator'?'Generator G'+g.row+' @ ':item.kind==='load'?'Load @ ':'Bus '}${esc(b.bus)}</strong><div class="values">${value('Terminal V',b.vm,'pu',b.v_bad)}${value('Angle',b.va,'°')}</div>`;
      if(g){
        html+=`<div class="values">${value('Pg',g.pg,'MW',g.p_bad)}${value('Qg',g.qg,'MVAr',g.q_bad)}</div><div>P limits ${num(g.pmin,1)} … ${num(g.pmax,1)} MW · Q limits ${num(g.qmin,1)} … ${num(g.qmax,1)} MVAr</div><div class="values">${value('Q excess',g.q_excess,'MVAr',g.q_bad)}${value('Q headroom up',g.q_up,'MVAr',g.q_up<-.001)}</div>`;
      }else if(item.kind==='load'){
        html+=`<div class="values">${value('P demand',b.pd,'MW')}${value('Q demand',b.qd,'MVAr')}</div><div class="muted">Demand is positive consumption; V and angle are the connected bus terminal state.</div>`;
      }else{
        html+=`<div class="values">${value('Total Pg',b.pg,'MW')}${value('Total Qg',b.qg,'MVAr')}${value('Load P',b.pd,'MW')}${value('Load Q',b.qd,'MVAr')}</div><div class="values amber">${value('rP',b.p_residual,'MW')}${value('rQ',b.q_residual,'MVAr')}</div><div>V limits ${num(b.vmin,3)} … ${num(b.vmax,3)} pu · nominal ${num(b.kv,1)} kV</div>`;
        const gs=r.generators.filter(g=>g.active&&g.bus_index===b.index);
        if(gs.length)html+='<div>'+gs.map(g=>`G${g.row}: <span class="${g.p_bad||g.q_bad?'bad':''}">P ${num(g.pg,2)} MW · Q ${num(g.qg,2)} MVAr</span>`).join('<br>')+'</div>';
      }
    }
    $(id).innerHTML=html;
  }
}
function draw(id,r){
  const svg=$(id);svg.replaceChildren();applyCamera();
  const {local,ids,pos}=mapPositions(r),visible=new Set(ids),z=600/camera.w,mode=$('labels').value;
  const inView=(x,y)=>x>camera.x-20/z&&x<camera.x+camera.w+20/z&&y>camera.y-20/z&&y<camera.y+camera.h+20/z;
  const visibleCount=ids.filter(i=>inView(...pos[i])).length;
  const detailed=mode==='detail'||mode==='auto'&&(local?z>=1.8:z>=8&&visibleCount<=35);
  const busLabels=local||mode==='detail'||z>=3&&visibleCount<=90;
  const branchLabels=local||mode==='detail'||z>=6&&visibleCount<=45;
  const annotations=[];
  function label(x,y,lines,color='#dce9f5',anchor='start',priority=1){annotations.push({x,y,lines,color,anchor,priority});}
  function entity(kind,index){return node('g',{'data-kind':kind,'data-index':index,tabindex:0,role:'button','aria-label':kind==='generator'?`Generator G${r.generators[index].row} at ${r.generators[index].bus}`:kind==='branch'?`Branch ${r.branches[index].row}`:`${kind} ${r.buses[index].bus}`,style:'cursor:pointer'});}
  const edges=r.branches.filter(e=>e.active&&visible.has(e.f)&&visible.has(e.t)),groups=new Map();
  edges.forEach(e=>{const k=[e.f,e.t].sort((a,b)=>a-b).join(':');if(!groups.has(k))groups.set(k,[]);groups.get(k).push(e)});
  groups.forEach(es=>es.forEach((e,k)=>{
    const [x1,y1]=pos[e.f],[x2,y2]=pos[e.t],dx=x2-x1,dy=y2-y1,len=Math.hypot(dx,dy)||1;
    const off=(k-(es.length-1)/2)*(local?22:6),cx=(x1+x2)/2-dy/len*off,cy=(y1+y2)/2+dx/len*off;
    const group=entity('branch',e.row-1),path=`M${x1} ${y1} Q${cx} ${cy} ${x2} ${y2}`;
    group.append(node('path',{d:path,fill:'none',stroke:'transparent','stroke-width':12,'vector-effect':'non-scaling-stroke'}));
    group.append(node('path',{d:path,fill:'none',stroke:e.bad?'#ff8077':e.admittance>250?'#70b5ff':'#556e80','stroke-width':local?2:1.2,'vector-effect':'non-scaling-stroke'}));
    group.append(node('title',{},`#${e.row}: ${e.from_bus} → ${e.to_bus}\nRating: ${e.rate===null?'Unrated':num(e.rate)+' MVA'}\nPf/Qf ${num(e.pf)} MW / ${num(e.qf)} MVAr\nPt/Qt ${num(e.pt)} MW / ${num(e.qt)} MVAr\n|Z| ${num(e.z,6)} pu; tap ${num(e.tap,4)}`));svg.append(group);
    const mx=(x1+2*cx+x2)/4,my=(y1+2*cy+y2)/4;
    if(branchLabels&&inView(mx,my)){
      const lines=[`#${e.row} · ${e.rate===null?'Unrated':num(e.rate,0)+' MVA'}`];
      if(detailed&&mode!=='compact')lines.push(`Pf ${num(e.pf,1)} MW · Qf ${num(e.qf,1)} MVAr`,`Pt ${num(e.pt,1)} MW · Qt ${num(e.qt,1)} MVAr`);
      const lx=mx-dy/len*12/z,ly=my+dx/len*12/z,lc=e.bad?'#ff8077':'#b6cbda';
      label(lx,ly,[lines[0]],lc,'middle',e.rate===null?2:.5);
      if(lines.length>1)label(lx,ly+18/z,lines.slice(1),lc,'middle',3);
    }
  }));
  const gens=new Map();r.generators.filter(g=>g.active).forEach(g=>{if(!gens.has(g.bus_index))gens.set(g.bus_index,[]);gens.get(g.bus_index).push(g)});
  ids.forEach(i=>{
    const b=r.buses[i],[x,y]=pos[i],gs=gens.get(i)||[];
    const imbalance=Math.max(Math.abs(b.p_residual),Math.abs(b.q_residual))>.001;
    const col=b.v_bad||gs.some(g=>g.p_bad||g.q_bad)?'#ff8077':imbalance?'#f1bd56':'#6cd6ad';
    const radius=(local?8:3)/Math.pow(Math.max(1,z),.45),group=entity('bus',i);
    group.append(node('circle',{cx:x,cy:y,r:radius,fill:col,stroke:i===active?'#70b5ff':'#111b25','stroke-width':i===active?3:1,'vector-effect':'non-scaling-stroke'}));
    group.append(node('title',{},`${b.bus}\nV ${num(b.vm,5)} pu ∠ ${num(b.va,3)}°\nGeneration P/Q: ${num(b.pg)} MW / ${num(b.qg)} MVAr\nLoad P/Q: ${num(b.pd)} MW / ${num(b.qd)} MVAr\nrP/rQ: ${num(b.p_residual)} MW / ${num(b.q_residual)} MVAr`));svg.append(group);
    if(!inView(x,y))return;
    if(busLabels){
      const lines=[b.bus];if(mode!=='compact')lines.push(`${num(b.vm,4)} pu ∠ ${num(b.va,2)}°`);
      if(detailed&&mode!=='compact')lines.push(`rP ${num(b.p_residual,1)} · rQ ${num(b.q_residual,1)}`);
      label(x,y+radius+14/z,lines,'#e9f1f8','middle',0);
    }
    // Symbols appear at useful zoom levels; detailed labels retain screen size.
    if(local||z>=3||mode==='detail'){
      gs.forEach((g,k)=>{
        const gx=x+(24+k*24)/z,gy=y-24/z,gg=entity('generator',g.row-1),gc=g.p_bad||g.q_bad?'#ff8077':'#6cd6ad';
        gg.append(node('line',{x1:x,y1:y,x2:gx,y2:gy,stroke:gc,'stroke-width':1,'vector-effect':'non-scaling-stroke'}));
        gg.append(node('circle',{cx:gx,cy:gy,r:8/z,fill:'#111b25',stroke:gc,'stroke-width':1.5,'vector-effect':'non-scaling-stroke'}));
        gg.append(node('text',{x:gx,y:gy+3/z,fill:gc,'font-size':9/z,'text-anchor':'middle'},'G'));
        gg.append(node('title',{},`Generator G${g.row} @ ${b.bus}\nPg ${num(g.pg)} MW · Qg ${num(g.qg)} MVAr\nV ${num(b.vm,5)} pu ∠ ${num(b.va,3)}°\nP limits [${g.pmin}, ${g.pmax}] MW\nQ limits [${g.qmin}, ${g.qmax}] MVAr`));svg.append(gg);
        if(detailed&&mode!=='compact')label(gx+12/z,gy-15/z,[`G${g.row}: P ${num(g.pg,1)} MW`,`Q ${num(g.qg,1)} MVAr`,`${num(b.vm,4)} pu ∠ ${num(b.va,2)}°`],gc);
      });
      if(b.pd!==0||b.qd!==0){
        const lx=x-24/z,ly=y-24/z,lg=entity('load',i);
        lg.append(node('line',{x1:x,y1:y,x2:lx,y2:ly,stroke:'#c397f5','stroke-width':1,'vector-effect':'non-scaling-stroke'}));
        lg.append(node('path',{d:`M${lx-7/z} ${ly-6/z} L${lx+7/z} ${ly-6/z} L${lx} ${ly+7/z} Z`,fill:'#c397f5'}));
        lg.append(node('title',{},`Load @ ${b.bus}\nP ${num(b.pd)} MW · Q ${num(b.qd)} MVAr\nV ${num(b.vm,5)} pu ∠ ${num(b.va,3)}°`));svg.append(lg);
        if(detailed&&mode!=='compact')label(lx-12/z,ly-15/z,[`Load P ${num(b.pd,1)} MW`,`Q ${num(b.qd,1)} MVAr`,`${num(b.vm,4)} pu ∠ ${num(b.va,2)}°`],'#d7b8ff','end');
      }
    }
  });
  // Keep screen-sized labels from painting over one another. Reveal labels as
  // their space becomes available on zoom; full values always remain inspectable.
  const boxes=[];
  annotations.sort((a,b)=>a.priority-b.priority).forEach(a=>{
    const w=Math.max(...a.lines.map(s=>s.length))*6.1/z,h=(a.lines.length*13+3)/z,pad=4/z;
    let placed=null;
    for(const offset of [[0,0],[0,22],[0,-26],[36,0],[-36,0],[0,48],[0,-52]]){
      const shift=a.anchor==='middle'?-w/2:a.anchor==='end'?-w:0;
      let x=a.x+shift+offset[0]/z,y=a.y-10/z+offset[1]/z;
      x=Math.max(camera.x+pad,Math.min(camera.x+camera.w-w-pad,x));
      y=Math.max(camera.y+pad,Math.min(camera.y+camera.h-h-pad,y));
      const box={x,y,w,h};
      if(boxes.some(b=>x<b.x+b.w+pad&&x+w+pad>b.x&&y<b.y+b.h+pad&&y+h+pad>b.y))continue;
      // Keep annotations off visible bus symbols as well as other labels.
      if(ids.some(i=>{const [bx,by]=pos[i];return bx>x-pad&&bx<x+w+pad&&by>y-pad&&by<y+h+pad}))continue;
      placed=box;break;
    }
    if(!placed)return;
    boxes.push(placed);
    const g=node('g',{transform:`translate(${placed.x} ${placed.y+10/z}) scale(${1/z})`,'class':'diagram-label'});
    a.lines.forEach((line,j)=>g.append(node('text',{x:0,y:j*13,fill:a.color,'font-size':10.5},line)));
    svg.append(g);
  });
}
function setupMaps(){
  $('zoomIn').onclick=()=>changeZoom(1.5);$('zoomOut').onclick=()=>changeZoom(1/1.5);
  $('zoomReset').onclick=()=>{camera=NetworkCamera.reset();drawMaps()};
  $('zoomBus').onclick=()=>{if(!data)return;const [x,y]=mapPositions(ref()).pos[active],w=$('view').value==='local'?240:50;camera={x:x-w/2,y:y-w*.6/2,w,h:w*.6};drawMaps()};
  $('labels').onchange=drawMaps;
  $('expandMaps').onclick=()=>{const expanded=$('diagrams').classList.toggle('expanded');$('expandMaps').textContent=expanded?'Close expanded view':'Expand diagrams';};
  document.addEventListener('keydown',e=>{if(e.key==='Escape'){$('diagrams').classList.remove('expanded');$('expandMaps').textContent='Expand diagrams'}});
  for(const id of ['refMap','modelMap']){
    const svg=$(id);
    svg.addEventListener('wheel',e=>{if(!data)return;e.preventDefault();const delta=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?360:1);changeZoom(Math.exp(-delta*.002),mapPoint(svg,e))},{passive:false});
    svg.addEventListener('dblclick',e=>{e.preventDefault();const bus=e.target.closest('[data-kind="bus"]');if(bus){const [x,y]=mapPositions(ref()).pos[Number(bus.dataset.index)];changeZoom(1.8,{x,y})}else changeZoom(1.8,mapPoint(svg,e))});
    svg.addEventListener('pointerdown',e=>{if(e.button!==0||!data)return;const matrix=svg.getScreenCTM().inverse();drag={svg,pointer:e.pointerId,matrix,start:mapPoint(svg,e,matrix),client:[e.clientX,e.clientY],camera:{...camera},target:e.target.closest('[data-kind]'),moved:false};svg.setPointerCapture(e.pointerId)});
    svg.addEventListener('pointermove',e=>{
      if(!drag||drag.svg!==svg)return;
      if(Math.hypot(e.clientX-drag.client[0],e.clientY-drag.client[1])>4)drag.moved=true;
      if(drag.moved){const p=mapPoint(svg,e,drag.matrix);camera=NetworkCamera.pan(drag.camera,p.x-drag.start.x,p.y-drag.start.y);svg.classList.add('dragging');applyCamera()}
    });
    svg.addEventListener('pointerup',e=>{
      if(!drag||drag.svg!==svg)return;const d=drag;drag=null;svg.classList.remove('dragging');svg.releasePointerCapture(e.pointerId);
      if(d.moved){drawMaps();return;}
      if(d.target){const item={kind:d.target.dataset.kind,index:Number(d.target.dataset.index)};if(item.kind==='bus')selectBus(item.index);else{pinned=item;showInspection(pinned)}}
    });
    svg.addEventListener('pointercancel',()=>{drag=null;svg.classList.remove('dragging')});
    svg.addEventListener('pointerover',e=>{if(drag)return;const target=e.target.closest('[data-kind]');if(target)showInspection({kind:target.dataset.kind,index:Number(target.dataset.index)})});
    svg.addEventListener('pointerleave',()=>{if(!drag)showInspection(pinned)});
    svg.addEventListener('keydown',e=>{
      if(e.target.dataset.kind&&(e.key==='Enter'||e.key===' ')){e.preventDefault();pinned={kind:e.target.dataset.kind,index:Number(e.target.dataset.index)};if(pinned.kind==='bus')selectBus(pinned.index);else showInspection(pinned);return;}
      if(e.key==='+'||e.key==='='){e.preventDefault();changeZoom(1.5)}else if(e.key==='-'){e.preventDefault();changeZoom(1/1.5)}else if(e.key==='0'){e.preventDefault();camera=NetworkCamera.reset();drawMaps()}
    });
  }
}
