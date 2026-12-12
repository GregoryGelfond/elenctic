"""Disjunctive heads, told apart from choices: a disjunct holds or another does, nothing chosen."""

from clingo import Number

from elenctic.contract import Solver
from elenctic.determination import Consistent
from elenctic.evidence_view import explanation_lines
from elenctic.explanation import Chosen, Counterexample, Disjunct, NotChosen
from elenctic.glyphs import Glyphs
from elenctic.json_view import encode
from elenctic.legend import EVIDENCE, Mark, cited, label, mark, words
from elenctic.literals import Assumption, Literal
from elenctic.paint import Color, Piece, Role
from elenctic.presentation import Style
from elenctic.program import Program
from elenctic.session import Session, session
from test_session import why


def _text(program: str, roots: list[Literal]) -> str:
    opening = session(Program(program, "t.lp"), Solver.CLINGO)
    assert isinstance(opening, Session)
    found = opening.solve()
    assert isinstance(found, Consistent)
    explanation = opening.explain(roots, Counterexample(found.evidence.first, 1, None))
    style = Style(Color.OFF, Glyphs.PLAIN)
    return "\n".join(explanation_lines(explanation, style, spans=False, own="t.lp"))


def test_a_disjunct_that_holds_is_a_disjunct_not_a_choice() -> None:
    by = why("q. a ; b :- q.", [Literal("a")], frozenset({Assumption(Literal("a"))}))
    reason = by["1/a"].reason
    assert isinstance(reason, Disjunct)
    assert (reason.instance, reason.held) == ("a; … :- q.", 1)
    assert by["1/a"].children == ("1/q",)


def test_a_disjunct_that_does_not_hold_is_a_disjunct_another_holds_in_place_of() -> None:
    by = why("q. a ; b :- q.", [Literal("b")], frozenset({Assumption(Literal("a"))}))
    node = by["1/not b#r2"]
    assert isinstance(node.reason, Disjunct)
    assert (node.holds, node.reason.held, node.children) == (False, 1, ())


def test_a_disjunct_counts_every_disjunct_that_holds() -> None:
    by = why("a ; b. a :- b. b :- a.", [Literal("a")])
    reason = by["1/a"].reason
    assert isinstance(reason, Disjunct)
    assert reason.held == 2


def test_a_conditional_disjunction_is_a_disjunction() -> None:
    scenario = frozenset({Assumption(Literal("p", (Number(2),)))})
    by = why(
        "q(1..2). p(X) : q(X).", [Literal("p", (Number(1),)), Literal("p", (Number(2),))], scenario
    )
    assert isinstance(by["1/p(2)"].reason, Disjunct)
    assert isinstance(by["1/not p(1)#r2(1)"].reason, Disjunct)


def test_a_choice_is_still_chosen_on_either_side() -> None:
    by = why("{ a ; b } = 1.", [Literal("a"), Literal("b")], frozenset({Assumption(Literal("a"))}))
    assert isinstance(by["1/a"].reason, Chosen)
    assert isinstance(by["1/not b#r1"].reason, NotChosen)


def test_a_disjunct_is_worded_as_one_and_never_as_chosen() -> None:
    text = _text("q. a ; b :- q. :- b.", [Literal("a"), Literal("b")])
    lines = [" ".join(line.split()) for line in text.splitlines()]
    assert "a; … :- q. disjunct, line 1 (1 holds)" in lines
    assert "└── b; … :- q. line 1: another disjunct holds (1 holds)" in lines
    assert "chosen" not in text


def test_two_disjuncts_that_hold_are_counted_in_the_plural() -> None:
    assert "disjunct, line 1 (2 hold)" in _text("a ; b. a :- b. b :- a.", [Literal("a")])


def test_a_disjunct_has_a_mark_of_its_own() -> None:
    by = why("a ; b.", [Literal("a"), Literal("b")], frozenset({Assumption(Literal("a"))}))
    assert {mark(by["1/a"]), mark(by["1/not b#r1"])} == {Mark.DISJUNCT}


def test_a_disjunct_is_a_kind_of_its_own_in_json() -> None:
    by = why("a ; b.", [Literal("a")], frozenset({Assumption(Literal("a"))}))
    encoded = encode(by["1/a"].reason)
    assert isinstance(encoded, dict)
    assert (encoded["kind"], encoded["held"], encoded["instance"]) == ("disjunct", 1, "a; ….")
    assert "chosen" not in encoded


def test_a_disjunct_is_painted_as_a_choice_is_on_either_side() -> None:
    by = why("a ; b.", [Literal("a"), Literal("b")], frozenset({Assumption(Literal("a"))}))
    held, other = by["1/a"], by["1/not b#r1"]
    assert label(held) == (Piece("a; ….", Role.EMPHASIS),)
    assert label(other) == (Piece("b; …."),)
    assert Piece("another disjunct holds", Role.WARNING) in words(other, "t.lp")


def test_a_disjunct_cites_its_rule() -> None:
    by = why("a ; b.", [Literal("a")], frozenset({Assumption(Literal("a"))}))
    reason = by["1/a"].reason
    assert isinstance(reason, Disjunct)
    assert cited(reason) == (reason.rule, "")


def test_a_disjunct_has_the_fork_glyph_and_no_other_mark_shares_it() -> None:
    assert EVIDENCE[Mark.DISJUNCT].nerd == "\uf126"
    assert len({glyph.nerd for glyph in EVIDENCE.values()}) == len(EVIDENCE)
