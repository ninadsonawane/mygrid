"""Read-only research snapshots, evaluated on their original MATPOWER equations."""
from pathlib import Path
from functools import lru_cache
import json
import os
import numpy as np

_data_root = Path(os.environ.get('MYGRID_DATA_DIR', Path(__file__).resolve().parents[1] / 'data'))
DATA = Path(os.environ.get('MYGRID_RESEARCH_DIR', _data_root / 'research'))

def datasets():
    try:
        return json.loads((DATA / 'index.json').read_text())
    except FileNotFoundError:
        return []

def _excess(value, lo, hi):
    return max(lo-value, value-hi, 0.)

def evaluate(c, s, labels):
    """No PF, clipping or substitution: flows are implied by the supplied phasors."""
    b=np.asarray(c['bus'],float);g=np.asarray(c['gen'],float);e=np.asarray(c['branch'],float)
    n=len(b);lookup={int(row[0]):i for i,row in enumerate(b)};base=float(c['baseMVA'])
    for key,length in [('vm',n),('va_deg',n),('pg_mw',len(g)),('qg_mvar',len(g))]:
        arr=np.asarray(s[key],float)
        if arr.shape!=(length,) or not np.isfinite(arr).all():raise ValueError(f'Invalid {key}')
    vm=np.asarray(s['vm']);va=np.asarray(s['va_deg']);pg=np.asarray(s['pg_mw']);qg=np.asarray(s['qg_mvar'])
    refidx=int(np.flatnonzero(b[:,1]==3)[0]);va=va-va[refidx]
    V=vm*np.exp(1j*np.deg2rad(va));out=np.zeros(n,complex);generation=np.zeros(n,complex)
    branches=[]
    for j,r in enumerate(e):
        f=lookup[int(r[0])];t=lookup[int(r[1])];z=complex(r[2],r[3]);tap=(r[8] or 1.)*np.exp(1j*np.deg2rad(r[9]))
        sf=st=0j
        if r[10]>0:
            y=1/z;bc=1j*r[4]/2
            sf=base*V[f]*np.conj((y+bc)/abs(tap)**2*V[f]-y/np.conj(tap)*V[t])
            st=base*V[t]*np.conj(-y/tap*V[f]+(y+bc)*V[t]);out[f]+=sf;out[t]+=st
        thermal=max(abs(sf),abs(st))-r[5] if r[5]>0 and r[10]>0 else 0.
        angle=va[f]-va[t];limited=not (r[11]==r[12]==0)
        angle_excess=max(r[11]-angle if r[11]>-360 else 0,angle-r[12] if r[12]<360 else 0,0) if limited and r[10]>0 else 0.
        branches.append(dict(row=j+1,f=f,t=t,from_bus=labels[f],to_bus=labels[t],r=r[2],x=r[3],z=abs(z),admittance=1/abs(z) if abs(z) else 0,charging=r[4],tap=r[8] or 1.,shift=r[9],active=bool(r[10]),rate=r[5] if r[5]>0 else None,pf=sf.real,qf=sf.imag,pt=st.real,qt=st.imag,thermal_excess=max(thermal,0),angle_excess=angle_excess,bad=bool(thermal>1e-3 or angle_excess>1e-3)))
    generators=[]
    for j,r in enumerate(g):
        i=lookup[int(r[0])];on=r[7]>0
        if on:generation[i]+=complex(pg[j],qg[j])
        pe=_excess(pg[j],r[9],r[8]) if on else abs(pg[j]);qe=_excess(qg[j],r[4],r[3]) if on else abs(qg[j])
        generators.append(dict(row=j+1,bus_index=i,bus=labels[i],active=bool(on),pg=float(pg[j]),qg=float(qg[j]),pmin=r[9],pmax=r[8],qmin=r[4],qmax=r[3],p_excess=pe,q_excess=qe,p_bad=pe>1e-3,q_bad=qe>1e-3,q_up=r[3]-qg[j],q_down=qg[j]-r[4]))
    shunt=(b[:,4]-1j*b[:,5])*vm**2
    residual=generation-(b[:,2]+1j*b[:,3])-out-shunt
    buses=[dict(index=i,bus=labels[i],type=int(r[1]),kv=r[9],vm=float(vm[i]),va=float(va[i]),vmin=r[12],vmax=r[11],pd=r[2],qd=r[3],pg=generation[i].real,qg=generation[i].imag,p_residual=residual[i].real,q_residual=residual[i].imag,outgoing_q=out[i].imag,shunt_q=shunt[i].imag,v_bad=_excess(vm[i],r[12],r[11])>1e-4) for i,r in enumerate(b)]
    stats=dict(max_p=float(abs(residual.real).max()),max_q=float(abs(residual.imag).max()),mean_q=float(abs(residual.imag).mean()),p_buses=int(sum(abs(residual.real)>1e-3)),q_buses=int(sum(abs(residual.imag)>1e-3)),pg_violations=sum(r['p_bad'] for r in generators),qg_violations=sum(r['q_bad'] for r in generators),v_violations=sum(r['v_bad'] for r in buses),branch_violations=sum(r['bad'] for r in branches))
    stats['feasible']=bool(stats['max_p']<=1e-3 and stats['max_q']<=1e-3 and not any(stats[k] for k in ['pg_violations','qg_violations','v_violations','branch_violations']))
    # Numpy comparison/sum scalars must not leak into the JSON API.
    return json.loads(json.dumps(dict(buses=buses,generators=generators,branches=branches,stats=stats),default=lambda x:x.item()))

@lru_cache(maxsize=4)
def snapshot(case_id):
    # IDs come from a local manifest, never a caller-controlled filesystem path.
    if case_id not in {x['id'] for x in datasets()}:raise KeyError(case_id)
    raw=json.loads((DATA / (case_id+'.json')).read_text())
    evaluated={k:evaluate(raw['case'],s,raw['labels']) for k,s in raw['states'].items()}
    reference=evaluated['ACOPF']
    if not reference['stats']['feasible']:raise ValueError('Saved ACOPF reference failed original-equation checks')
    return dict(id=case_id,title=raw['title'],note=raw['note'],positions=raw['positions'],hotspots=raw['hotspots'],models=evaluated,source=raw['source'],rated_branches=sum(r[5]>0 for r in raw['case']['branch']),baseMVA=raw['case']['baseMVA'])
