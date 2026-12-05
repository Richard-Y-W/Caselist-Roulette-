"""Read-only research bridge to an explicitly signed-in local evaluation app.

Credentials stay in the app process. This script never reads passwords or cookies.
Cached evidence and upstream responses stay under ignored build/ directories.
"""
import argparse
from contextlib import contextmanager
from html.parser import HTMLParser
import json
from pathlib import Path
from urllib.parse import urlsplit

import httpx


class TokenParser(HTMLParser):
    token = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("name") == "roulette-token":
            self.token = attrs.get("content", "")


@contextmanager
def client(url):
    if urlsplit(url).hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("Use the local evaluation app URL.")
    c = httpx.Client(base_url=url, timeout=90)
    try:
        parser = TokenParser()
        parser.feed(c.get("/").raise_for_status().text)
        if not parser.token:
            raise ValueError("No local app token found.")
        c.headers["X-Roulette-Token"] = parser.token
        yield c
    finally:
        c.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["status", "check", "caselists", "scout", "search", "import"])
    p.add_argument("--url", default="http://127.0.0.1:58509")
    p.add_argument("--shard", default="hspolicy25")
    p.add_argument("--kind", default="schools", choices=["schools", "teams", "rounds", "cites"])
    p.add_argument("--school", default="")
    p.add_argument("--team", default="")
    p.add_argument("--side", default="")
    p.add_argument("--query", default="")
    p.add_argument("--path", default="")
    p.add_argument("--source-url", default="")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    with client(args.url) as c:
        if args.command in ("status", "check", "caselists"):
            r = c.get("/api/" + {"status": "status", "check": "connection-check", "caselists": "caselists"}[args.command])
        elif args.command == "scout":
            r = c.get("/api/scout", params={"shard": args.shard, "kind": args.kind, "school": args.school, "team": args.team, "side": args.side})
        elif args.command == "search":
            r = c.get("/api/remote-search", params={"q": args.query, "shard": args.shard})
        else:
            r = c.post("/api/remote-import", json={"path": args.path, "source_url": args.source_url})
        data = r.json()
        if r.is_error:
            raise SystemExit(f"HTTP {r.status_code}: {data.get('detail', 'Request failed')}")
        rendered = json.dumps(data, indent=2, ensure_ascii=False)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(rendered, encoding="utf-8")
            print(f"Saved {args.out}")
        else:
            print(rendered)


if __name__ == "__main__":
    main()
