"""Open a verified opposing disclosure only after its retrieval run is frozen."""
import argparse
import hashlib
import json
from pathlib import Path
import httpx

from live_eval import client
from roulette.store import Store, now


def main():
    p = argparse.ArgumentParser()
    p.add_argument("case")
    p.add_argument("--cached-only", action="store_true")
    args = p.parse_args()
    cache = Path("build/evaluation")
    frozen = cache / "retrieval" / args.case / "frozen.json"
    digest = hashlib.sha256(frozen.read_bytes()).hexdigest()
    assert digest == frozen.with_suffix(".sha256").read_text().strip(), "Frozen retrieval changed"
    pair = next(p for p in json.loads((cache / "reference-pairs.json").read_text()) if p["case_id"] == args.case)
    if not pair["verified"] or len(pair["matches"]) != 1:
        raise SystemExit("No unique verified downloadable opponent reference; mark unscorable.")
    source = pair["matches"][0]
    output = cache / "references" / (args.case + ".json")
    if output.exists():
        print("Reference already collected; do not call this case unseen again.")
        return
    with client("http://127.0.0.1:58509") as c:
        store = Store(c.get("/api/status").raise_for_status().json()["data_dir"])
        doc = next((d for d in store.documents() if d["name"] == source["source_path"].split("/")[-1] and d["source_url"] == source["source_url"]), None)
        if not doc:
            if args.cached_only:
                print("Reference is not yet cached. No new import started.")
                return
            try:
                result = c.post("/api/remote-import", json={"path": source["source_path"], "source_url": source["source_url"]}, timeout=300).raise_for_status().json()
            except httpx.HTTPError as error:
                failure = cache / "reference-failures" / (args.case + ".json")
                failure.parent.mkdir(exist_ok=True)
                failure.write_text(json.dumps({"case": args.case, "error": type(error).__name__, "observed_at": now(), "timeout_seconds": 300}), encoding="utf-8")
                print(args.case + ": reference collection failed: " + type(error).__name__)
                return
            doc = store.document(result["id"])
        record = {**source, "case": args.case, "reference_opened_at": now(), "retrieval_sha256_before_opening": digest,
                  "sha256": doc["hash"], "local_original": str(store.home / "originals" / doc["filename"])}
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(args.case + ": verified reference collected after retrieval freeze")


if __name__ == "__main__":
    main()
