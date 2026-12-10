#!/usr/bin/env python3
"""Pure-Python .bib parser, deterministic metadata linter, .tex citation checker, and PDF matcher."""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b", re.IGNORECASE)
PAGE_SINGLE_HYPHEN_RE = re.compile(r"^\s*\d+\s*-\s*\d+\s*$")
MOJIBAKE_RE = re.compile(r"(?:Ã[\x80-\xbf]|â€[œž™–—]|ï¿½|Â[\xa0-\xbf])")
LATEX_CMD_RE = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?")
TEX_COMMENT_RE = re.compile(r"(?<!\\)%.*$")
TEX_INPUT_RE = re.compile(r"\\(?:input|include)\{([^}]+)\}")
TEX_CITE_RE = re.compile(
    r"\\(?:[a-zA-Z]*cite[a-zA-Z]*)\*?(?:\[[^\]]*\])*\{([^}]+)\}"
)
BIBLATEX_HINT_RE = re.compile(r"\\(?:usepackage(?:\[[^\]]*\])?\{biblatex\}|addbibresource\{)")
BIBTEX_HINT_RE = re.compile(r"\\(?:bibliographystyle|bibliography)\{")
STOPWORDS = {"a", "an", "and", "the", "of", "for", "in", "on", "to", "with", "de", "da", "do", "dos", "das", "e", "em", "para"}
NAME_PARTICLES = {"da", "de", "do", "dos", "das", "del", "della", "van", "von", "der", "den", "la", "le", "du", "e"}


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


def _normalize_text(text: str) -> str:
    cleaned = LATEX_CMD_RE.sub(" ", text)
    cleaned = cleaned.replace("{", "").replace("}", "")
    cleaned = _strip_accents(cleaned).lower()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalize_doi(doi: str) -> str:
    val = doi.strip().lower()
    val = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", val)
    return val.rstrip(".,;)")


def _skip_ws_and_comments(src: str, pos: int) -> int:
    n = len(src)
    while pos < n:
        if src[pos].isspace():
            pos += 1
        elif src[pos] == "%":
            nl = src.find("\n", pos)
            pos = n if nl == -1 else nl + 1
        else:
            break
    return pos


def _read_braced(src: str, pos: int, open_ch: str, close_ch: str) -> tuple[str, int]:
    """Read balanced {...} or (...) block starting at open_ch."""
    depth = 0
    start = pos + 1
    n = len(src)
    while pos < n:
        ch = src[pos]
        if ch == "\\" and pos + 1 < n:
            pos += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return src[start:pos], pos + 1
        pos += 1
    return src[start:], n


def _read_quoted(src: str, pos: int) -> tuple[str, int]:
    """Read "..." field value respecting nested braces and escaped quotes."""
    start = pos + 1
    pos += 1
    depth = 0
    n = len(src)
    while pos < n:
        ch = src[pos]
        if ch == "\\" and pos + 1 < n:
            pos += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        elif ch == '"' and depth == 0:
            return src[start:pos], pos + 1
        pos += 1
    return src[start:], n


def _read_field_value(src: str, pos: int) -> tuple[str, int]:
    """Read BibTeX field value including `#` string concatenations."""
    parts: list[str] = []
    n = len(src)
    while pos < n:
        pos = _skip_ws_and_comments(src, pos)
        if pos >= n:
            break
        ch = src[pos]
        if ch == "{":
            val, pos = _read_braced(src, pos, "{", "}")
            parts.append(val)
        elif ch == '"':
            val, pos = _read_quoted(src, pos)
            parts.append(val)
        else:
            start = pos
            while pos < n and src[pos] not in ",}#\n\r":
                pos += 1
            parts.append(src[start:pos].strip())

        pos = _skip_ws_and_comments(src, pos)
        if pos < n and src[pos] == "#":
            pos += 1
            continue
        break
    return " ".join(p for p in parts if p).strip(), pos


