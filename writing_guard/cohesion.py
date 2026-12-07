"""Zero-dependency discourse cohesion and connective analysis."""

from __future__ import annotations

import re

from .language import _EN_STOPWORDS, _PT_STOPWORDS, detect_language
from .models import (
    CohesionReport,
    CohesionStats,
    ParsedDocument,
    SectionCohesion,
)
from .readability import _WORD_RE, _iter_doc_blocks, split_sentences_with_spans

_ALPHA_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]+")

_EN_CONNECTIVES: tuple[str, ...] = (
    "on the other hand",
    "in addition",
    "in contrast",
    "by contrast",
    "as a result",
    "consequently",
    "nevertheless",
    "additionally",
    "furthermore",
    "nonetheless",
    "accordingly",
    "alternatively",
    "subsequently",
    "conversely",
    "similarly",
    "meanwhile",
    "therefore",
    "moreover",
    "likewise",
    "instead",
    "however",
    "hence",
    "thus",
)

_PT_CONNECTIVES: tuple[str, ...] = (
    "consequentemente",
    "simultaneamente",
    "em contrapartida",
    "por outro lado",
    "por conseguinte",
    "da mesma forma",
    "não obstante",
    "desta forma",
    "dessa forma",
    "deste modo",
    "desse modo",
    "além disso",
    "no entanto",
    "entretanto",
    "igualmente",
    "portanto",
    "todavia",
    "contudo",
    "ademais",
    "assim",
    "porém",
    "logo",
)


def _compile_connective_regex(connectives: tuple[str, ...]) -> re.Pattern[str]:
    ordered = sorted(connectives, key=len, reverse=True)
    joined = "|".join(re.escape(item) for item in ordered)
    return re.compile(rf'^[\s"\'“‘(\[]*(?:{joined})\b', re.IGNORECASE)


_EN_CONNECTIVE_RE = _compile_connective_regex(_EN_CONNECTIVES)
_PT_CONNECTIVE_RE = _compile_connective_regex(_PT_CONNECTIVES)


def _resolve_language(docs: list[ParsedDocument], lang: str) -> str:
    resolved = lang.lower().strip()
    if resolved == "auto":
        combined = "\n".join(d.full_clean_text for d in docs if d.full_clean_text)
        resolved = detect_language(combined)
    if resolved not in ("en", "pt"):
        raise ValueError(
            f"Unsupported language: {lang!r}. Expected 'en', 'pt', or 'auto'."
        )
    return resolved


def _normalize_stem(token: str, lang: str) -> str:
    """Apply lightweight EN/PT suffix normalization while keeping stems >= 3 chars."""
    if lang == "pt":
        if token.endswith("mente") and len(token) - 5 >= 3:
            token = token[:-5]
        if token.endswith("ões") and len(token) >= 5:
            return token[:-3] + "ão"
        if token.endswith(("res", "zes")) and len(token) - 2 >= 3:
            return token[:-2]
        if (
            token.endswith("s")
            and not token.endswith(("ss", "us", "is", "ês", "ás", "ós"))
            and len(token) - 1 >= 3
        ):
            return token[:-1]
        return token

    # English: strip plural endings first, then inflectional verb endings
    if token.endswith("ies") and len(token) >= 5:
        token = token[:-3] + "y"
    elif token.endswith(("sses", "shes", "ches", "xes", "zes")) and len(token) - 2 >= 3:
        token = token[:-2]
    elif (
        token.endswith("s")
        and not token.endswith(("ss", "us", "is"))
        and len(token) - 1 >= 3
    ):
        token = token[:-1]

    if token.endswith("ied") and len(token) >= 5:
        return token[:-3] + "y"
    if token.endswith("ing") and len(token) - 3 >= 3:
        return token[:-3]
    if token.endswith("ed") and len(token) - 2 >= 3:
        return token[:-2]
    return token


def _extract_content_stems(sentence: str, lang: str) -> set[str]:
    """Extract normalized content-word stems (len >= 3, excluding stopwords)."""
    stopwords = _PT_STOPWORDS if lang == "pt" else _EN_STOPWORDS
    stems: set[str] = set()
    for raw_tok in _ALPHA_RE.findall(sentence):
        tok = raw_tok.lower()
        if len(tok) < 3 or tok in stopwords:
            continue
        stems.add(_normalize_stem(tok, lang))
    return stems


