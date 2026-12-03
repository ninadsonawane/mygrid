import os
import sys
import pytest

from lab_case import demo
from gridsfm_convert import canonical_hash
from lab_solve import write_matpower


def test_scoped_preview_save_and_python_export(client, monkeypatch):
    parent = client.post("/api/lab/demo").json()
    path = f"/api/lab/scenarios/{parent['id']}"
    rules = [
        dict(kind="load", field="Pd (MW)", operation="percent", value=10, area=1),
        dict(kind="load", field="Qd (MVAr)", operation="percent", value=-5, buses=["A:138", "b:138"]),
        dict(kind="bus", field="Vmax (pu)", operation="set", value=1.03, buses=["A:138"]),
        dict(kind="gen", field="Pmax (MW)", operation="percent", value=-10, buses=["A:8"]),
        dict(kind="branch", field="Rate A (MVA)", operation="set", value=540, buses=["A:231","B:231"]),
    ]
    plan = dict(rules=rules, changes=[dict(kind="load", field="Pd (MW)", value=900, equipment="A:bus:138")])
    preview = client.post(path+"/preview", json=plan)
    preview.raise_for_status()
    result = preview.json()
    assert result["history"][-2]["matched"] == 2
    assert len(client.get("/api/lab/scenarios").json()) == 1
    case = demo()
    edited = client.post(path+"/edit", json=dict(**plan, name="Scoped limits")).json()
    updated = client.get(f"/api/lab/scenarios/{edited['id']}/input").json()
    for key, before, after in zip(case["bus_ids"],case["bus"],updated["bus"]):
        pd = before[2] * (1.1 if before[6] == 1 else 1)
        assert after[2] == pytest.approx(900 if key == "A:bus:138" else pd)
        assert after[3] == pytest.approx(before[3] * (.95 if key in ("A:bus:138","B:bus:138") else 1))
        assert after[11] == (1.03 if key == "A:bus:138" else before[11])
    assert updated["branch"][-1][5] == updated["branch"][-2][5] == 540
    assert updated["gen"][0][8] == pytest.approx(case["gen"][0][8]*.9)
    assert result["demand"] == edited["demand"] and result["history"] == edited["history"]
    assert client.get(path+"/input").json() == case
    name = 'A "quoted" study'
    script = client.post(path+"/script", json=dict(name=name, **plan)).text
    module = {"__name__": "exported_experiment"}
    exec(compile(script, "experiment.py", "exec"), module)
    assert module["INPUT_SHA256"] == parent["digest"] and module["EXPERIMENTS"] == [dict(name=name, **plan)]
    def local_api(server, suffix, body=None):
        route = "/api/lab"+suffix
        r = client.get(route) if body is None else client.post(route,json=body)
        r.raise_for_status()
        return r.json()
    module["api"] = local_api
    monkeypatch.setattr(sys, "argv", ["experiment.py"])
    module["main"]()
    assert len(client.get("/api/lab/scenarios").json()) == 2
    monkeypatch.setattr(sys, "argv", ["experiment.py", "--save"])
    module["main"]()
    assert client.get("/api/lab/scenarios").json()[-1]["digest"] == edited["digest"]


@pytest.mark.parametrize("overrides", [
    {"area": 999}, {"buses":["A:1","A:missing"]}, {"buses":[]}, {"value":-101}, {"area_typo":1},
    {"kind":"bus","field":"Vmin (pu)","operation":"set","value":2},
])
def test_invalid_group_cannot_create_scenario(client, overrides):
    path = f"/api/lab/scenarios/{client.post('/api/lab/demo').json()['id']}"
    rule = dict(kind="load", field="Pd (MW)", operation="percent", value=10)
    rule.update(overrides)
    assert client.post(path+"/preview", json={"rules":[rule]}).status_code == 422
    assert client.post(path+"/edit", json={"rules":[rule],"name":"Invalid"}).status_code == 422
    assert len(client.get("/api/lab/scenarios").json()) == 1


