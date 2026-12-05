"""Freeze bounded, reference-blind Open Evidence results through the live app.

Run from the repository root. Raw sources and candidate text stay ignored under
build/evaluation. This never reads the paired-opponent reference files.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

import httpx

from live_eval import client
from roulette.evidence import SUPPORTED, extract
from roulette.store import Store, now

CACHE = Path("build/evaluation")
QUERIES = {
    "case-01": ["permafrost disease", "pandemic extinction"],
    "case-02": ["passive takings", "Coast Guard politics"],
    "case-03": ["capitalism sustainable", "Putin regime collapse"],
    "case-04": ["Arctic shipping", "supply chain resilience"],
}
HOLDOUT_QUERIES = {
    "case-05": ["central economic planning", "executive orders"],
    "case-06": ['"passive takings"', '"Stafford Act"'],
    "case-07": ["Arctic deterrence", "Nordic proliferation"],
    "case-08": ["Solicitor General independence", "Confucian utilitarianism"],
}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:58509")
    parser.add_argument("--split", choices=["development", "holdout"], default="development")
    parser.add_argument("--case", choices=[*QUERIES, *HOLDOUT_QUERIES])
    args = parser.parse_args()
    selected_queries = QUERIES if args.split == "development" else HOLDOUT_QUERIES
    plan_path = CACHE / (args.split + "-query-plan.json")
    plan = {"queries": selected_queries, "year": 2025, "files_per_query": 2, "cards_per_case": 10,
            "selection": "First two upstream file matches, no relevance-based replacement; unsupported and failed files remain failures.",
            "scope": "Queries address selected positions, not every argument in each disclosure.", "references_opened": False}
    if plan_path.exists():
        if json.loads(plan_path.read_text(encoding="utf-8")) != plan:
            raise SystemExit("Query plan changed. Preserve the original run and use a new named experiment.")
    else:
        save(plan_path, plan)
    with client(args.url) as connection:
        live = Store(connection.get("/api/status").raise_for_status().json()["data_dir"])
        for case_id, queries in selected_queries.items():
            if args.case and args.case != case_id:
                continue
            run_dir = CACHE / "retrieval" / case_id
            frozen = run_dir / "frozen.json"
            if frozen.exists():
                print(case_id + " already frozen", flush=True)
                continue
            candidate_store = Store(run_dir / "candidate-library")
            started = time.perf_counter()
            records, document_paths = [], {}
            for query_index, query in enumerate(queries):
                search_path = run_dir / f"search-{query_index + 1}.json"
                if search_path.exists():
                    response = json.loads(search_path.read_text(encoding="utf-8"))
                else:
                    searched = connection.get("/api/remote-search", params={"q": query, "shard": "openev-2025"})
                    if searched.status_code == 429:
                        print("Respecting search rate limit; waiting 60 seconds", flush=True)
                        time.sleep(60)
                        searched = connection.get("/api/remote-search", params={"q": query, "shard": "openev-2025"})
                    response = searched.raise_for_status().json()
                    save(search_path, response)
                results = [r for r in response["results"] if r.get("download_path", "").startswith("openev/2025/")][:2]
                record = {"query": query, "upstream_matches": len(response["results"]), "cap_reached": len(response["results"]) >= 100, "sources": []}
                for rank, source in enumerate(results, 1):
                    path = source["download_path"]
                    item = {"rank": rank, "path": path, "title": source["title"]}
                    record["sources"].append(item)
                    if Path(path).suffix.lower() not in SUPPORTED:
                        item["status"] = "unsupported"
                        continue
                    source_url = "https://opencaselist.com/openev/2025"
                    existing = next((d for d in live.documents() if d["name"] == path.rsplit("/", 1)[-1] and d["source_url"] == source_url), None)
                    if not existing:
                        print(f"{case_id}: downloading rank {rank} for {query}", flush=True)
                        try:
                            imported = connection.post("/api/remote-import", json={"path": path, "source_url": source_url})
                            if imported.status_code == 429:
                                print("Respecting rate limit; waiting 60 seconds", flush=True)
                                time.sleep(60)
                                imported = connection.post("/api/remote-import", json={"path": path, "source_url": source_url})
                            imported.raise_for_status()
                            existing = live.document(imported.json()["id"])
                        except httpx.HTTPError as error:
                            existing = next((d for d in live.documents() if d["name"] == path.rsplit("/", 1)[-1] and d["source_url"] == source_url), None)
                            if not existing:
                                item.update(status="failed", error=type(error).__name__)
                                save(run_dir / "progress.json", records + [record])
                                continue
                    raw_path = live.home / "originals" / existing["filename"]
                    data = raw_path.read_bytes()
                    cards, warning = extract(existing["name"], data)
                    added = candidate_store.add_document(existing["name"], data, cards, warning, "open-evidence", source_url)
                    document_paths[added["id"]] = path
                    item.update(status="parsed", sha256=hashlib.sha256(data).hexdigest(), sections=len(cards), document_id=added["id"])
                    save(run_dir / "progress.json", records + [record])
                records.append(record)
                time.sleep(1)
            ranked_lists = [candidate_store.search(query, limit=10)["cards"] for query in queries]
            candidates, seen = [], set()
            for index in range(10):
                for cards in ranked_lists:
                    if index >= len(cards):
                        continue
                    card = cards[index]
                    fingerprint = hashlib.sha256((document_paths[card["document_id"]] + "\n" + str(card["ordinal"]) + "\n" + card["text"]).encode()).hexdigest()
                    if fingerprint in seen:
                        continue
                    seen.add(fingerprint)
                    candidates.append({**card, "fingerprint": fingerprint, "source_path": document_paths[card["document_id"]]})
                    if len(candidates) == 10:
                        break
                if len(candidates) == 10:
                    break
            algorithm_files = ["roulette/store.py", "roulette/evidence.py", "roulette/docx_text.py"]
            run = {"case": case_id, "frozen_at": now(), "references_opened": False, "queries": queries,
                   "algorithm_sha256": {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in algorithm_files},
                   "sources": records, "candidates": candidates, "sections_searched": candidate_store.stats()["cards"],
                   "seconds_this_invocation": round(time.perf_counter() - started, 3),
                   "ranking": "Per-query SQLite BM25, interleaved in query order, deduplicated by source/ordinal/text."}
            save(frozen, run)
            digest = hashlib.sha256(frozen.read_bytes()).hexdigest()
            frozen.with_suffix(".sha256").write_text(digest + "\n")
            print(f"{case_id}: frozen {len(candidates)} candidates from {run['sections_searched']} sections; {digest}", flush=True)


if __name__ == "__main__":
    main()
