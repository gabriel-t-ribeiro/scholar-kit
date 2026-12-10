# Citation Standards & Metadata Pitfalls Reference

Use this guide when auditing bibliography entries and fixing Zotero / BibTeX / manual reference lists. Always verify edge cases or institutional overrides via web search against the official specification of the requested standard.

---

## 1. Common Zotero & BibTeX Metadata Pitfalls

Reference managers often import broken metadata from publisher scrapers or PDF headers:

- **Compound Surnames & Given Names (Portuguese / Spanish / Multi-word names):**
  - Example: *António Morais Ribeiro* (first name `António`, middle name `Morais`, paternal/final surname `Ribeiro` — or a hyphenated/compound family name depending on the author's usage and the target norm).
  - Zotero sometimes places two words into `Last Name` (`Morais Ribeiro, António`) when only the final surname belongs there (`Ribeiro, António Morais`), or vice versa for genuine double-barrelled surnames (e.g., *García Márquez* in Spanish, or hyphenated *Silva-Santos*).
  - **Check the PDF** (and ORCID / publisher record / author's other papers) to determine which tokens are given names vs. family names, and apply the target standard's rule for compound surnames and particles (`da`, `de`, `do`, `dos`, `das`, `van`, `von`).
  - **In BibTeX (`.bib`)**: Use `Last, First Middle` (e.g. `Ribeiro, António Morais` -> initials `A. M. Ribeiro` or `Ribeiro, A. M.`). Wrap multi-word true surnames in braces only when both words are strictly part of the surname (e.g. `{García Márquez}, Gabriel`).
- **Capitalization Stripped by BibTeX Styles:**
  - Styles such as `IEEEtran` or APA/sentence-case converters lowercase titles unless proper nouns and acronyms are protected with braces: `{IEEE}`, `{COVID-19}`, `{Portugal}`, `{Python}`.
- **Pages & Article Numbers:**
  - Electronic-only journals often use an article ID (e.g., `e12345` or `104215`) rather than `pp. 12–24`. Verify in the PDF whether `pages` is a range (`12--24` in `.bib`) or an article number.
- **Accents & Encoding:**
  - Watch for mojibake (`Ã¡`, `Ã£`) or dropped diacritics (`Antonio` instead of `António`) in Zotero exports. Restore exact Unicode/LaTeX accents matching the source PDF.
- **Preprint vs. Published Version:**
  - Zotero often keeps an arXiv/bioRxiv preprint entry even when the PDF or publisher record shows a peer-reviewed journal/conference publication. Verify and update if the cited PDF is the published version (or keep preprint details if the preprint itself is cited).

---

## 2. Quick Comparison of Major Citation Standards

> **Important:** Details below summarize core conventions. Always check the exact edition/variant requested by the user (e.g., university thesis template variations).

| Standard | Ordering | In-Text Style | Author Format in Bibliography | Title Case | Date / Year Position | DOI / URL |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **IEEE** | Appearance order (`[1]`, `[2]`) | `[1]` | `F. M. Last` (`A. M. Ribeiro`); `et al.` when > 6 authors (check current IEEE Reference Guide) | Article/chapter in `"Sentence case"` (books/journals in *Title Case* italics) | Month Year (e.g., `Jan. 2024` or `2024`) near end before DOI | `doi: 10.xxxx/xxxxx.` |
| **APA (7th ed.)** | Alphabetical by 1st author surname | `(Last, Year)` | `Last, F. M., & Last2, F. M.` (up to 20 authors; `...` before last if >= 21) | Sentence case for article/book titles (books italicized) | `(Year)` immediately after authors | `https://doi.org/10.xxxx/xxxxx` (no trailing period) |
| **NP 405 (Portuguese Norm)** | Alphabetical or numeric (per document) | `(APELIDO, Ano)` or `[1]` | `APELIDO, Nome(s)` or `APELIDO, N.` (uppercase surname is standard in NP 405-1/405-4) | Sentence case (journal/book title italicized) | After publisher/venue (books) or with volume/number (articles) | `[Em linha]` / `Disponível em:` + `[Consult. ...]` for electronic docs (NP 405-4) |
| **ABNT (NBR 6023:2018)** | Alphabetical or numeric | `(APELIDO, ano)` | `APELIDO, Nome` (or abbreviated initials; `; ` separator; `et al.` for > 3 authors optional) | Sentence case (book title or journal name bold/italic consistently) | Year at end before/after pages depending on entry type | `DOI: ...` or `Disponível em: <...>. Acesso em: dd mmm. aaaa.` |
| **Chicago (Author-Date / Notes-Bib)** | Alphabetical | `(Last Year)` or footnotes | `Last, First Middle` (1st author inverted, subsequent `First Middle Last`) | Title case (articles in quotes, books/journals italicized) | After authors (Author-Date) or after publisher (Notes-Bib) | `https://doi.org/10.xxxx/xxxxx` |
| **Vancouver** | Appearance order | `(1)` or superscript `¹` | `Last FM` (no periods after initials, up to 6 authors then `et al.`) | Sentence case (no quotes, no italics; NLM/MEDLINE journal abbreviations) | `Year Mon Day;Vol(Issue):Pages` | `doi: 10.xxxx/xxxxx` |

---

## 3. Rules for Portuguese Names (Quick Check)

When formatting Portuguese/Lusophone author names:
1. **Standard single paternal/final surname**: `António Morais Ribeiro` -> family name is typically `Ribeiro`, given names `António Morais` (`Ribeiro, A. M.` / `RIBEIRO, António Morais` / `A. M. Ribeiro`).
2. **Compounds / Hyphenated / Expressly linked surnames**: Only keep two words together in the family-name position if the author uses a hyphenated surname (e.g. `Silva-Santos`) or an established compound family name per the target standard (verify against the paper's header, ORCID, and the standard's Portuguese/Spanish name rules).
3. **Particles (`de`, `da`, `do`, `dos`, `das`, `e`)**:
   - In **NP 405 / ABNT / APA / IEEE**: particles in Portuguese names are generally kept with the given names (`Ribeiro, A. M. da S.` or `SILVA, João de`) rather than treated as the alphabetization key, unlike French `De` or Italian `De` in some Anglo-American norms. Verify the specific norm's rule when particles appear.
4. **Suffixes (`Filho`, `Júnior`, `Neto`, `Sobrinho`)**:
   - In Portuguese/ABNT/NP 405, kinship suffixes (`Filho`, `Neto`, `Júnior`) stay attached to the preceding surname (`SILVA FILHO, José` / `Silva Filho, J.`).

---

## 4. BibTeX vs. BibLaTeX (LaTeX & Zotero Exports)

When a `.bib` file is used inside a LaTeX project, inspect the root `.tex` file first to check which bibliography engine is loaded—do **not** blindly convert fields between engines:

| Concept | Classic BibTeX (`\bibliographystyle{...}`) | BibLaTeX (`\usepackage{biblatex}`) |
| :--- | :--- | :--- |
| **Journal name** | `journal` | `journaltitle` (`journal` is also aliased by most styles) |
| **Publication date** | `year` + optional `month` | `date` (`YYYY` or `YYYY-MM-DD`; `year` also accepted) |
| **Publisher city** | `address` | `location` |
| **Access date** | `note = {Accessed: ...}` (or `urldate` if supported) | `urldate = {YYYY-MM-DD}` |
| **Conference / Book** | `booktitle` | `booktitle` |
| **Preprint ID** | `note` / `url` / `eprint` (style-dependent) | `eprint` + `eprinttype = {arxiv}` |

- **Zotero / Better BibTeX Note**: Zotero's built-in *BibTeX* exporter emits `year`/`journal`/`address`, whereas its *BibLaTeX* exporter emits `date`/`journaltitle`/`location` and often escapes accents or drops title braces. Better BibTeX preserves extra fields cleanly—preserve the project's existing engine convention consistently across all entries.

---

## 5. In-Text Citation Consistency Checks

Whenever the bibliography accompanies a manuscript (`.tex`, `.docx`, `.md`):
1. **Key completeness (`.tex` + `.bib`)**: Verify that every `\cite{...}` / `\parencite{...}` / `\textcite{...}` key exists in the `.bib` file (`missing_in_bib`), and flag `.bib` entries never cited in the document (`uncited_in_tex` orphans) so the user can decide whether to remove them.
2. **Numeric order (IEEE / Vancouver)**: In manually formatted reference lists, verify that reference numbers (`[1]`, `[2]`, ...) match the order of first appearance in the text and contain no gaps.
3. **Author–Year alignment (APA / NP 405 / Chicago)**: Verify that author surnames and years cited in the body text match the corrected bibliography entries (especially after fixing a mis-parsed compound surname or preprint year).
