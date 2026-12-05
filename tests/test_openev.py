import io
import json
import sqlite3
import time
import threading
import zipfile

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from fastapi.testclient import TestClient
import pytest
import requests

from roulette.app import create_app
from roulette.caselist import Caselist, UpstreamError
from roulette.docx_text import read_docx_paragraphs
from roulette.openev_search import OpenEvidenceSearch
from roulette.openev_files import search_keywords
from roulette.store import Store
from test_caselist import FakeSession


def source_bytes():
    doc = Document()
    doc.add_heading("Permafrost disease uncertainty", 4)
    doc.add_paragraph("Example Author 2025, Example Research, https://example.org/study")
    doc.add_paragraph("Permafrost disease claims depend on viability, exposure, and transmission; these are distinct mechanisms.")
    doc.add_paragraph("This study does not establish that all pathogen risks are negligible.")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


class EvidenceUpstream:
    connected = True

    def __init__(self):
        self.searches, self.downloads = [], []
        self.data = source_bytes()

    def search(self, query, shard):
        self.searches.append((query, shard))
        return {"cached": False, "results": [
            {"title": "Permafrost research.docx", "type": "file", "snippet": "Permafrost disease claims depend on viability.",
             "download_path": "openev/2025/CAMP/Permafrost research.docx", "year": 2025},
            {"title": "Legacy evidence.doc", "type": "file", "snippet": "Older disease evidence", "download_path": "openev/2013/CAMP/Legacy evidence.doc", "year": 2013},
            {"title": "Team disclosure", "type": "file", "download_path": "hspolicy25/School/file.docx"}]}

    def download(self, path, extractable_only=True):
        self.downloads.append((path, extractable_only))
        return path.rsplit("/", 1)[-1], self.data if path.endswith(".docx") else b"original legacy file bytes"


@pytest.fixture
def evidence_client(tmp_path):
    upstream = EvidenceUpstream()
    app = create_app(tmp_path / "private", upstream)
    with TestClient(app) as client:
        client.headers["X-Roulette-Token"] = app.state.token
        yield client, app, upstream


def wait_job(client, job_id):
    for _ in range(200):
        job = client.get("/api/openev/jobs/" + job_id).json()
        if job["status"] not in ("running", "waiting"):
            return job
        time.sleep(0.01)
    pytest.fail("Evidence job did not finish")


def test_fast_search_does_not_download_or_cut_files(evidence_client):
    client, app, upstream = evidence_client
    r = client.get("/api/openev/search", params={"q": "permafrost disease", "year": "all"})
    assert r.status_code == 200
    assert len(r.json()["files"]) == 2
    assert upstream.searches == [("permafrost disease", "openev")]
    assert upstream.downloads == []
    assert app.state.store.stats()["documents"] == 0
    assert r.json()["files"][0]["matched_terms"] == ["permafrost", "disease"]


def test_year_search_constrains_provider_and_checks_original_paths(evidence_client):
    client, _, upstream = evidence_client
    response = client.get("/api/openev/search", params={"q": "disease", "year": "2025"}).json()
    assert upstream.searches == [("(disease) AND year:2025", "openev-2025")]
    assert len(response["files"]) == 1
    assert response["files"][0]["year"] == 2025
    assert upstream.downloads == []


def test_source_selection_and_brief_survive_app_restart(tmp_path):
    home = tmp_path / "private"
    draft = {"query": "permafrost disease", "brief": "Draft a 2NC block", "title": "Disease answers", "sources": [
        {"download_path": "openev/2025/CAMP/source.docx", "title": "source.docx", "year": 2025}]}
    app = create_app(home, EvidenceUpstream())
    with TestClient(app) as client:
        client.headers["X-Roulette-Token"] = app.state.token
        assert client.put("/api/research-draft", json=draft).status_code == 200
    reopened = create_app(home, EvidenceUpstream())
    with TestClient(reopened) as client:
        client.headers["X-Roulette-Token"] = reopened.state.token
        saved = client.get("/api/research-draft").json()
        assert saved["brief"] == draft["brief"]
        assert saved["sources"][0]["download_path"] == draft["sources"][0]["download_path"]


