"""Validate updated routes with real sources via the already authorized local app.

The bridge uses only that app's documented local API; it never reads credentials
or upstream cookies. It validates all-year and year-constrained searches.
"""
import hashlib
import json
from pathlib import Path
import tempfile
import time

from fastapi.testclient import TestClient

from live_eval import client
from roulette.app import create_app
from roulette.store import Store


def main():
    with client("http://127.0.0.1:58509") as live:
        live_store = Store(live.get("/api/status").raise_for_status().json()["data_dir"])
        class Bridge:
            connected = True
            downloads = 0

            def search(self, query, shard):
                response = live.get("/api/remote-search", params={"q": query, "shard": shard})
                if response.status_code == 429:
                    time.sleep(61)
                    response = live.get("/api/remote-search", params={"q": query, "shard": shard})
                return response.raise_for_status().json()

            def download(self, path, extractable_only=True):
                self.downloads += 1
                url = "https://opencaselist.com/openev/" + path.split("/")[1]
                doc = next((d for d in live_store.documents() if d["name"] == path.rsplit("/", 1)[-1] and d["source_url"] == url), None)
                if not doc:
                    imported = live.post("/api/remote-import", json={"path": path, "source_url": url}).raise_for_status().json()
                    doc = live_store.document(imported["id"])
                return doc["name"], (live_store.home / "originals" / doc["filename"]).read_bytes()

        with tempfile.TemporaryDirectory(prefix="roulette-live-workflow-") as temporary:
            bridge = Bridge()
            app = create_app(Path(temporary), bridge)
            with TestClient(app) as current:
                current.headers["X-Roulette-Token"] = app.state.token
                started = time.perf_counter()
                response = current.get("/api/openev/search", params={"q": "please find cards about permafrost disease", "year": "2025"})
                assert response.status_code == 200, response.text
                search = response.json()
                assert search["files"] and bridge.downloads == 0
                assert all(f["download_path"].startswith("openev/2025/") for f in search["files"])
                all_years = current.get("/api/openev/search", params={"q": "permafrost disease", "year": "all"}).json()
                years = sorted({str(f["year"]) for f in all_years["files"]})
                assert len(years) > 1 and bridge.downloads == 0
                source = search["files"][0]
                original = current.get("/api/openev/original", params={"path": source["download_path"]})
                assert original.status_code == 200
                mentions = current.get("/api/openev/mentions", params={"path": source["download_path"], "q": "permafrost disease"})
                assert mentions.status_code == 200 and mentions.json()["matches"]
                answer = current.post("/api/openev/answer", json={"query": "permafrost disease", "brief": "Answer permafrost disease extinction; check mechanisms and cite sources.", "sources": [source]}).json()
                for _ in range(300):
                    job = current.get("/api/openev/jobs/" + answer["id"]).json()
                    if job["status"] not in ("running", "waiting"):
                        break
                    time.sleep(.1)
                assert job["status"] == "done", job
                packet = current.get("/api/blocks/" + job["packet_id"]).json()
                assert len(packet["source_documents"]) == 1
                stored = current.get("/api/documents/" + packet["source_documents"][0] + "/original")
                assert stored.content == original.content
                assert bridge.downloads == 1
                result = {"mode": "live authenticated compatibility bridge; all-year and specific-year search", "all_years_verified": True, "all_years_returned": years,
                    "file": source["title"], "source_path": source["download_path"], "sha256": hashlib.sha256(original.content).hexdigest(),
                    "file_matches": len(search["files"]), "fast_search_seconds": search["seconds"], "cached": search["cached"],
                    "mention_matches": mentions.json()["total_matches"], "packet_excerpts": sum(i["kind"] == "card" for i in packet["items"]),
                    "original_byte_parity": True, "google_live_verified": False, "total_seconds": round(time.perf_counter() - started, 3)}
                output = Path("build/evaluation/live-workflow.json")
                output.write_text(json.dumps(result, indent=2), encoding="utf-8")
                print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