def parse_bib_text(content: str) -> list[dict[str, Any]]:
    """Parse BibTeX/BibLaTeX entries from raw .bib content."""
    entries: list[dict[str, Any]] = []
    pos = 0
    n = len(content)
    idx = 0

    while pos < n:
        at_pos = content.find("@", pos)
        if at_pos == -1:
            break
        line_num = content.count("\n", 0, at_pos) + 1
        pos = at_pos + 1

        m_type = re.match(r"\s*([A-Za-z][A-Za-z0-9_-]*)", content[pos:])
        if not m_type:
            continue
        entry_type = m_type.group(1).lower()
        pos += m_type.end()
        pos = _skip_ws_and_comments(content, pos)
        if pos >= n or content[pos] not in "{(":
            continue

        open_ch = content[pos]
        close_ch = "}" if open_ch == "{" else ")"
        body, pos = _read_braced(content, pos, open_ch, close_ch)

        if entry_type in ("comment", "preamble", "string"):
            continue

        comma_pos = body.find(",")
        if comma_pos == -1:
            continue
        cite_key = body[:comma_pos].strip()
        fields_raw = body[comma_pos + 1 :]

        fields: dict[str, str] = {}
        fpos = 0
        fn = len(fields_raw)
        while fpos < fn:
            fpos = _skip_ws_and_comments(fields_raw, fpos)
            if fpos < fn and fields_raw[fpos] == ",":
                fpos += 1
                continue
            m_name = re.match(r"([A-Za-z0-9_:-]+)\s*=", fields_raw[fpos:])
            if not m_name:
                next_comma = fields_raw.find(",", fpos)
                if next_comma == -1:
                    break
                fpos = next_comma + 1
                continue
            fname = m_name.group(1).lower()
            fpos += m_name.end()
            fval, fpos = _read_field_value(fields_raw, fpos)
            fields[fname] = re.sub(r"\s+", " ", fval).strip()

        idx += 1
        entries.append(
            {
                "ref_id": f"ref-{idx}",
                "entry_type": entry_type,
                "key": cite_key,
                "line": line_num,
                "fields": fields,
            }
        )

    return entries


def _find_unbraced_acronyms(title: str) -> list[str]:
    """Detect all-caps acronyms (>= 2 chars) outside braces in a BibTeX title."""
    out: list[str] = []
    depth = 0
    buf: list[str] = []
    for ch in title:
        if ch == "{":
            depth += 1
            buf.append(" ")
        elif ch == "}":
            depth = max(0, depth - 1)
            buf.append(" ")
        elif depth == 0:
            buf.append(ch)
        else:
            buf.append(" ")
    unbraced = "".join(buf)
    for tok in re.findall(r"\b[A-Z]{2,}[A-Z0-9-]*\b", unbraced):
        if tok not in ("II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII"):
            out.append(tok)
    return sorted(set(out))


def _check_author_risks(author_field: str) -> list[str]:
    """Flag potential compound-surname mis-splits or un-comma'd multi-word names."""
    warnings: list[str] = []
    authors = [a.strip() for a in re.split(r"\s+and\s+", author_field, flags=re.IGNORECASE) if a.strip()]
    for raw in authors:
        cleaned = raw.replace("{", "").replace("}", "").strip()
        if "," in cleaned:
            last_part = cleaned.split(",", 1)[0].strip()
            last_tokens = [t for t in last_part.split() if t.lower() not in NAME_PARTICLES]
            if len(last_tokens) >= 2 and "-" not in last_part and "{" not in raw.split(",", 1)[0]:
                warnings.append(
                    f"Multi-word surname before comma ('{cleaned}'): verify against PDF whether "
                    "all tokens belong to the surname or if Zotero mis-split given/family names."
                )
        else:
            tokens = [t for t in cleaned.split() if t.lower() not in NAME_PARTICLES]
            if len(tokens) >= 3:
                warnings.append(
                    f"Uninverted 3+ token author ('{cleaned}'): verify surname boundary and prefer 'Last, First' in .bib."
                )
    return warnings


