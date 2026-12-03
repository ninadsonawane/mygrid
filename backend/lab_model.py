"""Frozen GridSFM worker and distribution pins. Heavy dependencies load only in the worker."""
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "1ca775fd436d7ce013a1c0ab946e61ac7ef59ad6"
REVISION = "1b41299b80252adf1869d5c3b479a4a402c52591"
SHA256 = "f8a4396122e603e8303afdebe3b093819c0f64dac0878394aed0bd63205fd831"
FILENAME = "gridsfm_open_v1.1.pt"
URL = f"https://huggingface.co/microsoft/GridSFM_Open/resolve/{REVISION}/{FILENAME}"


def checkpoint():
    return Path(os.environ.get("MYGRID_CHECKPOINT", ROOT / "data" / "models" / FILENAME))


def verify(path):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != SHA256:
        raise ValueError("GridSFM v1.1 checkpoint failed SHA-256 verification")


def predict(path):
    import gridsfm
    import torch

    weights = checkpoint()
    verify(weights)
    torch.manual_seed(0)
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    graph = json.loads(path.read_text())
    meta = graph["metadata"]
    if meta["dropped_bus_rows"]:
        raise ValueError("This workbench requires all buses in service")
    model = gridsfm.load_model(weights, device="cpu")
    model.eval()
    start = time.perf_counter()
    with torch.inference_mode():
        out = gridsfm.predict(model, path)
    base = graph["grid"]["context"][0][0][0]
    state = dict(vm=out["V"].tolist(), va_deg=list(map(math.degrees, out["theta"].tolist())))
    for key, field in [("Pg", "pg_mw"), ("Qg", "qg_mvar")]:
        state[field] = [0.] * (len(meta["gen_ids"]) + len(meta["dropped_gen_rows"]))
        for row, value in zip(meta["gen_source_rows"], out[key].tolist(), strict=True):
            state[field][row] = value * base
    return dict(state=state, engine="Microsoft GridSFM Open v1.1", checkpoint_sha256=SHA256,
                torch=str(torch.__version__), gridsfm=str(gridsfm.__version__), seed=0, device="cpu",
                inference_seconds=time.perf_counter()-start)


if __name__ == "__main__":
    result = predict(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(result, allow_nan=False))
