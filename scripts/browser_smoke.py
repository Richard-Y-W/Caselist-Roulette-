"""Real browser check of the local workflow. No external account required."""
import io
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import zipfile

import httpx
from docx import Document
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
output = root / "test-results"
output.mkdir(exist_ok=True)


def main():
    with tempfile.TemporaryDirectory(prefix="roulette-browser-") as temporary:
        private = Path(temporary)
        team = private / "Team Evidence"
        team.mkdir()
        doc = Document()
        doc.add_heading("Export controls have limits", 2)
        doc.add_paragraph("Example Author 2025, Example Journal, https://example.org/research")
        doc.add_paragraph("Export controls reduce access to advanced chips, but suppliers may adapt.")
        doc.add_paragraph("These results depend on the studied market and policy design.")
        doc.add_heading("Diplomacy improves coordination", 2)
        doc.add_paragraph("Other Author 2024, Example Review")
        doc.add_paragraph("Diplomacy improves policy coordination among partner countries.")
        source = private / "Opponent case.docx"
        doc.save(source)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        env = {**os.environ, "ROULETTE_DATA_DIR": str(private / "private")}
        log = (output / "browser-server.log").open("w", encoding="utf-8")
        process = subprocess.Popen([sys.executable, "run.py", "--no-browser", "--port", str(port)], cwd=root, env=env, stdout=log, stderr=log)
        try:
            for _ in range(120):
                if process.poll() is not None:
                    raise RuntimeError("App exited before startup; see test-results/browser-server.log")
                try:
                    if httpx.get(url, timeout=1).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.2)
            else:
                raise RuntimeError("App did not start")
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 1024}, device_scale_factor=1)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(url)
                page.locator("#stat-documents").filter(has_text="0").wait_for()
                page.screenshot(path=output / "01-search-desktop.png", full_page=True)
                page.locator('nav a[href="#import"]').click()
                page.locator("#file-input").set_input_files(source)
                page.locator("#import-progress .success").wait_for()
                page.locator("#case-document").select_option(label="Opponent case.docx")
                page.locator("#case-queries").click()
                page.locator("#case-results .query-chip").first.wait_for()
                page.locator("#include-case").click()
                page.locator("#page-packet").wait_for(state="visible")
                page.locator("#block-title").fill("Westlake AB — Export controls answers")
                page.locator("#block-target").fill("Opponent runs a semiconductor export-controls aff. Draft a 2NC case block with numbered answers, warrants, and impact comparison. Flag unsupported claims.")
                page.locator("#add-analysis").click()
                page.locator('#block-items textarea[aria-label="Team note"]').fill("Distinguish the opponent's material from our answer evidence. Find gaps before drafting.")
                page.locator("#save-block").click()
                page.locator("#save-status").filter(has_text="Saved on this device").wait_for()
                with page.expect_download() as downloaded:
                    page.locator("#export-block").click()
                archive = private / "packet.zip"
                downloaded.value.save_as(archive)
                with zipfile.ZipFile(archive) as z:
                    assert len(z.namelist()) == 3
                    packet_name = next(n for n in z.namelist() if "Research Packet" in n)
                    packet = Document(io.BytesIO(z.read(packet_name)))
                    assert any("[E1]" in paragraph.text for paragraph in packet.paragraphs)
                    prompt_name = next(n for n in z.namelist() if "Prompt Backend" in n)
                    prompt = Document(io.BytesIO(z.read(prompt_name)))
                    assert any("2NC" in paragraph.text for paragraph in prompt.paragraphs)
                page.screenshot(path=output / "02-packet-desktop.png", full_page=True)
                page.locator('nav a[href="#settings"]').click()
                page.locator("#settings-folder").fill(str(team))
                page.locator('#settings-form button[type="submit"]').click()
                page.get_by_text("Team folder saved.", exact=True).wait_for()
                page.locator('nav a[href="#packet"]').click()
                page.locator("#publish-block").click()
                page.locator("#publish-result .success").wait_for()
                assert len(list((team / "Roulette Exports").glob("*.docx"))) == 2
                page.locator('nav a[href="#library"]').click()
                page.locator("#library-query").fill('"export controls"')
                page.locator('#library-form button[type="submit"], #library-form button.primary').first.click()
                page.locator("#library-count").filter(has_text="1 source sections").wait_for()
                page.locator('#library-results button[data-action="preview"]').first.click()
                page.locator("#card-dialog").wait_for(state="visible")
                page.locator("#select-none").click()
                page.locator('input[name="passage"][value="1"]').check()
                page.locator("#collect-preview").click()
                page.locator("#card-dialog").wait_for(state="hidden")
                page.locator('nav a[href="#packet"]').click()
                page.locator("#google-publish").click()
                page.locator("#publish-result .error").wait_for()
                assert "Connect Google Drive" in page.locator("#publish-result").inner_text()
                page.goto(url + "/#search")
                page.set_viewport_size({"width": 390, "height": 844})
                page.screenshot(path=output / "03-search-mobile.png", full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile page overflows horizontally"
                page.goto(url + "/#packet")
                page.locator("#block-items .block-item").first.wait_for()
                page.screenshot(path=output / "04-packet-mobile.png", full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile packet overflows horizontally"
                assert not errors, errors
                browser.close()
            print("Browser workflow passed: upload, case queries, packet, ZIP, folder handoff, passage selection, error handling, mobile layout.")
        finally:
            process.terminate()
            process.wait(timeout=15)
            log.close()


if __name__ == "__main__":
    main()
