import io
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .caselist import Caselist, UpstreamError
from .evidence import MAX_FILE, SUPPORTED, export_docx, extract, paragraphs_from_file, suggest_queries, relevant_paragraphs
from .store import Store, uid
from .google_drive import GoogleDrive
from .handoff import PROMPT_TITLE, make_prompt, prompt_docx
from .openev_files import OpenEvidenceFiles, search_keywords
from .openev_search import OpenEvidenceSearch

STATIC = Path(__file__).parent / "static"


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=300)
    password: str = Field(min_length=1, max_length=1000)


class Settings(BaseModel):
    folder: str = Field(default="", max_length=2000)


class RemoteImport(BaseModel):
    path: str = Field(min_length=1, max_length=2000)
    source_url: str = Field(default="", max_length=3000)


class CardEdit(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    citation: str = Field(default="", max_length=4000)
    tags: str = Field(default="", max_length=1000)
    notes: str = Field(default="", max_length=10000)
    reviewed: bool = False


class Item(BaseModel):
    kind: str
    text: str = Field(default="", max_length=30000)
    card_id: str = Field(default="", max_length=100)
    ai: bool = False
    paragraph_indices: list[int] = Field(default_factory=list, max_length=500)


class Block(BaseModel):
    id: str = Field(default="", max_length=100, pattern=r"^[a-zA-Z0-9_-]*$")
    title: str = Field(min_length=1, max_length=300)
    target: str = Field(default="", max_length=12000)
    items: list[Item] = Field(default_factory=list, max_length=200)
    source_documents: list[str] = Field(default_factory=list, max_length=10)


class EvidenceSource(BaseModel):
    download_path: str = Field(min_length=1, max_length=2000)
    title: str = Field(min_length=1, max_length=500)
    year: str | int | None = None
    snippet: str = Field(default="", max_length=10000)


class AnswerResearch(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    brief: str = Field(min_length=1, max_length=12000)
    title: str = Field(default="", max_length=300)
    sources: list[EvidenceSource] = Field(min_length=1, max_length=6)


class ResearchDraft(BaseModel):
    query: str = Field(default="", max_length=300)
    brief: str = Field(default="", max_length=12000)
    title: str = Field(default="", max_length=300)
    sources: list[EvidenceSource] = Field(default_factory=list, max_length=6)


class OriginalSources(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=6)


class CaseRequest(BaseModel):
    document_id: str


def safe_name(name):
    return re.sub(r'[^\w .()-]', "_", name, flags=re.UNICODE).strip(" .")[:120] or "Untitled"


def create_app(home=None, upstream=None):
    app = FastAPI(title="Caselist Roulette local API", version="1.0.0", docs_url=None, redoc_url=None)
    store, upstream = Store(home), upstream or Caselist()
    token = secrets.token_urlsafe(32)
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="roulette-import")
    jobs, jobs_lock = {}, threading.Lock()
    app.state.store, app.state.upstream, app.state.token = store, upstream, token
    google = GoogleDrive(store)
    app.state.google = google
    openev_files = OpenEvidenceFiles(store, upstream)
    evidence_search = OpenEvidenceSearch(store, upstream, openev_files)
    app.state.evidence_search = evidence_search
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Cross-origin requests are not allowed."}, status_code=403)
        if request.url.path.startswith("/api/") and not secrets.compare_digest(request.headers.get("x-roulette-token", ""), token):
            return JSONResponse({"detail": "Open the app locally and reload this page."}, status_code=403)
        try:
            size = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"detail": "Invalid request size."}, status_code=400)
        if size > MAX_FILE + 1024 * 1024:
            return JSONResponse({"detail": "Requests must be smaller than 26 MB."}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response

    @app.exception_handler(UpstreamError)
    async def upstream_error(request, exc):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.exception_handler(ValueError)
    async def value_error(request, exc):
        return JSONResponse({"detail": str(exc)[:1000]}, status_code=400)

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (STATIC / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", token)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/api/status")
    def status():
        return {"stats": store.stats(), "connected": upstream.connected,
                "folder": store.get_setting("folder"), "data_dir": str(store.home), "google": google.status()}

    @app.post("/api/google/configure")
    def google_configure(file: UploadFile = File(...)):
        data = file.file.read(20000)
        try:
            config = json.loads(data)
        except ValueError as exc:
            raise ValueError("Choose the JSON downloaded for your Google OAuth Desktop client.") from exc
        if not isinstance(config, dict):
            raise ValueError("Invalid OAuth client JSON.")
        google.configure(config)
        return google.status()

    @app.post("/api/google/connect")
    def google_connect(request: Request):
        return {"url": google.begin(str(request.base_url))}

    @app.get("/oauth/google/callback", response_class=HTMLResponse)
    def google_callback(state: str = "", code: str = "", error: str = ""):
        if error:
            return HTMLResponse("<h1>Google sign-in was not completed</h1><p>Return to Caselist Roulette and try again.</p><a href='/#settings'>Return to app</a>", status_code=400)
        google.callback(state, code)
        return "<h1>Google Drive connected</h1><p>You can close this tab or return to the app.</p><a href='/#settings'>Return to Caselist Roulette</a>"

    @app.post("/api/google/disconnect")
    def google_disconnect():
        google.disconnect()
        return google.status()

    @app.put("/api/settings")
    def settings(body: Settings):
        folder = ""
        if body.folder.strip():
            path = Path(body.folder).expanduser().resolve()
            if not path.is_dir():
                raise ValueError("Choose an existing local or Drive-synced folder.")
            if path == store.home.resolve() or path in store.home.resolve().parents or store.home.resolve() in path.parents:
                raise ValueError("Choose an evidence folder outside the app's private data directory.")
            folder = str(path)
        store.set_setting("folder", folder)
        return status()

    @app.post("/api/folder-picker")
    def folder_picker():
        try:
            command = [sys.executable, "--pick-folder"] if getattr(sys, "frozen", False) else [sys.executable, "-m", "roulette.dialog"]
            flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
            result = subprocess.run(command, capture_output=True, text=True, timeout=120, **flags)
            if result.returncode != 0:
                raise ValueError("Folder picker is unavailable. Paste a folder path in Settings instead.")
            return {"folder": result.stdout.strip()}
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Folder picker could not open. Paste a folder path in Settings instead.") from exc

    @app.post("/api/login")
    def login(body: Credentials):
        return upstream.login(body.username.strip(), body.password)

    @app.post("/api/logout")
    def logout():
        upstream.logout()
        return {"connected": False}

    @app.get("/api/caselists")
    def caselists():
        return upstream.caselists()

    @app.get("/api/connection-check")
    def connection_check():
        return upstream.check_connection()

    @app.get("/api/scout")
    def scout(shard: str = Query(min_length=1, max_length=60), kind: str = "schools",
              school: str = Query(default="", max_length=250), team: str = Query(default="", max_length=250), side: str = ""):
        return upstream.browse(shard, kind, school, team, side)

    @app.get("/api/remote-search")
    def remote_search(q: str = Query(min_length=1, max_length=300), shard: str = Query(min_length=1, max_length=60)):
        return upstream.search(q.strip(), shard)

    @app.get("/api/openev/search")
    def search_openev(q: str = Query(min_length=1, max_length=300), year: str = "all"):
        return openev_files.search(q.strip(), year)

    @app.get("/api/research-draft")
    def research_draft():
        return json.loads(store.get_setting("research_draft", "{}"))

    @app.put("/api/research-draft")
    def save_research_draft(body: ResearchDraft):
        data = body.model_dump()
        store.set_setting("research_draft", json.dumps(data, ensure_ascii=False))
        return data

    @app.get("/api/openev/original")
    def download_openev(path: str = Query(min_length=1, max_length=2000)):
        raw = openev_files.original(path)
        return FileResponse(raw["local_path"], filename=raw["name"], media_type="application/octet-stream")

    @app.get("/api/openev/mentions")
    def source_mentions(path: str = Query(min_length=1, max_length=2000), q: str = Query(min_length=1, max_length=300)):
        return openev_files.mentions(path, q)

    @app.post("/api/openev/originals")
    def download_originals(body: OriginalSources):
        path = store.home / "exports" / (uid() + "-uncut-sources.zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
            for source_path in dict.fromkeys(body.paths):
                raw = openev_files.original(source_path)
                name = safe_name(Path(raw["name"]).stem) + "-" + raw["sha256"][:8] + Path(raw["name"]).suffix.lower()
                archive.write(raw["local_path"], name)
        return FileResponse(path, filename="OpenEvidence-uncut-sources.zip", media_type="application/zip")

    @app.post("/api/openev/answer")
    def prepare_answer(body: AnswerResearch):
        sources = list({s.download_path: s.model_dump() for s in body.sources}.values())
        if any(not s["download_path"].startswith("openev/") for s in sources):
            raise ValueError("Select Open Evidence files for this workflow.")
        return evidence_search.start(search_keywords(body.query), selected_sources=sources, batch_size=len(sources),
                                     brief=body.brief, title=body.title)

    @app.get("/api/openev/jobs/{job_id}")
    def evidence_job(job_id: str, offset: int = Query(default=0, ge=0), limit: int = Query(default=30, ge=1, le=100)):
        result = evidence_search.get(job_id, offset, limit)
        if not result:
            raise HTTPException(404, "Research job not found.")
        return result

    @app.post("/api/openev/jobs/{job_id}/cancel")
    def cancel_evidence_job(job_id: str):
        if not evidence_search.cancel(job_id):
            raise HTTPException(404, "Research job not found.")
        return {"cancelled": True}

    def import_data(name, data, source="upload", source_url=""):
        cards, warning = extract(name, data)
        return store.add_document(name, data, cards, warning, source, source_url)

    @app.post("/api/import")
    def import_file(file: UploadFile = File(...)):
        data = file.file.read(MAX_FILE + 1)
        name = Path((file.filename or "document").replace("\\", "/")).name
        try:
            return import_data(name, data)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Could not read this document. Re-save it as .docx, .pdf, or UTF-8 text and try again.") from exc

    @app.post("/api/remote-import")
    def remote_import(body: RemoteImport):
        name, data = upstream.download(body.path)
        url = body.source_url if body.source_url.startswith("https://opencaselist.com/") else "https://opencaselist.com/"
        return import_data(name, data, "opencaselist", url)

    @app.get("/api/documents")
    def documents():
        return store.documents()

    @app.get("/api/documents/{doc_id}/original")
    def original(doc_id: str):
        doc = store.document(doc_id)
        if not doc:
            raise HTTPException(404, "Document not found.")
        return FileResponse(store.home / "originals" / doc["filename"], filename=doc["name"])

    @app.get("/api/cards")
    def cards(q: str = Query(default="", max_length=500), tag: str = Query(default="", max_length=100),
              document_id: str = "", offset: int = Query(default=0, ge=0), limit: int = Query(default=40, ge=1, le=100)):
        return store.search(q, tag, document_id, offset, limit)

    def get_card(card_id):
        card = store.card(card_id)
        if not card:
            raise HTTPException(404, "Card not found.")
        return card

    @app.get("/api/cards/{card_id}")
    def card(card_id: str):
        return get_card(card_id)

    @app.put("/api/cards/{card_id}")
    def edit_card(card_id: str, body: CardEdit):
        get_card(card_id)
        tags = ",".join(dict.fromkeys(t.strip().lower() for t in body.tags.split(",") if t.strip()))
        store.update_card(card_id, body.title, body.citation, tags, body.notes, body.reviewed)
        return get_card(card_id)

    @app.post("/api/case-queries")
    def case_queries(body: CaseRequest):
        doc = store.document(body.document_id)
        if not doc:
            raise HTTPException(404, "Document not found.")
        paragraphs, _ = paragraphs_from_file(doc["name"], (store.home / "originals" / doc["filename"]).read_bytes())
        return {"queries": suggest_queries(paragraphs),
                "summary": "Search suggestions from headings and frequent terms. Edit these to target the answers you need."}

    @app.get("/api/passages")
    def passages(document_id: str, q: str = Query(default="", max_length=500)):
        found = store.search(q, document_id=document_id, limit=30)
        return {"total": found["total"], "cards": [
            {**c, "paragraph_indices": relevant_paragraphs(c["paragraphs"], q)} for c in found["cards"]]}

    def validate_block(body):
        for doc_id in body.source_documents:
            if not store.document(doc_id):
                raise ValueError("A source document is no longer available in the local library.")
        for item in body.items:
            if item.kind not in ("card", "heading", "analysis"):
                raise ValueError("Block items must be cards, headings, or analysis.")
            if item.kind == "card":
                card = get_card(item.card_id)
                if any(i < 0 or i >= len(card["paragraphs"]) for i in item.paragraph_indices):
                    raise ValueError("A selected passage no longer exists in this document.")
        return {**body.model_dump(), "id": body.id or uid()}

    @app.get("/api/blocks")
    def blocks():
        return store.blocks()

    @app.post("/api/blocks")
    def save_block(body: Block):
        return store.save_block(validate_block(body))

    @app.get("/api/blocks/{block_id}")
    def get_block(block_id: str):
        block = store.block(block_id)
        if not block:
            raise HTTPException(404, "Block not found.")
        return block

    def block_bytes(block_id):
        block = get_block(block_id)
        selected = {i["card_id"]: get_card(i["card_id"]) for i in block["items"] if i["kind"] == "card"}
        return block, export_docx(block, selected)

    def packet_cards(block):
        return {i["card_id"]: get_card(i["card_id"]) for i in block["items"] if i["kind"] == "card"}

    def packet_sources(block):
        sources = []
        for doc_id in block.get("source_documents", []):
            doc = store.document(doc_id)
            if not doc:
                raise ValueError("A full source document is no longer available. Review the packet before exporting.")
            sources.append(doc)
        return sources

    @app.get("/api/blocks/{block_id}/handoff")
    def handoff(block_id: str):
        block = get_block(block_id)
        return {"text": make_prompt(block, cards=packet_cards(block), sources=packet_sources(block))}

    @app.get("/api/blocks/{block_id}/bundle")
    def bundle(block_id: str):
        block, data = block_bytes(block_id)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(safe_name(block["title"]) + " — Research Packet.docx", data)
            prompt = make_prompt(block, cards=packet_cards(block), sources=packet_sources(block))
            z.writestr(PROMPT_TITLE + ".docx", prompt_docx(prompt))
            z.writestr("READ ME.txt", "Open the research packet and handoff in ChatGPT. Ask it to use the handoff to draft your blocks.\nThis bundle contains research excerpts and instructions, not automatically verified debate evidence.\n")
            for source in packet_sources(block):
                source_name = safe_name(Path(source["name"]).stem) + "-" + source["hash"][:8] + Path(source["name"]).suffix.lower()
                z.write(store.home / "originals" / source["filename"], "Sources/" + source_name)
        return Response(buffer.getvalue(), media_type="application/zip", headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(safe_name(block["title"]) + ".zip")})

    @app.post("/api/blocks/{block_id}/google")
    def publish_google(block_id: str):
        block, data = block_bytes(block_id)
        # Retry safely if the research doc succeeded but the handoff doc failed.
        with google.lock:
            folder = google.folder()
            content = {k: v for k, v in block.items() if k != "updated"}
            manifest = {k: {field: c[field] for field in ("title", "citation", "paragraphs", "reviewed", "document_name", "source_url")}
                        for k, c in packet_cards(block).items()}
            full_sources = packet_sources(block)
            source_manifest = [{"id": d["id"], "hash": d["hash"]} for d in full_sources]
            digest = hashlib.sha256(json.dumps([content, manifest, folder, source_manifest], sort_keys=True).encode()).hexdigest()
            key = "google_publish_" + digest
            record = json.loads(store.get_setting(key, "{}"))
            if full_sources and not record.get("sources"):
                links = []
                for source in full_sources:
                    source_key = "google_source_" + hashlib.sha256((folder + source["hash"]).encode()).hexdigest()
                    link = json.loads(store.get_setting(source_key, "{}"))
                    if not link:
                        original = (store.home / "originals" / source["filename"]).read_bytes()
                        if Path(source["name"]).suffix.lower() == ".docx":
                            docx_data = original
                        else:
                            paragraphs, _ = paragraphs_from_file(source["name"], original)
                            docx_data = prompt_docx(source["name"] + "\n\n" + "\n\n".join(p["text"] for p in paragraphs))
                        link = google.create_doc("Full Source — " + source["name"], docx_data, folder)
                        store.set_setting(source_key, json.dumps(link))
                    links.append({**link, "name": source["name"]})
                record["sources"] = links
                store.set_setting(key, json.dumps(record))
            if not record.get("research"):
                record["research"] = google.create_doc(block["title"] + " — Research Packet", data, folder)
                store.set_setting(key, json.dumps(record))
            if not record.get("handoff"):
                text = make_prompt(block, record["research"]["url"], packet_cards(block), sources=record.get("sources", []))
                record["handoff"] = google.create_doc(PROMPT_TITLE + " — " + block["title"], prompt_docx(text), folder)
                store.set_setting(key, json.dumps(record))
        return {**record, "folder_url": "https://drive.google.com/drive/folders/" + folder,
                "chatgpt_prompt": "Read the research and handoff Google Docs, including the full source documents linked in the handoff, and draft my requested policy debate blocks. "
                "Tell me if you cannot access either document.\nResearch: " + record["research"]["url"] +
                "\nHandoff: " + record["handoff"]["url"]}

    @app.get("/api/blocks/{block_id}/export")
    def export(block_id: str):
        block, data = block_bytes(block_id)
        filename = safe_name(block["title"]) + ".docx"
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename)})

    def shared_folder():
        value = store.get_setting("folder")
        if not value or not Path(value).is_dir():
            raise ValueError("Select an accessible team folder in Settings first.")
        return Path(value).resolve()

    @app.post("/api/blocks/{block_id}/publish")
    def publish(block_id: str):
        block, data = block_bytes(block_id)
        output = shared_folder() / "Roulette Exports"
        output.mkdir(exist_ok=True)
        filename = safe_name(block["title"]) + "-" + uid()[:8] + ".docx"
        path = output / filename
        with path.open("xb") as f:
            f.write(data)
        prompt_path = output / (path.stem + " — Prompt Backend.docx")
        with prompt_path.open("xb") as f:
            f.write(prompt_docx(make_prompt(block, cards=packet_cards(block), sources=packet_sources(block))))
        if block.get("source_documents"):
            sources_dir = output / (path.stem + " — Sources")
            sources_dir.mkdir(exist_ok=True)
            for source in packet_sources(block):
                source_name = safe_name(Path(source["name"]).stem) + "-" + source["hash"][:8] + Path(source["name"]).suffix.lower()
                with (sources_dir / source_name).open("xb") as source_output:
                    source_output.write((store.home / "originals" / source["filename"]).read_bytes())
        return {"path": str(path), "handoff_path": str(prompt_path), "message": "Saved both Word files to the team folder. Drive for desktop handles cloud sync; these are not native Google Docs."}

    @app.post("/api/documents/{doc_id}/publish")
    def publish_document(doc_id: str):
        doc = store.document(doc_id)
        if not doc:
            raise HTTPException(404, "Document not found.")
        output = shared_folder() / "Roulette Evidence"
        output.mkdir(exist_ok=True)
        path = output / (doc["hash"][:12] + "-" + safe_name(Path(doc["name"]).stem) + Path(doc["name"]).suffix.lower())
        if not path.exists():
            with path.open("xb") as f:
                f.write((store.home / "originals" / doc["filename"]).read_bytes())
        return {"path": str(path)}

    def run_scan(job_id, folder):
        def update(**values):
            with jobs_lock:
                jobs[job_id].update(values)
        seen, imported, duplicates, errors = 0, 0, 0, []
        try:
            for parent, dirs, files in os.walk(folder, followlinks=False):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("Roulette Exports", "node_modules")]
                for filename in files:
                    with jobs_lock:
                        cancelled = jobs[job_id].get("cancel", False)
                    if cancelled:
                        update(status="cancelled")
                        return
                    path = Path(parent) / filename
                    if path.suffix.lower() not in SUPPORTED or filename.startswith("~$") or path.is_symlink():
                        continue
                    seen += 1
                    if seen > 1000:
                        errors.append("Stopped after 1,000 files. Select a smaller folder to index more.")
                        update(status="done", errors=errors)
                        return
                    update(current=str(path.relative_to(folder)), scanned=seen)
                    try:
                        if folder not in path.resolve().parents:
                            continue
                        if path.stat().st_size > MAX_FILE:
                            raise ValueError("Larger than 25 MB")
                        data = path.read_bytes()
                        result = import_data(filename, data, "team-folder")
                        if result["duplicate"]:
                            duplicates += 1
                        else:
                            imported += 1
                    except Exception as exc:
                        errors.append(f"{filename}: {str(exc)[:180]}")
                    update(imported=imported, duplicates=duplicates, errors=errors[-100:])
            update(status="done", current="")
        except Exception:
            update(status="failed", errors=["Folder scan failed. Check folder access and try again."])

    @app.post("/api/scan")
    def scan():
        folder = shared_folder()
        with jobs_lock:
            if any(j["status"] == "running" for j in jobs.values()):
                raise HTTPException(409, "A folder scan is already running.")
            jobs.clear()
            job_id = uid()
            jobs[job_id] = {"id": job_id, "status": "running", "scanned": 0, "imported": 0,
                            "duplicates": 0, "errors": [], "current": ""}
        executor.submit(run_scan, job_id, folder)
        return {"id": job_id}

    @app.get("/api/jobs/{job_id}")
    def job(job_id: str):
        with jobs_lock:
            if job_id not in jobs:
                raise HTTPException(404, "Scan not found.")
            return dict(jobs[job_id])

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel(job_id: str):
        with jobs_lock:
            if job_id not in jobs:
                raise HTTPException(404, "Scan not found.")
            jobs[job_id]["cancel"] = True
        return {"cancelled": True}

    return app
