---
name: bibliography-formatter
description: >-
  Verifies, corrects, and formats bibliographies, .bib files, and reference
  lists against a requested citation standard (e.g., IEEE, APA, NP 405, ABNT,
  Chicago, Vancouver) using local PDFs and CrossRef/OpenAlex/web fallback.
  Trigger automatically—even if the user does not name this skill
  explicitly—whenever the user asks to check, fix, clean, verify, or format a
  bibliography, references, citations, or Zotero/BibTeX export (e.g., compound
  surnames, wrong author initials, missing DOIs/pages), or provides a
  document/reference list together with a citation style or folder of PDFs.
---

# Bibliography Verification & Citation-Standard Formatter

Audits and corrects reference lists (`.bib`, `.tex`, `.docx`, `.md`, `.txt`, `.pdf`) against **source PDFs**, **CrossRef/OpenAlex & web records**, and the **exact rules of the target citation standard**. Works identically on **Windows, macOS, and Linux**.

## Non-Negotiable Rules

1. **Ask directly when required inputs are missing.** Never guess the target citation standard or assume missing file paths. Ask concisely before starting (see Step 0).
2. **Never fabricate or guess metadata.** If a reference—or any specific field (author full name, year, journal, volume, issue, pages, DOI)—cannot be confirmed from the local PDFs or authoritative web sources, **do not invent or extrapolate it**. Leave uncertain parts flagged (`UNVERIFIED`) and report them explicitly.
3. **Verify the target citation standard & LaTeX engine.** Check [citation-standards.md](./references/citation-standards.md) first (and search online for specialized/institutional rules). For LaTeX projects, detect whether the document uses BibTeX or BibLaTeX before editing `.bib` fields.
4. **Fix root metadata when working with BibTeX.** Fix structured fields (`author`, `title`, `journal`/`journaltitle`, `year`/`date`, `pages`, `doi`) rather than bypassing them, because Zotero exports frequently mis-split compound surnames or drop case-protection braces.
5. **Summarize significant & sensitive changes before overwriting.** Present a concise pre-edit summary using `⚠️` alerts for any case needing human verification before applying destructive/sensitive changes (see Step 5).
6. **Preserve unrelated content.** Only edit bibliography entries or reference sections; leave document prose and unrelated files untouched.

---

## Step 0 — Check Inputs (Ask Simply & Directly if Missing)

Check whether the user has provided:
1. **Bibliography source** *(required)*: document path (`.bib`, `.tex`, `.docx`, `.md`, `.txt`, `.pdf`) or pasted reference list.
2. **Target citation standard** *(required)*: e.g., `IEEE`, `APA 7th`, `NP 405`, `ABNT`, `Chicago`, `Vancouver`, or institutional template rules.
3. **Local PDFs folder path** *(optional, recommended)*: directory containing the PDFs of the cited works. *(If working on a `.tex` project, also note the root `.tex` file path if available for BibTeX/BibLaTeX and `\cite{}` consistency checks.)*

