#!/usr/bin/env python3
"""Cross-platform CrossRef & OpenAlex API lookup for unverified bibliography entries."""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b", re.IGNORECASE)
LATEX_CMD_RE = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?")


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _norm(text: str) -> str:
    cleaned = LATEX_CMD_RE.sub(" ", text)
    cleaned = cleaned.replace("{", "").replace("}", "")
    cleaned = _strip_accents(cleaned).lower()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalize_doi(raw: str) -> str:
    val = raw.strip().lower()
    val = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", val)
    return val.rstrip(".,;)")


def _http_get_json(url: str, user_agent: str, timeout: int) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - HTTPS API URLs only
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _score_candidate(
    query_title: str,
    query_year: str,
    query_author: str,
    query_doi: str,
    cand_title: str,
    cand_year: str,
    cand_authors: list[dict[str, str]],
    cand_doi: str,
) -> float:
    if query_doi and cand_doi and _normalize_doi(query_doi) == _normalize_doi(cand_doi):
        return 1.0

    nt_q = _norm(query_title)
    nt_c = _norm(cand_title)
    if not nt_q or not nt_c:
        return 0.0

    score = SequenceMatcher(None, nt_q, nt_c).ratio() * 0.85
    if query_year and cand_year and query_year == str(cand_year):
        score += 0.08
    if query_author:
        qa = _norm(query_author)
        author_blob = " ".join(_norm(a.get("family", "") or a.get("raw", "")) for a in cand_authors)
        if qa and qa in author_blob:
            score += 0.07
    return round(min(0.99, score), 3)


def _parse_crossref_item(item: dict[str, Any]) -> dict[str, Any]:
    titles = item.get("title") or []
    title = titles[0] if titles else ""
    containers = item.get("container-title") or []
    venue = containers[0] if containers else ""

    authors = []
    for a in item.get("author") or []:
        given = (a.get("given") or "").strip()
        family = (a.get("family") or "").strip()
        raw = f"{given} {family}".strip() or (a.get("name") or "").strip()
        authors.append({"given": given, "family": family, "raw": raw})

    year = ""
    for date_key in ("published-print", "published-online", "issued", "created"):
        parts = ((item.get(date_key) or {}).get("date-parts") or [[]])[0]
        if parts:
            year = str(parts[0])
            break

    doi = _normalize_doi(item.get("DOI") or "")
    return {
        "source": "crossref",
        "source_url": f"https://doi.org/{doi}" if doi else (item.get("URL") or ""),
        "doi": doi,
        "title": title,
        "authors": authors,
        "year": year,
        "venue": venue,
        "volume": str(item.get("volume") or ""),
        "issue": str(item.get("issue") or ""),
        "pages": str(item.get("page") or item.get("article-number") or ""),
        "publisher": str(item.get("publisher") or ""),
        "type": str(item.get("type") or ""),
    }


def _parse_openalex_item(item: dict[str, Any]) -> dict[str, Any]:
    doi = _normalize_doi(item.get("doi") or "")
    authors = []
    for auth in item.get("authorships") or []:
        display = ((auth.get("author") or {}).get("display_name") or "").strip()
        parts = display.split()
        given = " ".join(parts[:-1]) if len(parts) > 1 else ""
        family = parts[-1] if parts else ""
        authors.append({"given": given, "family": family, "raw": display})

    biblio = item.get("biblio") or {}
    first_page = str(biblio.get("first_page") or "")
    last_page = str(biblio.get("last_page") or "")
    pages = f"{first_page}--{last_page}" if (first_page and last_page and first_page != last_page) else first_page

    loc = item.get("primary_location") or {}
    source_obj = loc.get("source") or {}
    return {
        "source": "openalex",
        "source_url": f"https://doi.org/{doi}" if doi else str(item.get("id") or ""),
        "doi": doi,
        "title": str(item.get("title") or ""),
        "authors": authors,
        "year": str(item.get("publication_year") or ""),
        "venue": str(source_obj.get("display_name") or ""),
        "volume": str(biblio.get("volume") or ""),
        "issue": str(biblio.get("issue") or ""),
        "pages": pages,
        "publisher": str(source_obj.get("host_organization_name") or ""),
        "type": str(item.get("type") or ""),
    }


