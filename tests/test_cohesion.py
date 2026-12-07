"""Unit tests for discourse cohesion and connective analysis."""

from __future__ import annotations

import pytest

from writing_guard.cohesion import analyze_cohesion
from writing_guard.models import LineRecord, ParsedDocument, SectionChunk


def _make_doc(
    sections: list[tuple[str, int, str]],
    file_path: str = "paper.md",
) -> ParsedDocument:
    lines: list[LineRecord] = []
    chunks: list[SectionChunk] = []
    full_parts: list[str] = []

    for title, start_line, text in sections:
        chunks.append(SectionChunk(title=title, file=file_path, start_loc=start_line, text=text))
        full_parts.append(text)
        for offset, raw in enumerate(text.splitlines()):
            lines.append(
                LineRecord(
                    file=file_path,
                    loc=start_line + offset,
                    loc_label="line",
                    section=title,
                    raw_text=raw,
                    clean_text=raw,
                )
            )

    return ParsedDocument(
        source_path=file_path,
        files=[file_path],
        loc_label="line",
        lines=lines,
        sections=chunks,
        full_clean_text="\n\n".join(full_parts),
    )


def test_connected_vs_disconnected_paragraphs_en() -> None:
    connected = (
        "Thermal models predict polymer flow accurately. "
        "Modeling complex processes requires calibrated parameters. "
        "Processing these parameters improves accuracy."
    )
    disconnected = (
        "Aluminum frames resist corrosion outdoors. "
        "Optical cameras capture high contrast images. "
        "Acoustic waves propagate rapidly underground."
    )
    doc = _make_doc([("Connected", 1, connected), ("Disconnected", 10, disconnected)])

    report = analyze_cohesion([doc], lang="en")
    assert report.language == "en"
    assert len(report.sections) == 2

    sec_conn, sec_disc = report.sections
    assert sec_conn.section == "Connected"
    assert sec_conn.file_path == "paper.md"
    assert sec_conn.line == 1
    assert sec_conn.stats.paragraphs == 1
    assert sec_conn.stats.adjacent_pairs == 2
    assert sec_conn.stats.overlapping_pairs == 2
    assert sec_conn.stats.adjacent_overlap_rate == 1.0

    assert sec_disc.section == "Disconnected"
    assert sec_disc.stats.paragraphs == 1
    assert sec_disc.stats.adjacent_pairs == 2
    assert sec_disc.stats.overlapping_pairs == 0
    assert sec_disc.stats.adjacent_overlap_rate == 0.0

    assert report.overall.paragraphs == 2
    assert report.overall.adjacent_pairs == 4
    assert report.overall.overlapping_pairs == 2
    assert report.overall.adjacent_overlap_rate == pytest.approx(0.5, abs=1e-4)


def test_paragraph_boundary_does_not_create_adjacent_pair() -> None:
    text = (
        "Sensors measure vibration.\n"
        "\n"
        "Sensors require calibration."
    )
    doc = _make_doc([("Methods", 1, text)])
    report = analyze_cohesion([doc], lang="en")

    assert report.overall.paragraphs == 2
    assert report.overall.adjacent_pairs == 0
    assert report.overall.overlapping_pairs == 0
    assert report.overall.adjacent_overlap_rate == 0.0


def test_stem_normalization_and_stopword_filtering() -> None:
    # 'results', 'however', 'the', 'and' are stopwords and must not drive overlap.
    # 'studies' <-> 'studied', 'processes' <-> 'processing' should match via stems.
    text = (
        "The results of recent studies look promising. "
        "However, researchers studied several processes carefully. "
        "Processing data remained slow."
    )
    doc = _make_doc([("Body", 1, text)])
    report = analyze_cohesion([doc], lang="en")

    assert report.overall.adjacent_pairs == 2
    assert report.overall.overlapping_pairs == 2
    assert report.overall.adjacent_overlap_rate == 1.0


def test_en_sentence_initial_connectives() -> None:
    text = (
        "We calibrated the baseline sensor. "
        "Moreover, the filter suppressed noise. "
        "However, latency increased slightly. "
        "The hardware, however, remained stable."
    )
    doc = _make_doc([("Results", 1, text)])
    report = analyze_cohesion([doc], lang="en")

    # 4 sentences, 19 words total, 2 sentence-initial connectives ('Moreover', 'However').
    # The mid-sentence 'however' in sentence 4 must not be counted.
    assert report.overall.connective_count == 2
    assert report.overall.connective_sentence_pct == pytest.approx(50.0, abs=1e-4)
    assert report.overall.connectives_per_100_words == pytest.approx(
        (2 / 19) * 100.0, abs=1e-3
    )


def test_pt_connectives_and_stem_overlap() -> None:
    text = (
        "Os sensores térmicos medem polímeros fundidos com precisão. "
        "Além disso, cada sensor analisa equações de fluxo rapidamente. "
        "No entanto, a equação principal simplifica a viscosidade. "
        "Portanto, validamos o polímero em laboratório."
    )
    doc = _make_doc([("Metodologia", 1, text)], file_path="relatorio.md")
    report = analyze_cohesion([doc], lang="auto")

    assert report.language == "pt"
    assert len(report.sections) == 1
    sec = report.sections[0]
    assert sec.file_path == "relatorio.md"
    assert sec.section == "Metodologia"
    assert sec.line == 1

    # Pairs:
    # (1, 2): sensores/sensor overlap
    # (2, 3): equações/equação overlap
    # (3, 4): no overlap (viscosidade/polímero vs polímeros in sent 1)
    assert sec.stats.paragraphs == 1
    assert sec.stats.adjacent_pairs == 3
    assert sec.stats.overlapping_pairs == 2
    assert sec.stats.adjacent_overlap_rate == pytest.approx(2 / 3, abs=1e-4)

    # 3 sentence-initial PT connectives: 'Além disso', 'No entanto', 'Portanto'
    assert sec.stats.connective_count == 3
    assert sec.stats.connective_sentence_pct == pytest.approx(75.0, abs=1e-4)
    assert sec.stats.connectives_per_100_words > 0.0


def test_empty_input_and_single_sentence_handling() -> None:
    empty_report = analyze_cohesion([], lang="en")
    assert empty_report.language == "en"
    assert empty_report.sections == []
    assert empty_report.overall.paragraphs == 0
    assert empty_report.overall.adjacent_pairs == 0
    assert empty_report.overall.overlapping_pairs == 0
    assert empty_report.overall.adjacent_overlap_rate == 0.0
    assert empty_report.overall.connective_count == 0
    assert empty_report.overall.connectives_per_100_words == 0.0
    assert empty_report.overall.connective_sentence_pct == 0.0

    empty_doc = ParsedDocument("empty.txt", ["empty.txt"], "line", [], [], "")
    empty_doc_report = analyze_cohesion([empty_doc], lang="pt")
    assert empty_doc_report.language == "pt"
    assert empty_doc_report.sections == []
    assert empty_doc_report.overall.paragraphs == 0

    single_doc = _make_doc([("Intro", 1, "Therefore, the experiment succeeded.")])
    single_report = analyze_cohesion([single_doc], lang="en")
    assert single_report.overall.paragraphs == 1
    assert single_report.overall.adjacent_pairs == 0
    assert single_report.overall.adjacent_overlap_rate == 0.0
    assert single_report.overall.connective_count == 1
    assert single_report.overall.connective_sentence_pct == 100.0


def test_invalid_language_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported language"):
        analyze_cohesion([], lang="fr")
