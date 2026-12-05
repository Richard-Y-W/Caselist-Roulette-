"""Google-installed-app OAuth + native Google Docs creation with drive.file."""
import base64
import hashlib
import json
import secrets
import threading
import time
from urllib.parse import urlencode

import httpx
import keyring

SCOPE = "https://www.googleapis.com/auth/drive.file"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
GOOGLE_DOC = "application/vnd.google-apps.document"


class GoogleDrive:
    def __init__(self, store, transport=None, persist=True):
        self.store, self.transport, self.persist = store, transport, persist
        self.credentials = json.loads(store.get_setting("google_client", "{}"))
        self.tokens, self.pending = {}, {}
        self.lock = threading.RLock()
        self.persistent = False
        if persist:
            try:
                saved = keyring.get_password("CaselistRoulette", str(store.home.resolve()))
                self.tokens = json.loads(saved) if saved else {}
                self.persistent = True
            except Exception:
                pass  # No plaintext fallback: login remains session-only.

    def status(self):
        return {"configured": bool(self.credentials), "connected": bool(self.tokens.get("refresh_token") or self.tokens.get("access_token")),
                "persistent": self.persistent, "folder_id": self.store.get_setting("google_folder")}

    def configure(self, data):
        installed = data.get("installed", {})
        if not isinstance(installed, dict):
            raise ValueError("Choose a valid Google Desktop OAuth client JSON.")
        client_id = installed.get("client_id", "")
        if not isinstance(client_id, str):
            raise ValueError("Google client_id must be a string.")
        if not client_id.endswith(".apps.googleusercontent.com") or len(client_id) > 300:
            raise ValueError("Upload the OAuth client JSON for a Google Desktop app (not a web app or service account).")
        with self.lock:
            self.disconnect()
            self.credentials = {"client_id": client_id, "client_secret": str(installed.get("client_secret", ""))[:300]}
            # An installed-app client configuration is public application metadata,
            # unlike user refresh tokens, which are stored only in the OS keyring.
            self.store.set_setting("google_client", json.dumps(self.credentials))

    def _save(self):
        if self.persist and self.persistent:
            try:
                keyring.set_password("CaselistRoulette", str(self.store.home.resolve()), json.dumps(self.tokens))
            except Exception:
                self.persistent = False

    def disconnect(self):
        with self.lock:
            self.tokens, self.pending = {}, {}
            if self.persist:
                try:
                    keyring.delete_password("CaselistRoulette", str(self.store.home.resolve()))
                except Exception:
                    pass
            self.store.set_setting("google_folder", "")

    def begin(self, base_url):
        if not self.credentials:
            raise ValueError("Upload your Google OAuth Desktop client JSON first. See docs/GOOGLE_SETUP.md.")
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        redirect = base_url.rstrip("/") + "/oauth/google/callback"
        with self.lock:
            self.pending = {"state": state, "verifier": verifier, "redirect": redirect, "created": time.monotonic()}
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": self.credentials["client_id"], "redirect_uri": redirect,
            "response_type": "code", "scope": SCOPE, "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256",
            "access_type": "offline", "prompt": "consent"})

    def http(self, method, url, **kwargs):
        try:
            with httpx.Client(transport=self.transport, timeout=60) as client:
                response = client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise ValueError("Could not reach Google. Check your connection and try again.") from exc
        if response.status_code >= 400:
            if response.status_code == 401:
                raise ValueError("Google access expired or was revoked. Reconnect Google Drive.")
            if response.status_code in (400, 403, 404):
                raise ValueError(f"Google rejected this request (HTTP {response.status_code}). Check the setup guide, Drive API access, and folder permissions. Reconnect if needed.")
            raise ValueError(f"Google is unavailable (HTTP {response.status_code}). Try again later.")
        return response.json()

    def callback(self, state, code):
        with self.lock:
            p = self.pending
            if not p or not secrets.compare_digest(state, p["state"]) or time.monotonic() - p["created"] > 600:
                raise ValueError("Google sign-in expired or state did not match. Start Connect Google Drive again.")
            self.pending = {}
            result = self.http("POST", "https://oauth2.googleapis.com/token", data={
                **self.credentials, "code": code, "grant_type": "authorization_code",
                "redirect_uri": p["redirect"], "code_verifier": p["verifier"]})
            if not result.get("access_token"):
                raise ValueError("Google did not return an access token. Please reconnect.")
            if SCOPE not in result.get("scope", SCOPE).split():
                raise ValueError("Drive file permission was not granted. Reconnect and allow the requested file access.")
            self.tokens = {**result, "expires_at": time.time() + result.get("expires_in", 3600)}
            self._save()

    def access_token(self):
        with self.lock:
            if self.tokens.get("access_token") and self.tokens.get("expires_at", 0) > time.time() + 60:
                return self.tokens["access_token"]
            if not self.tokens.get("refresh_token"):
                raise ValueError("Connect Google Drive in Connections first.")
            result = self.http("POST", "https://oauth2.googleapis.com/token", data={
                **self.credentials, "refresh_token": self.tokens["refresh_token"], "grant_type": "refresh_token"})
            self.tokens.update(result)
            self.tokens["expires_at"] = time.time() + result.get("expires_in", 3600)
            self._save()
            return self.tokens["access_token"]

    def folder(self):
        folder_id = self.store.get_setting("google_folder")
        if folder_id:
            return folder_id
        data = self.http("POST", "https://www.googleapis.com/drive/v3/files",
                         headers={"Authorization": "Bearer " + self.access_token()},
                         params={"fields": "id,name,webViewLink"},
                         json={"name": "Caselist Roulette — Team Research", "mimeType": "application/vnd.google-apps.folder"})
        self.store.set_setting("google_folder", data["id"])
        return data["id"]

    def create_doc(self, name, docx_bytes, folder):
        boundary = "roulette-" + secrets.token_hex(16)
        metadata = json.dumps({"name": name, "mimeType": GOOGLE_DOC, "parents": [folder]}, ensure_ascii=False)
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{metadata}\r\n"
                f"--{boundary}\r\nContent-Type: {DOCX}\r\n\r\n").encode() + docx_bytes + f"\r\n--{boundary}--\r\n".encode()
        data = self.http("POST", "https://www.googleapis.com/upload/drive/v3/files",
                         params={"uploadType": "multipart", "fields": "id,name,webViewLink", "supportsAllDrives": "true"},
                         headers={"Authorization": "Bearer " + self.access_token(),
                                  "Content-Type": "multipart/related; boundary=" + boundary}, content=body)
        return {"id": data["id"], "name": data.get("name", name),
                "url": data.get("webViewLink") or "https://docs.google.com/document/d/" + data["id"] + "/edit"}
