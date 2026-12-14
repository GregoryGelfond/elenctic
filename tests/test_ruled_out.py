"""What no answer set has, but some would without constraints or choice bounds: ruled out."""

import json

import pytest

from elenctic.check import check
from elenctic.determination import Range, Refutation
from elenctic.evidence_view import why_lines
from elenctic.explanation import Contradiction, Explanation, Explanations, Outranked, RuledOut
from elenctic.glyphs import Glyphs
from elenctic.human import render_ask
from elenctic.inquiry import Index, WhyExit, why
from elenctic.json_view import inquiry_json
from elenctic.legend import Question
from elenctic.literals import Assumption, Literal
from elenctic.paint import Color
from elenctic.presentation import PLAIN, Style
from elenctic.program import Program
from elenctic.query import All, Not, Warrant
from elenctic.session import Session, evidenced, session
from elenctic.tui import outline
from elenctic.verdicts import Finding, Report

PLAIN_STYLE = Style(Color.OFF, Glyphs.PLAIN)

A, B = Literal("a"), Literal("b")


def warranted(text: str, asked: Literal | Not, over: Range = Range.ALL) -> Warrant:
    found = why(Program(text, "t.lp"), asked, over=over)
    assert isinstance(found, Warrant), found
    return found


def ruled(text: str, asked: Literal | Not, over: Range = Range.ALL) -> RuledOut:
    found = warranted(text, asked, over).ruled_out
    assert found is not None
    return found


def test_an_atom_a_constraint_rules_out_is_ruled_out_by_it() -> None:
    found = ruled("{ a }.\n:- a.\n", A)
    assert (found.literals, found.lacking, found.minimal) == (frozenset({A}), frozenset(), True)
    (each,) = found.constraints
    assert each.rule.text == ":- a."
    assert each.explanation is not None
    assert Literal("a") in each.explanation.counterexample.answer_set.atoms


def test_an_atom_a_choice_bound_rules_out_states_the_bound() -> None:
    (each,) = ruled("1 { a; b } 1.\nb.\n", A).constraints
    assert each.bounds is not None
    assert (each.bounds.lower, each.bounds.upper, each.bounds.held) == (1, 1, 2)


def test_an_atom_no_rule_derives_is_not_ruled_out() -> None:
    assert warranted("b.\n:- c.\n", A).ruled_out is None


def test_an_atom_the_rules_rule_out_with_no_constraint_is_not_ruled_out() -> None:
    assert warranted("{ b }.\na :- b, not b.\n:- b.\n", A).ruled_out is None


def test_an_atom_some_answer_set_has_is_not_ruled_out() -> None:
    assert warranted("{ a }.\n", A).ruled_out is None


def test_an_atom_every_answer_set_has_is_not_ruled_out() -> None:
    assert warranted("a.\n", A).ruled_out is None


def test_a_negation_a_constraint_falsifies_everywhere_is_ruled_out_lacking_the_atom() -> None:
    found = ruled("{ a }.\n:- not a.\n", Not(A))
    assert (found.literals, found.lacking) == (frozenset(), frozenset({A}))
    assert [each.rule.text for each in found.constraints] == [":- not a."]


def test_a_warrant_with_an_atom_ruled_out_is_explained() -> None:
    found = warranted("{ a }.\n:- a.\n", A)
    assert WhyExit.of(found) is WhyExit.EXPLAINED


def test_an_atom_ruled_out_in_one_answer_set_asked_for_is_ruled_out() -> None:
    found = why(Program("{ a }.\n:- a.\n"), A, index=1)
    assert isinstance(found, RuledOut)
    assert WhyExit.of(found) is WhyExit.EXPLAINED


def test_an_atom_ruled_out_of_every_answer_set_asked_for_is_ruled_out() -> None:
    found = why(Program("{ a }.\nb.\n:- a.\n"), A, index=Index.EVERY)
    assert isinstance(found, RuledOut)
    assert WhyExit.of(found) is WhyExit.EXPLAINED


def test_every_answer_set_is_explained_when_some_has_the_atom_asked_for() -> None:
    found = why(Program("{ a }.\n"), Not(A), index=Index.EVERY)
    assert isinstance(found, Explanations)
    assert len(found.each) == 2


def test_an_atom_absent_from_one_answer_set_but_held_in_another_is_explained() -> None:
    assert isinstance(why(Program("{ a }.\n"), A, index=1), Explanation)


def test_an_atom_held_in_the_answer_set_asked_for_is_explained() -> None:
    assert isinstance(why(Program("a.\n"), A, index=1), Explanation)


