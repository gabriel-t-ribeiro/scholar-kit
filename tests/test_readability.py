"""Unit tests for Flesch readability formulas, bands, and sentence splitting."""

from __future__ import annotations

import pytest

from writing_guard.models import LineRecord, ParsedDocument, SectionChunk
from writing_guard.readability import (
    _compute_ari_coleman_liau,
    analyze_readability,
    classify_reading_ease,
    split_sentences,
)


def test_abbreviation_and_decimal_sentence_splitter() -> None:
    text = (
        "See Fig. 2 and Eq. (3), e.g., for x = 3.14, as reported by Smith et al. (2024). "
        "In Sec. 4, Prof. Silva and Dr. Costa tested n.º 5, p. ex. 2,71 cm, vs. baseline, etc. "
        "Next, we evaluate the final controller!"
    )
    sents = split_sentences(text)
    assert len(sents) == 3
    assert sents[0].startswith("See Fig. 2")
    assert sents[1].startswith("In Sec. 4")
    assert sents[2] == "Next, we evaluate the final controller!"

    mid_etc = split_sentences("We tested steel, aluminum, etc., and copper.")
    assert len(mid_etc) == 1


def test_slide_19_reading_ease_bands() -> None:
    assert classify_reading_ease(95.0)[0] == "5th grade"
    assert classify_reading_ease(85.0)[0] == "6th grade"
    assert classify_reading_ease(75.0)[0] == "7th grade"
    assert classify_reading_ease(65.0)[0] == "8th & 9th grade"
    assert classify_reading_ease(55.0)[0] == "10th to 12th grade"
    assert classify_reading_ease(40.0)[0] == "College"
    assert classify_reading_ease(20.0)[0] == "College graduate"
    assert classify_reading_ease(5.0)[0] == "Professional"


def test_exact_en_slide_18_formulas() -> None:
    # 10 one-syllable words across 2 sentences => ASL = 5.0, ASW = 1.0
    text = "Cat sat on mat now. Dog ran to big tree."
    doc = ParsedDocument(
        source_path="en.txt",
        files=["en.txt"],
        loc_label="line",
        lines=[LineRecord("en.txt", 1, "line", "Intro", text, text)],
        sections=[SectionChunk("Intro", "en.txt", 1, text)],
        full_clean_text=text,
    )
    report = analyze_readability([doc], lang="en")
    expected_fre = round(206.835 - 1.015 * 5.0 - 84.6 * 1.0, 2)
    expected_fkgl = round(0.39 * 5.0 + 11.8 * 1.0 - 15.59, 2)

    assert report.lang == "en"
    assert report.overall.words == 10
    assert report.overall.sentences == 2
    assert report.overall.syllables == 10
    assert report.overall.avg_words_per_sentence == 5.0
    assert report.overall.avg_syllables_per_word == 1.0
    assert report.overall.flesch_reading_ease == pytest.approx(expected_fre, abs=1e-2)
    assert report.overall.flesch_kincaid_grade == pytest.approx(expected_fkgl, abs=1e-2)
    assert report.overall.band_label == "5th grade"


def test_exact_pt_slide_18_formulas() -> None:
    # 7 one-syllable PT words across 2 sentences => ASL = 3.5, ASW = 1.0
    text = "O sol vem. O pão é bom."
    doc = ParsedDocument(
        source_path="pt.txt",
        files=["pt.txt"],
        loc_label="line",
        lines=[LineRecord("pt.txt", 1, "line", "Resumo", text, text)],
        sections=[SectionChunk("Resumo", "pt.txt", 1, text)],
        full_clean_text=text,
    )
    report = analyze_readability([doc], lang="pt")
    expected_fre = round(226.0 - 1.04 * 3.5 - 72.0 * 1.0, 2)
    expected_fkgl = round(0.36 * 3.5 + 10.4 * 1.0 - 18.0, 2)

    assert report.lang == "pt"
    assert report.syllable_backend == "phonetic_pt"
    assert report.overall.words == 7
    assert report.overall.sentences == 2
    assert report.overall.syllables == 7
    assert report.overall.flesch_reading_ease == pytest.approx(expected_fre, abs=1e-2)
    assert report.overall.flesch_kincaid_grade == pytest.approx(expected_fkgl, abs=1e-2)


