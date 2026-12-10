#!/usr/bin/env python3
"""Cross-platform PDF indexer for bibliography metadata verification (Windows, macOS, Linux)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
ISBN_RE = re.compile(
    r"(?:\bISBN(?:-1[03])?:?\s*(?:97[89][-\s]?)?\d[\d\s-]{8,15}[\dXx]\b"
    r"|\b97[89][-\s]\d{1,5}[-\s]\d{1,7}[-\s]\d{1,7}[-\s][\dXx]\b)"
)
COPYRIGHT_HINTS_RE = re.compile(
    r"\b(?:copyright|©|isbn|issn|published by|proceedings of|all rights reserved|cip)\b",
    re.IGNORECASE,
)


def _configure_utf8_stdio() -> None:
    """Ensure UTF-8 output on Windows consoles without requiring -X utf8."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001 - ignore non-reconfigurable streams
                pass


def _extract_pages_pymupdf(pdf_path: Path, max_pages: int) -> tuple[dict[str, str], list[str]]:
    try:
        import pymupdf  # type: ignore
    except ImportError:
        import fitz as pymupdf  # type: ignore

    with pymupdf.open(pdf_path) as doc:
        raw_meta = doc.metadata or {}
        metadata = {
            k: str(v).strip()
            for k, v in raw_meta.items()
            if v and str(v).strip()
        }
        pages_text = [
            doc[idx].get_text("text") or ""
            for idx in range(min(max_pages, len(doc)))
        ]
        return metadata, pages_text


def _extract_pages_pypdf(pdf_path: Path, max_pages: int) -> tuple[dict[str, str], list[str]]:
    from pypdf import PdfReader  # type: ignore

    reader = PdfReader(str(pdf_path))
    raw_meta = reader.metadata or {}
    metadata = {
        str(k).lstrip("/"): str(v).strip()
        for k, v in raw_meta.items()
        if v and str(v).strip()
    }
    pages_text = [
        reader.pages[idx].extract_text() or ""
        for idx in range(min(max_pages, len(reader.pages)))
    ]
    return metadata, pages_text


def _has_pdf_backend() -> bool:
    for mod_name in ("pymupdf", "fitz", "pypdf"):
        try:
            __import__(mod_name)
            return True
        except ImportError:
            continue
    return False


def _select_relevant_text(pages_text: list[str], initial_pages: int) -> tuple[str, int]:
    """Use initial_pages first; expand up to len(pages_text) when book/copyright cues are missing."""
    initial_slice = pages_text[:initial_pages]
    initial_joined = "\n".join(initial_slice)
    has_doi = bool(DOI_RE.search(initial_joined))
    has_isbn_or_copyright = bool(ISBN_RE.search(initial_joined) or COPYRIGHT_HINTS_RE.search(initial_joined))

    if len(pages_text) > initial_pages and (
        (not has_doi and not has_isbn_or_copyright) or len(initial_joined.strip()) < 400
    ):
        return "\n".join(pages_text), len(pages_text)
    return initial_joined, len(initial_slice)


def extract_pdf_summary(
    pdf_path: Path,
    root_dir: Path,
    initial_pages: int = 2,
    max_pages: int = 5,
    max_chars: int = 5000,
    has_backend: bool = True,
) -> dict[str, Any]:
    """Extract PDF metadata, DOIs, ISBNs, and truncated front/copyright-page text."""
    record: dict[str, Any] = {
        "filename": pdf_path.name,
        "relative_path": pdf_path.relative_to(root_dir).as_posix(),
        "absolute_path": pdf_path.resolve().as_posix(),
        "size_bytes": pdf_path.stat().st_size,
        "pages_scanned": 0,
        "pdf_metadata": {},
        "dois_found": [],
        "isbns_found": [],
        "first_pages_text": "",
        "error": None,
    }

    if not has_backend:
        record["error"] = (
            "MissingDependency: install 'pypdf' or 'pymupdf' (e.g. `pip install pypdf`), "
            "or inspect this PDF directly with file-reading tools."
        )
        return record

    pages_text: list[str] = []
    meta: dict[str, str] = {}
    last_err: Exception | None = None
    effective_max = max(initial_pages, max_pages)

    for extractor in (_extract_pages_pymupdf, _extract_pages_pypdf):
        try:
            meta, pages_text = extractor(pdf_path, effective_max)
            last_err = None
            break
        except ImportError as exc:
            last_err = exc
        except Exception as exc:  # noqa: BLE001 - continue to fallback or report error
            last_err = exc

    if last_err is not None and not pages_text and not meta:
        record["error"] = f"{type(last_err).__name__}: {last_err}"
        return record

    selected_text, pages_scanned = _select_relevant_text(pages_text, initial_pages)
    normalized_text = re.sub(r"[ \t]+", " ", selected_text).strip()
    meta_blob = " ".join(meta.values())
    combined_for_ids = f"{meta_blob}\n{normalized_text}"

    dois = sorted({m.rstrip(".,;)") for m in DOI_RE.findall(combined_for_ids)})
    isbns = sorted({re.sub(r"\s+", " ", m).strip() for m in ISBN_RE.findall(combined_for_ids)})

    record["pages_scanned"] = pages_scanned
    record["pdf_metadata"] = meta
    record["dois_found"] = dois
    record["isbns_found"] = isbns
    record["first_pages_text"] = normalized_text[:max_chars]
    return record


def main() -> int:
    _configure_utf8_stdio()

    parser = argparse.ArgumentParser(
        description="Index local PDF files for bibliography metadata verification."
    )
    parser.add_argument("pdf_dir", type=Path, help="Directory containing PDF files.")
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Search subdirectories recursively.",
    )
    parser.add_argument(
        "--pages",
        type=int,
        default=2,
        help="Initial leading pages to scan per PDF (default: 2).",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=5,
        help="Max leading pages to scan when book/copyright metadata is missing (default: 5).",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=5000,
        help="Maximum extracted characters per PDF (default: 5000).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional JSON output file path (prints to stdout if omitted).",
    )
    args = parser.parse_args()

    root_dir = args.pdf_dir.expanduser().resolve()
    if not root_dir.is_dir():
        print(f"Error: directory not found: {root_dir}", file=sys.stderr)
        return 1

    has_backend = _has_pdf_backend()
    if not has_backend:
        print(
            "Warning: no PDF reader installed ('pypdf' or 'pymupdf'). "
            "Returning file inventory only; install with `pip install pypdf` for text extraction.",
            file=sys.stderr,
        )

    pattern = "**/*.pdf" if args.recursive else "*.pdf"
    pdf_files = sorted(
        (p for p in root_dir.glob(pattern) if p.is_file()),
        key=lambda p: p.as_posix().lower(),
    )

    results = [
        extract_pdf_summary(
            pdf_path=p,
            root_dir=root_dir,
            initial_pages=max(1, args.pages),
            max_pages=max(1, args.max_pages),
            max_chars=max(200, args.max_chars),
            has_backend=has_backend,
        )
        for p in pdf_files
    ]

    payload = {
        "root_dir": root_dir.as_posix(),
        "has_pdf_backend": has_backend,
        "pdf_count": len(results),
        "files": results,
    }
    serialized = json.dumps(payload, indent=2, ensure_ascii=False)

    if args.output:
        out_path = args.output.expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(serialized, encoding="utf-8")
        print(f"Indexed {len(results)} PDF(s) -> {out_path}")
    else:
        print(serialized)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
