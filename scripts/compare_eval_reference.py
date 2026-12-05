"""Conservative source/paragraph overlap after a reference has been opened.

Shared URLs establish shared source identity, not that a card is a good answer.
Exact paragraph matches are reported separately from functional human review.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

from roulette.evidence import extract


def urls(text):
    return {u.rstrip(".,;:)]}>").rstrip("/").lower() for u in re.findall(r"https?://[^\s<>\"“”]+", text)}


def passages(card):
    return {re.sub(r"\s+", " ", p["text"]).strip() for p in card["paragraphs"] if len(p["text"]) >= 120}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("case")
    args = parser.parse_args()
    base = Path("build/evaluation")
    frozen = base / "retrieval" / args.case / "frozen.json"
    reference = json.loads((base / "references" / (args.case + ".json")).read_text(encoding="utf-8"))
    assert hashlib.sha256(frozen.read_bytes()).hexdigest() == reference["retrieval_sha256_before_opening"]
    run = json.loads(frozen.read_text(encoding="utf-8"))
    data = Path(reference["local_original"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == reference["sha256"]
    cards, _ = extract(reference["source_path"].split("/")[-1], data)
    overlap = []
    for rank, candidate in enumerate(run["candidates"], 1):
        candidate_urls = urls(candidate["citation"])
        candidate_passages = passages(candidate)
        matches = []
        for ordinal, card in enumerate(cards):
            common_urls = candidate_urls & urls(card["citation"])
            common_passages = candidate_passages & passages(card)
            if common_urls or common_passages:
                matches.append({"reference_section": ordinal, "reference_title": card["title"],
                                "shared_source_urls": sorted(common_urls), "exact_paragraphs": len(common_passages)})
        if matches:
            overlap.append({"candidate_rank": rank, "fingerprint": candidate["fingerprint"], "matches": matches})
    result = {"case": args.case, "frozen_sha256": reference["retrieval_sha256_before_opening"],
        "reference_sha256": reference["sha256"], "candidate_sections": len(run["candidates"]), "reference_sections": len(cards),
        "candidate_sections_with_shared_url": sum(any(m["shared_source_urls"] for m in o["matches"]) for o in overlap),
        "candidate_sections_with_exact_paragraph": sum(any(m["exact_paragraphs"] for m in o["matches"]) for o in overlap),
        "overlap": overlap, "limitation": "Conservative lexical overlap, not semantic equivalence, direction, quality, or a round ballot."}
    destination = base / "comparisons" / (args.case + ".json")
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
