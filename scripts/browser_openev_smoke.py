"""Exercise the two-stage UI against deterministic API fixtures, without accounts."""
import io
import socket
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from docx import Document
import httpx
from playwright.sync_api import sync_playwright
import uvicorn

from roulette.app import create_app


class Sources:
    connected = True

    def __init__(self):
        doc = Document()
        doc.add_heading("Permafrost disease uncertainty", 4)
        doc.add_paragraph("Example Author 2025, Example Research, https://example.org/study")
        doc.add_paragraph("Permafrost disease depends on viability, exposure, and transmission.")
        out = io.BytesIO()
        doc.save(out)
        self.data = out.getvalue()
        self.downloads = 0

    def search(self, query, shard):
        return {"results": [{"title": "Permafrost research.docx", "snippet": "Permafrost disease uncertainty",
            "download_path": "openev/2025/CAMP/Permafrost research.docx", "year": 2025}]}

    def download(self, path, extractable_only=True):
        self.downloads += 1
        return "Permafrost research.docx", self.data


def main():
    output = Path("test-results")
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="roulette-openev-browser-") as temporary:
        upstream = Sources()
        app = create_app(Path(temporary) / "private", upstream)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.1)
            assert server.started
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(url)
                page.locator("#search-query").fill("please find cards about permafrost disease")
                page.locator('#search-form button[type="submit"]').click()
                page.get_by_role("heading", name="Permafrost research.docx").wait_for()
                assert upstream.downloads == 0, "Fast search downloaded a source"
                assert "Searched keywords: permafrost disease" in page.locator("#search-results").inner_text()
                page.get_by_role("button", name="Locate mentions").click()
                page.get_by_text("Word paragraph 3", exact=True).wait_for()
                page.locator("#card-dialog").evaluate("dialog => dialog.close()")
                page.get_by_label("Use for answer").check()
                page.locator("#answer-brief").fill("Answer inevitable extinction from permafrost disease; distinguish transmission from viability. Draft a 2NC block with evidence gaps.")
                page.locator("#answer-title").fill("Disease answers")
                with page.expect_response(lambda r: r.url.endswith("/api/research-draft") and r.request.method == "PUT"):
                    page.locator("#answer-title").press("Tab")
                page.reload()
                page.locator("#selected-file-count").filter(has_text="1 of 6 files selected").wait_for()
                assert page.locator("#answer-title").input_value() == "Disease answers"
                assert "2NC block" in page.locator("#answer-brief").input_value()
                page.screenshot(path=output / "05-openev-files-desktop.png", full_page=True)
                with page.expect_download() as downloaded:
                    page.locator("#download-selected").click()
                archive = Path(temporary) / "sources.zip"
                downloaded.value.save_as(archive)
                with zipfile.ZipFile(archive) as z:
                    assert len(z.namelist()) == 1
                    assert z.read(z.namelist()[0]) == upstream.data
                page.locator("#answer-brief").fill("Answer inevitable extinction from permafrost disease; distinguish transmission from viability. Draft a 2NC block with evidence gaps.")
                page.locator("#answer-title").fill("Disease answers")
                page.locator("#prepare-answer").click()
                page.locator("#page-packet").wait_for(state="visible")
                page.locator("#save-status").filter(has_text="Saved on this device").wait_for()
                assert "1 uncut source file" in page.locator("#page-packet").inner_text()
                with page.expect_download() as downloaded:
                    page.locator("#export-block").click()
                archive = Path(temporary) / "packet.zip"
                downloaded.value.save_as(archive)
                with zipfile.ZipFile(archive) as z:
                    original = next(name for name in z.namelist() if name.startswith("Sources/"))
                    assert z.read(original) == upstream.data
                assert upstream.downloads == 1, "The answer stage ignored the original-file cache"
                page.goto(url + "/#search")
                page.set_viewport_size({"width": 390, "height": 844})
                page.screenshot(path=output / "06-openev-files-mobile.png", full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not errors, errors
                browser.close()
            print("Open Evidence browser check passed: fast search, locations, uncut ZIP, selection, answer packet, original cache, mobile.")
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
