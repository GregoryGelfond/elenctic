"""How a session reads an objective: what clingo counts once, and the sense each level has."""

from elenctic.contract import Solver
from elenctic.explanation import Outranked, Paid, Sense
from elenctic.literals import Literal
from elenctic.program import Program
from elenctic.session import Session, session

EITHER = "1 { p; q } 1."
"""A choice of one of two atoms: a statement over `q` is what the optimum has and `p` lacks."""


def opened(text: str) -> Session:
    made = session(Program(text, "t.lp"), Solver.CLINGO)
    assert isinstance(made, Session), made
    return made


def ranked(text: str, *wanted: str) -> Outranked:
    found = opened(text).outrank(frozenset(Literal(name) for name in wanted))
    assert isinstance(found, Outranked), found
    return found


def texts(payments: tuple[Paid, ...]) -> list[str]:
    return [paid.rule.text for paid in payments]


def paid_by(text: str) -> Paid:
    """Take the one instance a program pays differently when `p` is wanted, whichever side pays."""
    found = ranked(f"{EITHER} {text}", "p")
    (only,) = (*found.assuming_only, *found.optimum_only)
    return only


# What clingo counts once.


def test_a_tuple_two_minimize_statements_share_is_paid_once() -> None:
    found = ranked("{ p }. #minimize { 1@1,x : p }. #minimize { 1@1,x : p }.", "p")
    assert found.assuming == (1,)
    assert texts(found.assuming_only) == ["1@1,x : p"]


def test_a_tuple_one_minimize_statement_repeats_is_paid_once() -> None:
    found = ranked("{ p }. #minimize { 1@1,x : p; 1@1,x : p }.", "p")
    assert found.assuming == (1,)
    assert len(found.assuming_only) == 1


def test_a_tuple_two_weak_constraints_share_is_paid_once() -> None:
    found = ranked("{ p }. :~ p. [1@1,x] :~ p. [1@1,x]", "p")
    assert found.assuming == (1,)
    assert texts(found.assuming_only) == [":~ p. [1@1,x]"]


def test_a_tuple_a_minimize_and_a_weak_constraint_share_is_paid_once() -> None:
    found = ranked("{ p }. #minimize { 1@1,x : p }. :~ p. [1@1,x]", "p")
    assert found.assuming == (1,)
    assert texts(found.assuming_only) == ["1@1,x : p"]


def test_a_tuple_two_maximize_statements_share_is_paid_once() -> None:
    found = ranked(f"{EITHER} #maximize {{ 1@1,x : q }}. #maximize {{ 1@1,x : q }}.", "p")
    assert found.optimum == (-1,)
    assert len(found.optimum_only) == 1


def test_a_tuple_a_maximize_and_a_negated_minimize_share_is_paid_once() -> None:
    found = ranked(f"{EITHER} #maximize {{ 1@1,x : q }}. #minimize {{ -1@1,x : q }}.", "p")
    assert found.optimum == (-1,)
    assert len(found.optimum_only) == 1


def test_a_tuple_with_no_terms_two_statements_share_is_paid_once() -> None:
    found = ranked("{ p }. #minimize { 1@1 : p }. :~ p. [1@1]", "p")
    assert found.assuming == (1,)
    assert len(found.assuming_only) == 1


def test_the_instances_of_one_rule_that_make_a_tuple_are_paid_once() -> None:
    found = ranked("{ p }. q(1..3). :~ p, q(X). [1@1,k]", "p")
    assert found.assuming == (1,)
    (only,) = found.assuming_only
    assert str(only.substitution) == "{X=1}"


def test_the_first_statement_written_is_the_one_a_shared_tuple_cites() -> None:
    found = ranked("{ p }.\n:~ p. [1@1,x]\n#minimize { 1@1,x : p }.", "p")
    (only,) = found.assuming_only
    assert (only.rule.span.start.line, only.rule.text) == (2, ":~ p. [1@1,x]")


def test_two_weights_for_one_priority_and_terms_are_each_paid() -> None:
    found = ranked("{ p }. #minimize { 1@1,x : p; 2@1,x : p }.", "p")
    assert found.assuming == (3,)
    assert [paid.weight for paid in found.assuming_only] == [1, 2]


def test_two_priorities_for_one_weight_and_terms_are_each_paid() -> None:
    found = ranked("{ p }. #minimize { 1@1,x : p; 1@2,x : p }.", "p")
    assert found.assuming == (1, 1)
    assert [paid.priority for paid in found.assuming_only] == [2, 1]


def test_two_terms_for_one_weight_and_priority_are_each_paid() -> None:
    found = ranked("{ p }. #minimize { 1@1,x : p; 1@1,y : p }.", "p")
    assert found.assuming == (2,)
    assert len(found.assuming_only) == 2


def test_a_tuple_both_sides_pay_through_different_statements_is_listed_for_neither() -> None:
    text = "1 { a; b } 1. :~ a. [1@1,t] :~ b. [1@1,t] :~ b. [2@1,u]"
    found = ranked(text, "b")
    assert (found.optimum, found.assuming) == ((1,), (3,))
    assert found.optimum_only == ()
    assert texts(found.assuming_only) == [":~ b. [2@1,u]"]