def test_an_atom_a_worse_answer_set_has_is_outranked_not_ruled_out() -> None:
    found = warranted("1 { a; b } 1.\n#minimize { 1 : a; 2 : b }.\n", B, Range.OPTIMAL)
    assert isinstance(found.outranked, Outranked)
    assert found.ruled_out is None


def test_an_atom_no_answer_set_has_over_the_optima_is_ruled_out_not_outranked() -> None:
    text = "1 { a; b } 1.\n#minimize { 1 : a; 2 : b }.\n:- b.\n"
    found = warranted(text, B, Range.OPTIMAL)
    assert found.outranked is None
    assert found.ruled_out is not None
    assert isinstance(why(Program(text), B, index=1, over=Range.OPTIMAL), RuledOut)


def test_a_failed_brave_claim_is_evidenced_by_the_constraints_that_rule_it_out() -> None:
    program = Program("{ a }.\n:- a.\n% @expect sat\n% @brave { a }\n", "t.lp")
    report = check(program)
    assert isinstance(report, Report)
    found = evidenced(report, program, max_depth=3)
    assert isinstance(found, Report)
    (_, brave) = found.findings
    assert isinstance(brave.evidence, RuledOut)
    assert brave.evidence.literals == {A}


def test_a_failed_brave_claim_on_an_underivable_atom_is_explained() -> None:
    program = Program("{ b }.\n% @expect sat\n% @brave { a }\n", "t.lp")
    report = check(program)
    assert isinstance(report, Report)
    found = evidenced(report, program, max_depth=3)
    assert isinstance(found, Report)
    assert isinstance(found.findings[1].evidence, Explanation)


def test_a_failed_optimal_claim_no_answer_set_meets_is_ruled_out() -> None:
    text = "1 { a; b } 1.\n#minimize { 1 : a; 2 : b }.\n:- b.\n% @expect sat\n"
    program = Program(text + "% @brave optimal { b }\n", "t.lp")
    report = check(program)
    assert isinstance(report, Report)
    found = evidenced(report, program, max_depth=3)
    assert isinstance(found, Report)
    assert isinstance(found.findings[1].evidence, RuledOut)


def test_a_failed_brave_optimal_claim_is_evidenced_by_one_literal_it_lacks() -> None:
    text = "1 { a; b; n } 1.\n#minimize { 1, a : a; 1, b : b }.\n% @expect sat\n"
    program = Program(text + "% @brave optimal { a, b }\n", "t.lp")
    report = check(program)
    assert isinstance(report, Report)
    found = evidenced(report, program, max_depth=3)
    assert isinstance(found, Report)
    evidence = found.findings[1].evidence
    assert isinstance(evidence, Outranked)
    assert evidence.literals == {A}


def test_a_failed_brave_claim_is_ruled_out_one_literal_at_a_time() -> None:
    program = Program("{ a; b }.\n:- a.\n:- b.\n% @expect sat\n% @brave { a, b }\n", "t.lp")
    report = check(program)
    assert isinstance(report, Report)
    found = evidenced(report, program, max_depth=3)
    assert isinstance(found, Report)
    evidence = found.findings[1].evidence
    assert isinstance(evidence, RuledOut)
    assert evidence.literals == {A}
    assert [each.rule.text for each in evidence.constraints] == [":- a."]


def test_the_json_writes_a_ruled_out_atom_on_the_warrant() -> None:
    found = warranted("{ a }.\n:- a.\n", A)
    written = json.loads(inquiry_json("why", found, WhyExit.of(found)))["why"]["ruled_out"]
    assert written["kind"] == "ruled_out"
    assert (written["literals"], written["lacking"], written["minimal"]) == (["a"], [], True)
    assert written["constraints"][0]["kind"] == "blamed"


def test_the_text_says_what_no_answer_set_has_and_the_constraints_that_rule_it_out() -> None:
    style = Style(Color.OFF, Glyphs.PLAIN)
    found = why(Program("{ a }.\n:- a.\n"), A, index=1)
    assert isinstance(found, RuledOut)
    shown = "\n".join(
        why_lines("t.lp", "a", found, style, lambda _: None, spans=False, over=Range.ALL)
    )
    assert "ruled out: no answer set has a; these constraints together keep it out" in shown
    assert ":- a." in shown
    assert "its body holds where it fires" in shown


def test_the_text_leaves_what_to_drop_to_a_correction_when_another_constraint_forbids_it() -> None:
    found = why(Program("{ a }.\nb.\n:- a, b.\n:- a.\n"), A, index=1)
    assert isinstance(found, RuledOut)
    assert len(found.constraints) == 1
    assert found.correction is not None
    assert len(found.correction.constraints) == 2
    shown = "\n".join(
        why_lines("t.lp", "a", found, PLAIN_STYLE, lambda _: None, spans=False, over=Range.ALL)
    )
    assert "one does" not in shown
    assert "these constraints together keep it out" in shown
    assert "correction: dropping these together is enough" in shown


