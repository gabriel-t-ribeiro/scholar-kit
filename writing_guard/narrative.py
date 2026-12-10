"""Low-priority hints and an informational profile for connected narrative prose.

Nothing in this module judges a document: hints are LOW severity, never fail a check,
and the profile only places counts beside those of a few published papers.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from .cohesion import _extract_content_stems, _resolve_language, analyze_cohesion
from .models import (
    CohesionReport,
    Finding,
    LineRecord,
    ParsedDocument,
    ProseProfile,
    ProseRate,
)
from .parser import _strip_tex_comments
from .readability import _WORD_RE, split_sentences_with_spans

NARRATIVE_HINT_RULES = frozenset(
    {"PROSE_LIST", "PROSE_SEMICOLON", "PROSE_DASH", "PARAGRAPH_LINK"}
)

_CATEGORY = "Narrative Hint"

# Range over five published English papers in PDF. Semicolons and connectors were measured
# with this module; list items are approximate, as PDF text rarely marks them.
PAPER_RANGES: dict[str, tuple[float, float]] = {
    "semicolons": (1.0, 3.0),
    "list_items": (0.0, 0.6),
    "connectors": (0.9, 3.0),
}

_MIN_LINK_STEMS = 5

_TEX_SUFFIXES = (".tex", ".latex")
_MD_SUFFIXES = (".md", ".markdown")
_TEX_LIST_ENV_RE = re.compile(r"\\(begin|end)\{(?:itemize|enumerate|description)\*?\}")
_TEX_FLOAT_ENV_RE = re.compile(
    r"\\(begin|end)\{(?:figure|table|wrapfigure|sidewaysfigure|sidewaystable)\*?\}"
)
_TEX_ITEM_RE = re.compile(r"\\item(?![A-Za-z])")
_TEX_CAPTION_RE = re.compile(r"\\caption(?:of)?\*?(?![A-Za-z])")
_TEX_HEADING_RE = re.compile(r"\\(?:chapter|(?:sub)*section|(?:sub)?paragraph)\*?(?![A-Za-z])")
_TEX_BEAMER_RE = re.compile(r"\\documentclass(?:\[[^\]]*\])?\{beamer\}")
_MD_ITEM_RE = re.compile(r"^\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+")
_BULLET_RE = re.compile(r"^\s*[•▪◦‣●]\s*")

_CITATION_RE = re.compile(r"\([^()]*\b(?:1[89]|20)\d{2}[a-z]?\b[^()]*\)")
_HTML_ENTITY_RE = re.compile(r"&#?\w+;")
_NON_PROSE_RE = re.compile(
    r"(?<!\\)\$[^$]*(?<!\\)\$|\\\(.*?\\\)|`[^`]*`|<!--.*?-->|https?://\S+"
)
# Em dash anywhere, or a spaced en dash / double hyphen / hyphen that is not a numeric range.
_DASH_RE = re.compile(
    r"—|(?<!-)---(?!-)|(?:(?<=[^\d\s])\s+|^\s*)(?:–|--)(?:\s+|$)|(?<=[^\W\d])\s+-\s+(?=[^\W\d])"
)


@dataclass(slots=True)
class _Line:
    record: LineRecord
    kind: str  # "prose", "item", "skip" (captions, floats, tables), "code" or "blank"
    list_start: bool = False
    new_block: bool = False  # a heading, list or float ends the running text here


@dataclass(slots=True)
class _Paragraph:
    text: str
    record: LineRecord
    section: tuple[str, str]


def _is_beamer(doc: ParsedDocument) -> bool:
    return any(_TEX_BEAMER_RE.search(_strip_tex_comments(r.raw_text or "")) for r in doc.lines)


def _classify_tex(lines: list[LineRecord]) -> Iterator[_Line]:
    list_depth = 0
    float_depth = 0
    caption_open = 0
    for rec in lines:
        raw = _strip_tex_comments(rec.raw_text or "")
        was_list, was_float = list_depth > 0, float_depth > 0
        opens_list = False
        for m in _TEX_LIST_ENV_RE.finditer(raw):
            if m.group(1) == "begin":
                opens_list = opens_list or list_depth == 0
                list_depth += 1
            else:
                list_depth = max(0, list_depth - 1)
        for m in _TEX_FLOAT_ENV_RE.finditer(raw):
            float_depth = max(0, float_depth + (1 if m.group(1) == "begin" else -1))

        in_list = was_list or list_depth > 0
        in_float = was_float or float_depth > 0
        caption = _TEX_CAPTION_RE.search(raw)
        in_caption = caption_open > 0 or caption is not None
        if in_caption:
            tail = raw[caption.start() :] if caption and not caption_open else raw
            caption_open = max(0, caption_open + tail.count("{") - tail.count("}"))

        if not raw.strip():
            # A commented-out line does not end a paragraph in LaTeX.
            yield _Line(rec, "blank" if not (rec.raw_text or "").strip() else "code")
        elif _TEX_HEADING_RE.search(raw):
            yield _Line(rec, "prose" if rec.clean_text.strip() else "code", new_block=True)
        elif in_float or in_caption:
            yield _Line(rec, "skip", new_block=in_float)
        elif in_list:
            yield _Line(
                rec,
                "item" if _TEX_ITEM_RE.search(raw) else "skip",
                list_start=opens_list,
                new_block=True,
            )
        else:
            yield _Line(rec, "prose" if rec.clean_text.strip() else "code")


def _classify_plain(lines: list[LineRecord], markdown: bool) -> Iterator[_Line]:
    in_list = False
    for rec in lines:
        raw = rec.raw_text or ""
        if not raw.strip():
            yield _Line(rec, "blank")
            continue
        has_text = bool(rec.clean_text.strip())
        item = rec.is_list_item or bool(_BULLET_RE.match(raw))
        if markdown and not item:
            item = bool(_MD_ITEM_RE.match(raw))
        if item and has_text:
            yield _Line(rec, "item", list_start=not in_list, new_block=True)
            in_list = True
            continue
        if in_list and markdown and raw[0].isspace():
            yield _Line(rec, "skip", new_block=True)
            continue
        in_list = False
        if markdown and raw.lstrip().startswith("|"):
            yield _Line(rec, "skip", new_block=True)
        elif has_text:
            yield _Line(rec, "prose")
        else:
            yield _Line(rec, "code", new_block=raw.lstrip().startswith("#"))


def _classify(doc: ParsedDocument) -> Iterator[_Line]:
    """Classify lines file by file, so nested LaTeX includes do not split an environment."""
    by_file: dict[str, list[LineRecord]] = {}
    for rec in doc.lines:
        by_file.setdefault(rec.file, []).append(rec)
    for file, records in by_file.items():
        low = file.lower()
        if low.endswith(_TEX_SUFFIXES):
            yield from _classify_tex(records)
        else:
            yield from _classify_plain(records, markdown=low.endswith(_MD_SUFFIXES))


def _semicolon_records(lines: list[_Line]) -> Iterator[tuple[LineRecord, int]]:
    """Yield prose records with semicolons, ignoring citations even when they wrap."""
    records = [line.record for line in lines if line.kind == "prose"]
    if not records:
        return
    text = "\n".join(
        _HTML_ENTITY_RE.sub(" ", rec.clean_text.replace("\n", " ")) for rec in records
    )
    text = _CITATION_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    for rec, line_text in zip(records, text.split("\n"), strict=True):
        if count := line_text.count(";"):
            yield rec, count


def _dashes(rec: LineRecord) -> int:
    raw = rec.raw_text or ""
    if rec.file.lower().endswith(_TEX_SUFFIXES):
        raw = _strip_tex_comments(raw)
    return len(_DASH_RE.findall(_NON_PROSE_RE.sub(" ", raw)))


def _hint(rec: LineRecord, rule_id: str, excerpt: str, suggestion: str, why: str) -> Finding:
    excerpt = " ".join(excerpt.split())
    return Finding(
        rule_id=rule_id,
        category=_CATEGORY,
        severity="LOW",
        file=rec.file,
        loc=rec.loc,
        loc_label=rec.loc_label,
        excerpt=excerpt if len(excerpt) <= 120 else excerpt[:117] + "...",
        suggestion=suggestion,
        explanation=why,
    )


def _runs(lines: list[_Line]) -> Iterator[_Paragraph | None]:
    """Yield paragraphs, with None wherever the running text is interrupted."""
    buf: list[LineRecord] = []

    def flush() -> Iterator[_Paragraph]:
        if buf:
            text = " ".join(r.clean_text.strip() for r in buf)
            yield _Paragraph(text, buf[0], (buf[0].file, buf[0].section))
            buf.clear()

    for line in lines:
        if line.new_block:
            yield from flush()
            yield None
        elif line.kind == "blank":
            yield from flush()
        if line.kind == "prose":
            rec = line.record
            if buf and (buf[0].section != rec.section or buf[0].file != rec.file):
                yield from flush()
            buf.append(rec)
            if rec.loc_label == "paragraph":
                yield from flush()
    yield from flush()


def _paragraph_link_hints(lines: list[_Line], lang: str) -> Iterator[Finding]:
    prev: _Paragraph | None = None
    for para in _runs(lines):
        if para is None:
            prev = None
            continue
        if prev is not None and prev.section == para.section:
            if para.text[:1].islower():
                # Continuation of a sentence broken by an equation.
                prev = _Paragraph(f"{prev.text} {para.text}", prev.record, prev.section)
                continue
            ending = [s for _, s in split_sentences_with_spans(prev.text)][-2:]
            opening = [s for _, s in split_sentences_with_spans(para.text)][:2]
            before = _extract_content_stems(" ".join(ending), lang)
            after = _extract_content_stems(" ".join(opening), lang)
            if min(len(before), len(after)) >= _MIN_LINK_STEMS and before.isdisjoint(after):
                yield _hint(
                    para.record,
                    "PARAGRAPH_LINK",
                    para.text,
                    "Check that the previous paragraph leads to this one. If it already does, ignore this.",
                    "This paragraph opens without any key word from the end of the previous one. "
                    "The check cannot see a link made by meaning alone.",
                )
        prev = para


def check_narrative(docs: list[ParsedDocument], lang: str = "en") -> list[Finding]:
    """Return LOW-severity hints about lists, semicolons, dashes and unlinked paragraphs."""
    resolved = _resolve_language(docs, lang)
    findings: list[Finding] = []
    for doc in docs:
        if _is_beamer(doc):
            continue
        lines = list(_classify(doc))
        # A PDF page has no reliable paragraph breaks.
        is_pdf = doc.loc_label == "page"

        for line in lines:
            rec = line.record
            if line.list_start:
                findings.append(
                    _hint(
                        rec,
                        "PROSE_LIST",
                        rec.clean_text or rec.raw_text,
                        "Keep the list only if separating the items clearly helps the reader. "
                        "Otherwise write it as running text.",
                        "Lists take space and break the narrative, so they should be uncommon in body text.",
                    )
                )
            if line.kind != "prose":
                continue
            if not is_pdf and _dashes(rec):
                findings.append(
                    _hint(
                        rec,
                        "PROSE_DASH",
                        rec.clean_text,
                        "Use commas or parentheses, or rewrite the sentence.",
                        "Dashes are avoided as punctuation in formal prose.",
                    )
                )
        for rec, _ in _semicolon_records(lines):
            findings.append(
                _hint(
                    rec,
                    "PROSE_SEMICOLON",
                    rec.clean_text,
                    "Rewrite so the link between the two ideas is in the words. "
                    "Do not just swap the semicolon for a full stop.",
                    "Semicolons place ideas side by side without saying how they connect.",
                )
            )
        if not is_pdf:
            findings.extend(_paragraph_link_hints(lines, resolved))
    return findings


def build_prose_profile(
    docs: list[ParsedDocument],
    lang: str = "en",
    cohesion: CohesionReport | None = None,
) -> ProseProfile:
    """Count semicolons, list items and sentence-initial connectors per 1000 words."""
    if cohesion is None:
        cohesion = analyze_cohesion(docs, lang=lang)
    words = sum(len(_WORD_RE.findall(doc.full_clean_text)) for doc in docs)
    semicolons = list_items = 0
    for doc in docs:
        lines = list(_classify(doc))
        semicolons += sum(count for _, count in _semicolon_records(lines))
        list_items += sum(line.kind == "item" for line in lines)
    counts = {
        "semicolons": semicolons,
        "list_items": list_items,
        "connectors": cohesion.overall.connective_count,
    }
    return ProseProfile(
        words=words,
        rates=[
            ProseRate(
                name=name,
                count=count,
                per_1000_words=round(1000.0 * count / words, 2) if words else 0.0,
                paper_min=PAPER_RANGES[name][0],
                paper_max=PAPER_RANGES[name][1],
            )
            for name, count in counts.items()
        ],
    )
