"""Download sampled INPUT documents only. Opponent responses remain unopened."""
import argparse
import hashlib
import json
from pathlib import Path

from live_eval import client
from roulette.store import Store


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:58509")
    p.add_argument("--split", choices=["development", "holdout"], default="development")
    args = p.parse_args()
    cache = Path("build/evaluation")
    manifest = json.loads((cache / "sampling-manifest.json").read_text(encoding="utf-8"))
    with client(args.url) as c:
        status = c.get("/api/status").json()
        store = Store(status["data_dir"])
        for case in manifest["cases"]:
            if case["split"] != args.split:
                continue
            receipt_path = cache / "targets" / (case["id"] + ".json")
            if receipt_path.exists():
                print(case["id"] + " already downloaded", flush=True)
                continue
            existing = next((d for d in store.documents() if d["name"] == case["source_path"].split("/")[-1]
                             and d["source_url"] == case["source_url"]), None)
            if existing:
                document = existing
                card_count = existing["cards"]
            else:
                print(case["id"] + ": importing target through the compatibility server", flush=True)
                r = c.post("/api/remote-import", json={"path": case["source_path"], "source_url": case["source_url"]}, timeout=300)
                if r.is_error:
                    print(f"{case['id']}: HTTP {r.status_code}: {r.json().get('detail')}", flush=True)
                    continue
                document = store.document(r.json()["id"])
                card_count = r.json()["cards"]
            receipt_path.parent.mkdir(parents=True, exist_ok=True)
            receipt = {**case, "document_id": document["id"], "sha256": document["hash"],
                       "local_original": str(store.home / "originals" / document["filename"]),
                       "cards": card_count, "reference_opened": False}
            receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
            print(f"{case['id']}: target downloaded, {card_count} sections; reference remains unopened", flush=True)


if __name__ == "__main__":
    main()
