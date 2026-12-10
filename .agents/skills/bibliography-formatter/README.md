# `bibliography-formatter` Skill

Cross-platform agent skill (Windows, macOS, Linux) for auditing, verifying, and formatting bibliographies and `.bib` files against source PDFs, CrossRef/OpenAlex + web records, and a target citation standard (IEEE, APA 7th, NP 405, ABNT, Chicago, Vancouver, etc.).

## Prerequisites

- **Python 3.10+** (already required by `scholar-kit`)
- Optional PDF extraction library (`pypdf` or `pymupdf`):
  ```bash
  pip install -e ".[pdf]"   # from the scholar-kit root
  ```
  *(If neither `pypdf` nor `pymupdf` is installed, `inspect_pdfs.py` still inventories the PDF files and the agent falls back to reading PDFs directly with file tools.)*

## Usage Inside `scholar-kit`

Any Antigravity-compatible agent opened inside `scholar-kit` automatically discovers `.agents/skills/bibliography-formatter/SKILL.md` and `.agents/rules/bibliography-formatter.md`.

## Using Globally Across Other Repositories (Recommended)

Use the built-in `scholar-kit install-skills` command on **Windows, macOS, and Linux** so `~/.gemini/config/skills/bibliography-formatter` stays **live-linked** to your `scholar-kit` clone (updating automatically on every `git pull`):

```bash
# After `pip install -e .` from the scholar-kit repository:
scholar-kit install-skills
```

Useful options:
- `scholar-kit install-skills --status` — Check whether the global link is active and synced
- `scholar-kit install-skills --force` — Replace an older static copy with a live link (junction on Windows without admin rights; symlink on macOS/Linux)
- `scholar-kit install-skills --target ~/.agents/skills` — Install to a custom skills directory
- `scholar-kit install-skills --uninstall` — Remove the global link

*(If you have not installed the package into PATH yet, run from the `scholar-kit` root: `python -X utf8 -B -c "from writing_guard.cli import scholar_kit_main; raise SystemExit(scholar_kit_main(['install-skills']))"` on Windows or with `python3` on macOS/Linux.)*
