"""Unit tests for the bibliography-formatter skill scripts and `scholar-kit install-skills`."""

from __future__ import annotations

import importlib.util
import sys
import urllib.error
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

from pypdf import PdfWriter

from writing_guard.cli import scholar_kit_main

if TYPE_CHECKING:
    import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / ".agents" / "skills" / "bibliography-formatter" / "scripts"


def _load_skill_module(name: str) -> ModuleType:
    script_path = SCRIPTS_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"skill_{name}", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_parse_bib_and_lint_catches_zotero_issues() -> None:
    bib_audit = _load_skill_module("bib_audit")
    bib_text = r"""
@string{jfluids = "Journal of Fluids"}

@article{ribeiro2025,
  author = {Morais Ribeiro, Ant{\'o}nio and Silva, Jo{\~a}o de},
  title = {A Study on IEEE Hydraulic Networks},
  journal = jfluids,
  year = {2025},
  pages = {12-24}
}

@article{mixed2024,
  author = {Doe, Jane},
  title = {Broken Ã¡ Encoding},
  journal = {Some Journal},
  journaltitle = {Some Journal},
  year = {2024}
}
"""
    entries = bib_audit.parse_bib_text(bib_text)
    assert [e["key"] for e in entries] == ["ribeiro2025", "mixed2024"]
    assert entries[0]["fields"]["journal"] == "jfluids"

    codes_0 = {issue["code"] for issue in bib_audit.lint_bib_entry(entries[0], tex_mode="biblatex")}
    assert "SINGLE_HYPHEN_PAGE_RANGE" in codes_0
    assert "UNBRACED_ACRONYM_IN_TITLE" in codes_0
    assert "COMPOUND_NAME_REVIEW" in codes_0
    assert "MISSING_DOI" in codes_0
    assert "BIBLATEX_PREFERS_JOURNALTITLE" in codes_0

    codes_1 = {issue["code"] for issue in bib_audit.lint_bib_entry(entries[1], tex_mode="bibtex")}
    assert "MOJIBAKE_SUSPECT" in codes_1
    assert "MIXED_BIBTEX_BIBLATEX_FIELDS" in codes_1


