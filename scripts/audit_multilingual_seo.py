#!/usr/bin/env python3
"""Inventory multilingual SEO coverage without changing production pages."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://imadtbn.github.io/ri3aya/"
SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
FRENCH_MARKERS = re.compile(
    r"\b(?:bébé|bébés|nourrisson|nourrissons|soins|sommeil|"
    r"alimentation|allaitement|croissance|vaccination|"
    r"hygiène|couches|pleurs|coliques|parents|sécurisé|"
    r"sécurité|santé|développement|conseils|bain|"
    r"complémentaire|routine|enfant|enfants)\b",
    re.IGNORECASE,
)

def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))

def main() -> None:
    html_files = [ROOT / "index.html", *sorted((ROOT / "pages").rglob("*.html"))]
    catalog = read_json(ROOT / "content/search/catalog.json")
    articles = read_json(ROOT / "content/articles/catalog.json")
    sitemap = {
        node.text.strip()
        for node in ET.parse(ROOT / "sitemap.xml").findall("sm:url/sm:loc", SITEMAP_NS)
        if node.text
    }

    pages = []
    totals = {
        "html_pages": len(html_files),
        "search_catalog_pages": len(catalog.get("pages", {})),
        "article_records": len(articles.get("articles", [])),
        "sitemap_urls": len(sitemap),
        "sections": 0,
        "list_items": 0,
        "pages_with_french_visible_text": 0,
        "pages_with_meta_keywords": 0,
        "pages_with_french_schema_keywords": 0,
        "pages_missing_canonical": 0,
        "pages_missing_description": 0,
        "pages_missing_h1": 0,
        "list_items_without_id": 0,
    }

    for path in html_files:
        relative = path.relative_to(ROOT).as_posix()
        soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "html.parser")
        text = soup.get_text(" ", strip=True)
        sections = soup.find_all("section")
        items = soup.select("main li")
        meta_keywords = soup.find("meta", attrs={"name": "keywords"})
        description = soup.find("meta", attrs={"name": "description"})
        canonical = soup.find("link", rel="canonical")
        schema_keywords = []
        for node in soup.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(node.string or node.get_text())
            except (json.JSONDecodeError, TypeError):
                continue
            nodes = data.get("@graph", []) if isinstance(data, dict) else []
            if isinstance(data, dict) and "@type" in data:
                nodes = [*nodes, data]
            for entity in nodes:
                values = entity.get("keywords", [])
                if isinstance(values, str):
                    schema_keywords.append(values)
                elif isinstance(values, list):
                    schema_keywords.extend(str(value) for value in values)

        has_french = bool(FRENCH_MARKERS.search(text))
        french_schema = any(FRENCH_MARKERS.search(value) for value in schema_keywords)
        if has_french:
            totals["pages_with_french_visible_text"] += 1
        if meta_keywords:
            totals["pages_with_meta_keywords"] += 1
        if french_schema:
            totals["pages_with_french_schema_keywords"] += 1
        if not canonical:
            totals["pages_missing_canonical"] += 1
        if not description or not description.get("content", "").strip():
            totals["pages_missing_description"] += 1
        if len(soup.find_all("h1")) != 1:
            totals["pages_missing_h1"] += 1

        totals["sections"] += len(sections)
        totals["list_items"] += len(items)
        totals["list_items_without_id"] += sum(not item.get("id") for item in items)

        expected_url = BASE_URL if relative == "index.html" else BASE_URL + relative
        pages.append({
            "path": relative,
            "in_sitemap": expected_url in sitemap,
            "has_canonical": bool(canonical),
            "has_description": bool(description and description.get("content", "").strip()),
            "has_meta_keywords": bool(meta_keywords),
            "has_french_visible_text": has_french,
            "has_french_schema_keywords": french_schema,
            "sections": len(sections),
            "main_list_items": len(items),
            "list_items_without_id": sum(not item.get("id") for item in items),
        })

    result = {
        "audit_version": 1,
        "scope": "repository snapshot; static source inspection only",
        "base_url": BASE_URL,
        "totals": totals,
        "sitemap_urls_not_matching_html": sorted(
            url for url in sitemap
            if not any(url == (BASE_URL if p["path"] == "index.html" else BASE_URL + p["path"]) for p in pages)
        ),
        "pages": pages,
        "interpretation": [
            "French text detection is a lexical inventory, not a keyword-quality or search-volume assessment.",
            "The meta keywords tag is reported for legacy inventory only; Google does not use it for web ranking.",
            "List-item IDs are not required for indexing; stable IDs are useful only when a real section anchor or data relationship needs them.",
            "The sitemap check compares public HTML URLs with the current XML sitemap; search and utility endpoints may intentionally be excluded."
        ]
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