def test_sections_and_hardest_sentences_ranking() -> None:
    easy_sec = "We run fast tests. They give good scores."
    hard_sec = (
        "Consequently, multidimensional thermo-mechanical finite-element characterization "
        "demonstrates substantial microstructural heterogeneity across anisotropic composite "
        "interfaces under cyclic loading conditions. "
        "Short line here."
    )
    lines = [
        LineRecord("paper.md", 2, "line", "Intro", easy_sec, easy_sec),
        LineRecord("paper.md", 6, "line", "Analysis", hard_sec, hard_sec),
    ]
    doc = ParsedDocument(
        source_path="paper.md",
        files=["paper.md"],
        loc_label="line",
        lines=lines,
        sections=[
            SectionChunk("Intro", "paper.md", 2, easy_sec),
            SectionChunk("Analysis", "paper.md", 6, hard_sec),
        ],
        full_clean_text=f"{easy_sec}\n\n{hard_sec}",
    )
    report = analyze_readability([doc], lang="en", top_sentences=3)
    assert len(report.sections) == 2
    assert report.sections[0].title == "Intro"
    assert report.sections[1].title == "Analysis"
    assert report.sections[0].stats.flesch_reading_ease > report.sections[1].stats.flesch_reading_ease

    assert len(report.hardest_sentences) == 1
    hotspot = report.hardest_sentences[0]
    assert hotspot.section == "Analysis"
    assert hotspot.loc == 6
    assert hotspot.words >= 15
    assert hotspot.reading_ease < 20.0


def test_empty_document_returns_zero_stats() -> None:
    doc = ParsedDocument("empty.txt", ["empty.txt"], "line", [], [], "")
    report = analyze_readability([doc], lang="en")
    assert report.overall.words == 0
    assert report.overall.sentences == 0
    assert report.overall.characters == 0
    assert report.overall.complex_words == 0
    assert report.overall.ari == 0.0
    assert report.overall.coleman_liau == 0.0
    assert report.overall.band_label == "N/A"
    assert report.hardest_sentences == []
    assert _compute_ari_coleman_liau(10, 0, 1) == (0.0, 0.0)
    assert _compute_ari_coleman_liau(10, 5, 0) == (0.0, 0.0)


def test_ari_and_coleman_liau_controlled_en_and_pt() -> None:
    # EN: two sections so both per-section and overall calculations are verified.
    sec1 = "Cat sat on mat."  # 4 words, 1 sentence, 11 alpha chars
    sec2 = "Simple computer-based test."  # 3 words ("Simple", "computer-based", "test"), 1 sentence, 6+13+4=23 alpha chars
    doc_en = ParsedDocument(
        source_path="en_ari.txt",
        files=["en_ari.txt"],
        loc_label="line",
        lines=[
            LineRecord("en_ari.txt", 1, "line", "Sec1", sec1, sec1),
            LineRecord("en_ari.txt", 2, "line", "Sec2", sec2, sec2),
        ],
        sections=[
            SectionChunk("Sec1", "en_ari.txt", 1, sec1),
            SectionChunk("Sec2", "en_ari.txt", 2, sec2),
        ],
        full_clean_text=f"{sec1}\n\n{sec2}",
    )
    en_report = analyze_readability([doc_en], lang="en")

    # Section 1: CH=11, WO=4, SE=1
    s1 = en_report.sections[0].stats
    assert s1.characters == 11
    assert s1.ari == pytest.approx(round(4.71 * (11 / 4) + 0.5 * (4 / 1) - 21.43, 2), abs=1e-2)
    assert s1.coleman_liau == pytest.approx(
        round(5.88 * (11 / 4) - 29.6 * (1 / 4) - 15.8, 2), abs=1e-2
    )

    # Section 2: CH=23 (hyphen excluded), WO=3, SE=1
    s2 = en_report.sections[1].stats
    assert s2.characters == 23
    assert s2.ari == pytest.approx(round(4.71 * (23 / 3) + 0.5 * (3 / 1) - 21.43, 2), abs=1e-2)
    assert s2.coleman_liau == pytest.approx(
        round(5.88 * (23 / 3) - 29.6 * (1 / 3) - 15.8, 2), abs=1e-2
    )

    # Overall EN: CH=34, WO=7, SE=2
    assert en_report.overall.characters == 34
    assert en_report.overall.words == 7
    assert en_report.overall.sentences == 2
    assert en_report.overall.ari == pytest.approx(
        round(4.71 * (34 / 7) + 0.5 * (7 / 2) - 21.43, 2), abs=1e-2
    )
    assert en_report.overall.coleman_liau == pytest.approx(
        round(5.88 * (34 / 7) - 29.6 * (2 / 7) - 15.8, 2), abs=1e-2
    )

    # PT: controlled text with accented characters.
    pt_sec1 = "O sol vem."  # 3 words, 1 sentence, 1+3+3 = 7 alpha chars
    pt_sec2 = "O pão é bom."  # 4 words, 1 sentence, 1+3+1+3 = 8 alpha chars
    doc_pt = ParsedDocument(
        source_path="pt_ari.txt",
        files=["pt_ari.txt"],
        loc_label="line",
        lines=[
            LineRecord("pt_ari.txt", 1, "line", "Resumo", pt_sec1, pt_sec1),
            LineRecord("pt_ari.txt", 2, "line", "Conclusao", pt_sec2, pt_sec2),
        ],
        sections=[
            SectionChunk("Resumo", "pt_ari.txt", 1, pt_sec1),
            SectionChunk("Conclusao", "pt_ari.txt", 2, pt_sec2),
        ],
        full_clean_text=f"{pt_sec1}\n\n{pt_sec2}",
    )
    pt_report = analyze_readability([doc_pt], lang="pt")

    pt_s1 = pt_report.sections[0].stats
    assert pt_s1.characters == 7
    assert pt_s1.ari == pytest.approx(round(4.71 * (7 / 3) + 0.5 * (3 / 1) - 21.43, 2), abs=1e-2)
    assert pt_s1.coleman_liau == pytest.approx(
        round(5.88 * (7 / 3) - 29.6 * (1 / 3) - 15.8, 2), abs=1e-2
    )

    # Overall PT: CH=15, WO=7, SE=2
    assert pt_report.overall.characters == 15
    assert pt_report.overall.words == 7
    assert pt_report.overall.sentences == 2
    assert pt_report.overall.ari == pytest.approx(
        round(4.71 * (15 / 7) + 0.5 * (7 / 2) - 21.43, 2), abs=1e-2
    )
    assert pt_report.overall.coleman_liau == pytest.approx(
        round(5.88 * (15 / 7) - 29.6 * (2 / 7) - 15.8, 2), abs=1e-2
    )