def lint_bib_entry(entry: dict[str, Any], tex_mode: str | None = None) -> list[dict[str, str]]:
    """Run deterministic metadata & formatting checks on a parsed .bib entry."""
    issues: list[dict[str, str]] = []
    fields = entry["fields"]
    etype = entry["entry_type"]

    pages = fields.get("pages", "")
    if pages and PAGE_SINGLE_HYPHEN_RE.match(pages):
        issues.append(
            {
                "code": "SINGLE_HYPHEN_PAGE_RANGE",
                "severity": "low",
                "message": f"Pages '{pages}' use a single hyphen '-' instead of BibTeX en-dash '--'.",
            }
        )

    title = fields.get("title", "")
    if title:
        acronyms = _find_unbraced_acronyms(title)
        if acronyms:
            issues.append(
                {
                    "code": "UNBRACED_ACRONYM_IN_TITLE",
                    "severity": "low",
                    "message": f"Unbraced acronyms in title ({', '.join(acronyms)}) may be lowercased by BibTeX styles.",
                }
            )
    else:
        issues.append(
            {"code": "MISSING_TITLE", "severity": "high", "message": "Missing 'title' field."}
        )

    for fname, fval in fields.items():
        if MOJIBAKE_RE.search(fval):
            issues.append(
                {
                    "code": "MOJIBAKE_SUSPECT",
                    "severity": "high",
                    "message": f"Possible character-encoding corruption in '{fname}': {fval}",
                }
            )

    if not fields.get("author") and not fields.get("editor"):
        issues.append(
            {"code": "MISSING_AUTHOR_OR_EDITOR", "severity": "medium", "message": "Missing 'author' and 'editor'."}
        )
    elif fields.get("author"):
        for warn in _check_author_risks(fields["author"]):
            issues.append(
                {"code": "COMPOUND_NAME_REVIEW", "severity": "medium", "message": warn}
            )

    has_year = bool(fields.get("year") or fields.get("date"))
    if not has_year:
        issues.append(
            {"code": "MISSING_YEAR_OR_DATE", "severity": "high", "message": "Missing 'year' / 'date' field."}
        )

    if etype in ("article", "inproceedings", "conference") and not fields.get("doi"):
        issues.append(
            {"code": "MISSING_DOI", "severity": "low", "message": f"Missing 'doi' for @{etype} entry."}
        )

    has_bibtex_fields = bool(fields.get("journal") or fields.get("year") or fields.get("address"))
    has_biblatex_fields = bool(fields.get("journaltitle") or fields.get("date") or fields.get("location"))
    if has_bibtex_fields and has_biblatex_fields:
        issues.append(
            {
                "code": "MIXED_BIBTEX_BIBLATEX_FIELDS",
                "severity": "medium",
                "message": "Entry mixes classic BibTeX (journal/year/address) and BibLaTeX (journaltitle/date/location) fields.",
            }
        )
    elif tex_mode == "biblatex" and fields.get("journal") and not fields.get("journaltitle"):
        issues.append(
            {
                "code": "BIBLATEX_PREFERS_JOURNALTITLE",
                "severity": "low",
                "message": "Document uses BibLaTeX; verify whether 'journaltitle'/'date' are preferred over 'journal'/'year'.",
            }
        )
    elif tex_mode == "bibtex" and has_biblatex_fields:
        issues.append(
            {
                "code": "BIBTEX_INCOMPATIBLE_FIELDS",
                "severity": "medium",
                "message": "Document uses classic BibTeX; BibLaTeX fields (journaltitle/date/location) may be ignored.",
            }
        )

    return issues


def _extract_first_author_surname(author_field: str) -> str:
    if not author_field:
        return ""
    first = re.split(r"\s+and\s+", author_field, maxsplit=1, flags=re.IGNORECASE)[0]
    first = first.replace("{", "").replace("}", "").strip()
    if "," in first:
        surname = first.split(",", 1)[0].strip()
    else:
        parts = first.split()
        surname = parts[-1] if parts else ""
    return _normalize_text(surname)


def _extract_year(fields: dict[str, str]) -> str:
    raw = fields.get("year") or fields.get("date") or ""
    m = re.search(r"\b(19|20)\d{2}\b", raw)
    return m.group(0) if m else ""


