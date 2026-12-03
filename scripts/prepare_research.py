"""Feed saved research states into mygrid; also export exact engine-loadable grids.

Run in the mygrid Python environment. No inference, training or numerical repair.
Optional --prediction CASE MODEL STATE_JSON adds a user's own raw state, after
shape/finite checks and original-equation evaluation. Existing snapshots remain
the sole source of the archived report results.
"""
from pathlib import Path
import argparse
import hashlib
import json
import sys
import numpy as np
import networkx as nx
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from research import DATA, evaluate
DEFAULT_STUDY = ROOT.parent / 'GridSFM-study'
def read(p):return json.loads(p.read_text())
def save(p,obj):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj,allow_nan=False,indent=1)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def writecase(c,p,name):
    text=[f'function mpc = {name}',"mpc.version = '2';",f"mpc.baseMVA = {c['baseMVA']};"]
    for key in ['bus','gen','branch','gencost']:
        text.append(f'mpc.{key} = [')
        text.extend(' '.join(format(float(v),'.17g') for v in row)+';' for row in c[key]);text.append('];')
    p.write_text('\n'.join(text)+'\n')
def build(study):
    old=study/'results/inference/2026-10-21-base-cases'
    frozen=study/'studies/2026-11-08-case300x2-reactive-diagnosis/results/baseline'
    specs=[('case300','MATPOWER case300',old/'case300-input.json',{'ACOPF':old/'case300-reference.json','V1 frozen':old/'case300-prediction.json'},'Single-copy baseline: archived ACOPF and frozen V1 from 21 October. V2/GENCO snapshots are not attached to this case.'),('case300x2','case300 x 2 · two parallel ties',frozen/'input.json',{'ACOPF':frozen/'ac-native.json','V1 frozen':frozen/'microsoft-v1.1-native.json','V2 frozen':frozen/'newer-base-v2-native.json','GENCO frozen':frozen/'genco-native.json'},'Exact frozen outputs underlying Eval-report; no fine-tuning, PF completion or projection. All branch flows are recomputed from each supplied voltage state.')]
    required = [p for _, _, case, states, _ in specs for p in [case, *states.values()]]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise SystemExit('Archived study files are missing. Restore the research data bundle or supply the study workspace with --study-root. Missing files:\n' + '\n'.join(missing))
    DATA.mkdir(parents=True,exist_ok=True)
    index=[];audit=[]
    import VeraGridEngine.api as vg
    for key,title,path,statepaths,note in specs:
        c=read(path);labels=[v.replace(':bus:',':') for v in c['bus_ids']] if 'bus_ids' in c else [str(int(b[0])) for b in c['bus']]
        states={k:read(v) for k,v in statepaths.items()};lookup={int(b[0]):i for i,b in enumerate(c['bus'])}
        graph=nx.Graph();graph.add_nodes_from(range(len(labels)))
        graph.add_edges_from((lookup[int(r[0])],lookup[int(r[1])]) for r in c['branch'] if r[10]>0)
        pos=nx.spring_layout(graph,seed=7,iterations=150)
        positions=[[float(pos[i][0]),float(pos[i][1])] for i in range(len(labels))]
        hot=[dict(bus=x,model=m,branch=b) for x,m,b in [('B:9001','V1 frozen',412),('A:238','V1 frozen',321),('A:137','V2 frozen',217),('A:231','GENCO frozen',317)]] if key=='case300x2' else []
        source=dict(input_path=str(path),input_sha256=sha(path),states={name:dict(path=str(p),sha256=sha(p)) for name,p in statepaths.items()})
        raw=dict(title=title,note=note,case=c,labels=labels,states=states,positions=positions,hotspots=hot,source=source)
        evaluated={m:evaluate(c,s,labels) for m,s in states.items()}
        assert evaluated['ACOPF']['stats']['feasible']
        if key=='case300x2':
            assert len(c['bus'])==600 and len(c['gen'])==138 and len(c['branch'])==824
            assert c['branch'][-1]==c['branch'][-2] and sum(r[5]>0 for r in c['branch'])==2
            assert abs(evaluated['V1 frozen']['stats']['max_q']-9376.44905210888)<1e-6
            assert abs(evaluated['V2 frozen']['stats']['max_q']-9231.461)<.02
            assert evaluated['GENCO frozen']['stats']['qg_violations']==56
        save(DATA/(key+'.json'),raw)
        name='Research_'+key;mp=DATA/(name+'.m');writecase(c,mp,name)
        circuit=vg.open_file(str(mp));circuit.name=title
        assert len(circuit.buses)==len(c['bus']) and len(circuit.get_generators())==len(c['gen'])
        for i,b in enumerate(circuit.buses):b.name=labels[i]
        for j,g in enumerate(circuit.get_generators()):g.name=f'G{j+1} @ {g.bus.name}';g.code=str(j+1)
        branches=circuit.get_lines()+circuit.get_transformers2w()
        assert len(branches)==len(c['branch'])
        # Importer identifies branches by original MATPOWER endpoint IDs plus a
        # parallel-circuit suffix. Match by endpoints/R/X, preserving all rows.
        remaining=list(range(len(c['branch'])))
        for br in branches:
            cand=[j for j in remaining if int(c['branch'][j][0])==int(br.bus_from.code) and int(c['branch'][j][1])==int(br.bus_to.code) and abs(c['branch'][j][2]-br.R)<1e-12 and abs(c['branch'][j][3]-br.X)<1e-12]
            assert cand,br.code
            j=cand[0];remaining.remove(j);r=c['branch'][j]
            assert abs(br.B-r[4])<1e-12
            if hasattr(br,'tap_module'):assert abs(br.tap_module-(r[8] or 1))<1e-12
            assert bool(br.monitor_loading)==bool(r[5]>0)
            br.name=f'#{j+1} {br.bus_from.name} - {br.bus_to.name}';br.code=str(j+1)
        assert not remaining
        target=DATA.parent/(name+'.veragrid');vg.FileSave(circuit,file_name=str(target)).save()
        index.append(dict(id=key,title=title,grid=name,buses=len(c['bus']),generators=len(c['gen']),branches=len(c['branch']),models=list(states)))
        audit.append(dict(id=key,source=source,engine_file=str(target),engine_sha256=sha(target),stats={m:r['stats'] for m,r in evaluated.items()},branch_mapping_verified=True))
    save(DATA/'index.json',index);save(DATA/'audit.json',audit)
    print(json.dumps(index,indent=2))
def feed(case,model,path):
    if case not in {r['id'] for r in read(DATA/'index.json')}:raise ValueError('Unknown case')
    if model=='ACOPF':raise ValueError('Reference replacement is not allowed')
    f=DATA/(case+'.json');raw=read(f);s=read(Path(path));evaluate(raw['case'],s,raw['labels'])
    raw['states'][model]=s;raw['source']['states'][model]=dict(path=str(Path(path).resolve()),sha256=sha(Path(path)))
    save(f,raw);idx=read(DATA/'index.json')
    for r in idx:
        if r['id']==case:r['models']=list(raw['states'])
    save(DATA/'index.json',idx)
    print('Prediction imported; restart mygrid to refresh its snapshot cache.')
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--study-root', type=Path, default=DEFAULT_STUDY)
    ap.add_argument('--prediction',nargs=3,metavar=('CASE','MODEL','STATE_JSON'))
    args=ap.parse_args()
    if args.prediction:feed(*args.prediction)
    else:build(args.study_root.expanduser().resolve())
