"""Seeded task selection using metadata only; never inspect round reports."""
import hashlib
import json
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "build/evaluation"
TEAMS = [("MontgomeryBell", "HoLi"), ("MontgomeryBell", "SeJo"),
         ("GlenbrookNorth", "CaRo"), ("Westwood", "AnGu")]


def canonical(value):
    text = "".join(c.lower() for c in value if c.isalnum())
    for tokens, result in [(("montgomerybell", "mba"), "mba"), (("glenbrooknorth", "gbn"), "gbn"), (("westwood",), "westwood")]:
        for token in tokens:
            if text.startswith(token):
                text = result + text[len(token):].replace("academy", "")
                break
    return text


def main():
    rng = random.Random(20261204)
    selected, reserves, used = [], {}, set()
    for school, team in TEAMS:
        rounds = json.loads((CACHE / f"rounds-{school}-{team}.json").read_text(encoding="utf-8"))
        short = {"HoLi": "HL", "SeJo": "JS", "CaRo": "CR", "AnGu": "AG"}[team]
        for side in ("A", "N"):
            eligible = [r for r in rounds if r.get("side") == side and r.get("opensource")
                        and ("toc" in r.get("tournament", "").lower() or "tournament of champions" in r.get("tournament", "").lower())
                        and r.get("round", "").lower() not in ("final", "finals")]
            eligible.sort(key=lambda r: r["round_id"])
            rng.shuffle(eligible)
            options = []
            for r in eligible:
                participants = sorted([canonical(school + short), canonical(r.get("opponent", ""))])
                key = (str(r["round"]).lower(), *participants)
                if key in used:
                    continue
                options.append({"school": school, "team": team, "round_id": r["round_id"],
                                "tournament": r["tournament"], "round": r["round"], "side": side,
                                "opponent": r.get("opponent", ""), "source_path": r["opensource"],
                                "source_url": f"https://opencaselist.com/hspolicy25/{school}/{team}",
                                "matchup_key": list(key)})
            if not options:
                continue
            selected.append(options[0])
            used.add(tuple(options[0]["matchup_key"]))
            reserves[f"{school}/{team}/{side}"] = options[1:]
    rng.shuffle(selected)
    for index, case in enumerate(selected):
        case["id"] = f"case-{index + 1:02d}"
        case["split"] = "development" if index < 4 else "holdout"
    manifest = {"protocol": "docs/EVALUATION_PROTOCOL.md", "seed": 20261204,
                "baseline_revision": "51ba3693d383a6bcc03d9789431317a0ecf39648", "cases": selected, "reserves": reserves,
                "selection_uses": "round metadata only; no report, title, card body, or reference text"}
    output = CACHE / "sampling-manifest.json"
    if output.exists():
        raise SystemExit("A sampling manifest already exists. Preserve it; do not silently redraw.")
    data = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    output.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    (CACHE / "sampling-manifest.sha256").write_text(digest + "\n")
    print(json.dumps({"sha256": digest, "cases": selected}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
