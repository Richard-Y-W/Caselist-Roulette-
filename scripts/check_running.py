"""Smoke-test a source or packaged app already running on localhost."""
import io
import re
import sys
import zipfile
import httpx

url = sys.argv[1].rstrip("/")
assert url.startswith("http://127.0.0.1:"), "Use a local app URL"
with httpx.Client(base_url=url, timeout=30) as c:
    index = c.get("/")
    index.raise_for_status()
    token = re.search(r'name="roulette-token" content="([^"]+)"', index.text).group(1)
    c.headers["X-Roulette-Token"] = token
    assert c.get("/static/app.js").status_code == 200
    assert c.get("/static/google-setup.html").status_code == 200
    r = c.post("/api/import", files={"file": ("Package smoke test.txt", b"# Package smoke test\nExample Author 2025\nSample evidence for checking the packaged app.")})
    r.raise_for_status()
    doc_id = r.json()["id"]
    cards = c.get("/api/cards", params={"document_id": doc_id}).json()["cards"]
    r = c.post("/api/blocks", json={"title": "Package smoke test", "target": "Verify local export", "items": [{"kind": "card", "card_id": cards[0]["id"]}]})
    r.raise_for_status()
    r = c.get("/api/blocks/" + r.json()["id"] + "/bundle")
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert len(z.namelist()) == 3
    print("Running app passed: static assets, setup guide, import, search, packet save, and two-document ZIP export.")