**If any required input is missing**, stop and ask the user in a **short, direct message** (in the user's language, 1–3 concise bullets, no preamble). For example:
- Which document (or pasted reference list) should I check?
- Which citation standard should be applied (e.g., IEEE, APA 7th, NP 405)?
- Do you have a folder with the cited PDFs? If yes, please share the path (otherwise I will verify online).

*(If the input document is a compiled `.pdf`, explain briefly that PDFs cannot be edited cleanly in place and output a corrected `.md`/`.txt`/`.bib` file or structured report instead.)*

---

## Step 1 — Deterministic Indexing & Pre-Audit (Zero-Token Scripts)

Resolve `<skill_dir>` to the directory containing this `SKILL.md` and write intermediate JSON files into a temporary/scratch/artifact directory (never inside the user's repository). Use `python -X utf8 -B` on Windows or `python3 -X utf8 -B` on macOS/Linux:

1. **Index local PDFs** (when a PDF folder is provided) with [scripts/inspect_pdfs.py](./scripts/inspect_pdfs.py) — scans 2 pages by default and automatically expands up to 5 pages for books/proceedings missing DOI/ISBN/copyright cues on the first 2 pages:
   ```bash
   python3 -X utf8 -B "<skill_dir>/scripts/inspect_pdfs.py" "<pdf_folder>" --recursive --output "<scratch_dir>/pdf_index.json"
   ```
   *(If `pypdf`/`pymupdf` is missing, the script still returns the PDF file inventory so you can inspect individual PDFs directly with file-reading tools.)*

2. **Parse `.bib`, lint mechanics, check `.tex` citations & match PDFs** with [scripts/bib_audit.py](./scripts/bib_audit.py) *(for `.bib` inputs)*:
   ```bash
   python3 -X utf8 -B "<skill_dir>/scripts/bib_audit.py" "<refs.bib>" --pdf-index "<scratch_dir>/pdf_index.json" --tex "<main.tex>" --output "<scratch_dir>/bib_audit.json"
   ```
   *(Omit `--pdf-index` or `--tex` if not provided. For non-`.bib` files like `.md`/`.docx`/`.tex` manual lists, inventory entries `ref-1`, `ref-2`, ... directly and match against `pdf_index.json`.)*

---

## Step 2 — Verify Matched Local PDFs

For entries matched to a local PDF (`matched` or `ambiguous`), verify directly from the PDF text:
- **Author names & surname boundaries**: Check how the paper writes each author's full name. Pay special attention to `COMPOUND_NAME_REVIEW` warnings (e.g., Portuguese/Spanish names like *António Morais Ribeiro*), particles (`da`, `de`, `do`, `dos`, `van`, `von`), accents, and suffixes (`Jr.`, `Filho`, `Neto`).
- **Title, venue & bibliographic details**: Exact title/acronyms, journal/conference/book name, year/date, volume, issue, page range or article number, publisher/location (if required), and DOI/ISBN.

> **Scaling with Subagents (10+ references):** When parallel subagent tools are available and there are 10+ references, split verification across batches of 5–10 entries using `research` subagents, passing each batch the `bib_audit.json` / `pdf_index.json` slice and target standard rules. Aggregate all results before Step 5.

---

## Step 3 — CrossRef / OpenAlex API & Web Fallback

For any reference marked `unmatched_needs_web` or `ambiguous`, or whose local PDF lacks publication metadata (e.g., preprint missing journal/volume/pages/DOI):

1. **Run batch API lookup** via [scripts/web_lookup.py](./scripts/web_lookup.py) (queries CrossRef & OpenAlex in pure Python):
   ```bash
   python3 -X utf8 -B "<skill_dir>/scripts/web_lookup.py" --bib-audit "<scratch_dir>/bib_audit.json" --output "<scratch_dir>/web_lookup.json"
   ```
   *(Or for single/non-`.bib` entries: `--doi "<doi>"` or `--query "<title author year>"`.)*
2. **Use `search_web`** for any entry still returning `ambiguous`, `not_found`, or `network_error` (e.g., books, standards, websites, theses).
3. **Strict No-Fabrication Rule**: Only accept `verified_high_confidence` or unambiguously confirmed records. If a reference or specific field cannot be verified, mark it `UNVERIFIED` and never guess.

---

## Step 4 — Apply Citation Standard & Consistency Rules

Check [citation-standards.md](./references/citation-standards.md) (and online specification if needed) for:
1. **Standard formatting**: Author format/order, compound surnames, *et al.* limits, title casing, italics, punctuation, date/pages, and DOI/URL format.
2. **BibTeX vs. BibLaTeX consistency**: Preserve `journal`/`year`/`address` vs. `journaltitle`/`date`/`location` matching the `.tex` setup.
3. **In-text citation consistency**: Report any `missing_in_bib` keys, `uncited_in_tex` orphan `.bib` entries, out-of-order numeric citations (`[1]`, `[3]`, `[2]`), or Author–Year mismatches with the body text.

---

## Step 5 — Concise Pre-Edit Summary (`⚠️` Alerts) & Final Application

Before overwriting the target file (especially when editing `.bib`/`.tex`/`.docx` with substantive or sensitive changes):

1. Present a **short, focused summary** in the user's language:
   - **Simple mechanical fixes**: Summarize briefly in 1–2 lines with counts (e.g., *"12 mechanical fixes: page en-dashes `--`, `{ACRONYM}` title braces, and DOIs added from verified PDFs"*).
   - **Significant changes**: List concisely what actually changed (e.g., corrected author surname/initials, replaced arXiv preprint with published journal record, fixed year/venue).
   - **Sensitive cases requiring user review (`⚠️`)**: Highlight clearly with `⚠️` any item that needs the user's judgment or confirmation, such as:
     - `⚠️` Ambiguous compound surnames (e.g., whether a middle token is part of the surname);
     - `⚠️` Borderline/ambiguous PDF or CrossRef/OpenAlex matches;
     - `⚠️` Orphan `.bib` entries (`uncited_in_tex`), missing `\cite{}` keys, or BibTeX↔BibLaTeX mismatches;
     - `⚠️` `UNVERIFIED` references or fields that could not be found in PDFs or online (confirming nothing was invented).
2. Ask the user for quick confirmation to apply the changes whenever `⚠️` items exist (or when edits are extensive); once confirmed (or when changes are purely unambiguous and the user requested direct fixing), write the updated file and report the final outcome.