def test_original_download_is_unchanged_and_cached(evidence_client):
    client, app, upstream = evidence_client
    path = "openev/2025/CAMP/Permafrost research.docx"
    original = client.get("/api/openev/original", params={"path": path})
    assert original.content == upstream.data
    assert client.get("/api/openev/original", params={"path": path}).content == original.content
    assert len(upstream.downloads) == 1
    archive = client.post("/api/openev/originals", json={"paths": [path, "openev/2013/CAMP/Legacy evidence.doc"]})
    assert archive.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        assert sorted(z.read(name) for name in z.namelist()) == sorted([upstream.data, b"original legacy file bytes"])
    assert app.state.store.stats()["cards"] == 0
    assert client.get("/api/openev/original", params={"path": "hspolicy25/private.docx"}).status_code == 400


def test_mentions_have_real_locations_and_do_not_create_cards(evidence_client):
    client, app, upstream = evidence_client
    response = client.get("/api/openev/mentions", params={
        "path": "openev/2025/CAMP/Permafrost research.docx", "q": "find cards about permafrost disease"})
    assert response.status_code == 200
    result = response.json()
    assert result["total_matches"] == 2
    assert result["matches"][0]["location"] == "Word paragraph 1"
    assert "viability, exposure, and transmission" in result["matches"][1]["text"]
    assert app.state.store.stats()["cards"] == 0
    assert client.get("/api/openev/mentions", params={"path": "openev/2013/CAMP/Legacy evidence.doc", "q": "disease"}).status_code == 400


@pytest.mark.parametrize("query, expected", [
    ("please find cards about permafrost disease", "permafrost disease"),
    ('"Arctic Council" AND cooperation', '"Arctic Council" AND cooperation'),
    ("find evidence on resource extraction?", "resource extraction"),
])
def test_search_removes_request_filler_but_preserves_topic(query, expected):
    assert search_keywords(query) == expected


def test_empty_request_does_not_search_everything(evidence_client):
    client, _, upstream = evidence_client
    assert client.get("/api/openev/search", params={"q": "find cards please"}).status_code == 400
    assert upstream.searches == []


def test_uploaded_case_suggestions_keep_the_actual_legal_mechanism():
    from roulette.evidence import suggest_queries
    suggestions = suggest_queries([
        {"heading": True, "text": "Open Source---TOC Octas"},
        {"heading": True, "text": "FTCA (or Federal Tort Claims Act) cases overwhelmingly favor the government due to hypothetical policy immunity. The CP replaces this with liability, revitalizing accountable governance."},
        {"heading": False, "text": "An unrelated term occurs frequently. " * 20},
    ])
    assert suggestions[0] == '"Federal Tort Claims Act"'
    assert not any("Open Source" in q for q in suggestions)
    assert all(len(q) <= 160 for q in suggestions)


@pytest.mark.parametrize("path", ["openev/2025/../secret.docx", "openev/2025/C:/secret.docx", "openev/2025/CAMP\\secret.docx", "openev/2025/" + "a" * 2100])
def test_original_rejects_invalid_paths_before_upstream(evidence_client, path):
    client, _, upstream = evidence_client
    assert client.get("/api/openev/original", params={"path": path}).status_code in (400, 422)
    assert upstream.downloads == []


def test_duplicate_selection_prepares_one_source(evidence_client):
    client, _, upstream = evidence_client
    source = client.get("/api/openev/search", params={"q": "permafrost"}).json()["files"][0]
    job_id = client.post("/api/openev/answer", json={"query": "permafrost", "brief": "Answer disease", "sources": [source, source]}).json()["id"]
    job = wait_job(client, job_id)
    assert job["matched_files"] == 1
    assert len(job["document_ids"]) == 1
    assert len(upstream.downloads) == 1


def test_cancel_during_download_does_not_create_a_packet(tmp_path):
    entered, release = threading.Event(), threading.Event()
    class Blocking(EvidenceUpstream):
        def download(self, path, extractable_only=True):
            entered.set()
            assert release.wait(5)
            return super().download(path, extractable_only)
    app = create_app(tmp_path, Blocking())
    with TestClient(app) as client:
        client.headers["X-Roulette-Token"] = app.state.token
        source = client.get("/api/openev/search", params={"q": "permafrost"}).json()["files"][0]
        job_id = client.post("/api/openev/answer", json={"query": "permafrost", "brief": "Answer the argument", "sources": [source]}).json()["id"]
        assert entered.wait(5)
        assert client.post(f"/api/openev/jobs/{job_id}/cancel").status_code == 200
        release.set()
        job = wait_job(client, job_id)
        assert job["status"] == "cancelled"
        assert app.state.store.stats()["blocks"] == 0


