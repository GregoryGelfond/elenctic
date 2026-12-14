"""`Session.expand`: the `not` literals of the rule instance an atom holds by, explained."""

from typing import Final

import pytest

from elenctic.contract import Solver
from elenctic.determination import Consistent
from elenctic.evidence_view import explanation_lines
from elenctic.explanation import (
    Contradiction,
    Counterexample,
    Derived,
    Explanation,
    Node,
    NoRule,
    RuledOut,
)
from elenctic.glyphs import Glyphs
from elenctic.inquiry import why
from elenctic.literals import Literal
from elenctic.paint import Color
from elenctic.presentation import Style
from elenctic.program import Program
from elenctic.session import Session, session

GUARDED: Final = "q. s :- t. r :- s. p :- q, not r."
"""`p` holds by `q` and the absence of `r`, whose one rule rests on `s`, which nothing derives."""
LOOP: Final = "p :- not r. r :- not p. :- r."
"""`p` holds by the absence of `r`, and `r` is absent by the presence of `p`."""
TWICE: Final = "q. p :- not not q."
NESTED: Final = "q. t :- not q. p :- q, not t. w :- p, not v."
"""`w` holds by `p` and the absence of `v`; `p` by `q` and the absence of `t`."""


def _opened(text: str) -> tuple[Session, Counterexample]:
    opened = session(Program(text, "t.lp"), Solver.CLINGO)
    assert isinstance(opened, Session)
    found = opened.solve()
    assert isinstance(found, Consistent)
    return opened, Counterexample(found.evidence.first, 1, None)


def _explained(text: str, root: str) -> tuple[Session, Explanation]:
    opened, at = _opened(text)
    return opened, opened.explain([Literal.parse(root)], at)


def _node(explanation: Explanation, handle: str) -> Node:
    return next(node for node in explanation.nodes if node.handle == handle)


def test_a_condition_is_listed_and_not_explained_until_it_is_expanded() -> None:
    _, explanation = _explained(GUARDED, "p")
    node = _node(explanation, "1/p")
    assert isinstance(node.reason, Derived)
    assert node.reason.conditions == ("not r",)
    assert node.children == ("1/q",)
    assert explanation.expanded == frozenset()


def test_expanding_an_atom_explains_the_absence_of_each_literal_its_rule_negates() -> None:
    opened, explanation = _explained(GUARDED, "p")
    expanded = opened.expand(explanation, "1/p")
    assert _node(expanded, "1/p").children == ("1/q", "1/not r")
    assert isinstance(_node(expanded, "1/not r").reason, NoRule)
    assert expanded.expanded == {"1/p"}
    assert expanded.roots == explanation.roots


def test_what_an_explanation_expanded_cannot_be_changed() -> None:
    opened, explanation = _explained(GUARDED, "p")
    expanded = opened.expand(explanation, "1/p")
    assert type(expanded.expanded) is frozenset


def test_expanding_keeps_what_the_explanation_held_and_its_depth() -> None:
    opened, at = _opened(GUARDED)
    explanation = opened.explain([Literal("p")], at, max_depth=1)
    expanded = opened.expand(explanation, "1/p")
    assert expanded.max_depth == 1
    assert {node.handle for node in explanation.nodes} <= {node.handle for node in expanded.nodes}
    assert not expanded.complete


def test_expanding_twice_is_expanding_once() -> None:
    opened, explanation = _explained(GUARDED, "p")
    once = opened.expand(explanation, "1/p")
    assert opened.expand(once, "1/p") == once


def test_a_double_negation_is_explained_as_the_presence_it_needs() -> None:
    opened, explanation = _explained(TWICE, "p")
    expanded = opened.expand(explanation, "1/p")
    assert _node(expanded, "1/p").children == ("1/q",)
    assert _node(expanded, "1/q").holds


def test_a_presence_resting_on_an_absence_that_rests_on_it_is_drawn_once() -> None:
    opened, explanation = _explained(LOOP, "p")
    expanded = opened.expand(explanation, "1/p")
    drawn = "\n".join(
        explanation_lines(expanded, Style(Color.OFF, Glyphs.PLAIN), spans=False, own="t.lp")
    )
    assert drawn.count("p :- not r.") == 1
    assert "shown above [1/p]" in drawn


@pytest.mark.parametrize("handle", ["1/q", "1/not r", "1/nothing"])
def test_only_an_atom_derived_by_a_rule_instance_expands(handle: str) -> None:
    opened, explanation = _explained(GUARDED, "p")
    expanded = opened.expand(explanation, "1/p")
    with pytest.raises(ValueError, match="only an atom a rule instance derives expands"):
        opened.expand(expanded, handle)


def test_an_expanded_handle_names_a_node_of_the_explanation() -> None:
    _, explanation = _explained(GUARDED, "p")
    with pytest.raises(ValueError, match="an expanded handle names a node"):
        Explanation(
            explanation.counterexample,
            explanation.roots,
            explanation.nodes,
            explanation.minimality,
            explanation.max_depth,
            explanation.complete,
            frozenset({"1/nothing"}),
        )


def test_expanding_again_keeps_what_was_expanded_before() -> None:
    opened, explanation = _explained(NESTED, "w")
    once = opened.expand(explanation, "1/w")
    twice = opened.expand(once, "1/p")
    assert _node(twice, "1/w").children == ("1/p", "1/not v")
    assert _node(twice, "1/p").children == ("1/q", "1/not t")
    assert twice.expanded == {"1/w", "1/p"}


def test_a_handle_the_explanation_does_not_reach_is_not_expanded() -> None:
    opened, at = _opened(NESTED)
    explanation = opened.explain([Literal.parse("w")], at, expanded=frozenset({"1/nothing"}))
    assert explanation.expanded == frozenset()


def test_expanding_explains_only_the_atoms_a_rule_negates_not_the_comparisons() -> None:
    opened, explanation = _explained("n(2). r. p(X) :- n(X), X > 1, not s(X).", "p(2)")
    expanded = opened.expand(explanation, "1/p(2)")
    assert _node(expanded, "1/p(2)").children == ("1/n(2)", "1/not s(2)")


def test_a_blame_witness_step_explains_its_conditions_when_expanded() -> None:
    found = why(Program("q :- not z.\n:- q.\n"), None, index=1, expanded=frozenset({"1/q"}))
    assert isinstance(found, Contradiction)
    (blamed,) = found.constraints
    assert blamed.explanation is not None
    assert _node(blamed.explanation, "1/q").children == ("1/not z",)
    assert blamed.explanation.expanded == {"1/q"}


def test_a_ruled_out_witness_step_explains_its_conditions_when_expanded() -> None:
    text = "{ a }.\nq :- not z.\n:- a, q.\n"
    found = why(Program(text), Literal("a"), index=1, expanded=frozenset({"1/q"}))
    assert isinstance(found, RuledOut)
    (blamed,) = found.constraints
    assert blamed.explanation is not None
    assert _node(blamed.explanation, "1/q").children == ("1/not z",)
