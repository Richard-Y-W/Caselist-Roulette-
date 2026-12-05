"""Read-only upstream adapter. Preserve fields the community client's models omit."""
import html
import re
import threading
import time
from collections import deque
from pathlib import PurePosixPath
from urllib.parse import quote

import requests
from opencaselist import OpenCaselistClient

from .evidence import MAX_FILE, SUPPORTED


class UpstreamError(Exception):
    def __init__(self, message, status=502, retry_after=0):
        self.message, self.status, self.retry_after = message, status, retry_after
        super().__init__(message)


class Caselist:
    BASE = "https://api.opencaselist.com/v1"

    def __init__(self, session=None):
        # Reuse the supplied community client's session/cookie handling, but retain
        # raw search metadata: v0.2.0 SearchResult drops snippet/download_path/title.
        self.client = OpenCaselistClient(auto_login=False)
        self.session = session or self.client._session
        self.session.headers.update({"User-Agent": "CaselistRoulette/1.0 (local team research)"})
        self.connected = False
        self.lock = threading.RLock()
        self.cache = {}
        self.search_times, self.download_times = deque(), deque()

    def _response(self, response):
        if response.status_code >= 400:
            message = "OpenCaselist could not complete this request."
            try:
                message = response.json().get("message", message)
            except (ValueError, AttributeError):
                pass
            if response.status_code in (401, 403):
                self.connected = False
                message = "Sign in with your OpenCaselist/Tabroom account in Settings. Your session may have expired."
            retry_after = response.headers.get("Retry-After", "60")
            retry_after = min(120, int(retry_after)) if retry_after.isdigit() else 60
            raise UpstreamError(str(message)[:500], response.status_code if response.status_code in (400, 401, 403, 404, 429) else 502,
                                retry_after if response.status_code == 429 else 0)
        return response

    def request(self, method, path, **kwargs):
        try:
            return self._response(self.session.request(method, self.BASE + path,
                                                       timeout=(10, 45), allow_redirects=False, **kwargs))
        except requests.Timeout as exc:
            raise UpstreamError("OpenCaselist timed out. Wait a moment and try again.") from exc
        except requests.exceptions.SSLError as exc:
            raise UpstreamError("The secure connection to OpenCaselist failed. Check your computer's date, certificate settings, or VPN.") from exc
        except requests.RequestException as exc:
            if any(term in str(exc).lower() for term in ("10013", "permission denied", "eacces", "access is denied")):
                raise UpstreamError("This computer blocked the connection to OpenCaselist. Check the app's network or firewall permissions.") from exc
            raise UpstreamError("Cannot reach OpenCaselist. Check your connection and try again.") from exc

    def check_connection(self):
        with self.lock:
            self.request("GET", "/status")
        return {"reachable": True, "connected": self.connected,
                "message": "OpenCaselist is reachable. " + ("A local session is present; searches will check whether it is still valid." if self.connected else "Sign in with your OpenCaselist / Tabroom account next.")}

    def browse(self, shard, kind="schools", school="", team="", side=""):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", shard):
            raise UpstreamError("Choose a valid caselist collection.", 400)
        if kind not in ("schools", "teams", "rounds", "cites"):
            raise UpstreamError("Choose schools, teams, rounds, or citations.", 400)
        path = "/caselists/" + quote(shard, safe="") + "/schools"
        if kind != "schools":
            if not school:
                raise UpstreamError("Choose a school first.", 400)
            path += "/" + quote(school, safe="") + "/teams"
        if kind in ("rounds", "cites"):
            if not team:
                raise UpstreamError("Choose a team first.", 400)
            path += "/" + quote(team, safe="") + "/" + kind
        if side and side not in ("A", "N"):
            raise UpstreamError("Side must be A or N.", 400)
        with self.lock:
            data = self.request("GET", path, params={"side": side} if side else {}).json()
        if not isinstance(data, list):
            raise UpstreamError("OpenCaselist returned an unexpected browsing response.")
        return data

    def login(self, username, password):
        with self.lock:
            r = self.request("POST", "/login", json={"username": username, "password": password, "remember": False})
            data = r.json()
            token = data.get("token")
            if token:
                self.session.cookies.set("caselist_token", token, domain="api.opencaselist.com", path="/")
            self.connected = True
            self.cache.clear()
        return {"connected": True}

    def logout(self):
        with self.lock:
            self.session.cookies.clear()
            self.connected = False
            self.cache.clear()

    @staticmethod
    def limit(times, maximum, action):
        current = time.monotonic()
        while times and current - times[0] >= 61:
            times.popleft()
        if len(times) >= maximum:
            wait = max(1, int(62 - (current - times[0])))
            raise UpstreamError(f"OpenCaselist {action} limit reached. Try again in {wait} seconds.", 429, wait)
        times.append(current)

    def caselists(self):
        with self.lock:
            data = self.request("GET", "/caselists", params={"archived": "true"}).json()
        return [{"slug": r.get("slug") or r.get("name"),
                 "name": r.get("display_name") or r.get("name"), "year": r.get("year")}
                for r in data if "policy" in str(r).lower()]

    def search(self, query, shard):
        if re.search(r"[|~^;?!&%$*+=]", query):
            raise UpstreamError("OpenCaselist does not accept these search characters: | ~ ^ ; ? ! & % $ * + =", 400)
        if shard != "openev-*" and not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", shard):
            raise UpstreamError("Choose a valid caselist or Open Evidence year.", 400)
        key = (query.strip(), shard)
        with self.lock:
            cached = self.cache.get(key)
            if cached and time.monotonic() - cached[0] < 300:
                return {"results": cached[1], "cached": True}
            self.limit(self.search_times, 4, "search")
            data = self.request("GET", "/search", params={"q": query, "shard": shard}).json()
            if not isinstance(data, list):
                raise UpstreamError("OpenCaselist returned an unexpected search response.")
            results = []
            for r in data[:100]:
                path = str(r.get("path") or "")
                download = str(r.get("download_path") or "")
                snippet = html.unescape(re.sub(r"<[^>]*>", "", str(r.get("snippet") or r.get("content") or "")))
                results.append({"title": r.get("title") or r.get("team_display_name") or path,
                                "type": r.get("type") or "file", "snippet": snippet,
                                "school": r.get("school_display_name") or r.get("school") or "",
                                "team": r.get("team_display_name") or r.get("team") or "",
                                "year": r.get("year"), "path": path, "download_path": download,
                                "url": "https://opencaselist.com/" + quote(path.lstrip("/"), safe="/")})
            self.cache[key] = (time.monotonic(), results)
            return {"results": results, "cached": False}

    def download(self, path, extractable_only=True):
        clean = PurePosixPath(path)
        if not path or ".." in clean.parts or path.startswith(("/", "\\")) or ":" in path or "\\" in path:
            raise UpstreamError("Invalid OpenCaselist download path.", 400)
        allowed = SUPPORTED if extractable_only else SUPPORTED | {".doc", ".rtf", ".odt", ".zip"}
        if clean.suffix.lower() not in allowed:
            raise UpstreamError("This result is not a supported evidence document. Open its disclosure page instead.", 400)
        with self.lock:
            self.limit(self.download_times, 10, "download")
            r = self.request("GET", "/download", params={"path": path}, stream=True)
            try:
                data = bytearray()
                for chunk in r.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > MAX_FILE:
                        raise UpstreamError("This document exceeds the 25 MB import limit.", 400)
                return clean.name, bytes(data)
            except requests.RequestException as exc:
                raise UpstreamError("The document download was interrupted. Try again.") from exc
            finally:
                r.close()