def test_the_warrant_text_ends_with_the_constraints_that_rule_it_out() -> None:
    found = warranted("{ a }.\n:- a.\n", A)
    rendered = render_ask(Question("t.lp"), All((A,)), found, PLAIN, spans=False)
    assert "ruled out: no answer set has a" in rendered.stdout


def _lines(rows: list[outline.Row]) -> list[str]:
    found: list[str] = []
    for row in rows:
        found.append("".join(piece.text for piece in (*row.phrase, *row.words)))
        found += _lines(row.children)
    return found


def _flat(rows: list[outline.Row]) -> list[outline.Row]:
    return [found for row in rows for found in (row, *_flat(row.children))]


def _evidenced(text: str) -> Finding:
    program = Program(text, "t.lp")
    report = check(program)
    assert isinstance(report, Report)
    found = evidenced(report, program, max_depth=3)
    assert isinstance(found, Report)
    return found.findings[-1]


def test_the_tui_shows_a_claim_ruled_out_with_the_constraints_and_why_they_fire() -> None:
    finding = _evidenced("{ a }.\n:- a.\n% @expect sat\n% @brave { a }\n")
    shown = _lines(outline.evidence(finding, PLAIN_STYLE, lambda _: None, 0))
    assert any("ruled out: no answer set has a" in line for line in shown)
    assert any(":- a." in line for line in shown)
    assert any("chosen" in line for line in shown)


def test_the_tui_shows_a_claim_contradicted_with_the_constraints_blamed() -> None:
    finding = _evidenced("p.\n:- p.\n% @expect sat\n")
    shown = _lines(outline.evidence(finding, PLAIN_STYLE, lambda _: None, 0))
    assert any("blamed: these constraints" in line for line in shown)


def test_the_tui_shows_why_an_atom_is_ruled_out_of_the_answer_set_asked_for() -> None:
    found = why(Program("{ a }.\n:- a.\n"), A, index=1)
    assert isinstance(found, RuledOut)
    rows = outline.explaining(found, PLAIN_STYLE, lambda _: None, own="t.lp", over=Range.ALL)
    assert "ruled out: no answer set has a" in _lines(rows)[0]
    drawn = [row.about for row in _flat(rows) if isinstance(row.about, outline.Drawn)]
    assert drawn
    assert {each.block for each in drawn} == {0}


def test_the_tui_shows_a_warrant_ending_with_what_rules_its_query_out() -> None:
    found = warranted("{ a }.\n:- a.\n", A)
    rows = outline.ask(Question("t.lp"), All((A,)), found, PLAIN_STYLE, lambda _: None)
    assert any("ruled out: no answer set has a" in line for line in _lines(rows))


def test_a_blame_cut_short_rules_out_nothing_no_relaxation_lets_hold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def cut(_self: Session, refutation: Refutation, *_: object) -> Contradiction:
        return Contradiction(refutation, (), minimal=False)

    opened = session(Program("{ c }.\na :- c.\n:- c.\n"))
    assert isinstance(opened, Session)
    monkeypatch.setattr(Session, "blamed", cut)
    lacking_c = frozenset({Assumption(Literal("c"), holds=False)})
    assert opened.rule_out(frozenset({A}), lacking_c) is None


def test_a_blame_cut_short_is_ruled_out_as_not_minimal(monkeypatch: pytest.MonkeyPatch) -> None:
    def unshrunk(_self: Session, _scenario: object, kept: object, *_: object) -> object:
        return kept, False

    monkeypatch.setattr(Session, "_shrink", unshrunk)
    found = why(Program("{ a }.\n:- a.\n"), A, index=1)
    assert isinstance(found, RuledOut)
    assert not found.minimal
    style = Style(Color.OFF, Glyphs.PLAIN)
    shown = "\n".join(
        why_lines("t.lp", "a", found, style, lambda _: None, spans=False, over=Range.ALL)
    )
    assert "the search was cut, so they may not be minimal" in shown


def test_a_negation_ruled_out_in_the_answer_set_asked_for_is_ruled_out() -> None:
    found = why(Program("{ a }.\n:- not a.\n"), Not(A), index=1)
    assert isinstance(found, RuledOut)
    assert found.lacking == {A}


def test_the_atoms_an_answer_set_shows_are_explained_not_ruled_out() -> None:
    assert isinstance(why(Program("a.\n{ b }.\n:- b.\n"), None, index=1), Explanation)
