"""Read-only public ATS feed adapters. No application API calls."""
import html
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from .matching import Job

class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)

def plain(raw):
    p = Text()
    p.feed(html.unescape(raw or ""))
    return " ".join(p.parts)

HOSTS = {
    "greenhouse": {"boards.greenhouse.io", "job-boards.greenhouse.io"},
    "lever": {"jobs.lever.co", "jobs.eu.lever.co"}
}

def supported_url(url, source=None):
    try:
        p = urlparse(url)
        hosts = HOSTS[source] if source else set.union(*HOSTS.values())
        return p.scheme == "https" and p.hostname in hosts and p.username is None and p.password is None and p.port in (None, 443)
    except (ValueError, KeyError):
        return False

def feed_url(source, board):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", board):
        raise ValueError("Provide only the company's published board slug")
    if source == "greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
    if source == "lever":
        return f"https://api.lever.co/v0/postings/{board}?mode=json"
    raise ValueError("Supported sources: greenhouse, lever")

def parse_feed(source, company, payload):
    if source == "greenhouse":
        return [Job(source, company, str(j["id"]), j["title"],
                    (j.get("location") or {}).get("name", ""), plain(j.get("content")),
                    j["absolute_url"]) for j in payload["jobs"]]
    if source == "lever":
        return [Job(source, company, str(j["id"]), j["text"],
                    (j.get("categories") or {}).get("location", ""),
                    j.get("descriptionPlain") or plain(j.get("description")),
                    j.get("applyUrl") or j["hostedUrl"]) for j in payload]
    raise ValueError("Unsupported source")

def discover(source, board, company):
    req = Request(feed_url(source, board), headers={"Accept": "application/json",
                                                   "User-Agent": "LocalJobAgent/0.1"})
    with urlopen(req, timeout=20) as response:
        if urlparse(response.geturl()).hostname != urlparse(req.full_url).hostname:
            raise ValueError("Unexpected feed redirect")
        raw = response.read(10_000_001)
        if len(raw) > 10_000_000:
            raise ValueError("Job feed too large")
    return parse_feed(source, company, json.loads(raw))
