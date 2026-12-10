"""Core data models for writing_guard."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class LineRecord:
    """Single source line or logical unit extracted from a document."""

    file: str
    loc: int
    loc_label: str
    section: str
    raw_text: str
    clean_text: str
    is_list_item: bool = False


@dataclass(slots=True)
class SectionChunk:
    """Contiguous prose section within a parsed document."""

    title: str
    file: str
    start_loc: int
    text: str


@dataclass(slots=True)
class ParsedDocument:
    """Normalized representation of a parsed document or document tree."""

    source_path: str
    files: list[str]
    loc_label: str
    lines: list[LineRecord]
    sections: list[SectionChunk]
    full_clean_text: str


@dataclass(slots=True)
class Finding:
    """Diagnostic finding emitted by style or language guards."""

    rule_id: str
    category: str
    severity: str
    file: str
    loc: int
    loc_label: str
    excerpt: str
    suggestion: str
    explanation: str


@dataclass(slots=True)
class ReadabilityStats:
    """Aggregate Flesch readability metrics and grade band."""

    words: int
    sentences: int
    syllables: int
    avg_words_per_sentence: float
    avg_syllables_per_word: float
    flesch_reading_ease: float
    flesch_kincaid_grade: float
    band_label: str
    band_note: str
    characters: int = 0
    complex_words: int = 0
    ari: float = 0.0
    coleman_liau: float = 0.0


@dataclass(slots=True)
class SectionReadability:
    """Readability metrics scoped to a single document section."""

    title: str
    file: str
    start_loc: int
    stats: ReadabilityStats


@dataclass(slots=True)
class SentenceHotspot:
    """Hard-to-read sentence surfaced for revision."""

    file: str
    section: str
    loc: int
    loc_label: str
    words: int
    syllables: int
    avg_syllables_per_word: float
    reading_ease: float
    text: str


@dataclass(slots=True)
class ReadabilityReport:
    """Complete bilingual readability analysis report."""

    lang: str
    syllable_backend: str
    overall: ReadabilityStats
    sections: list[SectionReadability]
    hardest_sentences: list[SentenceHotspot]


@dataclass(slots=True)
class StylometryStats:
    """Aggregate stylometric and lexical diversity metrics."""

    words: int
    sentences: int
    sentence_length_cv: float
    word_freq_burstiness: float
    lexical_density: float
    shannon_entropy: float
    ttr: float


@dataclass(slots=True)
class SectionStylometry:
    """Stylometry metrics scoped to a single document section."""

    file_path: str
    section: str
    line: int
    stats: StylometryStats


@dataclass(slots=True)
class StylometryReport:
    """Complete stylometry analysis report across a document."""

    language: str
    overall: StylometryStats
    sections: list[SectionStylometry] = field(default_factory=list)


@dataclass(slots=True)
class CohesionStats:
    """Aggregate discourse cohesion and connective usage metrics."""

    paragraphs: int
    adjacent_pairs: int
    overlapping_pairs: int
    adjacent_overlap_rate: float
    connective_count: int
    connectives_per_100_words: float
    connective_sentence_pct: float


@dataclass(slots=True)
class SectionCohesion:
    """Cohesion metrics scoped to a single document section."""

    file_path: str
    section: str
    line: int
    stats: CohesionStats


@dataclass(slots=True)
class CohesionReport:
    """Complete discourse cohesion analysis report across a document."""

    language: str
    overall: CohesionStats
    sections: list[SectionCohesion] = field(default_factory=list)


@dataclass(slots=True)
class ProseRate:
    """Frequency of one prose feature beside its range in published papers."""

    name: str
    count: int
    per_1000_words: float
    paper_min: float
    paper_max: float


@dataclass(slots=True)
class ProseProfile:
    """Informational prose counts; carries no score or target."""

    words: int
    rates: list[ProseRate] = field(default_factory=list)
