"""Preview saved-grid edits with Python. Add --save to create scenarios, or --save --run PF ACOPF GridSFM."""
import argparse
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

# BEGIN experiment settings
SERVER = "http://127.0.0.1:8000"
PARENT = 1
INPUT_SHA256 = None
EXPERIMENTS = [
    {"name": f"Area 1 active demand +{percent}%",
     "rules": [{"kind": "load", "field": "Pd (MW)", "area": 1,
                "operation": "percent", "value": percent}]}
    for percent in (5, 10)
]
# END experiment settings


def api(server, path, body=None):
    data = None if body is None else json.dumps(body, allow_nan=False).encode()
    req = Request(server.rstrip("/") + "/api/lab" + path, data=data,
                  headers={"Content-Type": "application/json"})
    try:
        with urlopen(req) as response:
            return json.load(response)
    except HTTPError as exc:
        raise SystemExit(f"{path}: {exc.read().decode()}") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=SERVER, help="Running workbench URL")
    parser.add_argument("--parent", type=int, default=PARENT, help="Parent scenario ID on this server")
    parser.add_argument("--save", action="store_true", help="Save each previewed scenario")
    parser.add_argument("--run", nargs="+", choices=["PF", "ACOPF", "GridSFM"])
    args = parser.parse_args()
    if args.run and not args.save:
        parser.error("--run requires --save")
    parent = next((s for s in api(args.url, "/scenarios") if s["id"] == args.parent), None)
    if not parent or (INPUT_SHA256 and parent["digest"] != INPUT_SHA256):
        raise SystemExit("Select the saved parent with the matching input hash.")
    print(f"Parent #{parent['id']} {parent['name']} · {parent['digest']}")
    for experiment in EXPERIMENTS:
        name = experiment["name"]
        plan = {k: v for k, v in experiment.items() if k != "name"}
        path = f"/scenarios/{args.parent}"
        preview = api(args.url, path + "/preview", plan)
        print(f"{name}: {len(preview['changes'])} fields, "
              f"{preview['demand']['pd']:.3f} MW / {preview['demand']['qd']:.3f} MVAr")
        if args.save:
            scenario = api(args.url, path + "/edit", experiment)
            print(f"Saved scenario #{scenario['id']}")
            for method in args.run or []:
                run = api(args.url, f"/scenarios/{scenario['id']}/run/{method}", {})
                print(f"{method} run #{run['id']}: {run['status']} · {run['details'].get('error', run['details'].get('stats'))}")


if __name__ == "__main__":
    main()
