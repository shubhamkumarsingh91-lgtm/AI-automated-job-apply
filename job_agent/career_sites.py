"""Read-only official company career-page discovery and verified-page data import.

These adapters do not log in, upload, or submit applications. Public pages vary
by employer and can change. Empty/dynamic pages require manual review.
"""
import hashlib
import json
import re
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, urlunparse
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser

from .discovery import plain
from .matching import Job, contains

# URLs verified from official public employer career pages on 2026-12-22.
SITES = {
    "Gainwell Technologies": ("https://jobs.gainwelltechnologies.com/go/View-All-Jobs/8808000", r"^/job/[^/]+/\d+/?$"),
    "Acentra Health": ("https://careers.acentra.com/us/jobs", r"^/(?:us/)?jobs/\d+/?$"),
    "UnitedHealth Group / Optum": ("https://careers.unitedhealthgroup.com/search-jobs", r"^/(?:en/)?job/.+/\d+/\d+/?$"),
    "Conduent": ("https://careers.conduent.com/us/en/search-results/", r"^/us/en/job/\d+(?:/[^/]*)?/?$"),
    "Centene": ("https://jobs.centene.com/us/en/jobs/", r"^/us/en/jobs/\d+/[^/]+/?$"),
    "Elevance Health": ("https://careers.elevancehealth.com/jobs", r"^/jobs/[^/]+/.+"),
    "Molina Healthcare": ("https://careers.molinahealthcare.com/", r"^/(?:en/)?job/.+/\d+/\d+/?$"),
    "CVS Health / Aetna": ("https://jobs.cvshealth.com/us/en/search-results?from=0&s=1", r"^/us/en/job/[^/]+(?:/[^/]*)?/?$"),
    "Maximus": ("https://maximus.com/careers", None),
}

def canonical_url(company, url):
    if company not in SITES:
        raise ValueError("Company is not in the official career-site catalog")
    root, pattern = SITES[company]
    p, expected = urlparse(url), urlparse(root)
    if p.scheme != "https" or p.hostname != expected.hostname or p.username or p.password or p.port not in (None, 443):
        raise ValueError("Off-site or insecure job link")
    if not pattern or not re.fullmatch(pattern, p.path):
        raise ValueError("URL is not an approved job-detail path")
    # Query parameters sometimes determine language; drop only tracking keys.
    from urllib.parse import parse_qsl, urlencode
    query = urlencode([(k,v) for k,v in parse_qsl(p.query) if not (k.lower().startswith("utm_") or k.lower() in {"campaignid","feedid","source"})])
    return urlunparse((p.scheme,p.netloc,p.path,"",query,""))

def make_job(company, url, title, location, description, job_id=None):
    normalized = canonical_url(company, url)
    stable = str(job_id or hashlib.sha256(normalized.encode()).hexdigest()[:16])
    return Job("career-page", company, stable, title.strip(), location.strip(), description.strip(), normalized)

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.jsonld = []
        self._a = None
        self._script = None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            self._a = [a.get("href",""), []]
        elif tag == "script" and a.get("type","").lower() == "application/ld+json":
            self._script = []
    def handle_endtag(self, tag):
        if tag == "a" and self._a is not None:
            self.links.append((self._a[0], " ".join(" ".join(self._a[1]).split())))
            self._a = None
        elif tag == "script" and self._script is not None:
            try:
                self.jsonld.append(json.loads("".join(self._script)))
            except ValueError:
                pass
            self._script = None
    def handle_data(self, data):
        if self._script is not None:
            self._script.append(data)
        if self._a is not None:
            self._a[1].append(data)

def extract_links(company, page_html, roles, limit=10):
    page = Page()
    page.feed(page_html)
    root, _ = SITES[company]
    results = {}
    for href, title in page.links:
        if not title or not any(contains(title, term) for term in roles):
            continue
        try:
            url = canonical_url(company, urljoin(root, href))
        except ValueError:
            continue
        results.setdefault(url, title)
        if len(results) >= limit:
            break
    return results

def walk_json(data):
    if isinstance(data, list):
        for item in data:
            yield from walk_json(item)
    elif isinstance(data, dict):
        yield data
        for key in ("@graph", "mainEntity"):
            if key in data:
                yield from walk_json(data[key])

def parse_posting(company, url, html, fallback_title):
    if any(marker in plain(html).casefold() for marker in ("this position has been filled", "job you are trying to apply for has been filled", "no longer accepting applications", "job is no longer available")):
        return None
    page = Page()
    page.feed(html)
    for data in walk_json(page.jsonld):
        types = data.get("@type", [])
        if "JobPosting" not in ([types] if isinstance(types,str) else types):
            continue
        places = data.get("jobLocation", [])
        if isinstance(places,dict):
            places = [places]
        locations = []
        for place in places:
            if not isinstance(place,dict):
                continue
            a = place.get("address",{})
            if isinstance(a,dict):
                locations.append(", ".join(str(a[k]) for k in ("addressLocality","addressRegion","addressCountry") if a.get(k)))
            elif isinstance(a,str):
                locations.append(a)
        if str(data.get("jobLocationType","")).upper()=="TELECOMMUTE":
            locations.append("Remote")
        ident = data.get("identifier")
        if isinstance(ident,dict):
            ident = ident.get("value")
        return make_job(company,url,str(data.get("title") or fallback_title),
                        " | ".join(locations),plain(data.get("description","")),ident)
    return make_job(company,url,fallback_title,"","")

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url,code,"Redirect requires manual review",headers,fp)

def _read(url):
    request = Request(url,headers={"User-Agent":"LocalJobAgent/0.2", "Accept":"text/html,text/plain"})
    with build_opener(NoRedirect()).open(request,timeout=15) as response:
        data=response.read(5_000_001)
        if len(data)>5_000_000:
            raise ValueError("Response too large")
        encoding=response.headers.get_content_charset() or "utf-8"
        return data.decode(encoding,errors="replace")

def scan_company(company, preferences, limit=10):
    """One listing page and up to limit job-detail pages; stop on restrictions.

    The operator must first confirm the site's terms allow automated reads.
    Robots policy is an additional respected restriction, not permission itself.
    """
    if company not in SITES:
        raise ValueError("Unknown company")
    root, pattern = SITES[company]
    if not pattern:
        raise ValueError("Portal currently needs manual job discovery")
    p = urlparse(root)
    parser=RobotFileParser()
    robots_url=f"https://{p.hostname}/robots.txt"
    try:
        parser.parse(_read(robots_url).splitlines())
    except HTTPError as exc:
        if exc.code==404:
            parser.parse([])
        else:
            raise ValueError("Robots policy unavailable; stop for manual review") from exc
    if not parser.can_fetch("LocalJobAgent",root):
        raise ValueError("Career listing disallowed by robots policy")
    result=[]
    for url,title in extract_links(company,_read(root),preferences["roles"],min(max(1,limit),20)).items():
        if not parser.can_fetch("LocalJobAgent",url):
            continue
        time.sleep(max(1,parser.crawl_delay("LocalJobAgent") or 0))
        posting=parse_posting(company,url,_read(url),title)
        if posting is not None:
            result.append(posting)
    return result

def import_postings(records):
    """Accept operator-verified public posting records rather than inventing ATS URLs."""
    unique={}
    for row in records:
        job=make_job(row["company"],row["url"],row["title"],row.get("location",""),
                     row.get("description",""),row.get("id"))
        unique[job.key]=job
    return list(unique.values())