def test_rate_limit_wait_reports_progress_then_retries(evidence_client):
    client, app, upstream = evidence_client
    attempts = []
    original = upstream.download
    def limited(path, extractable_only=True):
        attempts.append(path)
        if len(attempts) == 1:
            raise UpstreamError("Wait", 429, retry_after=1)
        return original(path, extractable_only)
    upstream.download = limited
    source = client.get("/api/openev/search", params={"q": "permafrost"}).json()["files"][0]
    job_id = client.post("/api/openev/answer", json={"query": "permafrost", "brief": "Answer the argument", "sources": [source]}).json()["id"]
    for _ in range(100):
        job = client.get(f"/api/openev/jobs/{job_id}").json()
        if job["status"] == "waiting":
            break
        time.sleep(.005)
    assert job["retry_seconds"] == 1
    assert wait_job(client, job_id)["status"] == "done"
    assert len(attempts) == 2


def test_answer_prepares_full_sources_and_a_grounded_handoff(evidence_client):
    client, app, upstream = evidence_client
    sources = client.get("/api/openev/search", params={"q": "permafrost disease"}).json()["files"]
    r = client.post("/api/openev/answer", json={"query": "permafrost disease", "brief": "Answer the claim that permafrost disease inevitably causes extinction. Draft a 2NC block, and flag missing warrants.", "sources": [sources[0]]})
    assert r.status_code == 200
    job = wait_job(client, r.json()["id"])
    assert job["status"] == "done", job
    packet = client.get("/api/blocks/" + job["packet_id"]).json()
    assert len(packet["source_documents"]) == 1
    assert any(i["kind"] == "card" for i in packet["items"])
    handoff = client.get(f"/api/blocks/{packet['id']}/handoff").json()["text"]
    assert "FULL SOURCE DOCUMENTS (UNCUT)" in handoff
    assert "answers" in handoff and "2NC" in handoff
    assert "Permafrost research.docx" in handoff
    bundled = client.get(f"/api/blocks/{packet['id']}/bundle")
    with zipfile.ZipFile(io.BytesIO(bundled.content)) as z:
        assert z.read(next(n for n in z.namelist() if n.startswith("Sources/"))) == upstream.data
    assert upstream.searches == [("permafrost disease", "openev")]
    assert len(upstream.downloads) == 1


def test_google_handoff_contains_full_source_links(evidence_client, monkeypatch):
    client, app, upstream = evidence_client
    source = client.get("/api/openev/search", params={"q": "permafrost"}).json()["files"][0]
    job_id = client.post("/api/openev/answer", json={"query": "permafrost", "brief": "Draft answers", "sources": [source]}).json()["id"]
    packet_id = wait_job(client, job_id)["packet_id"]
    monkeypatch.setattr(app.state.google, "folder", lambda: "folder123")
    calls = []
    def create(name, data, folder):
        calls.append((name, data))
        return {"id": str(len(calls)), "name": name, "url": "https://docs.google.com/document/d/" + str(len(calls)) + "/edit"}
    monkeypatch.setattr(app.state.google, "create_doc", create)
    r = client.post(f"/api/blocks/{packet_id}/google")
    assert r.status_code == 200, r.text
    assert len(r.json()["sources"]) == 1
    assert calls[0][1] == upstream.data
    prompt = Document(io.BytesIO(calls[-1][1]))
    assert "https://docs.google.com/document/d/1/edit" in "\n".join(p.text for p in prompt.paragraphs)
    assert client.post(f"/api/blocks/{packet_id}/google").status_code == 200
    assert len(calls) == 3


def test_legacy_files_can_download_but_are_not_claimed_as_extracted(evidence_client):
    client, _, _ = evidence_client
    source = client.get("/api/openev/search", params={"q": "disease"}).json()["files"][1]
    job_id = client.post("/api/openev/answer", json={"query": "disease", "brief": "Answer disease claims", "sources": [source]}).json()["id"]
    job = wait_job(client, job_id)
    assert job["status"] == "failed" and job["unsupported_files"] == 1
    assert job["cards"] == []


def test_partial_preparation_records_excluded_sources_in_the_handoff(evidence_client):
    client, _, _ = evidence_client
    sources = client.get("/api/openev/search", params={"q": "disease"}).json()["files"]
    job_id = client.post("/api/openev/answer", json={"query": "disease", "brief": "Answer disease", "sources": sources}).json()["id"]
    job = wait_job(client, job_id)
    assert job["status"] == "done" and job["unsupported_files"] == 1
    packet = client.get("/api/blocks/" + job["packet_id"]).json()
    assert len(packet["source_documents"]) == 1
    handoff = client.get(f"/api/blocks/{packet['id']}/handoff").json()["text"]
    assert "Legacy evidence.doc" in handoff and "NOT included" in handoff


