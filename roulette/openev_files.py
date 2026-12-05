"""Fast Open Evidence document search and unmodified source downloads."""
import hashlib
import json
from pathlib import PurePosixPath
import re
import threading
import time

from .store import uid

REQUEST_WORDS = set("find finding get give show me please want need look looking search searches for a an the evidence card cards material stuff topic topics about whether can could would should is are was were be being that this these those it to of in on and or answering answer answers argument arguments".split())


def search_keywords(query):
    parts = re.findall(r'"[^"\n]+"|[^\s]+', query.strip())
    kept = []
    for part in parts:
        clean = re.sub(r"[|~^;?!&%$*+=]", " ", part).strip()
        if not clean:
            continue
        if clean.startswith('"') or clean in ("AND", "OR", "NOT") or clean.lower() not in REQUEST_WORDS:
            kept.append(clean)
    value = " ".join(kept).strip()
    if not value:
        raise ValueError("Add a topic, author, or exact phrase to search for.")
    return value


class OpenEvidenceFiles:
    def __init__(self, store, upstream):
        self.store, self.upstream = store, upstream
        self.directory = store.home / "open-evidence-files"
        self.directory.mkdir(exist_ok=True)
        self.lock = threading.RLock()

    def search(self, query, year="all"):
        if year != "all" and (not year.isdigit() or not 2000 <= int(year) <= 2100):
            raise ValueError("Choose all Open Evidence years or a four-digit year.")
        shard = "openev" if year == "all" else "openev-" + year
        started = time.perf_counter()
        actual_query = search_keywords(query)
        # Live responses can include other years despite a year-specific shard.
        # Constrain the indexed year as well, then verify original-file paths.
        provider_query = actual_query if year == "all" else f"({actual_query}) AND year:{year}"
        response = self.upstream.search(provider_query, shard)
        terms = list(dict.fromkeys(w.lower() for w in re.findall(r"\w[\w-]*", actual_query) if w.upper() not in ("AND", "OR", "NOT")))
        files = []
        for rank, source in enumerate(response["results"]):
            path = source.get("download_path", "")
            year_match = re.match(r"^openev/(\d{4})/.+", path)
            if not year_match:
                continue
            if year != "all" and not path.startswith(f"openev/{year}/"):
                continue
            text = (source.get("title", "") + " " + source.get("snippet", "")).lower()
            matches = [t for t in terms if t in text]
            files.append({**source, "matched_terms": matches,
                          "year": int(year_match.group(1)),
                          "preview_location": "Open Evidence search excerpt",
                          "source_page": "https://opencaselist.com/openev/" + path.split("/")[1],
                          "upstream_rank": rank + 1})
        return {"files": files, "cached": response.get("cached", False), "query": query, "search_query": actual_query, "provider_query": provider_query, "year": year,
                "seconds": round(time.perf_counter() - started, 3), "result_cap_reached": len(response["results"]) >= 100,
                "ordering": "Open Evidence's indexed relevance ranking; answer quality has not yet been reviewed"}

    def mentions(self, path, query):
        from .evidence import paragraphs_from_file, SUPPORTED
        raw = self.original(path)
        if raw["local_path"].suffix.lower() not in SUPPORTED:
            raise ValueError("This original format is downloadable, but mention locations cannot yet be extracted from it.")
        paragraphs, warning = paragraphs_from_file(raw["name"], raw["local_path"].read_bytes())
        terms = [t for t in re.findall(r"\w[\w-]*", search_keywords(query)) if t.upper() not in ("AND", "OR", "NOT")]
        pattern = re.compile("|".join(re.escape(t) for t in terms), re.I)
        matches = []
        for index, paragraph in enumerate(paragraphs, 1):
            if not pattern.search(paragraph["text"]):
                continue
            location = "Word paragraph " + str(paragraph.get("source_paragraph", index))
            if paragraph.get("page"):
                location = "PDF page " + str(paragraph["page"])
            elif paragraph.get("line"):
                location = "Text line " + str(paragraph["line"])
            matches.append({"location": location, "text": paragraph["text"][:1600],
                            "truncated": len(paragraph["text"]) > 1600})
        return {"name": raw["name"], "matches": matches[:100], "total_matches": len(matches),
                "paragraphs_checked": len(paragraphs), "warning": warning, "limited": len(matches) > 100}

    def original(self, path):
        if (len(path) > 2000 or not re.match(r"^openev/\d{4}/.+", path)
                or ".." in PurePosixPath(path).parts or ":" in path or "\\" in path):
            raise ValueError("Choose an Open Evidence source file.")
        key = hashlib.sha256(path.encode()).hexdigest()
        with self.lock:
            meta_path = self.directory / (key + ".json")
            if meta_path.exists():
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                local = self.directory / meta["filename"]
                if local.is_file() and time.time() - meta.get("checked_at", 0) < 86400:
                    return {**meta, "local_path": local, "cached": True}
            name, data = self.upstream.download(path, extractable_only=False)
            digest = hashlib.sha256(data).hexdigest()
            filename = digest + PurePosixPath(name).suffix.lower()
            local = self.directory / filename
            if not local.exists():
                temporary = self.directory / (uid() + ".tmp")
                temporary.write_bytes(data)
                temporary.replace(local)
            meta = {"name": name, "filename": filename, "path": path, "sha256": digest,
                    "checked_at": time.time(), "bytes": len(data)}
            temporary = self.directory / (uid() + ".json.tmp")
            temporary.write_text(json.dumps(meta), encoding="utf-8")
            temporary.replace(meta_path)
            return {**meta, "local_path": local, "cached": False}
