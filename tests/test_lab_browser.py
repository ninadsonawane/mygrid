"""Exercise the ordinary browser workflow against an isolated server and real engines."""
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.getenv("MYGRID_BROWSER_TEST") != "1", reason="Optional Chromium acceptance test")


def test_workbench_browser(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    root = Path(__file__).resolve().parents[1]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--app-dir", "backend",
                               "--port", str(port)], cwd=root, env={**os.environ, "MYGRID_DATA_DIR": str(tmp_path)})
    try:
        for _ in range(150):
            try:
                with urllib.request.urlopen(base + "/api/lab/fields", timeout=1):
                    break
            except OSError:
                if server.poll() is not None:
                    pytest.fail("Workbench server exited")
                time.sleep(.5)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(base + "/lab")
            page.locator("#demo").click()
            expect(page.locator("#metrics")).to_contain_text("47,051.7")
            page.get_by_role("button", name="Run ACOPF", exact=True).click()
            expect(page.locator("#progress")).to_contain_text("Saved #1", timeout=240000)
            page.locator("#search").fill("tie:2")
            page.locator("#matches button").click()
            expect(page.get_by_label("Rate A (MVA)", exact=True)).to_have_value("600")
            page.locator("#ruleScope").select_option("buses")
            page.locator("#ruleBuses").fill("A:138")
            page.locator("#ruleField").select_option("Qd (MVAr)")
            page.get_by_role("button", name="Add group edit").click()
            expect(page.locator("#diffCount")).to_contain_text("1 changed field")
            page.locator("#diffCount").click()
            expect(page.locator("#diff tbody tr")).to_have_count(1)
            expect(page.locator("#diff")).to_contain_text("A:bus:138")
            expect(page.locator("#diff")).to_contain_text("Qd")
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            page.set_viewport_size({"width": 1280, "height": 800})
            page.get_by_role("button", name="Remove A:138").click()
            expect(page.locator("#save")).to_be_disabled()
            page.locator("#ten").click()
            expect(page.locator("#preview")).to_contain_text("51,756.87")
            page.locator("#save").click()
            expect(page.locator("#metrics")).to_contain_text("51,756.87")
            page.get_by_role("button", name="Run GridSFM", exact=True).click()
            expect(page.locator("#progress")).to_contain_text("Saved #2", timeout=240000)
            held = []
            page.route("**/api/lab/scenarios/1/input", lambda route: held.append(route))
            with page.expect_request("**/api/lab/scenarios/1/input"):
                page.locator("#scenario").select_option("1")
            expect(page.locator("#editor")).to_be_hidden()
            held[0].continue_()
            expect(page.locator("#metrics")).to_contain_text("47,051.7")
            expect(page.locator("#editor")).to_be_visible()
            page.unroute("**/api/lab/scenarios/1/input")
            page.get_by_role("link", name="Compare any two").click()
            expect(page.locator("#results")).to_be_visible(timeout=60000)
            expect(page.locator("#refTitle")).to_contain_text("ACOPF")
            expect(page.locator("#modelTitle")).to_contain_text("GridSFM")
            page.locator("#busSearch").fill("A:")
            page.locator("#busOrder").select_option("extremes")
            page.locator("#busMetric").select_option("pd")
            page.locator("#busSide").select_option("delta")
            expect(page.locator("#busCount")).to_contain_text("300 of 300")
            expect(page.locator("#busTable tbody tr")).to_have_count(2)
            expect(page.locator("#busTable tbody tr").last).to_contain_text("A:138")
            page.locator("#busOrder").select_option("high")
            expect(page.locator("#busTable tbody tr")).to_have_count(8)
            expect(page.locator("#busTable tbody tr").first).to_contain_text("A:138")
            page.locator("#genOrder").select_option("low")
            page.locator("#genMetric").select_option("p_down")
            expect(page.locator("#genTable tbody tr")).to_have_count(8)
            page.locator("#lineOrder").select_option("extremes")
            page.locator("#lineMetric").select_option("rate")
            expect(page.locator("#lineCount")).to_contain_text("2 of 824")
            expect(page.locator("#lineTable tbody tr")).to_have_count(1)
            expect(page.locator("#lineTable")).to_contain_text("2 tied")
            for prefix in ("bus", "gen", "line"):
                page.locator("#"+prefix+"Order").select_option("search")
            page.locator("#quantity").select_option("pd")
            expect(page.locator("#largest button").first).to_contain_text("138")
            page.locator("#busSearch").fill("A:138")
            row = page.locator("#busTable tbody tr")
            expect(row).to_have_count(1)
            expect(row).to_contain_text("1,019.200")
            expect(row).to_contain_text("1,121.120")
            page.locator("#genSearch").fill("G1")
            expect(page.locator("#genTable tbody tr")).to_have_count(1)
            page.locator("#lineSearch").fill("tie:2")
            page.locator("#lineTable button").click()
            expect(page.locator("#refInspect")).to_contain_text("Branch #824")
            page.reload()
            expect(page.locator("#refTitle")).to_contain_text("#1", timeout=60000)
            assert errors == []
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=30)