def test_complex_words_language_threshold() -> None:
    # EN (>= 3 syllables): cat(1), simple(2), banana(3), computer(3), algorithm(4) -> 3 complex words
    en_text = "Cat simple banana computer algorithm."
    en_doc = ParsedDocument(
        source_path="en_cx.txt",
        files=["en_cx.txt"],
        loc_label="line",
        lines=[LineRecord("en_cx.txt", 1, "line", "Intro", en_text, en_text)],
        sections=[SectionChunk("Intro", "en_cx.txt", 1, en_text)],
        full_clean_text=en_text,
    )
    en_report = analyze_readability([en_doc], lang="en")
    assert en_report.overall.complex_words == 3
    assert en_report.sections[0].stats.complex_words == 3

    # PT (>= 4 syllables): sol(1), banana(3), sistema(3), modelo(3), algoritmo(4), temperatura(5) -> 2 complex words
    pt_text = "Sol banana sistema modelo algoritmo temperatura."
    pt_doc = ParsedDocument(
        source_path="pt_cx.txt",
        files=["pt_cx.txt"],
        loc_label="line",
        lines=[LineRecord("pt_cx.txt", 1, "line", "Intro", pt_text, pt_text)],
        sections=[SectionChunk("Intro", "pt_cx.txt", 1, pt_text)],
        full_clean_text=pt_text,
    )
    pt_report = analyze_readability([pt_doc], lang="pt")
    assert pt_report.overall.complex_words == 2
    assert pt_report.sections[0].stats.complex_words == 2

    # Same 3-syllable word ("Banana.") is complex in EN (>=3) but not in PT (>=4).
    shared_doc = ParsedDocument(
        source_path="shared.txt",
        files=["shared.txt"],
        loc_label="line",
        lines=[LineRecord("shared.txt", 1, "line", "Intro", "Banana.", "Banana.")],
        sections=[SectionChunk("Intro", "shared.txt", 1, "Banana.")],
        full_clean_text="Banana.",
    )
    assert analyze_readability([shared_doc], lang="en").overall.complex_words == 1
    assert analyze_readability([shared_doc], lang="pt").overall.complex_words == 0
