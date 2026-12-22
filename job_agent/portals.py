"""Official job detail entry points and intentionally narrow application destinations."""
from urllib.parse import urlparse
from .career_sites import SITES, canonical_url
from .discovery import supported_url

# Employer-specific external ATS destinations are permitted only after verifying
# an official company's application link. UHG's listing links to uhg.taleo.net.
VERIFIED_EXTERNAL = {"UnitedHealth Group / Optum": {"uhg.taleo.net"}}

def entry_url(job):
    if job.source == "career-page":
        return canonical_url(job.company, job.url)
    if supported_url(job.url, job.source):
        return job.url
    raise ValueError("Unsupported or unverified job URL")

def destination_allowed(job, url):
    try:
        initial = urlparse(entry_url(job))
        p = urlparse(url)
        if p.scheme != "https" or p.username or p.password or p.port not in (None,443):
            return False
        if job.source == "career-page":
            allowed = {initial.hostname} | VERIFIED_EXTERNAL.get(job.company,set())
            return p.hostname in allowed
        # Hosted ATS: keep the same employer board/tenant and host.
        a,b = initial.path.strip("/").split("/"),p.path.strip("/").split("/")
        return p.hostname == initial.hostname and bool(a[0]) and a[0] == b[0]
    except (ValueError,KeyError):
        return False
