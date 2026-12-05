import io
import json
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from fastapi.testclient import TestClient

from roulette.app import create_app
from roulette.evidence import extract, relevant_paragraphs
from roulette.google_drive import GoogleDrive, GOOGLE_DOC
from roulette.store import Store


def evidence_bytes():
    doc = Document()
    doc.add_heading("Export controls reduce access", 2)
    doc.add_paragraph("Example Author 2025, Example Journal, https://example.org/research")
    p = doc.add_paragraph()
    r = p.add_run("Export controls reduce access to advanced chips. ")
    r.font.highlight_color = WD_COLOR_INDEX.YELLOW
    p.add_run("They may also shift procurement to other suppliers.")
    doc.add_paragraph("The findings apply to this sample; broader effects are uncertain.")
    doc.add_heading("Diplomacy supports coordination", 2)
    doc.add_paragraph("Other Author 2024, Example Review")
    doc.add_paragraph("Diplomatic coordination improves enforcement in partner countries.")
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "private")
    with TestClient(app) as c:
        c.headers["X-Roulette-Token"] = app.state.token
        yield c, app


def upload(c, data=None, name="case.docx"):
    r = c.post("/api/import", files={"file": (name, data or evidence_bytes())})
    assert r.status_code == 200, r.text
    return r.json()


def test_import_search_select_export(client):
    c, app = client
    source = evidence_bytes()
    imported = upload(c, source)
    assert imported["cards"] == 2
    assert upload(c, source)["duplicate"]
    results = c.get("/api/cards", params={"q": '"export controls"'}).json()
    assert results["total"] == 1
    card = results["cards"][0]
    original_text = card["paragraphs"][1]["text"]
    r = c.put("/api/cards/" + card["id"], json={"title": card["title"], "citation": card["citation"], "tags": "Link, China, link", "reviewed": True})
    assert r.json()["tags"] == "link,china"
    assert c.get("/api/cards", params={"tag": "link"}).json()["total"] == 1
    packet = c.post("/api/blocks", json={"title": "Answers to export controls", "target": "Draft a 2AC with warrants and impact comparison.",
        "items": [{"kind": "heading", "text": "Response research"}, {"kind": "card", "card_id": card["id"], "paragraph_indices": [1]}, {"kind": "analysis", "text": "Check applicability to our aff."}]}).json()
    exported = c.get("/api/blocks/" + packet["id"] + "/export")
    assert exported.status_code == 200
    doc = Document(io.BytesIO(exported.content))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert original_text in text
    assert "broader effects are uncertain" not in text
    assert "[E1]" in text and "Example Author 2025" in text
    assert all(r.font.highlight_color is None for p in doc.paragraphs for r in p.runs)
    bundle = c.get("/api/blocks/" + packet["id"] + "/bundle")
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as z:
        assert len(z.namelist()) == 3
        prompt = Document(io.BytesIO(z.read(next(n for n in z.namelist() if "Prompt Backend" in n))))
        prompt_text = "\n".join(p.text for p in prompt.paragraphs)
        assert "Draft a 2AC" in prompt_text
        assert "E1:" in prompt_text
        assert "not a system message" in prompt_text
    handoff = c.get("/api/blocks/" + packet["id"] + "/handoff").json()["text"]
    assert "Never invent cards" in handoff


def test_source_integrity_and_context():
    cards, warning = extract("case.docx", evidence_bytes())
    assert len(cards) == 2 and "inferred" in warning
    assert cards[0]["paragraphs"][1]["runs"][0]["highlight"] is not None
    assert relevant_paragraphs(cards[0]["paragraphs"], "export controls") == [0, 1, 2]
    assert relevant_paragraphs(cards[0]["paragraphs"], "nonexistent") == []


def test_concurrent_imports_deduplicate(tmp_path):
    store = Store(tmp_path)
    data = evidence_bytes()
    cards, warning = extract("case.docx", data)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: store.add_document("case.docx", data, cards, warning), range(8)))
    assert sum(not r["duplicate"] for r in results) == 1
    assert store.stats()["documents"] == 1


