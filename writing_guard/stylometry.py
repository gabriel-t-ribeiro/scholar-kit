"""Zero-dependency stylometry and lexical diversity analysis."""

from __future__ import annotations

import math
import statistics
from collections import Counter

from .language import _EN_STOPWORDS, _PT_STOPWORDS, detect_language
from .models import (
    ParsedDocument,
    SectionStylometry,
    StylometryReport,
    StylometryStats,
)
from .readability import _WORD_RE, _iter_doc_blocks, split_sentences_with_spans


def _resolve_language(docs: list[ParsedDocument], lang: str) -> str:
    """Resolve and validate the target language ('en' or 'pt')."""
    resolved = lang.lower().strip()
    if resolved == "auto":
        combined = "\n".join(d.full_clean_text for d in docs if d.full_clean_text)
        resolved = detect_language(combined)
    if resolved not in ("en", "pt"):
        raise ValueError(f"Unsupported language: {lang!r}. Expected 'en', 'pt', or 'auto'.")
    return resolved


def _coefficient_of_variation(values: list[int]) -> float:
    """Return population CV (pstdev / mean) for 2+ values with positive mean."""
    if len(values) < 2:
        return 0.0
    mean_val = statistics.mean(values)
    if mean_val <= 0:
        return 0.0
    return statistics.pstdev(values) / mean_val


def _compute_stylometry_stats(
    tokens: list[str],
    sentence_lengths: list[int],
    stopwords: frozenset[str],
) -> StylometryStats:
    """Compute aggregate stylometric metrics from lowercased tokens and sentence lengths."""
    n_words = len(tokens)
    n_sentences = len(sentence_lengths)
    if n_words == 0:
        return StylometryStats(
            words=0,
            sentences=n_sentences,
            sentence_length_cv=_coefficient_of_variation(sentence_lengths),
            word_freq_burstiness=0.0,
            lexical_density=0.0,
            shannon_entropy=0.0,
            ttr=0.0,
        )

    counts = Counter(tokens)
    freqs = list(counts.values())

    sentence_length_cv = _coefficient_of_variation(sentence_lengths)
    word_freq_burstiness = _coefficient_of_variation(freqs)

    n_content = sum(1 for tok in tokens if tok not in stopwords)
    lexical_density = n_content / n_words

    shannon_entropy = -sum(
        (count / n_words) * math.log2(count / n_words)
        for count in freqs
        if count > 0
    )
    if shannon_entropy == 0.0:
        shannon_entropy = 0.0

    ttr = len(counts) / n_words

    return StylometryStats(
        words=n_words,
        sentences=n_sentences,
        sentence_length_cv=sentence_length_cv,
        word_freq_burstiness=word_freq_burstiness,
        lexical_density=lexical_density,
        shannon_entropy=shannon_entropy,
        ttr=ttr,
    )


def analyze_stylometry(
    docs: list[ParsedDocument],
    lang: str = "en",
) -> StylometryReport:
    """Compute overall and per-section stylometry metrics across parsed documents."""
    resolved_lang = _resolve_language(docs, lang)
    stopwords = _PT_STOPWORDS if resolved_lang == "pt" else _EN_STOPWORDS

    all_tokens: list[str] = []
    all_sentence_lengths: list[int] = []
    section_results: list[SectionStylometry] = []

    for doc in docs:
        for sec_title, sec_file, sec_start_loc, paras in _iter_doc_blocks(doc):
            sec_tokens: list[str] = []
            sec_sentence_lengths: list[int] = []

            for para_text, _ in paras:
                for _, sent_text in split_sentences_with_spans(para_text):
                    sent_tokens = [tok.lower() for tok in _WORD_RE.findall(sent_text)]
                    if not sent_tokens:
                        continue
                    sec_tokens.extend(sent_tokens)
                    sec_sentence_lengths.append(len(sent_tokens))

            if sec_tokens:
                sec_stats = _compute_stylometry_stats(
                    sec_tokens, sec_sentence_lengths, stopwords
                )
                section_results.append(
                    SectionStylometry(
                        file_path=sec_file,
                        section=sec_title,
                        line=sec_start_loc,
                        stats=sec_stats,
                    )
                )
                all_tokens.extend(sec_tokens)
                all_sentence_lengths.extend(sec_sentence_lengths)

    overall = _compute_stylometry_stats(all_tokens, all_sentence_lengths, stopwords)
    return StylometryReport(
        language=resolved_lang,
        overall=overall,
        sections=section_results,
    )
