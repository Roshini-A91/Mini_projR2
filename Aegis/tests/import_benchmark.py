"""Run against a temporary server using the bundled CSVs, a fresh browser and real UI clicks."""

import logging
import os
import sys
import tempfile
import threading
from pathlib import Path
from time import perf_counter

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app


def run(url):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("AEGIS_CHROMIUM") or None)
        page = browser.new_page(viewport={"width": 1440, "height": 990})
        page.set_default_timeout(14000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto(url + "/#import")
        page.wait_for_selector("#file")

        def measure(path, expected, save=False):
            page.locator("#persist").set_checked(save)
            start = perf_counter()
            page.set_input_files("#file", path)
            page.wait_for_selector("#score:enabled")
            preview = perf_counter() - start
            page.click("#score")
            page.wait_for_selector("#export")
            page.evaluate(
                "() => new Promise(resolve => requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))"
            )
            elapsed = perf_counter() - start
            count = page.locator("#results .kpi strong").all_text_contents()
            assert int(count[0].replace(",", "")) == expected, count
            assert int(count[1].replace(",", "")) == expected, count
            assert len(page.locator("[data-read]").all()) == min(12, expected)
            print(
                f"{expected} rows | save {save} | preview {preview:.3f} s | complete risk results {elapsed:.3f} s",
                flush=True,
            )
            print(" ", page.locator("#count").text_content(), flush=True)
            return elapsed

        try:
            for name, n, save in [
                ("demo_fleet.csv", 1152, False),
                ("maintenance_data.csv", 24000, False),
                ("maintenance_data.csv", 24000, True),
            ]:
                measure(ROOT / "data" / name, n, save)
                page.locator("#detailCount").filter(has_text="12 of").wait_for()
            page.click('[data-sort="probability"]')
            page.click('[data-sort="probability"]')
            page.click("#next")
            page.click("#prev")
            page.select_option("#filter", "critical")
            with page.expect_download() as download:
                page.click("#export")
            assert "details_status" in download.value.path().read_text().splitlines()[0]
            page.locator("[data-read]").first.click()
            page.wait_for_selector("#method")
            page.click('[data-view="import"]')
            page.wait_for_selector("#export")
            assert page.locator("#filter").input_value() == "critical"
            page.uncheck("#persist")
            page.fill(
                "#paste",
                "Type,Air temperature [K],Process temperature [K],RPM,Torque [Nm],Tool wear [min]\nL,300,310,1000,22,5\nL,300,310,1000,bad,5",
            )
            page.click("#score")
            page.locator("#detailCount").filter(has_text="1 of 1").wait_for()
            assert "torque" in page.locator("#results").inner_text()
            page.select_option("#filter", "invalid")
            assert page.locator("#results tbody tr").count() == 1
            assert not errors, errors
            print(
                "Filtering, export, details, row analysis, return navigation and invalid-row checks passed."
            )
        except Exception:
            print("Console:", errors, "\nPage:", page.locator("body").inner_text()[:1250])
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(Path(tmp) / "test.db", seed=False)
        server = make_server("127.0.0.1", 0, app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            run(f"http://127.0.0.1:{server.server_port}")
        finally:
            server.shutdown()