# What was written: #maximize.


def test_a_maximize_element_is_paid_with_the_weight_clingo_minimizes() -> None:
    only = paid_by("#maximize { 3@1 : q }.")
    assert (only.maximized, only.weight) == (True, -3)


def test_a_maximize_element_of_a_negative_weight_is_paid_with_a_positive_one() -> None:
    only = paid_by("#maximize { -3@1 : p }.")
    assert (only.maximized, only.weight) == (True, 3)


def test_a_maximize_whose_weight_is_an_expression_is_maximized() -> None:
    assert paid_by("#maximize { 1+2@1 : q }.").maximized


def test_a_maximize_whose_weight_is_a_variable_is_maximized() -> None:
    assert paid_by("n(3). #maximize { N@1 : q, n(N) }.").maximized


def test_each_element_of_a_maximize_is_maximized() -> None:
    found = ranked(f"{EITHER} #maximize {{ 1@1,a : q; 2@1,b : q }}.", "p")
    assert [paid.maximized for paid in found.optimum_only] == [True, True]


def test_a_maximize_written_over_two_lines_is_maximized() -> None:
    assert paid_by("#maximize {\n  3@1 : q\n}.").maximized


def test_a_minimize_is_not_maximized() -> None:
    assert not paid_by("#minimize { 3@1 : p }.").maximized


def test_a_weak_constraint_is_not_maximized() -> None:
    assert not paid_by(":~ p. [3@1]").maximized


def test_a_minimize_of_a_negative_weight_is_not_maximized() -> None:
    only = paid_by("#minimize { -3@1 : q }.")
    assert (only.maximized, only.weight) == (False, -3)


def test_a_minimize_of_a_doubly_negated_weight_is_not_maximized() -> None:
    assert not paid_by("#minimize { --3@1 : p }.").maximized


def test_a_minimize_of_a_negated_expression_is_not_maximized() -> None:
    assert not paid_by("#minimize { -(1+2)@1 : q }.").maximized


def test_a_weak_constraint_of_a_doubly_negated_weight_is_not_maximized() -> None:
    assert not paid_by(":~ p. [--3@1]").maximized


def test_a_tuple_a_minimize_and_a_maximize_share_is_cited_as_the_first_of_them_is_written() -> None:
    found = ranked(f"{EITHER}\n#minimize {{ -1@1,x : q }}.\n#maximize {{ 1@1,x : q }}.", "p")
    (only,) = found.optimum_only
    assert (only.maximized, only.rule.span.start.line) == (False, 2)


# The sense of each level.


def senses(text: str) -> tuple[Sense, ...]:
    return ranked(text, "p").senses


def test_a_level_of_minimize_statements_is_minimized() -> None:
    assert senses("{ p }. #minimize { 1@1 : p }. :~ p. [1@1,x]") == (Sense.MINIMIZE,)


def test_a_level_of_maximize_statements_is_maximized() -> None:
    text = f"{EITHER} #maximize {{ 1@1 : q }}. #maximize {{ 2@1,x : q }}."
    assert senses(text) == (Sense.MAXIMIZE,)


def test_a_level_of_both_is_mixed() -> None:
    text = f"{EITHER} #maximize {{ 1@1 : q }}. #minimize {{ 2@1 : p }}."
    assert senses(text) == (Sense.MIXED,)


def test_each_level_has_its_own_sense_highest_priority_first() -> None:
    text = f"{EITHER} #maximize {{ 1@3 : q }}. #minimize {{ 1@2 : p }}. #maximize {{ 1@1 : q }}."
    assert senses(text) == (Sense.MAXIMIZE, Sense.MINIMIZE, Sense.MAXIMIZE)


def test_a_level_is_not_mixed_by_a_statement_that_grounds_away() -> None:
    text = f"{EITHER} #maximize {{ 1@1 : q }}. #minimize {{ 1@1 : r }}."
    assert senses(text) == (Sense.MAXIMIZE,)


def test_a_level_whose_priority_is_a_variable_has_the_sense_of_its_instances() -> None:
    text = f"{EITHER} l(1..2). #maximize {{ 1@L : q, l(L) }}."
    assert senses(text) == (Sense.MAXIMIZE, Sense.MAXIMIZE)


def test_a_level_is_not_mixed_by_a_weight_that_is_not_a_number() -> None:
    text = f"{EITHER} #maximize {{ 1@1 : q }}. #minimize {{ a@1 : p }}."
    assert senses(text) == (Sense.MAXIMIZE,)


def test_the_sense_at_a_priority_is_the_sense_of_its_level() -> None:
    found = ranked(f"{EITHER} #maximize {{ 1@1 : q }}. #minimize {{ 1@2 : p }}.", "p")
    assert (found.sense_at(1), found.sense_at(2)) == (Sense.MAXIMIZE, Sense.MINIMIZE)


def test_a_priority_the_objective_lacks_is_minimized() -> None:
    found = ranked(f"{EITHER} #maximize {{ 1@1 : q }}.", "p")
    assert found.sense_at(7) is Sense.MINIMIZE