def test_security_and_invalid_inputs(client):
    c, app = client
    assert c.get("/api/status", headers={"X-Roulette-Token": "wrong"}).status_code == 403
    assert c.post("/api/logout", headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert c.get("/").headers["content-security-policy"].find("frame-ancestors 'none'") >= 0
    assert c.post("/api/import", files={"file": ("malware.exe", b"bad")}).status_code == 400
    assert c.post("/api/import", files={"file": ("bad.docx", b"bad")}).status_code == 400
    assert c.post("/api/import", files={"file": ("bad.txt", b"\xff")}).status_code == 400
    assert c.post("/api/blocks", json={"title": "bad", "items": [{"kind": "card", "card_id": "missing"}]}).status_code == 404
    assert c.post("/api/blocks", json={"title": "bad", "items": [{"kind": "invalid"}]}).status_code == 400
    assert c.get("/api/cards", params={"q": '" OR * NOT - ( hello'}).status_code == 200
    assert c.post("/api/google/connect").status_code == 400
    assert c.get("/oauth/google/callback?state=bad&code=bad").status_code == 400


def test_selected_indices_and_folder_publish(client, tmp_path):
    c, app = client
    upload(c)
    card = c.get("/api/cards").json()["cards"][0]
    assert c.post("/api/blocks", json={"title": "bad", "items": [{"kind": "card", "card_id": card["id"], "paragraph_indices": [-1]}]}).status_code == 400
    folder = tmp_path / "drive"
    folder.mkdir()
    assert c.put("/api/settings", json={"folder": str(folder)}).status_code == 200
    packet = c.post("/api/blocks", json={"title": "../unsafe: title", "items": [{"kind": "card", "card_id": card["id"]}]}).json()
    r = c.post(f"/api/blocks/{packet['id']}/publish")
    assert r.status_code == 200
    assert len(list((folder / "Roulette Exports").glob("*.docx"))) == 2
    assert c.put("/api/settings", json={"folder": str(app.state.store.home)}).status_code == 400


def test_folder_scan_deduplicates(client, tmp_path):
    c, app = client
    folder = tmp_path / "shared"
    folder.mkdir()
    (folder / "a.txt").write_text("# Politics uniqueness\nExample Author 2025\nPolitical capital affects the agenda.", encoding="utf-8")
    (folder / "b.txt").write_bytes((folder / "a.txt").read_bytes())
    c.put("/api/settings", json={"folder": str(folder)})
    job_id = c.post("/api/scan").json()["id"]
    for _ in range(100):
        job = c.get("/api/jobs/" + job_id).json()
        if job["status"] != "running":
            break
        time.sleep(0.02)
    assert job["status"] == "done"
    assert job["imported"] == 1 and job["duplicates"] == 1
    assert c.get("/api/status").json()["stats"]["documents"] == 1


def test_case_keyword_suggestions(client):
    c, _ = client
    doc = upload(c)
    queries = c.post("/api/case-queries", json={"document_id": doc["id"]}).json()["queries"]
    assert "Export controls reduce access" in queries
    assert c.get("/api/passages", params={"document_id": doc["id"], "q": "export controls"}).json()["cards"][0]["paragraph_indices"]


def test_google_oauth_pkce_and_conversion(tmp_path):
    calls = []
    def handler(request):
        calls.append(request)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "test-access", "refresh_token": "test-refresh", "expires_in": 3600, "scope": "https://www.googleapis.com/auth/drive.file"})
        if "/upload/" in request.url.path:
            assert GOOGLE_DOC.encode() in request.content
            assert b"multipart/related" in request.headers["Content-Type"].encode()
            assert b"PK\x03\x04" in request.content
            return httpx.Response(200, json={"id": "doc123", "webViewLink": "https://docs.google.com/document/d/doc123/edit"})
        return httpx.Response(200, json={"id": "folder123"})
    g = GoogleDrive(Store(tmp_path), transport=httpx.MockTransport(handler), persist=False)
    g.configure({"installed": {"client_id": "test.apps.googleusercontent.com", "client_secret": "test"}})
    url = g.begin("http://127.0.0.1:12345/")
    assert "code_challenge_method=S256" in url and "drive.file" in url
    with pytest.raises(ValueError):
        g.callback("wrong", "code")
    g.callback(g.pending["state"], "code")
    assert g.status()["connected"]
    folder = g.folder()
    assert g.create_doc("Research", evidence_bytes(), folder)["id"] == "doc123"
    assert g.folder() == folder
    g.tokens["expires_at"] = 0
    assert g.access_token() == "test-access"
    assert b"grant_type=refresh_token" in calls[-1].content
    g.disconnect()
    assert not g.status()["connected"]


def test_google_packet_retry_does_not_duplicate_documents(client, monkeypatch):
    c, app = client
    upload(c)
    card = c.get("/api/cards").json()["cards"][0]
    body = {"title": "Team response prep", "target": "Write 2AC blocks", "items": [{"kind": "card", "card_id": card["id"]}]}
    packet = c.post("/api/blocks", json=body).json()
    calls = []
    failures = [True]
    monkeypatch.setattr(app.state.google, "folder", lambda: "folder123")
    def create(name, data, folder):
        calls.append(name)
        if "Prompt Backend" in name and failures[0]:
            failures[0] = False
            raise ValueError("Simulated interrupted handoff upload")
        return {"id": "handoff123" if "Prompt Backend" in name else "research123", "name": name,
                "url": "https://docs.google.com/document/d/" + ("handoff123" if "Prompt Backend" in name else "research123") + "/edit"}
    monkeypatch.setattr(app.state.google, "create_doc", create)
    path = f"/api/blocks/{packet['id']}/google"
    assert c.post(path).status_code == 400
    result = c.post(path)
    assert result.status_code == 200
    assert "research123" in result.json()["chatgpt_prompt"]
    assert len(calls) == 3  # research + failed handoff + successful handoff
    # Saving an unchanged packet does not upload duplicates either.
    c.post("/api/blocks", json={**body, "id": packet["id"]})
    assert c.post(path).status_code == 200
    assert len(calls) == 3