def match_entry_to_pdfs(entry: dict[str, Any], pdf_files: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministically match a bibliography entry against indexed local PDFs."""
    fields = entry["fields"]
    entry_doi = _normalize_doi(fields.get("doi", "")) or _normalize_doi(fields.get("url", ""))
    if not entry_doi and fields.get("url"):
        m_doi = DOI_RE.search(fields["url"])
        if m_doi:
            entry_doi = _normalize_doi(m_doi.group(0))

    norm_title = _normalize_text(fields.get("title", ""))
    title_tokens = {t for t in norm_title.split() if t not in STOPWORDS and len(t) > 2}
    surname = _extract_first_author_surname(fields.get("author", "") or fields.get("editor", ""))
    year = _extract_year(fields)

    scored: list[dict[str, Any]] = []
    for pdf in pdf_files:
        pdf_dois = {_normalize_doi(d) for d in pdf.get("dois_found", [])}
        if entry_doi and entry_doi in pdf_dois:
            return {
                "match_status": "matched",
                "confidence": 1.0,
                "reason": f"Exact DOI match ({entry_doi})",
                "matched_pdf": pdf["relative_path"],
                "candidates": [{"relative_path": pdf["relative_path"], "score": 1.0}],
            }

        meta_title = _normalize_text((pdf.get("pdf_metadata") or {}).get("title", ""))
        text_head = _normalize_text((pdf.get("first_pages_text") or "")[:1800])
        fname_norm = _normalize_text(Path(pdf["filename"]).stem)

        best_title_score = 0.0
        if norm_title:
            if norm_title in text_head:
                best_title_score = 0.95
            elif meta_title:
                best_title_score = max(
                    best_title_score,
                    SequenceMatcher(None, norm_title, meta_title).ratio(),
                )
            if title_tokens:
                head_tokens = set(text_head.split()) | set(fname_norm.split())
                overlap = len(title_tokens & head_tokens) / len(title_tokens)
                best_title_score = max(best_title_score, overlap * 0.9)

        bonus = 0.0
        full_blob = f"{meta_title} {text_head} {fname_norm}"
        if surname and surname in full_blob:
            bonus += 0.08
        if year and year in full_blob:
            bonus += 0.05

        score = round(min(0.99, best_title_score + bonus), 3)
        if score >= 0.45:
            scored.append(
                {
                    "relative_path": pdf["relative_path"],
                    "score": score,
                    "title_score": round(best_title_score, 3),
                }
            )

    scored.sort(key=lambda c: c["score"], reverse=True)
    if not scored:
        return {
            "match_status": "unmatched_needs_web",
            "confidence": 0.0,
            "reason": "No local PDF exceeded similarity threshold.",
            "matched_pdf": None,
            "candidates": [],
        }

    top = scored[0]
    second = scored[1] if len(scored) > 1 else None
    if top["score"] >= 0.78 and (second is None or (top["score"] - second["score"]) >= 0.12):
        return {
            "match_status": "matched",
            "confidence": top["score"],
            "reason": "Strong title/author/year match against local PDF.",
            "matched_pdf": top["relative_path"],
            "candidates": scored[:3],
        }

    return {
        "match_status": "ambiguous",
        "confidence": top["score"],
        "reason": "Borderline or multiple competing local PDF matches; manual verification needed.",
        "matched_pdf": None,
        "candidates": scored[:3],
    }


def _collect_tex_files(tex_path: Path, visited: set[Path] | None = None) -> list[Path]:
    if visited is None:
        visited = set()
    resolved = tex_path.resolve()
    if resolved in visited or not resolved.is_file():
        return []
    visited.add(resolved)
    files = [resolved]
    try:
        raw = resolved.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return files

    for line in raw.splitlines():
        stripped = TEX_COMMENT_RE.sub("", line)
        for m in TEX_INPUT_RE.finditer(stripped):
            inc = m.group(1).strip()
            candidate = resolved.parent / inc
            if candidate.suffix == "":
                candidate = candidate.with_suffix(".tex")
            files.extend(_collect_tex_files(candidate, visited))
    return files


def inspect_tex_citations(tex_path: Path, bib_keys: set[str]) -> dict[str, Any]:
    """Detect BibTeX vs BibLaTeX mode and check in-text citation keys against .bib keys."""
    tex_files = _collect_tex_files(tex_path)
    cited_order: list[str] = []
    seen_cited: set[str] = set()
    saw_biblatex = False
    saw_bibtex = False

    for tf in tex_files:
        raw = tf.read_text(encoding="utf-8", errors="replace")
        cleaned_lines = [TEX_COMMENT_RE.sub("", line) for line in raw.splitlines()]
        cleaned = "\n".join(cleaned_lines)
        if BIBLATEX_HINT_RE.search(cleaned):
            saw_biblatex = True
        if BIBTEX_HINT_RE.search(cleaned):
            saw_bibtex = True
        for m in TEX_CITE_RE.finditer(cleaned):
            for key in m.group(1).split(","):
                k = key.strip()
                if k and k not in seen_cited:
                    seen_cited.add(k)
                    cited_order.append(k)

    tex_mode = "biblatex" if saw_biblatex else ("bibtex" if saw_bibtex else "unknown")
    missing_in_bib = [k for k in cited_order if k not in bib_keys]
    uncited_in_tex = sorted(bib_keys - seen_cited)

    return {
        "tex_root": tex_path.resolve().as_posix(),
        "tex_files_scanned": [p.as_posix() for p in tex_files],
        "citation_engine": tex_mode,
        "cited_keys_in_order": cited_order,
        "missing_in_bib": missing_in_bib,
        "uncited_in_tex": uncited_in_tex,
    }


def main() -> int:
    _configure_utf8_stdio()

    parser = argparse.ArgumentParser(
        description="Audit a .bib file, check .tex citation consistency, and match against pdf_index.json."
    )
    parser.add_argument("bib_file", type=Path, help="Path to the .bib file.")
    parser.add_argument(
        "--pdf-index",
        type=Path,
        default=None,
        help="Optional JSON generated by inspect_pdfs.py.",
    )
    parser.add_argument(
        "--tex",
        type=Path,
        default=None,
        help="Optional root .tex file to verify BibTeX/BibLaTeX mode and \\cite{} keys.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional JSON output path (prints to stdout if omitted).",
    )
    args = parser.parse_args()

    bib_path = args.bib_file.expanduser().resolve()
    if not bib_path.is_file():
        print(f"Error: .bib file not found: {bib_path}", file=sys.stderr)
        return 1

    entries = parse_bib_text(bib_path.read_text(encoding="utf-8", errors="replace"))
    bib_keys = {e["key"] for e in entries}

    tex_report: dict[str, Any] | None = None
    tex_mode: str | None = None
    if args.tex:
        tex_path = args.tex.expanduser().resolve()
        if not tex_path.is_file():
            print(f"Error: .tex file not found: {tex_path}", file=sys.stderr)
            return 1
        tex_report = inspect_tex_citations(tex_path, bib_keys)
        if tex_report["citation_engine"] in ("bibtex", "biblatex"):
            tex_mode = tex_report["citation_engine"]

    pdf_files: list[dict[str, Any]] = []
    if args.pdf_index:
        idx_path = args.pdf_index.expanduser().resolve()
        if not idx_path.is_file():
            print(f"Error: pdf_index JSON not found: {idx_path}", file=sys.stderr)
            return 1
        pdf_payload = json.loads(idx_path.read_text(encoding="utf-8"))
        pdf_files = pdf_payload.get("files", [])

    audited: list[dict[str, Any]] = []
    counts = {"matched": 0, "ambiguous": 0, "unmatched_needs_web": 0}
    for entry in entries:
        issues = lint_bib_entry(entry, tex_mode=tex_mode)
        if pdf_files:
            match_info = match_entry_to_pdfs(entry, pdf_files)
        else:
            match_info = {
                "match_status": "unmatched_needs_web",
                "confidence": 0.0,
                "reason": "No PDF index supplied.",
                "matched_pdf": None,
                "candidates": [],
            }
        counts[match_info["match_status"]] += 1
        audited.append(
            {
                **entry,
                "issues": issues,
                **match_info,
            }
        )

    payload = {
        "bib_file": bib_path.as_posix(),
        "entry_count": len(audited),
        "match_summary": counts,
        "tex_check": tex_report,
        "entries": audited,
    }
    serialized = json.dumps(payload, indent=2, ensure_ascii=False)

    if args.output:
        out_path = args.output.expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(serialized, encoding="utf-8")
        print(
            f"Audited {len(audited)} entries "
            f"(matched={counts['matched']}, ambiguous={counts['ambiguous']}, "
            f"needs_web={counts['unmatched_needs_web']}) -> {out_path}"
        )
    else:
        print(serialized)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
