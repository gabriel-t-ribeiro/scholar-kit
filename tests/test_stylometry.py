"""Unit tests for zero-dependency stylometry and lexical diversity analysis."""

from __future__ import annotations

import math
import statistics

import pytest

from writing_guard.models import LineRecord, ParsedDocument, SectionChunk
from writing_guard.stylometry import analyze_stylometry


def _make_doc(
    text: str,
    *,
    path: str = "sample.md",
    section: str = "Intro",
    loc: int = 1,
) -> ParsedDocument:
    return ParsedDocument(
        source_path=path,
        files=[path],
        loc_label="line",
        lines=[LineRecord(path, loc, "line", section, text, text)],
        sections=[SectionChunk(section, path, loc, text)],
        full_clean_text=text,
    )


def test_uniform_vs_varied_sentence_lengths_cv() -> None:
    uniform_text = "Alpha beta gamma delta. Epsilon zeta eta theta. Iota kappa lambda mu."
    varied_text = "One two. Three four five six. Seven eight nine ten eleven twelve."

    uniform_report = analyze_stylometry([_make_doc(uniform_text)], lang="en")
    varied_report = analyze_stylometry([_make_doc(varied_text)], lang="en")

    assert uniform_report.overall.sentences == 3
    assert uniform_report.overall.words == 12
    assert uniform_report.overall.sentence_length_cv == 0.0

    # Lengths: [2, 4, 6] => mean = 4.0, pstdev = sqrt(8/3)
    expected_cv = statistics.pstdev([2, 4, 6]) / 4.0
    assert varied_report.overall.sentences == 3
    assert varied_report.overall.words == 12
    assert varied_report.overall.sentence_length_cv == pytest.approx(expected_cv)
    assert varied_report.overall.sentence_length_cv > uniform_report.overall.sentence_length_cv

    # Single sentence yields CV == 0.0
    single_report = analyze_stylometry([_make_doc("Only one sentence here.")], lang="en")
    assert single_report.overall.sentences == 1
    assert single_report.overall.sentence_length_cv == 0.0


def test_lexical_density_en_and_pt() -> None:
    # Stopwords in EN: "the", "is", "on", "and" (4); content: "cat", "mat", "dog", "runs" (4)
    en_text = "The cat is on the mat and dog runs."
    # Words: the, cat, is, on, the, mat, and, dog, runs => 9 tokens, 5 stopwords ("the", "is", "on", "the", "and")
    en_report = analyze_stylometry([_make_doc(en_text)], lang="en")
    assert en_report.language == "en"
    assert en_report.overall.words == 9
    assert en_report.overall.lexical_density == pytest.approx(4 / 9)

    # Stopwords in PT: "que", "com", "para", "não" (4); content: "sistema", "opera", "falhas" (3)
    pt_text = "Sistema que opera com precisão para não falhas."
    # Words: sistema, que, opera, com, precisão, para, não, falhas => 8 tokens, 4 stopwords => 4/8 = 0.5
    pt_report = analyze_stylometry([_make_doc(pt_text)], lang="pt")
    assert pt_report.language == "pt"
    assert pt_report.overall.words == 8
    assert pt_report.overall.lexical_density == pytest.approx(4 / 8)


def test_shannon_entropy_and_ttr() -> None:
    # 4 unique tokens => TTR = 1.0, entropy = 2.0 bits
    unique_doc = _make_doc("Alpha beta gamma delta.")
    unique_report = analyze_stylometry([unique_doc], lang="en")
    assert unique_report.overall.ttr == pytest.approx(1.0)
    assert unique_report.overall.shannon_entropy == pytest.approx(2.0)

    # Case-insensitive normalization: "Cat cat CAT dog." => {"cat": 3, "dog": 1}, N=4
    skewed_doc = _make_doc("Cat cat CAT dog.")
    skewed_report = analyze_stylometry([skewed_doc], lang="en")
    expected_entropy = -(0.75 * math.log2(0.75) + 0.25 * math.log2(0.25))
    assert skewed_report.overall.words == 4
    assert skewed_report.overall.ttr == pytest.approx(0.5)
    assert skewed_report.overall.shannon_entropy == pytest.approx(expected_entropy)

    # Single repeated word type => entropy = 0.0, burstiness = 0.0
    mono_doc = _make_doc("Signal signal signal.")
    mono_report = analyze_stylometry([mono_doc], lang="en")
    assert mono_report.overall.ttr == pytest.approx(1 / 3)
    assert mono_report.overall.shannon_entropy == 0.0
    assert mono_report.overall.word_freq_burstiness == 0.0


