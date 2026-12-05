"""Find source documents across Open Evidence, then return their actual cards.

The upstream API supplies document-level matches, not individual cards. A bounded
background job downloads requested sources, extracts them, and reports progress
and coverage. No snippet is represented as complete source evidence.
"""
import copy
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
import threading
import time

from .caselist import UpstreamError
from .evidence import SUPPORTED, extract, relevant_paragraphs
from .store import uid


class OpenEvidenceSearch:
    def __init__(self, store, upstream, files=None):
        self.store, self.upstream = store, upstream
        self.files = files
        self.jobs, self.lock = {}, threading.RLock()
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="openev-search")

    def start(self, query, year="all", batch_size=4, offset=0, exclude_ids=(), selected_sources=None, brief="", title=""):
        query = query.strip()
        if selected_sources:
            unique = {}
            for source in selected_sources:
                unique.setdefault(source["download_path"], source)
            selected_sources = list(unique.values())
        if not query:
            raise ValueError("Enter evidence keywords or an exact phrase.")
        if year != "all" and (not year.isdigit() or not 2000 <= int(year) <= 2100):
            raise ValueError("Choose all Open Evidence years or a four-digit year.")
        with self.lock:
            selection = tuple(s["download_path"] for s in (selected_sources or []))
            active = [j for j in self.jobs.values() if j["status"] in ("running", "waiting")]
            for j in active:
                if (j["query"], j["year"], j["offset"], j["batch_size"], tuple(s["download_path"] for s in j.get("selected_sources", [])), j.get("brief", "")) == (query, year, offset, batch_size, selection, brief):
                    return {"id": j["id"]}
            if len(active) >= 2:
                raise ValueError("Two evidence searches are already running. Stop one or wait for it to finish.")
            if len(self.jobs) >= 30:
                for key in list(self.jobs):
                    if self.jobs[key]["status"] not in ("running", "waiting"):
                        del self.jobs[key]
                        break
            job_id = uid()
            self.jobs[job_id] = {"id": job_id, "query": query, "year": year, "status": "running",
                "phase": "Finding Open Evidence files", "offset": offset, "batch_size": batch_size,
                "matched_files": 0, "attempted_files": 0, "parsed_files": 0, "cached_files": 0,
                "unsupported_files": 0, "failed_files": 0, "document_ids": [], "sources": [], "errors": [],
                "started_at": time.time(), "first_card_seconds": None, "total_cards": 0, "match_cap": 100,
                "exclude_ids": list(exclude_ids), "cancel": False, "retry_seconds": 0}
            self.jobs[job_id].update(selected_sources=selected_sources or [], brief=brief, packet_title=title)
            self.executor.submit(self._run, job_id)
            return {"id": job_id}

    def _update(self, job_id, **values):
        with self.lock:
            self.jobs[job_id].update(values)

    def _retry(self, job_id, function):
        for attempt in range(3):
            with self.lock:
                if self.jobs[job_id]["cancel"]:
                    raise InterruptedError()
            try:
                return function()
            except UpstreamError as exc:
                if exc.status != 429 or attempt == 2:
                    raise
                wait = max(1, min(120, exc.retry_after or 60))
                for remaining in range(wait, 0, -1):
                    with self.lock:
                        if self.jobs[job_id]["cancel"]:
                            raise InterruptedError()
                    self._update(job_id, status="waiting", phase="Waiting for OpenCaselist rate limit", retry_seconds=remaining)
                    time.sleep(1)
                self._update(job_id, status="running", retry_seconds=0)

    def _run(self, job_id):
        with self.lock:
            j = copy.deepcopy(self.jobs[job_id])
        try:
            shard = "openev" if j["year"] == "all" else "openev-" + j["year"]
            provider_query = j["query"] if j["year"] == "all" else f"({j['query']}) AND year:{j['year']}"
            response = {"results": j["selected_sources"], "cached": True} if j["selected_sources"] else self._retry(job_id, lambda: self.upstream.search(provider_query, shard))
            # Do not mix caselist matches into an Open Evidence-only search.
            sources = [r for r in response["results"] if str(r.get("download_path", "")).startswith("openev/")]
            if not j["selected_sources"] and j["year"] != "all":
                sources = [r for r in sources if r["download_path"].startswith(f"openev/{j['year']}/")]
            self._update(job_id, matched_files=len(sources), search_cached=response.get("cached", False),
                         result_cap_reached=len(response["results"]) >= 100,
                         phase="Downloading source documents")
            selected = sources[j["offset"]:j["offset"] + j["batch_size"]]
            for source in selected:
                with self.lock:
                    if self.jobs[job_id]["cancel"]:
                        raise InterruptedError()
                    current = self.jobs[job_id]
                    current["attempted_files"] += 1
                    current["phase"] = "Reading " + source["title"]
                path = source["download_path"]
                if not any(path.lower().endswith(suffix) for suffix in SUPPORTED):
                    with self.lock:
                        self.jobs[job_id]["unsupported_files"] += 1
                        self.jobs[job_id]["sources"].append({**source, "status": "unsupported", "message": "Download the original; this format cannot yet be extracted."})
                    continue
                cache_key = "openev_file_" + hashlib.sha256(path.encode()).hexdigest()
                try:
                    cached = json.loads(self.store.get_setting(cache_key, "{}"))
                    doc = self.store.document(cached.get("id", "")) if cached else None
                    if doc and time.time() - cached.get("checked_at", 0) < 86400:
                        result, from_cache = {"id": doc["id"]}, True
                    else:
                        if self.files:
                            raw = self._retry(job_id, lambda: self.files.original(path))
                            name, data = raw["name"], raw["local_path"].read_bytes()
                        else:
                            name, data = self._retry(job_id, lambda: self.upstream.download(path))
                        with self.lock:
                            if self.jobs[job_id]["cancel"]:
                                raise InterruptedError()
                        cards, warning = extract(name, data)
                        # A landing-page URL plus the exact source file title/path
                        # stays meaningful even if browser API cookies differ.
                        year = path.split("/")[1]
                        result = self.store.add_document(name, data, cards, warning, "open-evidence", "https://opencaselist.com/openev/" + year)
                        from_cache = False
                        self.store.set_setting(cache_key, json.dumps({"id": result["id"], "checked_at": time.time(), "path": path}))
                    with self.lock:
                        current = self.jobs[job_id]
                        if result["id"] not in current["document_ids"]:
                            current["document_ids"].append(result["id"])
                        current["cached_files" if from_cache else "parsed_files"] += 1
                        current["sources"].append({**source, "status": "cached" if from_cache else "parsed", "document_id": result["id"]})
                    matches = self.store.search(j["query"], document_ids=self.jobs[job_id]["document_ids"], exclude_document_ids=j["exclude_ids"], limit=1)
                    with self.lock:
                        current = self.jobs[job_id]
                        current["total_cards"] = matches["total"]
                        if matches["total"] and current["first_card_seconds"] is None:
                            current["first_card_seconds"] = round(time.time() - current["started_at"], 3)
                except InterruptedError:
                    raise
                except Exception as exc:
                    with self.lock:
                        self.jobs[job_id]["failed_files"] += 1
                        self.jobs[job_id]["errors"].append({"file": source["title"], "message": str(exc)[:400]})
            with self.lock:
                if self.jobs[job_id]["cancel"]:
                    raise InterruptedError()
                doc_ids = list(self.jobs[job_id]["document_ids"])
            if j["selected_sources"] and doc_ids:
                items = [{"kind": "heading", "text": "Research material for answering the argument"},
                         {"kind": "analysis", "text": "Selected Open Evidence sources are provided uncut alongside these matching excerpts. Determine which evidence answers the claim, supports it, or needs more context before drafting blocks."}]
                with self.lock:
                    current = self.jobs[job_id]
                    exclusions = [source["title"] + ": " + source["message"] for source in current["sources"] if source["status"] == "unsupported"]
                    exclusions += [error["file"] + ": " + error["message"] for error in current["errors"]]
                if exclusions:
                    items.append({"kind": "analysis", "text": "Source coverage: these selected files were NOT included in this packet or its full-source documents. Download their originals separately if needed.\n" + "\n".join(exclusions)})
                found = self.store.search(j["query"], document_ids=doc_ids, exclude_document_ids=j["exclude_ids"], limit=100)
                counts, seen_excerpts, duplicate_excerpts = {}, set(), 0
                for card in found["cards"]:
                    doc_id = card["document_id"]
                    if counts.get(doc_id, 0) >= 4:
                        continue
                    fingerprint = hashlib.sha256(" ".join(card["text"].split()).encode()).hexdigest()
                    if fingerprint in seen_excerpts:
                        duplicate_excerpts += 1
                        continue
                    indices = relevant_paragraphs(card["paragraphs"], j["query"])
                    if not indices:
                        continue
                    seen_excerpts.add(fingerprint)
                    items.append({"kind": "card", "card_id": card["id"], "paragraph_indices": indices})
                    counts[doc_id] = counts.get(doc_id, 0) + 1
                packet = self.store.save_block({"id": uid(), "title": j["packet_title"] or "Answers — " + j["query"][:160],
                    "target": j["brief"] or "Research answers to: " + j["query"], "items": items,
                    "source_documents": doc_ids})
                self._update(job_id, packet_id=packet["id"], duplicate_excerpts_skipped=duplicate_excerpts)
            elif j["selected_sources"]:
                self._update(job_id, status="failed", phase="Selected files could not be extracted. Download the uncut sources and attach them to ChatGPT.")
                return
            self._update(job_id, status="done", phase="Source batch searched", retry_seconds=0)
        except InterruptedError:
            self._update(job_id, status="cancelled", phase="Search stopped")
        except Exception as exc:
            self._update(job_id, status="failed", phase=str(exc)[:500])

    def get(self, job_id, offset=0, limit=30):
        with self.lock:
            if job_id not in self.jobs:
                return None
            result = copy.deepcopy(self.jobs[job_id])
        found = self.store.search(result["query"], document_ids=result["document_ids"],
                                  exclude_document_ids=result["exclude_ids"], offset=offset, limit=limit)
        result["cards"], result["total_cards"] = found["cards"], found["total"]
        result["next_file_offset"] = result["offset"] + result["attempted_files"]
        result["has_more_files"] = result["next_file_offset"] < result["matched_files"]
        result.pop("exclude_ids", None)
        result.pop("cancel", None)
        return result

    def cancel(self, job_id):
        with self.lock:
            if job_id not in self.jobs:
                return False
            self.jobs[job_id]["cancel"] = True
            return True
