"""One-command setup and launcher for the local research workbench (Python 3.11)."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import venv

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
from lab_model import SOURCE, URL, checkpoint, verify

ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def command(*args):
    subprocess.run([str(PYTHON), *args], cwd=ROOT, check=True)


def setup():
    if sys.version_info[:2] != (3, 11):
        raise SystemExit("Use Python 3.11 to set up the workbench.")
    if not PYTHON.is_file():
        venv.EnvBuilder(with_pip=True).create(ENV)
    command("-m", "pip", "install", "--upgrade", "pip")
    package = f"gridsfm @ git+https://github.com/microsoft/GridSFM.git@{SOURCE}#subdirectory=model"
    command("-m", "pip", "install", "-r", "requirements.txt", package)
    target = checkpoint()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file():
        verify(target)
    else:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as file:
            temp = Path(file.name)
        try:
            with urllib.request.urlopen(URL, timeout=180) as source, temp.open("wb") as dest:
                shutil.copyfileobj(source, dest)
            verify(temp)
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    print("Setup complete. Start the workbench with the run command.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "run", "test"])
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    os.environ.setdefault("NUMBA_CACHE_DIR", str(Path(tempfile.gettempdir()) / "mygrid-numba"))
    if args.action == "setup":
        setup()
    elif not PYTHON.is_file():
        parser.exit(1, "Run the setup command first.\n")
    elif args.action == "test":
        command("-m", "pip", "install", "pytest", "httpx")
        if os.getenv("MYGRID_BROWSER_TEST") == "1":
            command("-m", "pip", "install", "playwright")
            command("-m", "playwright", "install", "chromium")
        os.environ["MYGRID_TEST_INFERENCE"] = "1"
        command("-m", "pytest", "-q")
    else:
        print(f"Open http://127.0.0.1:{args.port}/lab", flush=True)
        command("-m", "uvicorn", "main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", str(args.port))


if __name__ == "__main__":
    main()