def _has_initial_connective(sentence: str, lang: str) -> bool:
    pattern = _PT_CONNECTIVE_RE if lang == "pt" else _EN_CONNECTIVE_RE
    return bool(pattern.match(sentence))


def _build_stats(
    paragraphs: int,
    adjacent_pairs: int,
    overlapping_pairs: int,
    connective_count: int,
    connective_sentences: int,
    words: int,
    sentences: int,
) -> CohesionStats:
    adjacent_overlap_rate = (
        round(overlapping_pairs / adjacent_pairs, 4) if adjacent_pairs else 0.0
    )
    connectives_per_100_words = (
        round((connective_count / words) * 100.0, 4) if words else 0.0
    )
    connective_sentence_pct = (
        round((connective_sentences / sentences) * 100.0, 4) if sentences else 0.0
    )
    return CohesionStats(
        paragraphs=paragraphs,
        adjacent_pairs=adjacent_pairs,
        overlapping_pairs=overlapping_pairs,
        adjacent_overlap_rate=adjacent_overlap_rate,
        connective_count=connective_count,
        connectives_per_100_words=connectives_per_100_words,
        connective_sentence_pct=connective_sentence_pct,
    )


def analyze_cohesion(
    docs: list[ParsedDocument],
    lang: str = "en",
) -> CohesionReport:
    """Analyze adjacent-sentence lexical overlap and discourse connectives."""
    resolved_lang = _resolve_language(docs, lang)

    total_paragraphs = 0
    total_adjacent_pairs = 0
    total_overlapping_pairs = 0
    total_connectives = 0
    total_connective_sentences = 0
    total_words = 0
    total_sentences = 0
    section_results: list[SectionCohesion] = []

    for doc in docs:
        for sec_title, sec_file, sec_start_loc, paras in _iter_doc_blocks(doc):
            sec_paragraphs = 0
            sec_adjacent_pairs = 0
            sec_overlapping_pairs = 0
            sec_connectives = 0
            sec_connective_sentences = 0
            sec_words = 0
            sec_sentences = 0

            for para_text, _ in paras:
                for chunk in re.split(r"\n\s*\n+", para_text):
                    chunk = chunk.strip()
                    if not chunk:
                        continue
                    sents = [sent for _, sent in split_sentences_with_spans(chunk)]
                    if not sents:
                        continue

                    sec_paragraphs += 1
                    sent_stems: list[set[str]] = []

                    for sent_text in sents:
                        sec_words += len(_WORD_RE.findall(sent_text))
                        sec_sentences += 1
                        if _has_initial_connective(sent_text, resolved_lang):
                            sec_connectives += 1
                            sec_connective_sentences += 1
                        sent_stems.append(_extract_content_stems(sent_text, resolved_lang))

                    for idx in range(len(sent_stems) - 1):
                        sec_adjacent_pairs += 1
                        if not sent_stems[idx].isdisjoint(sent_stems[idx + 1]):
                            sec_overlapping_pairs += 1

            if sec_sentences > 0:
                sec_stats = _build_stats(
                    paragraphs=sec_paragraphs,
                    adjacent_pairs=sec_adjacent_pairs,
                    overlapping_pairs=sec_overlapping_pairs,
                    connective_count=sec_connectives,
                    connective_sentences=sec_connective_sentences,
                    words=sec_words,
                    sentences=sec_sentences,
                )
                section_results.append(
                    SectionCohesion(
                        file_path=sec_file,
                        section=sec_title,
                        line=sec_start_loc,
                        stats=sec_stats,
                    )
                )
                total_paragraphs += sec_paragraphs
                total_adjacent_pairs += sec_adjacent_pairs
                total_overlapping_pairs += sec_overlapping_pairs
                total_connectives += sec_connectives
                total_connective_sentences += sec_connective_sentences
                total_words += sec_words
                total_sentences += sec_sentences

    overall = _build_stats(
        paragraphs=total_paragraphs,
        adjacent_pairs=total_adjacent_pairs,
        overlapping_pairs=total_overlapping_pairs,
        connective_count=total_connectives,
        connective_sentences=total_connective_sentences,
        words=total_words,
        sentences=total_sentences,
    )
    return CohesionReport(
        language=resolved_lang,
        overall=overall,
        sections=section_results,
    )
