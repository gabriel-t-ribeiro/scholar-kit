---
trigger: model_decision
description: >-
  Automatically activate the bibliography-formatter skill whenever the user
  asks to verify, fix, clean, or format a bibliography, reference list, or .bib
  file, even if they do not mention the skill by name.
---

# Bibliography Formatter Auto-Trigger

Whenever the user asks to check, verify, fix, or format references, citations, a bibliography section, or a `.bib` file (e.g., fixing Zotero/BibTeX metadata, author surnames, or applying IEEE, APA, NP 405, ABNT, Chicago, or Vancouver), automatically read and follow `.agents/skills/bibliography-formatter/SKILL.md`—even if the user did not explicitly mention the skill.

If required inputs (bibliography document/list or target citation standard) are missing, ask for them concisely and directly before proceeding.
