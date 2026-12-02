"""Point the app at a temporary data directory before it is imported.

``DATA_DIR`` in ``backend/main.py`` is bound at import time from
``MYGRID_DATA_DIR``.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_DATA_DIR = Path(tempfile.mkdtemp(prefix="mygrid-data-"))
os.environ["MYGRID_DATA_DIR"] = str(_DATA_DIR)

_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "backend"
_TESTS = Path(__file__).resolve().parent
for _path in (_BACKEND, _TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import main


@pytest.fixture
def client():
    main.GRIDS.clear()
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    for path in _DATA_DIR.iterdir():
        if path.is_file():
            path.unlink()
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def nptel_bytes() -> bytes:
    from nptel_case import nptel_veragrid_bytes

    return nptel_veragrid_bytes()
