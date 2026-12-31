"""Optional Playwright acceptance suite. Uses an isolated local database and model copy."""

import logging
import os
import shutil
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import DATA, MODELS, NAME, create_app


def smoke(api):
    def hit(endpoint, code=200, method="GET", **kw):
        response = api.fetch("/api/" + endpoint, method=method, **kw)
        assert response.status == code, (endpoint, response.status, response.text()[:180])
        print(method, endpoint, response.status)
        return response

    hit("health")
    data = hit("model-info").json()
    hit("evaluation")
    hit("paper")
    hit("columns", method="POST", data={"columns": ["Type", "RPM"]})
    hit("template.csv")
    row = dict(data["samples"]["high"], machine_id="TEMP-01")
    hit("predict", method="POST", data=row)
    hit("explain", method="POST", data=row)
    hit("batch-predict?save=1&source=upload", method="POST", data=[row, {}])
    hit("ingest", 201, method="POST", data=row)
    hit("fleet")
    hit("machines/TEMP-01/history")
    for src in ("ingest", "upload"):
        hit("fleet?source=" + src, method="DELETE")
    hit("demo/load", 202, method="POST", data={})
    while hit("health").json()["demo_status"] == "loading":
        time.sleep(0.2)
    raw = b"\n".join((DATA / "maintenance_data.csv").read_bytes().splitlines()[:401])
    hit("retrain", 202, method="POST", data=raw, headers={"Content-Type": "text/csv"})
    while (s := hit("retrain/status").json())["running"]:
        time.sleep(1)
    assert s["stage"] == "Complete", s
    hit("retrain/restore", method="POST", data={})
    assert hit("model-info").json()["trained_at"] == data["trained_at"]


def browser_test(b, url):
    folder = ROOT / "screenshots"
    folder.mkdir(exist_ok=True)
    errors = []
    page = b.new_page(viewport={"width": 1440, "height": 950}, color_scheme="light")
    page.set_default_timeout(9000)
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("response", lambda res: errors.append(res.url) if res.status >= 400 else None)
    page.goto(url)
    views = {
        "overview": "#hist svg",
        "analyze": "#analysisform",
        "import": "#paste",
        "live": "#start",
        "model": "#train",
        "paper": "#paperprint",
        "docs": ".code",
    }

    def visit(key):
        if page.viewport_size["width"] < 950:
            page.locator("#menu").click()
        page.locator('[data-view="' + key + '"]').click()
        page.locator(views[key]).first.wait_for()

    def snap(key, theme):
        page.evaluate("window.scrollTo(0,0)")
        page.wait_for_timeout(750)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), key
        page.screenshot(path=folder / f"{key}-{theme}.png", full_page=True)
        print("Captured", key, theme)

    for theme in ["light", "dark"]:
        if theme == "dark":
            page.locator("#theme").click()
            page.reload()
        page.wait_for_selector('html[data-theme="' + theme + '"]')
        visit("overview")
        snap("overview", theme)
        page.select_option("#bins", index=1)
        assert page.locator("#hist rect").count() == 10
        page.click("#showall")
        assert page.locator(".openmachine").count() >= 24
        page.click("#search")
        page.fill("#term", "MX-103")
        page.click('[data-pick="0"]')
        page.wait_for_selector("#method")
        for key in ["healthy", "borderline", "high"]:
            with page.expect_response(lambda r: "/api/predict" in r.url) as promise:
                page.locator('[data-example="' + key + '"]').click()
            result = promise.value.json()
            page.wait_for_selector("#method")
            risk = result["prediction"]["failure_probability"]
            assert result["latency_ms"] < 1000
            assert result["explanations"]["shap"]["residual"] < 0.05
            assert (
                abs(float(page.locator(".gauge .large").text_content().rstrip("%")) / 100 - risk)
                < 0.00006
            )
            for tab in ["1", "2", "3", "0"]:
                page.click('[data-tab="' + tab + '"]')
                assert page.locator("#method").inner_text()
            print(theme, key, "p", risk, "ms", round(result["latency_ms"], 1))
        snap("analyze", theme)
        page.locator(".slider input").nth(3).focus()
        page.keyboard.press("Home")
        page.locator("#delta").filter(has_text="pp").wait_for()
        page.click("#resetsim")
        visit("import")
        if theme == "light":
            page.click("#samplecsv")
        else:
            sample = page.request.get(url + "/api/template.csv").body()
            page.set_input_files(
                "#file", {"name": "example.csv", "mimeType": "text/csv", "buffer": sample}
            )
        page.click("#score")
        page.wait_for_selector("#export")
        assert page.locator("[data-read]").count() == 3
        with page.expect_download():
            page.click("#export")
        page.click('[data-sort="probability"]')
        snap("import", theme)
        visit("live")
        page.select_option("#scene", index=2)
        page.click("#start")
        page.locator("#ticker .ticker").wait_for(timeout=30000)
        page.wait_for_timeout(4300)
        page.click("#start")
        snap("live", theme)
        page.select_option("#watch", label="MX-103")
        page.click("#start")
        page.wait_for_selector("#events .feed")
        page.click("#start")
        page.click("#reset")
        page.click("#connect")
        page.wait_for_selector("#modal[open]")
        page.click("#close")
        for view in ["model", "paper", "docs"]:
            visit(view)
            snap(view, theme)
        if theme == "light":
            page.request.delete(url + "/api/fleet?source=simulation")
    page.set_viewport_size({"width": 390, "height": 844})
    for key in views:
        visit(key)
        if key == "analyze":
            page.click("#run")
            page.wait_for_selector("#method")
        page.wait_for_timeout(350)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), (
            "Mobile overflow",
            key,
        )
    assert not errors, errors
    print("All views passed on mobile. No page, console or HTTP errors.")
    page.close()


def main():
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with TemporaryDirectory() as d, sync_playwright() as p:
        tmp = Path(d)
        for f in (NAME, "evaluation.json", "versions.json"):
            shutil.copy2(MODELS / f, tmp / f)
        app = create_app(tmp / "test.db", folder=tmp)
        server = make_server("127.0.0.1", 0, app, threaded=True)
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:" + str(server.server_port)
            client = p.request.new_context(base_url=url)
            if "--ui-only" not in sys.argv:
                smoke(client)
            while client.get("/api/health").json()["demo_status"] == "loading":
                time.sleep(0.3)
            b = p.chromium.launch(executable_path=os.environ.get("AEGIS_CHROMIUM") or None)
            browser_test(b, url)
            b.close()
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