def lookup_reference(
    *,
    title: str = "",
    author_surname: str = "",
    year: str = "",
    doi: str = "",
    raw_query: str = "",
    mailto: str | None = None,
    timeout: int = 12,
) -> dict[str, Any]:
    """Query CrossRef and OpenAlex for a single bibliographic entry."""
    clean_doi = _normalize_doi(doi)
    ua = f"scholar-kit-bib-formatter/1.0 (mailto:{mailto})" if mailto else "scholar-kit-bib-formatter/1.0"
    query_str = raw_query.strip() or " ".join(p for p in (title, author_surname, year) if p).strip()

    candidates: list[dict[str, Any]] = []
    errors: list[str] = []

    # 1. CrossRef
    try:
        if clean_doi:
            cr_url = f"https://api.crossref.org/works/{urllib.parse.quote(clean_doi, safe='')}"
            data = _http_get_json(cr_url, ua, timeout)
            msg = data.get("message")
            if isinstance(msg, dict):
                candidates.append(_parse_crossref_item(msg))
        elif query_str:
            params: dict[str, str] = {"query.bibliographic": query_str, "rows": "3"}
            if mailto:
                params["mailto"] = mailto
            cr_url = f"https://api.crossref.org/works?{urllib.parse.urlencode(params)}"
            data = _http_get_json(cr_url, ua, timeout)
            for item in (data.get("message") or {}).get("items") or []:
                candidates.append(_parse_crossref_item(item))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        errors.append(f"CrossRef: {type(exc).__name__}: {exc}")

    # 2. OpenAlex (run if DOI wasn't already resolved cleanly or to cross-check)
    try:
        if clean_doi:
            oa_url = f"https://api.openalex.org/works/https://doi.org/{urllib.parse.quote(clean_doi, safe='')}"
            if mailto:
                oa_url += f"?mailto={urllib.parse.quote(mailto)}"
            data = _http_get_json(oa_url, ua, timeout)
            if isinstance(data, dict) and data.get("id"):
                candidates.append(_parse_openalex_item(data))
        elif query_str:
            params = {"search": query_str, "per-page": "3"}
            if mailto:
                params["mailto"] = mailto
            oa_url = f"https://api.openalex.org/works?{urllib.parse.urlencode(params)}"
            data = _http_get_json(oa_url, ua, timeout)
            for item in data.get("results") or []:
                candidates.append(_parse_openalex_item(item))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        errors.append(f"OpenAlex: {type(exc).__name__}: {exc}")

    for cand in candidates:
        cand["confidence"] = _score_candidate(
            query_title=title or query_str,
            query_year=year,
            query_author=author_surname,
            query_doi=clean_doi,
            cand_title=cand.get("title", ""),
            cand_year=cand.get("year", ""),
            cand_authors=cand.get("authors", []),
            cand_doi=cand.get("doi", ""),
        )

    candidates.sort(key=lambda c: c.get("confidence", 0.0), reverse=True)

    if not candidates and errors:
        status = "network_error"
    elif not candidates:
        status = "not_found"
    else:
        top_conf = candidates[0]["confidence"]
        if top_conf >= 0.82:
            status = "verified_high_confidence"
        elif top_conf >= 0.52:
            status = "ambiguous"
        else:
            status = "not_found"

    return {
        "status": status,
        "query": {"title": title, "author_surname": author_surname, "year": year, "doi": clean_doi, "raw_query": query_str},
        "best_match": candidates[0] if status == "verified_high_confidence" else None,
        "candidates": candidates[:4],
        "errors": errors,
    }


def _first_surname(author_field: str) -> str:
    if not author_field:
        return ""
    first = re.split(r"\s+and\s+", author_field, maxsplit=1, flags=re.IGNORECASE)[0]
    first = first.replace("{", "").replace("}", "").strip()
    if "," in first:
        return first.split(",", 1)[0].strip()
    parts = first.split()
    return parts[-1] if parts else ""


def main() -> int:
    _configure_utf8_stdio()

    parser = argparse.ArgumentParser(
        description="Look up missing or ambiguous bibliography metadata via CrossRef & OpenAlex."
    )
    parser.add_argument(
        "--bib-audit",
        type=Path,
        default=None,
        help="Path to JSON output from bib_audit.py.",
    )
    parser.add_argument("--all", action="store_true", help="Look up all entries, not only unmatched/ambiguous.")
    parser.add_argument("--doi", type=str, default="", help="Single DOI to look up.")
    parser.add_argument("--query", type=str, default="", help="Single bibliographic search query.")
    parser.add_argument("--mailto", type=str, default=None, help="Optional contact email for CrossRef/OpenAlex polite pool.")
    parser.add_argument("--timeout", type=int, default=12, help="HTTP timeout per request in seconds (default: 12).")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON output file path.")
    args = parser.parse_args()

    if not args.bib_audit and not args.doi and not args.query:
        parser.error("Provide --bib-audit, --doi, or --query.")

    results: list[dict[str, Any]] = []
    if args.bib_audit:
        audit_path = args.bib_audit.expanduser().resolve()
        if not audit_path.is_file():
            print(f"Error: bib_audit JSON not found: {audit_path}", file=sys.stderr)
            return 1
        audit_data = json.loads(audit_path.read_text(encoding="utf-8"))
        for entry in audit_data.get("entries", []):
            status = entry.get("match_status")
            if not args.all and status == "matched":
                continue
            fields = entry.get("fields", {})
            raw_year = fields.get("year") or fields.get("date") or ""
            ym = re.search(r"\b(19|20)\d{2}\b", raw_year)
            year = ym.group(0) if ym else ""
            res = lookup_reference(
                title=fields.get("title", ""),
                author_surname=_first_surname(fields.get("author", "") or fields.get("editor", "")),
                year=year,
                doi=fields.get("doi", ""),
                mailto=args.mailto,
                timeout=max(3, args.timeout),
            )
            results.append({"ref_id": entry.get("ref_id"), "key": entry.get("key"), **res})
    else:
        results.append(
            lookup_reference(
                doi=args.doi,
                raw_query=args.query,
                mailto=args.mailto,
                timeout=max(3, args.timeout),
            )
        )

    payload = {"lookup_count": len(results), "results": results}
    serialized = json.dumps(payload, indent=2, ensure_ascii=False)

    if args.output:
        out_path = args.output.expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(serialized, encoding="utf-8")
        print(f"Looked up {len(results)} reference(s) -> {out_path}")
    else:
        print(serialized)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
