"""Compare a fixed production parser with the new parser on cached real inputs."""
import json
from pathlib import Path
import subprocess
import time
import types

from roulette.evidence import paragraphs_from_file

root = Path(__file__).resolve().parents[1]
source = subprocess.check_output(["git", "show", "51ba369:roulette/evidence.py"], cwd=root).decode("utf-8")
baseline = types.ModuleType("baseline_evidence")
exec(compile(source, "baseline_evidence.py", "exec"), baseline.__dict__)
results = []
for path in sorted((root / "build/evaluation/targets").glob("*.json"))[:2]:
    meta = json.loads(path.read_text())
    data = Path(meta["local_original"]).read_bytes()
    started = time.perf_counter()
    old, _ = baseline.paragraphs_from_file(meta["source_path"], data)
    old_seconds = time.perf_counter() - started
    started = time.perf_counter()
    new, _ = paragraphs_from_file(meta["source_path"], data)
    new_seconds = time.perf_counter() - started
    parity = [p["text"] for p in old] == [p["text"] for p in new]
    results.append({"case": meta["id"], "old_seconds": round(old_seconds, 4), "new_seconds": round(new_seconds, 4),
                    "old_paragraphs": len(old), "new_paragraphs": len(new), "paragraph_text_identical": parity})
    print(json.dumps(results[-1]), flush=True)
(root / "build/evaluation/extraction-comparison.json").write_text(json.dumps(results, indent=2))
