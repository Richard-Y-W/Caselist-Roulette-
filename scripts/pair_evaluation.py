"""Verify opponent files from reciprocal metadata without reading their reports."""
import json
from pathlib import Path
import re

from live_eval import client

CACHE = Path("build/evaluation")
OPPONENT_SCHOOLS = {"case-01": "BASISPeoria", "case-02": "WhitneyYoung", "case-03": "BrooklynTechnical",
    "case-04": "MontgomeryBell", "case-05": "BlueValleyNorth", "case-06": "LiberalArtsAndScienceAcademy",
    "case-07": "Interlake", "case-08": "MontgomeryBell"}


def team_identity(name):
    text = re.sub(r"[^a-z]", "", name.lower())
    for aliases, key in [(("montgomerybellacademy", "montgomerybell", "mba"), "mba"),
                         (("glenbrooknorth", "gbn"), "gbn"), (("westwood",), "westwood")]:
        for alias in aliases:
            if text.startswith(alias):
                code = text[len(alias):]
                return key, "".join(sorted(code if len(code) == 2 else code[::2] if len(code) == 4 else code))
    return "", text


def round_name(name):
    value = name.lower().strip()
    return {"octos": "octas", "octofinals": "octas", "semifinals": "semis", "quarterfinals": "quarters"}.get(value, value)


def main():
    manifest = json.loads((CACHE / "sampling-manifest.json").read_text())
    output = []
    with client("http://127.0.0.1:58509") as c:
        for case in manifest["cases"]:
            school = OPPONENT_SCHOOLS[case["id"]]
            teams = json.loads((CACHE / f"teams-{school}.json").read_text(encoding="utf-8"))
            code = re.findall(r"[A-Z]{2}$", case["opponent"])
            code = sorted(code[0]) if code else []
            preferred = [t for t in teams if len(t["name"]) == 4 and sorted((t["name"][0] + t["name"][2]).upper()) == code]
            candidates = preferred or [t for t in teams if t["name"].lower() not in ("all", "novices")]
            matches = []
            for team in candidates:
                path = CACHE / f"rounds-{school}-{team['name']}.json"
                if not path.exists():
                    response = c.get("/api/scout", params={"shard": "hspolicy25", "kind": "rounds", "school": school, "team": team["name"]})
                    response.raise_for_status()
                    path.write_text(json.dumps(response.json(), indent=2), encoding="utf-8")
                rounds = json.loads(path.read_text(encoding="utf-8"))
                identity = team_identity(case["school"] + case["team"])
                for r in rounds:
                    tournament = r.get("tournament", "").lower()
                    is_toc = bool(re.search(r"\btoc\b", tournament)) or "tournament of champions" in tournament
                    if (is_toc and round_name(r.get("round", "")) == round_name(case["round"])
                            and r.get("side") != case["side"] and r.get("side") in ("A", "N")
                            and team_identity(r.get("opponent", "")) == identity and r.get("opensource")):
                        matches.append({"school": school, "team": team["name"], "round_id": r["round_id"],
                            "side": r["side"], "round": r["round"], "tournament": r["tournament"], "opponent": r.get("opponent"),
                            "source_path": r["opensource"], "source_url": f"https://opencaselist.com/hspolicy25/{school}/{team['name']}"})
            record = {"case_id": case["id"], "verified": len(matches) == 1, "matches": matches,
                      "verification": "reciprocal tournament, round, side, and opponent identity; report text not inspected"}
            output.append(record)
            print(json.dumps(record), flush=True)
    (CACHE / "reference-pairs.json").write_text(json.dumps(output, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
