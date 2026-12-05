"""Export public metadata and measurements, never raw evidence or local paths."""
import hashlib
import json
from pathlib import Path
import re


def main():
    cache = Path("build/evaluation")
    sampling = json.loads((cache / "sampling-manifest.json").read_text(encoding="utf-8"))
    pairs = {p["case_id"]: p for p in json.loads((cache / "reference-pairs.json").read_text())}
    cases, all_sources = [], set()
    for sampled in sampling["cases"]:
        case_id = sampled["id"]
        frozen = cache / "retrieval" / case_id / "frozen.json"
        data = json.loads(frozen.read_text(encoding="utf-8"))
        sources = [{k: source[k] for k in ("rank", "path", "title", "status", "sha256", "sections") if k in source}
                   for result in data["sources"] for source in result["sources"]]
        all_sources.update(s["sha256"] for s in sources if "sha256" in s)
        texts = [hashlib.sha256(re.sub(r"\s+", " ", card["text"]).strip().encode()).hexdigest() for card in data["candidates"]]
        comparison_path = cache / "comparisons" / (case_id + ".json")
        comparison = json.loads(comparison_path.read_text(encoding="utf-8")) if comparison_path.exists() else None
        pair = pairs[case_id]
        failure_path = cache / "reference-failures" / (case_id + ".json")
        failure = json.loads(failure_path.read_text()) if failure_path.exists() else None
        target = json.loads((cache / "targets" / (case_id + ".json")).read_text(encoding="utf-8"))
        cases.append({**{k: sampled[k] for k in ("id", "split", "school", "team", "side", "round", "opponent", "source_url", "source_path")},
            "target_sha256": target["sha256"], "frozen_retrieval_sha256": hashlib.sha256(frozen.read_bytes()).hexdigest(),
            "frozen_at": data["frozen_at"], "algorithm_sha256": data["algorithm_sha256"], "queries": data["queries"],
            "upstream_counts": [r["upstream_matches"] for r in data["sources"]], "source_selections": sources,
            "sections_searched": data["sections_searched"], "candidate_sections": len(data["candidates"]),
            "distinct_candidate_texts": len(set(texts)),
            "candidate_fingerprints": [c["fingerprint"] for c in data["candidates"]],
            "reference_pair_verified": pair["verified"],
            "reference_status": "compared" if comparison else "collection_failed" if failure else "not_collected" if pair["verified"] else "no_verified_downloadable_pair",
            "reference_collection_failure": failure,
            "reference_sources": pair["matches"],
            "comparison": {k: v for k, v in comparison.items() if k != "overlap"} if comparison else None})
    result = {"sampling_sha256": hashlib.sha256((cache / "sampling-manifest.json").read_bytes()).hexdigest(), "seed": sampling["seed"],
        "description": "Reference-blind baseline retrieval before the explicit year-constraint fix. Each case searched only downloaded 2025 sources, but the provider returned mixed-year records inside its 100-result cap.",
        "cases": cases, "unique_downloaded_source_hashes": len(all_sources), "total_candidate_sections": sum(c["candidate_sections"] for c in cases),
        "cases_with_verified_downloadable_reference": sum(c["reference_pair_verified"] for c in cases),
        "comparisons_completed": sum(c["comparison"] is not None for c in cases),
        "live_workflow": json.loads((cache / "live-workflow.json").read_text()),
        "extraction_comparison": json.loads((cache / "extraction-comparison.json").read_text()),
        "limitations": ["Small purposive team pool and seeded within-team sample; not representative of all debate.",
            "Two human-authored queries and at most two eligible files per query; no claim to exhaustive source coverage.",
            "Case-02 contained a human query-construction mistake: passive takings rather than the actual Federal Tort Claims Act position.",
            "Later product fixes were informed by these runs. These frozen results do not measure the final implementation's answer precision.",
            "URL and exact-paragraph overlap are not semantic answer quality or an actual round ballot."]}
    output = Path("docs/benchmarks/2026-12-05.json")
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print({k: result[k] for k in ("unique_downloaded_source_hashes", "total_candidate_sections", "cases_with_verified_downloadable_reference", "comparisons_completed")})


if __name__ == "__main__":
    main()
