"""Terminal, JSON, and Markdown report formatters for writing_guard."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from .models import (
    CohesionReport,
    CohesionStats,
    Finding,
    ParsedDocument,
    ProseProfile,
    ReadabilityReport,
    ReadabilityStats,
    StylometryReport,
    StylometryStats,
)

_SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def _severity_counts(findings: list[Finding]) -> dict[str, int]:
    counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for f in findings:
        sev = f.severity.upper()
        counts[sev] = counts.get(sev, 0) + 1
    return counts


def _format_severity_summary(counts: dict[str, int]) -> str:
    parts = [f"{k}={v}" for k, v in counts.items() if v > 0 or k in ("HIGH", "MEDIUM", "LOW")]
    return ", ".join(parts)


def _sorted_findings(findings: list[Finding]) -> list[Finding]:
    return sorted(
        findings,
        key=lambda f: (_SEVERITY_ORDER.get(f.severity.upper(), 9), f.file, f.loc, f.rule_id),
    )


def _truncate(text: str, limit: int = 120) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 3] + "..."


def _serialize_report(report: Any | None, *, show_sections: bool) -> dict[str, Any] | None:
    if report is None:
        return None
    data = asdict(report)
    if not show_sections and "sections" in data:
        data["sections"] = []
    return data


def _complex_threshold_label(lang: str) -> str:
    return ">=4 syl" if lang == "pt" else ">=3 syl"


def build_report_payload(
    *,
    target: str,
    lang: str,
    mode: str,
    docs: list[ParsedDocument],
    readability: ReadabilityReport | None,
    findings: list[Finding],
    stylometry: StylometryReport | None = None,
    cohesion: CohesionReport | None = None,
    prose_profile: ProseProfile | None = None,
    show_sections: bool = True,
    gate_failures: list[str] | None = None,
) -> dict[str, Any]:
    """Build a JSON-serializable report dictionary."""
    all_files: list[str] = []
    for doc in docs:
        for f in doc.files:
            if f not in all_files:
                all_files.append(f)

    readability_dict = _serialize_report(readability, show_sections=show_sections)
    stylometry_dict = _serialize_report(stylometry, show_sections=show_sections)
    cohesion_dict = _serialize_report(cohesion, show_sections=show_sections)

    ordered_findings = _sorted_findings(findings)
    counts = _severity_counts(ordered_findings)

    return {
        "target": target,
        "lang": lang,
        "mode": mode,
        "files": all_files,
        "readability": readability_dict,
        "stylometry": stylometry_dict,
        "cohesion": cohesion_dict,
        "prose_profile": asdict(prose_profile) if prose_profile is not None else None,
        "findings": [asdict(f) for f in ordered_findings],
        "summary": {
            "total_findings": len(ordered_findings),
            "severity_counts": counts,
            "gate_failures": list(gate_failures or []),
            "passed": not bool(gate_failures),
        },
    }


def format_json_report(
    *,
    target: str,
    lang: str,
    mode: str,
    docs: list[ParsedDocument],
    readability: ReadabilityReport | None,
    findings: list[Finding],
    stylometry: StylometryReport | None = None,
    cohesion: CohesionReport | None = None,
    prose_profile: ProseProfile | None = None,
    show_sections: bool = True,
    gate_failures: list[str] | None = None,
) -> str:
    """Render report as formatted JSON."""
    payload = build_report_payload(
        target=target,
        lang=lang,
        mode=mode,
        docs=docs,
        readability=readability,
        findings=findings,
        stylometry=stylometry,
        cohesion=cohesion,
        prose_profile=prose_profile,
        show_sections=show_sections,
        gate_failures=gate_failures,
    )
    return json.dumps(payload, indent=2, ensure_ascii=False)


def _readability_hints(ov: ReadabilityStats) -> list[str]:
    """Return concise reference-range hints for ASL, FRE, and FKGL."""
    asl_note = "OK" if ov.avg_words_per_sentence <= 30.0 else "long on average (check each is clear on first read)"
    if 25.0 <= ov.flesch_reading_ease <= 45.0:
        fre_note = "in engineering range"
    elif ov.flesch_reading_ease < 25.0:
        fre_note = "very dense"
    else:
        fre_note = "easier than typical engineering prose"

    if 12.0 <= ov.flesch_kincaid_grade <= 15.0:
        fkgl_note = "in MSc/paper range"
    elif ov.flesch_kincaid_grade > 15.0:
        fkgl_note = "high (long sentences)"
    else:
        fkgl_note = "below typical MSc/paper range"

    return [
        f"    -> Guide ASL: about 30.0 words/sent (flags > 35.0) [{asl_note}]",
        f"    -> Scale FRE: 0-100 (higher = easier; engineering target: 25-45, < 30 feels dense) [{fre_note}]",
        f"    -> Target FKGL: 12-15 US grade (MSc/paper sweet spot; 16+ = overly long sentences) [{fkgl_note}]",
    ]


def _stylometry_hints(st: StylometryStats) -> list[str]:
    """Return concise reference-range hints for sentence-length CV and lexical density."""
    if st.sentence_length_cv < 0.25:
        cv_note = "uniform (monotonous rhythm)"
    elif st.sentence_length_cv <= 0.65:
        cv_note = "natural variation"
    else:
        cv_note = "high variance"

    if st.lexical_density < 0.55:
        ld_note = "low (conversational/padded)"
    elif st.lexical_density <= 0.75:
        ld_note = "balanced academic"
    else:
        ld_note = "dense technical"

    return [
        f"    -> Sentence Length CV: 0.25-0.65 typical (< 0.25 feels uniform) [{cv_note}]",
        f"    -> Lexical Density: 55-75% balanced academic (> 75% dense technical) [{ld_note}]",
    ]


def _cohesion_hints(co: CohesionStats) -> list[str]:
    """Return concise reference-range hints for adjacent overlap and initial connectives."""
    if co.adjacent_overlap_rate < 0.30:
        ov_note = "low (abrupt topic shifts)"
    elif co.adjacent_overlap_rate <= 0.75:
        ov_note = "good continuity"
    else:
        ov_note = "very tight / repetitive"

    conn_note = (
        "heavy transition scaffolding"
        if co.connective_sentence_pct > 25.0
        else "OK"
    )

    return [
        f"    -> Adjacent Overlap: 30-75% typical (< 30% = abrupt shifts) [{ov_note}]",
        f"    -> Initial Connectives: <= 25% of sentences [{conn_note}]",
    ]


_PROSE_RATE_LABELS = {
    "semicolons": "Semicolons",
    "list_items": "List items",
    "connectors": "Sentences opening with a connector",
}


def format_terminal_report(
    *,
    target: str,
    lang: str,
    mode: str,
    docs: list[ParsedDocument],
    readability: ReadabilityReport | None,
    findings: list[Finding],
    stylometry: StylometryReport | None = None,
    cohesion: CohesionReport | None = None,
    prose_profile: ProseProfile | None = None,
    show_sections: bool = True,
    gate_failures: list[str] | None = None,
) -> str:
    """Render human-friendly terminal report with Slide 19 bands, sections, and findings."""
    all_files: list[str] = []
    for doc in docs:
        for f in doc.files:
            if f not in all_files:
                all_files.append(f)

    lines: list[str] = []
    bar = "=" * 76
    lines.append(bar)
    backend_info = f"  |  Syllables: {readability.syllable_backend}" if readability else ""
    lines.append(
        f"scholar-kit / writecheck  |  Language: {lang.upper()}  |  Mode: {mode}{backend_info}"
    )
    lines.append(f"Source: {target} ({len(all_files)} file{'s' if len(all_files) != 1 else ''})")
    lines.append(bar)

    if readability is not None:
        ov = readability.overall
        lines.append("Readability (Overall)")
        lines.append(
            f"  Words: {ov.words}  |  Sentences: {ov.sentences}  |  Syllables: {ov.syllables}"
        )
        lines.append(
            f"  ASL: {ov.avg_words_per_sentence:.2f} words/sent  |  "
            f"ASW: {ov.avg_syllables_per_word:.2f} syl/word"
        )
        lines.append(
            f"  Flesch Reading Ease: {ov.flesch_reading_ease:.1f} ({ov.band_label} — {ov.band_note})"
        )
        lines.append(f"  Flesch-Kincaid Grade: {ov.flesch_kincaid_grade:.1f}")
        complex_thresh = _complex_threshold_label(readability.lang)
        complex_pct = (ov.complex_words / ov.words * 100.0) if ov.words > 0 else 0.0
        lines.append(
            f"  ARI: {ov.ari:.1f}  |  Coleman-Liau: {ov.coleman_liau:.1f}  |  "
            f"Complex Words ({complex_thresh}): {ov.complex_words} ({complex_pct:.1f}%)"
        )
        lines.extend(_readability_hints(ov))

        if show_sections and readability.sections:
            lines.append("")
            lines.append("Per-Section Breakdown")
            header = (
                f"  {'Section':<28} {'Words':>6} {'Sents':>6} "
                f"{'ASL':>7} {'ASW':>6} {'FRE':>6} {'FKGL':>6}  Band"
            )
            lines.append(header)
            lines.append("  " + "-" * 78)
            for sec in readability.sections:
                st = sec.stats
                title = sec.title if len(sec.title) <= 27 else sec.title[:24] + "..."
                lines.append(
                    f"  {title:<28} {st.words:>6} {st.sentences:>6} "
                    f"{st.avg_words_per_sentence:>7.2f} {st.avg_syllables_per_word:>6.2f} "
                    f"{st.flesch_reading_ease:>6.1f} {st.flesch_kincaid_grade:>6.1f}  "
                    f"{st.band_label}"
                )

        if readability.hardest_sentences:
            lines.append("")
            lines.append(f"Hardest Sentences (top {len(readability.hardest_sentences)})")
            for idx, hs in enumerate(readability.hardest_sentences, start=1):
                lines.append(
                    f"  {idx}. [{hs.file}:{hs.loc} | {hs.section} | "
                    f"{hs.words} words | FRE {hs.reading_ease:.1f}]"
                )
                lines.append(f"     \"{_truncate(hs.text, 140)}\"")

    if stylometry is not None:
        st = stylometry.overall
        lines.append("")
        lines.append("Stylometry & Rhythm")
        lines.append(
            f"  Sentence Length CV: {st.sentence_length_cv:.3f}  |  "
            f"Word Burstiness: {st.word_freq_burstiness:.3f}  |  "
            f"TTR: {st.ttr:.3f}"
        )
        lines.append(
            f"  Lexical Density: {st.lexical_density * 100:.1f}%  |  "
            f"Shannon Entropy: {st.shannon_entropy:.2f} bits"
        )
        lines.extend(_stylometry_hints(st))

    if cohesion is not None:
        co = cohesion.overall
        lines.append("")
        lines.append("Referential Cohesion")
        lines.append(
            f"  Paragraphs: {co.paragraphs}  |  "
            f"Adjacent Overlap: {co.adjacent_overlap_rate * 100:.1f}% "
            f"({co.overlapping_pairs}/{co.adjacent_pairs} pairs)"
        )
        lines.append(
            f"  Initial Connectives: {co.connective_count}  |  "
            f"Per 100 Words: {co.connectives_per_100_words:.2f}  |  "
            f"Sentences Starting w/ Connective: {co.connective_sentence_pct:.1f}%"
        )
        lines.extend(_cohesion_hints(co))

    if prose_profile is not None:
        lines.append("")
        lines.append("Prose Profile per 1000 words (information only, no target)")
        for rate in prose_profile.rates:
            lines.append(
                f"  {_PROSE_RATE_LABELS[rate.name]}: {rate.per_1000_words:.1f}  |  "
                f"published papers: {rate.paper_min:.1f}-{rate.paper_max:.1f}"
            )

    if mode in ("all", "style", "spelling"):
        ordered = _sorted_findings(findings)
        counts = _severity_counts(ordered)
        lines.append("")
        lines.append(f"Findings ({len(ordered)} total: {_format_severity_summary(counts)})")
        if not ordered:
            lines.append("  No style or language issues detected.")
        else:
            for f in ordered:
                sev = f"[{f.severity.upper()}]"
                lines.append(f"  {sev:<10} {f.file}:{f.loc} ({f.loc_label}) {f.rule_id} [{f.category}]")
                lines.append(f"           Excerpt:    {_truncate(f.excerpt, 100)}")
                if f.suggestion:
                    lines.append(f"           Suggestion: {f.suggestion}")
                if f.explanation:
                    lines.append(f"           Why:        {f.explanation}")

    if gate_failures:
        lines.append("")
        lines.append("Quality Gate Failures")
        for msg in gate_failures:
            lines.append(f"  FAIL: {msg}")

    lines.append(bar)
    return "\n".join(lines)


def format_markdown_report(
    *,
    target: str,
    lang: str,
    mode: str,
    docs: list[ParsedDocument],
    readability: ReadabilityReport | None,
    findings: list[Finding],
    stylometry: StylometryReport | None = None,
    cohesion: CohesionReport | None = None,
    prose_profile: ProseProfile | None = None,
    show_sections: bool = True,
    gate_failures: list[str] | None = None,
) -> str:
    """Render report as GitHub-flavored Markdown."""
    all_files: list[str] = []
    for doc in docs:
        for f in doc.files:
            if f not in all_files:
                all_files.append(f)

    lines: list[str] = [
        "# Writing Guard Report",
        "",
        f"- **Source:** `{target}` ({len(all_files)} file{'s' if len(all_files) != 1 else ''})",
        f"- **Language:** `{lang.upper()}`",
        f"- **Mode:** `{mode}`",
    ]
    if readability is not None:
        lines.append(f"- **Syllable backend:** `{readability.syllable_backend}`")

    if readability is not None:
        ov = readability.overall
        complex_thresh = _complex_threshold_label(readability.lang)
        complex_pct = (ov.complex_words / ov.words * 100.0) if ov.words > 0 else 0.0
        lines.extend(
            [
                "",
                "## Readability (ADPE Slide 18 & 19)",
                "",
                "| Metric | Value |",
                "| :--- | :--- |",
                f"| Words | {ov.words} |",
                f"| Sentences | {ov.sentences} |",
                f"| Syllables | {ov.syllables} |",
                f"| Complex Words ({complex_thresh}) | {ov.complex_words} ({complex_pct:.1f}%) |",
                f"| Avg. Words / Sentence (ASL) | {ov.avg_words_per_sentence:.2f} |",
                f"| Avg. Syllables / Word (ASW) | {ov.avg_syllables_per_word:.2f} |",
                f"| Flesch Reading Ease (FRE) | **{ov.flesch_reading_ease:.1f}** ({ov.band_label}) |",
                f"| Flesch-Kincaid Grade (FKGL) | **{ov.flesch_kincaid_grade:.1f}** |",
                f"| Automated Readability Index (ARI) | {ov.ari:.1f} |",
                f"| Coleman-Liau Index | {ov.coleman_liau:.1f} |",
                "",
                f"> {ov.band_note}",
            ]
        )

        if show_sections and readability.sections:
            lines.extend(
                [
                    "",
                    "### Per-Section Breakdown",
                    "",
                    "| Section | File | Words | Sentences | ASL | ASW | FRE | FKGL | Band |",
                    "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
                ]
            )
            for sec in readability.sections:
                st = sec.stats
                safe_title = sec.title.replace("|", "\\|")
                lines.append(
                    f"| {safe_title} | `{sec.file}:{sec.start_loc}` | {st.words} | {st.sentences} | "
                    f"{st.avg_words_per_sentence:.2f} | {st.avg_syllables_per_word:.2f} | "
                    f"{st.flesch_reading_ease:.1f} | {st.flesch_kincaid_grade:.1f} | {st.band_label} |"
                )

        if readability.hardest_sentences:
            lines.extend(["", "### Hardest Sentences", ""])
            for idx, hs in enumerate(readability.hardest_sentences, start=1):
                lines.append(
                    f"{idx}. **`{hs.file}:{hs.loc}`** ({hs.section}, {hs.words} words, "
                    f"FRE `{hs.reading_ease:.1f}`): \"{_truncate(hs.text, 180)}\""
                )

    if stylometry is not None:
        st = stylometry.overall
        lines.extend(
            [
                "",
                "## Stylometry & Rhythm",
                "",
                "| Metric | Value |",
                "| :--- | :--- |",
                f"| Sentence Length CV | {st.sentence_length_cv:.3f} |",
                f"| Word-Frequency Burstiness | {st.word_freq_burstiness:.3f} |",
                f"| Lexical Density | {st.lexical_density * 100:.1f}% |",
                f"| Shannon Entropy | {st.shannon_entropy:.2f} bits |",
                f"| Type-Token Ratio (TTR) | {st.ttr:.3f} |",
            ]
        )

    if cohesion is not None:
        co = cohesion.overall
        lines.extend(
            [
                "",
                "## Referential Cohesion",
                "",
                "| Metric | Value |",
                "| :--- | :--- |",
                f"| Paragraphs | {co.paragraphs} |",
                (
                    f"| Adjacent Sentence Overlap | {co.adjacent_overlap_rate * 100:.1f}% "
                    f"({co.overlapping_pairs}/{co.adjacent_pairs} pairs) |"
                ),
                f"| Initial Connectives | {co.connective_count} |",
                f"| Connectives / 100 Words | {co.connectives_per_100_words:.2f} |",
                f"| Sentences Starting with Connective | {co.connective_sentence_pct:.1f}% |",
            ]
        )

    if prose_profile is not None:
        lines.extend(
            [
                "",
                "## Prose Profile (information only)",
                "",
                "| Per 1000 words | This document | Published papers |",
                "| :--- | ---: | ---: |",
            ]
        )
        for rate in prose_profile.rates:
            lines.append(
                f"| {_PROSE_RATE_LABELS[rate.name]} | {rate.per_1000_words:.1f} | "
                f"{rate.paper_min:.1f}-{rate.paper_max:.1f} |"
            )

    if mode in ("all", "style", "spelling"):
        ordered = _sorted_findings(findings)
        counts = _severity_counts(ordered)
        lines.extend(
            [
                "",
                f"## Findings ({len(ordered)} total)",
                "",
                f"- {_format_severity_summary(counts).replace(', ', ' | ')}",
                "",
            ]
        )
        if not ordered:
            lines.append("No style or language issues detected.")
        else:
            lines.extend(
                [
                    "| Severity | Location | Rule | Excerpt | Suggestion |",
                    "| :--- | :--- | :--- | :--- | :--- |",
                ]
            )
            for f in ordered:
                exc = _truncate(f.excerpt, 60).replace("|", "\\|")
                sug = f.suggestion.replace("|", "\\|")
                lines.append(
                    f"| {f.severity} | `{f.file}:{f.loc}` | `{f.rule_id}` | {exc} | {sug} |"
                )

    if gate_failures:
        lines.extend(["", "## Quality Gate Failures", ""])
        for msg in gate_failures:
            lines.append(f"- **FAIL:** {msg}")

    lines.append("")
    return "\n".join(lines)