def test_equipment_edits_and_duplicate_import(client):
    base = client.post("/api/lab/demo").json()
    sid = base["id"]
    r = client.get(f"/api/lab/scenarios/{sid}/input")
    assert client.post("/api/lab/import", files={"file": ("duplicate.json", r.content)}).json()["id"] == sid
    changes = [
        dict(kind="cost", equipment="A:gen:1", field="c1", value=77),
        dict(kind="gen", equipment="A:gen:1", field="Pmax (MW)", value=123),
        dict(kind="bus", equipment="A:bus:1", field="Vm initial (pu)", value=1.01),
        dict(kind="branch", equipment=demo()["branch_ids"][-1], field="Rate A (MVA)", value=550),
    ]
    response = client.post(f"/api/lab/scenarios/{sid}/edit", json=dict(name="limits", changes=changes))
    response.raise_for_status()
    edited = response.json()
    assert edited["parent"] == sid and len(edited["history"]) == 4
    c = client.get(f"/api/lab/scenarios/{edited['id']}/input").json()
    assert (c["gencost"][0][5], c["gen"][0][8], c["bus"][0][7], c["branch"][-1][5]) == (77,123,1.01,550)
    changes[1]["value"] = -100000
    assert client.post(f"/api/lab/scenarios/{sid}/edit", json=dict(name="bad", changes=changes)).status_code == 422
    assert len(client.get("/api/lab/scenarios").json()) == 2


def test_matpower_import_preserves_rows(client, tmp_path):
    case = demo()
    case["bus"][0][2] *= 1.1
    path = tmp_path / "scenario.m"
    write_matpower(case, path)
    result = client.post("/api/lab/import", files={"file": ("case.m", path.read_bytes())})
    result.raise_for_status()
    imported = client.get(f"/api/lab/scenarios/{result.json()['id']}/input").json()
    for key in ("branch","bus","gen","gencost","bus_ids","gen_ids","branch_ids"):
        assert imported[key] == case[key]
    malformed = path.read_bytes() + b"mpc.extra = 1;"
    assert client.post("/api/lab/import", files={"file": ("case.m",malformed)}).status_code == 422


def test_pf_uses_edited_generator_voltage_control(client):
    base = client.post("/api/lab/demo").json()
    change = dict(kind="gen", equipment="A:gen:1", field="Vset (pu)", value=1.025)
    edited = client.post(f"/api/lab/scenarios/{base['id']}/edit",
                         json=dict(name="G1 setpoint", changes=[change])).json()
    run = client.post(f"/api/lab/scenarios/{edited['id']}/run/PF").json()
    assert run["status"] == "saved" and run["details"]["converged"]
    bus = demo()["bus_ids"].index("A:bus:8")
    assert run["state"]["vm"][bus] == pytest.approx(1.025, abs=1e-6)


@pytest.mark.skipif(os.getenv("MYGRID_TEST_INFERENCE") != "1", reason="Requires installed GridSFM checkpoint")
def test_six_real_runs(client):
    base = client.post("/api/lab/demo").json()
    sid = base["id"]
    edited = client.post(f"/api/lab/scenarios/{sid}/edit", json=dict(name="+10%", load_factor=1.1)).json()
    modified = client.get(f"/api/lab/scenarios/{edited['id']}/input").json()
    for old,new in zip(demo()["bus"], modified["bus"], strict=True):
        assert new[2:4] == pytest.approx([old[2]*1.1, old[3]*1.1])
    assert client.get(f"/api/lab/scenarios/{sid}/input").json() == demo()
    runs = []
    for scenario in (base, edited):
        for method in ("PF", "ACOPF", "GridSFM"):
            r = client.post(f"/api/lab/scenarios/{scenario['id']}/run/{method}").json()
            assert r["status"] == "saved", r["details"]
            assert len(r["state"]["vm"]) == 600 and len(r["state"]["pg_mw"]) == 138
            assert r["details"]["input_sha256"] == scenario["digest"]
            runs.append(r)
    assert runs[1]["details"]["converged"] and runs[1]["details"]["stats"]["feasible"]
    assert runs[2]["details"]["stats"]["max_q"] == pytest.approx(9376.45, rel=.001)
    assert runs[2]["details"]["graph_sha256"] != runs[5]["details"]["graph_sha256"]
    for r in (runs[2], runs[5]):
        graph = client.get(f"/api/lab/runs/{r['id']}/graph").json()
        assert canonical_hash(graph) == r["details"]["graph_sha256"]
        assert "solution" not in graph
    assert runs[2]["state"]["pg_mw"] != runs[5]["state"]["pg_mw"]
    for a, b in [(0, 4), (2, 5), (4, 5)]:
        comparison = client.get("/api/lab/compare", params=dict(left=runs[a]["id"], right=runs[b]["id"])).json()
        l,r = comparison["models"].values()
        assert len(l["branches"]) == len(r["branches"]) == 824
        assert l["branches"][-1]["equipment"] == r["branches"][-1]["equipment"]
        if a < 3:
            assert r["buses"][0]["pd"] == pytest.approx(1.1*l["buses"][0]["pd"])
