"""HTTP coverage for the mygrid FastAPI app. No application logic changes."""
from __future__ import annotations

import math
import os
from pathlib import Path

import main
import pytest

# Layouts the UI offers, plus ``shell``, which ``grid_layout`` also implements.
LAYOUTS = ("spring", "power_system", "circular", "kamada", "spectral", "shell")

# Per-unit band for a converged Newton-Raphson solution of this case.
# The slack setpoint is 1.05; the other two buses land just under 1.0.
SANE_VMIN = 0.90
SANE_VMAX = 1.15

ACOPF_KEYS = (
    "voltage",
    "loading",
    "generator_power",
    "generator_reactive_power",
    "generator_names",
    "bus_shadow_prices",
    "bus_names",
    "converged",
    "error",
)


def upload(client, payload: bytes, filename: str = "NPTEL_3Bus_NR.veragrid") -> dict:
    response = client.post(
        "/api/grids/upload",
        files={"file": (filename, payload, "application/octet-stream")},
    )
    assert response.status_code == 200, response.text
    return response.json()


def voltage_magnitudes(results: dict) -> dict[str, float]:
    voltage = results["voltage"]
    mags = [
        math.hypot(real, imag)
        for real, imag in zip(voltage["real"], voltage["imag"], strict=True)
    ]
    return dict(zip(results["bus_names"], mags, strict=True))