def test_inspect_tex_citations_detects_engine_and_orphans(tmp_path: Path) -> None:
    bib_audit = _load_skill_module("bib_audit")
    chapter = tmp_path / "chap1.tex"
    main_tex = tmp_path / "main.tex"
    chapter.write_text(
        "% \\cite{commentedOut}\nSee \\parencite{ribeiro2025, missing2026}.\n",
        encoding="utf-8",
    )
    main_tex.write_text(
        "\\documentclass{article}\n"
        "\\usepackage{biblatex}\n"
        "\\addbibresource{refs.bib}\n"
        "\\begin{document}\n"
        "\\input{chap1}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    report = bib_audit.inspect_tex_citations(main_tex, {"ribeiro2025", "orphan2023"})
    assert report["citation_engine"] == "biblatex"
    assert report["missing_in_bib"] == ["missing2026"]
    assert report["uncited_in_tex"] == ["orphan2023"]
    assert "commentedOut" not in report["cited_keys_in_order"]


def test_match_entry_to_pdfs_doi_title_and_unmatched() -> None:
    bib_audit = _load_skill_module("bib_audit")
    pdf_files = [
        {
            "filename": "ribeiro2025.pdf",
            "relative_path": "sub/ribeiro2025.pdf",
            "dois_found": ["10.1109/HYD.2025.001"],
            "pdf_metadata": {"title": "Hydraulic Networks"},
            "first_pages_text": "Hydraulic Networks by Antonio Morais Ribeiro 2025",
        },
        {
            "filename": "fluid_handbook.pdf",
            "relative_path": "fluid_handbook.pdf",
            "dois_found": [],
            "pdf_metadata": {"title": "Handbook of Fluid Mechanics"},
            "first_pages_text": "Handbook of Fluid Mechanics John Smith 2024",
        },
    ]

    doi_entry = {
        "fields": {
            "doi": "https://doi.org/10.1109/hyd.2025.001",
            "title": "Different Title",
        }
    }
    m_doi = bib_audit.match_entry_to_pdfs(doi_entry, pdf_files)
    assert m_doi["match_status"] == "matched"
    assert m_doi["confidence"] == 1.0
    assert m_doi["matched_pdf"] == "sub/ribeiro2025.pdf"

    title_entry = {
        "fields": {
            "author": "Smith, John",
            "title": "Handbook of Fluid Mechanics",
            "year": "2024",
        }
    }
    m_title = bib_audit.match_entry_to_pdfs(title_entry, pdf_files)
    assert m_title["match_status"] == "matched"
    assert m_title["matched_pdf"] == "fluid_handbook.pdf"

    miss_entry = {
        "fields": {
            "author": "Unknown, Alice",
            "title": "Completely Unrelated Quantum Biology Paper",
            "year": "2019",
        }
    }
    m_miss = bib_audit.match_entry_to_pdfs(miss_entry, pdf_files)
    assert m_miss["match_status"] == "unmatched_needs_web"
    assert m_miss["matched_pdf"] is None


def test_inspect_pdfs_smart_pages_and_isbn_regex() -> None:
    inspect_pdfs = _load_skill_module("inspect_pdfs")

    book_pages = [
        "Handbook of Fluid Mechanics",
        "Preface and Acknowledgments",
        "Copyright 2024 Academic Press\nISBN 978-0-12-345678-9",
        "Chapter 1",
    ]
    selected, scanned = inspect_pdfs._select_relevant_text(book_pages, initial_pages=2)
    assert scanned == 4
    assert "978-0-12-345678-9" in selected

    article_pages = [
        "A" * 500 + "\ndoi: 10.1109/HYD.2025.001",
        "Section 2",
        "References",
    ]
    _, scanned_art = inspect_pdfs._select_relevant_text(article_pages, initial_pages=2)
    assert scanned_art == 2

    isbns = inspect_pdfs.ISBN_RE.findall("Published 2024, ISBN 978-0-12-345678-9, ref 1109")
    assert isbns == ["ISBN 978-0-12-345678-9"]


def test_inspect_pdfs_fallback_and_real_pypdf_metadata(tmp_path: Path) -> None:
    inspect_pdfs = _load_skill_module("inspect_pdfs")
    pdf_path = tmp_path / "sample.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_metadata({"/Title": "Sample Paper", "/Subject": "doi: 10.1000/xyz123"})
    with pdf_path.open("wb") as fh:
        writer.write(fh)

    inv_rec = inspect_pdfs.extract_pdf_summary(pdf_path, tmp_path, has_backend=False)
    assert inv_rec["error"] is not None
    assert inv_rec["error"].startswith("MissingDependency:")
    assert inv_rec["relative_path"] == "sample.pdf"

    real_rec = inspect_pdfs.extract_pdf_summary(pdf_path, tmp_path, has_backend=True)
    assert real_rec["error"] is None
    meta_lower = {k.lower(): v for k, v in real_rec["pdf_metadata"].items()}
    assert meta_lower.get("title") == "Sample Paper"
    assert "10.1000/xyz123" in real_rec["dois_found"]


def test_web_lookup_high_confidence_and_network_error(monkeypatch: pytest.MonkeyPatch) -> None:
    web_lookup = _load_skill_module("web_lookup")

    def fake_get_ok(url: str, user_agent: str, timeout: int) -> dict:
        if "api.crossref.org" in url:
            return {
                "message": {
                    "DOI": "10.1109/HYD.2025.001",
                    "title": ["A Study on Hydraulic Networks"],
                    "container-title": ["Journal of Fluids"],
                    "author": [{"given": "António Morais", "family": "Ribeiro"}],
                    "published-print": {"date-parts": [[2025]]},
                    "volume": "12",
                    "issue": "3",
                    "page": "12-24",
                }
            }
        return {"id": "https://openalex.org/W123", "title": "A Study on Hydraulic Networks"}

    monkeypatch.setattr(web_lookup, "_http_get_json", fake_get_ok)
    res_ok = web_lookup.lookup_reference(doi="10.1109/HYD.2025.001")
    assert res_ok["status"] == "verified_high_confidence"
    assert res_ok["best_match"] is not None
    assert res_ok["best_match"]["authors"][0]["family"] == "Ribeiro"

    def fake_get_err(url: str, user_agent: str, timeout: int) -> dict:
        raise urllib.error.URLError("TLS offline")

    monkeypatch.setattr(web_lookup, "_http_get_json", fake_get_err)
    res_err = web_lookup.lookup_reference(title="Unreachable Paper", year="2024")
    assert res_err["status"] == "network_error"
    assert res_err["best_match"] is None
    assert len(res_err["errors"]) == 2


def test_scholar_kit_install_skills_lifecycle(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = tmp_path / "skills_dest"

    try:
        rc_help = scholar_kit_main(["install-skills", "--help"])
    except SystemExit as exc:
        rc_help = exc.code
    assert rc_help == 0
    capsys.readouterr()

    assert scholar_kit_main(["install-skills", "--target", str(target), "--status"]) == 0
    assert "not installed" in capsys.readouterr().out

    assert scholar_kit_main(["install-skills", "--target", str(target), "--copy"]) == 0
    copy_out = capsys.readouterr().out
    assert "Copied bibliography-formatter" in copy_out
    assert (target / "bibliography-formatter" / "SKILL.md").is_file()

    # Without --force, existing destination is preserved and skipped
    assert scholar_kit_main(["install-skills", "--target", str(target)]) == 0
    assert "Skipped bibliography-formatter" in capsys.readouterr().out

    # --force replaces static copy with live link (junction/symlink) or copy fallback
    assert scholar_kit_main(["install-skills", "--target", str(target), "--force"]) == 0
    force_out = capsys.readouterr().out
    assert "bibliography-formatter" in force_out

    assert scholar_kit_main(["install-skills", "--target", str(target), "--status"]) == 0
    status_out = capsys.readouterr().out
    assert "bibliography-formatter:" in status_out

    assert scholar_kit_main(["install-skills", "--target", str(target), "--uninstall"]) == 0
    assert "Removed bibliography-formatter" in capsys.readouterr().out
    assert not (target / "bibliography-formatter").exists()