def test_empty_source_scope_never_searches_other_documents(tmp_path):
    store = Store(tmp_path)
    from roulette.evidence import extract
    data = source_bytes()
    cards, warning = extract("source.docx", data)
    doc = store.add_document("source.docx", data, cards, warning)
    assert store.search("permafrost", document_ids=[])["total"] == 0
    assert store.search("permafrost", exclude_document_ids=[doc["id"]])["total"] == 0


def test_windowed_parser_preserves_text_tabs_hyperlinks_and_breaks():
    doc = Document()
    p = doc.add_paragraph("A")
    p.add_run().add_break(WD_BREAK.PAGE)
    p.add_run("B").add_break()
    p.add_run("C").add_tab()
    p.add_run("D")
    link = OxmlElement("w:hyperlink")
    run, text = OxmlElement("w:r"), OxmlElement("w:t")
    text.text = " linked words"
    run.append(text); link.append(run); p._p.append(link)
    out = io.BytesIO(); doc.save(out)
    result = read_docx_paragraphs(out.getvalue())
    assert result[0]["text"] == p.text
    assert result[0]["source_paragraph"] == 1


def test_long_bold_card_tag_is_not_misnamed_as_the_speech_header():
    from roulette.evidence import extract
    doc = Document()
    doc.add_heading("1NC", 2)
    tag = "Arctic military securitization marginalizes indigenous human security. " * 5
    doc.add_paragraph().add_run(tag).bold = True
    doc.add_paragraph("Example Author 2021, Example Book, https://example.org/book")
    doc.add_paragraph("The source explains a distinct mechanism of insecurity.")
    out = io.BytesIO(); doc.save(out)
    cards, _ = extract("long-tag.docx", out.getvalue())
    assert len(cards) == 1
    assert cards[0]["title"] == tag.strip()
    assert cards[0]["paragraphs"][-1]["text"] == "The source explains a distinct mechanism of insecurity."


def test_identical_excerpts_across_different_originals_are_consolidated(evidence_client):
    client, app, upstream = evidence_client
    doc = Document(io.BytesIO(upstream.data))
    doc.core_properties.title = "Different original, same evidence"
    out = io.BytesIO(); doc.save(out)
    second = out.getvalue()
    assert second != upstream.data
    original_download = upstream.download
    upstream.download = lambda path, extractable_only=True: ("Another file.docx", second) if "Another" in path else original_download(path, extractable_only)
    source = client.get("/api/openev/search", params={"q": "permafrost disease"}).json()["files"][0]
    another = {**source, "download_path": "openev/2025/CAMP/Another file.docx", "title": "Another file.docx"}
    job_id = client.post("/api/openev/answer", json={"query": "permafrost disease", "brief": "Answer disease", "sources": [source, another]}).json()["id"]
    job = wait_job(client, job_id)
    assert job["status"] == "done"
    packet = client.get("/api/blocks/" + job["packet_id"]).json()
    assert len(packet["source_documents"]) == 2
    assert sum(i["kind"] == "card" for i in packet["items"]) == 1
    assert job["duplicate_excerpts_skipped"] == 1


def test_existing_packet_migrates_without_losing_content(tmp_path):
    path = tmp_path / "library.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE blocks(id TEXT PRIMARY KEY,title TEXT,target TEXT,items TEXT,updated TEXT)")
        db.execute("INSERT INTO blocks VALUES(?,?,?,?,?)", ("old", "Existing packet", "Existing target", '[{"kind":"analysis","text":"keep me"}]', "old date"))
    store = Store(tmp_path)
    packet = store.block("old")
    assert packet["source_documents"] == []
    assert packet["items"][0]["text"] == "keep me"


@pytest.mark.parametrize("failure, expected", [(requests.Timeout(), "timed out"),
    (requests.exceptions.SSLError(), "secure connection"), (requests.ConnectionError("WinError 10013 Permission denied"), "blocked the connection")])
def test_connection_errors_explain_the_failure(failure, expected):
    class Broken(FakeSession):
        def request(self, *args, **kwargs):
            raise failure
    with pytest.raises(UpstreamError, match=expected):
        Caselist(Broken()).check_connection()