def test_index_serves_frontend(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "<html" in response.text.lower()
    assert "mygrid" in response.text


def test_data_dir_is_temporary(client, nptel_bytes):
    repo_data = Path(__file__).resolve().parents[1] / "data"
    assert Path(main.DATA_DIR).resolve() != repo_data.resolve()
    assert os.environ["MYGRID_DATA_DIR"] == str(main.DATA_DIR)

    body = upload(client, nptel_bytes)
    saved = Path(body["saved_path"])
    assert saved.is_file()
    assert saved.parent.resolve() == Path(main.DATA_DIR).resolve()
    assert saved.name == "NPTEL_3Bus_NR.veragrid"
    assert saved.stat().st_size < 1_000_000


def test_upload_list_and_summary(client, nptel_bytes):
    assert client.get("/api/grids").json() == {"grids": []}

    body = upload(client, nptel_bytes)
    assert body["name"] == "NPTEL_3Bus_NR"
    summary = body["summary"]
    assert summary["n_buses"] == 3
    assert summary["n_lines"] == 3
    assert summary["n_loads"] == 2
    assert summary["n_generators"] == 2
    assert summary["Sbase_MVA"] == 100

    listed = client.get("/api/grids")
    assert listed.status_code == 200
    assert listed.json()["grids"] == ["NPTEL_3Bus_NR"]

    fetched = client.get("/api/grids/NPTEL_3Bus_NR")
    assert fetched.status_code == 200
    payload = fetched.json()
    assert payload["name"] == "NPTEL_3Bus_NR"
    assert payload["summary"]["n_buses"] == 3
    assert {bus["name"] for bus in payload["summary"]["buses"]} == {"Bus 0", "Bus 1", "Bus 2"}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_layout_options(client, nptel_bytes, layout):
    name = upload(client, nptel_bytes)["name"]
    response = client.get(f"/api/grids/{name}/layout", params={"layout": layout})
    assert response.status_code == 200, response.text
    lay = response.json()["layout"]
    assert set(lay["bus_names"]) == {"Bus 0", "Bus 1", "Bus 2"}
    assert set(lay["positions"]) == set(lay["bus_names"])
    for xy in lay["positions"].values():
        assert len(xy) == 2
        assert all(isinstance(value, (int, float)) and math.isfinite(value) for value in xy)
    assert len(lay["edges"]) == 3
    assert lay["Sbase"] == 100


def test_layout_defaults_to_spring(client, nptel_bytes):
    name = upload(client, nptel_bytes)["name"]
    default = client.get(f"/api/grids/{name}/layout")
    spring = client.get(f"/api/grids/{name}/layout", params={"layout": "spring"})
    assert default.status_code == 200
    assert spring.status_code == 200
    assert default.json()["layout"]["positions"] == spring.json()["layout"]["positions"]


def test_power_flow_converges_on_nptel_3bus(client, nptel_bytes):
    name = upload(client, nptel_bytes)["name"]
    response = client.post(
        "/api/simulate",
        json={
            "grid": name,
            "simulation": "power_flow",
            "max_iter": 20,
            "tolerance": 1e-6,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["grid"] == name
    assert body["simulation"] == "power_flow"

    results = body["results"]
    mags = voltage_magnitudes(results)
    assert set(mags) == {"Bus 0", "Bus 1", "Bus 2"}
    for bus, mag in mags.items():
        assert SANE_VMIN <= mag <= SANE_VMAX, (bus, mag)
    # Slack voltage stays on its setpoint when Newton-Raphson has converged.
    assert mags["Bus 0"] == pytest.approx(1.05, abs=1e-3)

    scheduled = dict(zip(results["gen_names"], results["gen_p"], strict=True))
    assert scheduled["gen@Bus 1"] == pytest.approx(50.0, abs=1.0)


def test_ac_opf_returns_well_formed_result(client, nptel_bytes):
    name = upload(client, nptel_bytes)["name"]
    response = client.post(
        "/api/simulate",
        json={"grid": name, "simulation": "ac_opf"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["grid"] == name
    assert body["simulation"] == "ac_opf"

    results = body["results"]
    for key in ACOPF_KEYS:
        assert key in results, key
    assert isinstance(results["converged"], bool)
    assert isinstance(results["error"], (int, float)) and math.isfinite(results["error"])
    assert len(results["generator_names"]) == 2
    assert len(results["generator_power"]) == 2
    assert len(results["generator_reactive_power"]) == 2
    assert len(results["bus_shadow_prices"]) == 3
    assert len(results["voltage"]["real"]) == 3
    assert len(results["voltage"]["imag"]) == 3
    assert isinstance(results["loading"], list)


def test_delete_removes_grid_and_file(client, nptel_bytes):
    body = upload(client, nptel_bytes)
    name = body["name"]
    saved = Path(body["saved_path"])
    assert saved.is_file()

    response = client.delete(f"/api/grids/{name}")
    assert response.status_code == 200
    assert response.json() == {"deleted": name}
    assert client.get(f"/api/grids/{name}").status_code == 404
    assert client.get("/api/grids").json()["grids"] == []
    assert not saved.exists()


def test_unsupported_upload_is_415(client):
    response = client.post(
        "/api/grids/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert response.status_code == 415


def test_corrupt_grid_is_400(client):
    # .json is an accepted extension. Malformed JSON is rejected by the engine.
    # A non-zip .veragrid is not: open_file turns it into an empty circuit.
    response = client.post(
        "/api/grids/upload",
        files={"file": ("broken.json", b"{not json", "application/json")},
    )
    assert response.status_code == 400
    assert "Failed to open grid file" in response.json()["detail"]


def test_missing_upload_file_is_422(client):
    assert client.post("/api/grids/upload").status_code == 422


def test_unknown_grid_is_404(client):
    assert client.get("/api/grids/missing").status_code == 404
    assert client.get("/api/grids/missing/layout").status_code == 404
    response = client.post(
        "/api/simulate",
        json={"grid": "missing", "simulation": "power_flow"},
    )
    assert response.status_code == 404


def test_unknown_simulation_is_400(client, nptel_bytes):
    name = upload(client, nptel_bytes)["name"]
    response = client.post(
        "/api/simulate",
        json={"grid": name, "simulation": "short_circuit"},
    )
    assert response.status_code == 400


def test_simulate_bad_body_is_422(client):
    assert client.post("/api/simulate", json={}).status_code == 422
    assert client.post("/api/simulate", json={"grid": "x"}).status_code == 422
    response = client.post(
        "/api/simulate",
        json={"grid": "x", "simulation": "power_flow", "max_iter": "many"},
    )
    assert response.status_code == 422