def test_word_freq_burstiness() -> None:
    # Uniform word frequencies: every word appears once => burstiness == 0.0
    flat_doc = _make_doc("Red blue green yellow.")
    flat_report = analyze_stylometry([flat_doc], lang="en")
    assert flat_report.overall.word_freq_burstiness == 0.0

    # Bursty frequencies: "pulse" x4, "wave" x1, "node" x1, "grid" x1 => freqs [4, 1, 1, 1]
    bursty_doc = _make_doc("Pulse pulse pulse pulse wave node grid.")
    bursty_report = analyze_stylometry([bursty_doc], lang="en")
    freqs = [4, 1, 1, 1]
    expected_burstiness = statistics.pstdev(freqs) / statistics.mean(freqs)
    assert bursty_report.overall.word_freq_burstiness == pytest.approx(expected_burstiness)
    assert bursty_report.overall.word_freq_burstiness > 0.0


def test_per_section_and_overall_aggregation() -> None:
    sec1 = "Alpha beta. Gamma delta."
    sec2 = "Alpha epsilon zeta eta theta iota."
    doc = ParsedDocument(
        source_path="paper.md",
        files=["paper.md"],
        loc_label="line",
        lines=[
            LineRecord("paper.md", 3, "line", "Intro", sec1, sec1),
            LineRecord("paper.md", 10, "line", "Methods", sec2, sec2),
        ],
        sections=[
            SectionChunk("Intro", "paper.md", 3, sec1),
            SectionChunk("Methods", "paper.md", 10, sec2),
        ],
        full_clean_text=f"{sec1}\n\n{sec2}",
    )

    report = analyze_stylometry([doc], lang="en")
    assert len(report.sections) == 2

    s1, s2 = report.sections
    assert s1.file_path == "paper.md"
    assert s1.section == "Intro"
    assert s1.line == 3
    assert s1.stats.words == 4
    assert s1.stats.sentences == 2
    assert s1.stats.sentence_length_cv == 0.0

    assert s2.file_path == "paper.md"
    assert s2.section == "Methods"
    assert s2.line == 10
    assert s2.stats.words == 6
    assert s2.stats.sentences == 1
    assert s2.stats.sentence_length_cv == 0.0

    # Overall aggregates sentence lengths [2, 2, 6] across sections, not mean of section CVs
    expected_overall_cv = statistics.pstdev([2, 2, 6]) / statistics.mean([2, 2, 6])
    assert report.overall.words == 10
    assert report.overall.sentences == 3
    assert report.overall.sentence_length_cv == pytest.approx(expected_overall_cv)
    # "alpha" appears in both sections => 9 unique types / 10 tokens
    assert report.overall.ttr == pytest.approx(9 / 10)


def test_empty_and_non_alphabetic_input_handling() -> None:
    empty_doc = ParsedDocument("empty.txt", ["empty.txt"], "line", [], [], "")
    punct_doc = _make_doc("12345 ... 6789! ---")

    for docs in ([], [empty_doc], [punct_doc]):
        report = analyze_stylometry(docs, lang="en")
        assert report.overall.words == 0
        assert report.overall.sentences == 0
        assert report.overall.sentence_length_cv == 0.0
        assert report.overall.word_freq_burstiness == 0.0
        assert report.overall.lexical_density == 0.0
        assert report.overall.shannon_entropy == 0.0
        assert report.overall.ttr == 0.0
        assert report.sections == []


def test_auto_language_and_invalid_language() -> None:
    pt_doc = _make_doc("A análise térmica apresenta resultados consistentes com a literatura.")
    report = analyze_stylometry([pt_doc], lang="auto")
    assert report.language == "pt"

    with pytest.raises(ValueError, match="Unsupported language"):
        analyze_stylometry([pt_doc], lang="fr")
