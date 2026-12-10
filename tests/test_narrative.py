"""Tests for narrative prose hints and the informational prose profile."""

from __future__ import annotations

import json

import pytest

from writing_guard.cli import main
from writing_guard.narrative import build_prose_profile, check_narrative
from writing_guard.parser import parse_path


def _parse(tmp_path, text, name="doc.tex"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return parse_path(str(path))


def _rules(tmp_path, text, name="doc.tex", lang="en"):
    return [f.rule_id for f in check_narrative(_parse(tmp_path, text, name), lang)]


def test_one_list_gives_one_low_hint_in_tex_and_markdown(tmp_path):
    tex = "\\begin{itemize}\n\\item Pumps; valves\n\\item\nTanks\n\\end{itemize}\n"
    findings = check_narrative(_parse(tmp_path, tex), "en")
    assert [(f.rule_id, f.severity, f.loc) for f in findings] == [("PROSE_LIST", "LOW", 1)]
    md = "Pumps run.\n\n- one\n  wrapped\n- two\n\n- three\n\nText.\n\n1. again\n"
    assert _rules(tmp_path, md, "doc.md") == ["PROSE_LIST", "PROSE_LIST"]


def test_semicolons_ignore_citations_captions_tables_and_equations(tmp_path):
    tex = (
        "Pumps run (Smith, 2004;\nJones, 2005) at night.\n"
        "\\begin{figure}\n\\caption{Pump; tank}\n\\end{figure}\n"
        "\\begin{equation}\na; b\n\\end{equation}\n"
        "The pump stops; the tank drains.\n% hidden; comment\n"
    )
    findings = check_narrative(_parse(tmp_path, tex), "en")
    assert [(f.rule_id, f.loc) for f in findings] == [("PROSE_SEMICOLON", 9)]
    assert _rules(tmp_path, "| a; b |\n| --- |\n", "doc.md") == []


@pytest.mark.parametrize(
    "text", ["The pump --- an old one --- stops.", "The pump -- an old one -- stops.", "The pump — old — stops."]
)
def test_dash_punctuation_is_hinted(tmp_path, text):
    assert _rules(tmp_path, text) == ["PROSE_DASH"]


@pytest.mark.parametrize(
    "text",
    [
        "A state-of-the-art pump.",
        "Between 10--20 hours and 5 -- 6 days.",
        "The Darcy--Weisbach law.",
        "Here $a - b$ holds.",
        "Verificou-se o caudal.",
    ],
)
def test_hyphens_ranges_and_names_are_not_hinted(tmp_path, text):
    assert _rules(tmp_path, text) == []


_A = "The pump schedule lowers the energy cost of the network every single night."
_B = "Moulded polymer samples cooled slowly inside the steel cavity during testing."
_C = "That network still loses pressure whenever morning demand rises above the forecast."


def test_unlinked_paragraph_is_hinted_and_linked_one_is_not(tmp_path):
    assert _rules(tmp_path, f"{_A}\n\n{_B}\n") == ["PARAGRAPH_LINK"]
    assert _rules(tmp_path, f"{_A}\n\n{_C}\n") == []


@pytest.mark.parametrize(
    "gap",
    [
        "\n\n\\subsubsection{Moulding}\n",
        "\n\n\\section{Moulding}\n\n",
        "\n%\n",
        "\n\n\\begin{figure}\n\\caption{A pump.}\n\\end{figure}\n\n",
    ],
)
def test_no_link_expected_across_headings_floats_or_comments(tmp_path, gap):
    assert "PARAGRAPH_LINK" not in _rules(tmp_path, f"{_A}{gap}{_B}\n")


def test_text_after_an_equation_continues_the_paragraph(tmp_path):
    tex = f"{_A}\n\n\\begin{{equation}}\nx\n\\end{{equation}}\n\nwhere moulded polymer samples cooled slowly inside steel cavity.\n"
    assert _rules(tmp_path, tex) == []


def test_beamer_slides_are_out_of_scope(tmp_path):
    tex = "\\documentclass{beamer}\n\\begin{document}\n\\begin{itemize}\n\\item A; b\n\\end{itemize}\n\\end{document}\n"
    assert _rules(tmp_path, tex) == []


def test_hints_never_fail_a_check(tmp_path, capsys):
    path = tmp_path / "doc.tex"
    path.write_text("The pump stops; the tank drains.\n", encoding="utf-8")
    assert main([str(path), "--lang", "en", "--fail-on-issues"]) == 0
    assert "PROSE_SEMICOLON" in capsys.readouterr().out


def test_profile_counts_and_reports(tmp_path, capsys):
    docs = _parse(tmp_path, "The pump stops; the tank drains. However, it refills.\n\n- one\n- two\n", "doc.md")
    profile = build_prose_profile(docs, "en")
    assert {r.name: r.count for r in profile.rates} == {
        "semicolons": 1,
        "list_items": 2,
        "connectors": 1,
    }
    path = str(tmp_path / "doc.md")
    main([path, "--lang", "en"])
    assert "information only, no target" in capsys.readouterr().out
    main([path, "--lang", "en", "--markdown"])
    assert "## Prose Profile" in capsys.readouterr().out
    main([path, "--lang", "en", "--json"])
    assert len(json.loads(capsys.readouterr().out)["prose_profile"]["rates"]) == 3
    main([path, "--lang", "en", "--mode", "style", "--json"])
    assert json.loads(capsys.readouterr().out)["prose_profile"] is None


def test_weak_conjunction_advice_no_longer_suggests_furthermore(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("And the pump stops.\n", encoding="utf-8")
    main([str(path), "--lang", "en", "--mode", "style"])
    out = capsys.readouterr().out
    assert "EN_WEAK_START_CONJ" in out and "Furthermore" not in out
