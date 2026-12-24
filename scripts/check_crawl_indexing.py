#!/usr/bin/env python3
"""Validate crawl directives, canonical URLs, sitemap coverage and internal reachability."""
from collections import deque
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://imadtbn.github.io/ri3aya/"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
PAGES = [ROOT / "index.html", *sorted((ROOT / "pages").rglob("*.html"))]
SOUPS = {p: BeautifulSoup(p.read_text(encoding="utf-8"), "html.parser") for p in PAGES}
ERRORS = []

def rel(path):
    return path.relative_to(ROOT).as_posix()

def canonical_url(path):
    return BASE if path == ROOT / "index.html" else BASE + rel(path)

def noindex(soup):
    tag = soup.find("meta", attrs={"name": lambda value: value and value.lower() == "robots"})
    return bool(tag and "noindex" in tag.get("content", "").lower())

# Canonical: exactly one self-referencing URL per HTML document.
for path, soup in SOUPS.items():
    tags = soup.select('link[rel~="canonical"][href]')
    if len(tags) != 1:
        ERRORS.append(f"{rel(path)}: expected one canonical link, found {len(tags)}")
    elif tags[0]["href"].strip() != canonical_url(path):
        ERRORS.append(f"{rel(path)}: canonical must be {canonical_url(path)}")

# robots.txt: allow public pages, advertise one sitemap, never block HTML pages.
lines = [line.split("#", 1)[0].strip() for line in (ROOT / "robots.txt").read_text(encoding="utf-8").splitlines()]
lines = [line for line in lines if line]
if not any(line.lower() == "user-agent: *" for line in lines):
    ERRORS.append("robots.txt: missing User-agent: *")
if not any(line.lower() == "allow: /" for line in lines):
    ERRORS.append("robots.txt: missing Allow: /")
sitemaps = [line.split(":", 1)[1].strip() for line in lines if line.lower().startswith("sitemap:")]
if sitemaps != [BASE + "sitemap.xml"]:
    ERRORS.append(f"robots.txt: expected one sitemap directive, found {sitemaps!r}")
rules = [line.split(":", 1)[1].strip() for line in lines if line.lower().startswith("disallow:") and line.split(":", 1)[1].strip()]
# These sensitive resources live below the GitHub Pages project base path.
protected_paths = ("/ri3aya/content/medical/", "/ri3aya/search/index.json")
for protected_path in protected_paths:
    if not any(protected_path.startswith(rule.rstrip("$")) for rule in rules):
        ERRORS.append(f"robots.txt: protected resource is not covered by a Disallow rule: {protected_path}")
for path in PAGES:
    url_path = urlsplit(canonical_url(path)).path
    for rule in rules:
        blocked = url_path == rule[:-1] if rule.endswith("$") else url_path.startswith(rule)
        if blocked:
            ERRORS.append(f"robots.txt: public HTML page {rel(path)} is disallowed by {rule}")

# Sitemap: valid XML, unique URLs, exact coverage of canonical/indexable HTML pages.
try:
    root = ET.parse(ROOT / "sitemap.xml").getroot()
except ET.ParseError as exc:
    raise SystemExit(f"sitemap.xml: invalid XML: {exc}")
if root.tag != NS + "urlset":
    ERRORS.append("sitemap.xml: root is not the standard urlset element")
urls = []
for entry in root.findall(NS + "url"):
    loc, lastmod = entry.find(NS + "loc"), entry.find(NS + "lastmod")
    if loc is None or not loc.text:
        ERRORS.append("sitemap.xml: URL entry has no loc")
        continue
    url = loc.text.strip()
    urls.append(url)
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != "imadtbn.github.io" or not parsed.path.startswith("/ri3aya/") or parsed.query or parsed.fragment:
        ERRORS.append(f"sitemap.xml: invalid URL {url}")
    if lastmod is not None and lastmod.text:
        try:
            date.fromisoformat(lastmod.text.strip())
        except ValueError:
            ERRORS.append(f"sitemap.xml: invalid lastmod for {url}")
if len(urls) != len(set(urls)):
    ERRORS.append("sitemap.xml: duplicate loc values")
indexable = {p for p, soup in SOUPS.items() if not noindex(soup)}
expected = {canonical_url(p) for p in indexable}
actual = set(urls)
for url in sorted(expected - actual):
    ERRORS.append(f"sitemap.xml: missing indexable page {url}")
for url in sorted(actual - expected):
    ERRORS.append(f"sitemap.xml: contains unknown or noindex URL {url}")

# Crawl graph: every indexable HTML page must be reachable from the homepage.
known = set(SOUPS)
graph = {p: set() for p in known}
for source, soup in SOUPS.items():
    for anchor in soup.select("a[href], area[href]"):
        href = anchor.get("href", "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:", "blob:")):
            continue
        target_url = urljoin(canonical_url(source), href)
        parsed = urlsplit(target_url)
        if parsed.scheme not in ("http", "https") or parsed.netloc != "imadtbn.github.io" or not parsed.path.startswith("/ri3aya/"):
            continue
        target_rel = unquote(parsed.path[len("/ri3aya/"):])
        if not target_rel or target_rel.endswith("/"):
            target_rel += "index.html"
        target = (ROOT / target_rel).resolve()
        if target in known:
            graph[source].add(target)
reachable, queue = set(), deque([ROOT / "index.html"])
while queue:
    current = queue.popleft()
    if current in reachable:
        continue
    reachable.add(current)
    queue.extend(graph[current] - reachable)
for path in sorted(indexable - reachable, key=rel):
    ERRORS.append(f"orphan indexable page: {rel(path)} is not reachable from homepage")

if ERRORS:
    print(f"FAIL: {len(ERRORS)} crawl/indexing issue(s)")
    for error in ERRORS:
        print(" - " + error)
    raise SystemExit(1)
print(f"PASS: {len(PAGES)} HTML canonicals, {len(actual)} sitemap URLs, {len(rules)} robots exclusions, {len(reachable)} reachable HTML pages; no orphan indexable pages.")
