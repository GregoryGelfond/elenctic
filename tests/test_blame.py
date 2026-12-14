import pytest
from clingo import Function, Number, String, Symbol

from elenctic.check import check
from elenctic.clauses import Guard
from elenctic.determination import NoAssumptions, Range, These
from elenctic.evidence_view import why_lines
from elenctic.explanation import Bounds, Contradiction, Fact
from elenctic.glyphs import Glyphs
from elenctic.inquiry import Index, WhyExit, why
from elenctic.legend import needs
from elenctic.literals import Assumption, Literal
from elenctic.paint import Color
from elenctic.presentation import Style
from elenctic.program import Fault, Locus, Program
from elenctic.session import Session, evidenced, limits_of, session
from elenctic.verdicts import Report


def blamed(text: str, scenario: frozenset[Assumption] = frozenset()) -> Contradiction:
    found = why(Program(text), None, index=1, scenario=scenario)
    assert isinstance(found, Contradiction)
    return found


def test_a_constraint_that_fires_is_blamed_with_its_text_and_why_its_body_holds() -> None:
    found = blamed("p.\nq :- p.\n:- q.\n")
    assert found.refutation == NoAssumptions()
    assert found.minimal
    (each,) = found.constraints
    assert (each.rule.text, each.rule.span.start.line, each.bounds) == (":- q.", 3, None)
    assert each.explanation is not None
    assert each.explanation.counterexample.index == 1
    nodes = {node.atom: node for node in each.explanation.nodes}
    assert [nodes[r.split("/", 1)[1]].atom for r in each.explanation.roots] == ["q"]
    assert isinstance(nodes["p"].reason, Fact)


def test_a_blamed_instance_that_fires_in_no_answer_set_has_no_explanation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unshrunk(
        _self: Session,
        _scenario: object,
        _kept: frozenset[Assumption],
        every: frozenset[Assumption],
        *_: object,
    ) -> tuple[frozenset[Assumption], bool]:
        return every, False

    monkeypatch.setattr(Session, "_shrink", unshrunk)
    found = blamed("a.\n{ c }.\nd :- c.\n:- a.\n:- d, not c.\n")
    assert {each.rule.text: each.explanation is None for each in found.constraints} == {
        ":- a.": False,
        ":- d, not c.": True,
    }


def test_an_interval_in_a_conditional_literal_stays_as_written_in_the_instance() -> None:
    (each,) = blamed("p(1..2).\nq(1).\n:- q(1) : p(1..2).\n").constraints
    assert each.instance == "#false :- q(1): p((1..2))."


def test_a_blamed_instance_carries_the_binding_of_its_variables() -> None:
    (each,) = blamed("p(1..3).\n:- p(X), X > 2.\n").constraints
    assert str(each.substitution) == "{X=3}"
    assert "p(3)" in each.instance


def test_a_choice_with_no_candidates_is_blamed_with_its_bounds() -> None:
    text = "task(1;2).\nok(1,a).\n1 { at(T,X) : ok(T,X) } 1 :- task(T).\n"
    (each,) = blamed(text).constraints
    assert str(each.substitution) == "{T=2}"
    assert each.bounds == Bounds(1, 1, 0, 0)
    assert each.explanation is not None
    assert [node.atom for node in each.explanation.nodes] == ["task(2)"]


def test_a_choice_with_fewer_candidates_than_its_lower_bound_says_how_many() -> None:
    (each,) = blamed("c(1).\n2 { a(X) : c(X) } 3.\n").constraints
    assert each.bounds is not None
    assert (each.bounds.lower, each.bounds.upper, each.bounds.candidates) == (2, 3, 1)
    assert needs(each.bounds).startswith("needs 2..3, only 1 candidate")


def test_a_choice_whose_candidates_are_ruled_out_is_blamed_with_the_constraints() -> None:
    found = blamed("c(1;2).\n1 { a(X) : c(X) } 1.\n:- a(X).\n")
    lines = sorted(each.rule.span.start.line for each in found.constraints)
    assert lines == [2, 3, 3]
    (choice,) = [each for each in found.constraints if each.bounds is not None]
    assert choice.bounds == Bounds(1, 1, 2, 0)
    assert needs(choice.bounds) == "needs 1..1, 0 of 2 candidates hold"


def test_a_choice_needs_the_greater_of_two_lower_bounds() -> None:
    (each,) = blamed("2 <= { a } >= 1.\na.\n").constraints
    assert each.bounds is not None
    assert needs(each.bounds).startswith("needs 2.., only 1 candidate")


def test_a_choice_allows_the_lesser_of_two_upper_bounds() -> None:
    (each,) = blamed("2 >= { a; b; c } <= 3.\na.\nb.\nc.\n").constraints
    assert each.bounds is not None
    assert each.bounds.upper == 2


def test_a_choice_bound_that_is_no_number_is_shown_as_written() -> None:
    (each,) = blamed("z <= { a }.\n").constraints
    assert each.bounds == Bounds(Function("z"), None, 1, 0)
    assert needs(each.bounds) == "needs z.., 0 of 1 candidate hold"


def test_a_choice_whose_upper_bound_is_exceeded_says_how_many_hold() -> None:
    (each,) = blamed("c(1;2;3).\n{ a(X) : c(X) } 1.\na(1).\na(2).\n").constraints
    assert each.bounds == Bounds(None, 1, 3, 2)
    assert needs(each.bounds) == "needs ..1, 2 of 3 candidates hold"


def test_a_choice_counts_a_doubly_negated_element_apart_from_its_atom() -> None:
    found = blamed("2 { a; not not a }.\n:- a.\n")
    assert sorted(each.rule.span.start.line for each in found.constraints) == [1, 2]
    (choice,) = [each for each in found.constraints if each.bounds is not None]
    assert choice.bounds is not None
    assert choice.bounds.candidates == 2


def test_a_choice_counts_an_atom_written_twice_once() -> None:
    (each,) = blamed("2 { p; p }.\n").constraints
    assert each.bounds is not None
    assert (each.bounds.lower, each.bounds.candidates) == (2, 1)


def test_a_choice_element_that_cannot_hold_is_still_a_candidate() -> None:
    (each,) = blamed("2 { not a }.\na.\n").constraints
    assert each.bounds is not None
    assert (each.bounds.candidates, each.bounds.held) == (1, 0)


def test_a_comparison_in_a_choice_is_counted_and_leaves_other_blame_alone() -> None:
    assert [each.rule.text for each in blamed("0 { 1 = 1 }.\np.\n:- p.\n").constraints] == [":- p."]
    (each,) = blamed("2 { 1 = 1 }.\n").constraints
    assert each.bounds is not None
    assert (each.bounds.candidates, each.bounds.held) == (1, 1)
    (each,) = blamed("3 { 1 = 1; 2 = 2 }.\n").constraints
    assert each.bounds is not None
    assert (each.bounds.candidates, each.bounds.held) == (2, 2)


def test_a_choice_bounded_by_equality_is_bounded_on_both_sides() -> None:
    (each,) = blamed("{ a; b } = 1.\na.\nb.\n").constraints
    assert each.bounds is not None
    assert (each.bounds.lower, each.bounds.upper) == (1, 1)


def test_each_piece_of_a_pooled_constraint_is_switched_apart() -> None:
    (each,) = blamed("p(2).\n:- p(1;2).\n").constraints
    assert each.instance == "#false :- p(2)."


def test_with_no_constraint_to_blame_the_refutation_is_given_as_it_is() -> None:
    assert why(Program("a :- not a.\n"), None, index=1) == NoAssumptions()


def test_assumptions_that_clash_with_the_rules_alone_blame_no_constraint() -> None:
    clash = frozenset({Assumption(Literal("a"), holds=False)})
    assert why(Program("a.\n"), None, index=1, scenario=clash) == These(clash)


def test_assumptions_blame_the_constraint_they_make_fire() -> None:
    assumed = frozenset({Assumption(Literal("a"))})
    found = blamed("{ a }.\n:- a.\n", assumed)
    assert found.refutation == These(assumed)
    assert [each.rule.text for each in found.constraints] == [":- a."]


def test_a_choice_bounded_by_inequality_is_not_switched() -> None:
    assert why(Program("{ a } != 1.\na.\n"), None, index=1) == NoAssumptions()


def test_a_warrant_for_a_program_without_answer_sets_blames_its_constraints() -> None:
    found = why(Program("p.\n:- p.\n"), Literal("p"))
    assert isinstance(found, Contradiction)


def test_every_answer_set_of_a_program_without_any_blames_its_constraints() -> None:
    assert isinstance(why(Program("p.\n:- p.\n"), None, index=Index.EVERY), Contradiction)


def test_why_exits_as_a_fault_when_constraints_are_blamed() -> None:
    assert WhyExit.of(blamed("p.\n:- p.\n")) is WhyExit.FAULT


def test_a_failed_expectation_of_an_answer_set_is_evidenced_by_the_constraints_blamed() -> None:
    program = Program("p.\n:- p.\n% @expect sat\n", "t.lp")
    report = check(program)
    assert isinstance(report, Report)
    found = evidenced(report, program, max_depth=3)
    assert isinstance(found, Report)
    (finding,) = found.findings
    assert isinstance(finding.evidence, Contradiction)


def test_only_a_switched_session_blames_on_itself() -> None:
    opened = session(Program("p.\n:- p.\n"))
    assert isinstance(opened, Session)
    with pytest.raises(ValueError, match="only a switched session"):
        opened.blamed(NoAssumptions(), frozenset(), 1)


def test_a_session_unable_to_switch_gives_the_refutation_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = session(Program("p.\n:- p.\n"))
    assert isinstance(opened, Session)
    monkeypatch.setattr(opened, "_switched", lambda: Fault(Locus.REQUEST, ()))
    assert opened.blame(NoAssumptions()) == NoAssumptions()


def test_limits_are_read_from_each_operator_of_a_guard() -> None:
    def term(left: int | None, right: int | None) -> Symbol:
        side = [
            Function("", [Number(v)]) if v is not None else Function("", []) for v in (left, right)
        ]
        return Function("", side)

    assert limits_of((Guard("<", left=True),), term(1, None)) == (2, None)
    assert limits_of((Guard("<", left=False),), term(None, 3)) == (None, 2)
    assert limits_of((Guard("<=", left=True), Guard("<=", left=False)), term(1, 3)) == (1, 3)
    assert limits_of((Guard(">", left=False),), term(None, 1)) == (2, None)
    assert limits_of((Guard(">=", left=False),), term(None, 1)) == (1, None)
    assert limits_of((Guard("=", left=False),), term(None, 4)) == (4, 4)
    named = Function("", [Function("", []), Function("", [String("x")])])
    assert limits_of((Guard("<=", left=False),), named) == (None, String("x"))


def test_the_text_view_states_the_bounds_and_the_body_that_holds() -> None:
    text = "task(1;2).\nok(1,a).\n1 { at(T,X) : ok(T,X) } 1 :- task(T).\n"
    style = Style(Color.OFF, Glyphs.PLAIN)
    lines = why_lines(
        "t.lp", "shown", blamed(text), style, lambda _: None, spans=False, over=Range.ALL
    )
    shown = "\n".join(lines)
    assert "blamed: these constraints together leave no answer set" in shown
    assert "needs 1..1, 0 candidates" in shown
    assert "task(2)" in shown


def test_a_head_that_derives_no_atom_is_not_switched() -> None:
    assert why(Program("a.\nb.\nnot a :- b.\n"), None, index=1) == NoAssumptions()


def test_a_choice_within_both_of_its_bounds_is_not_blamed() -> None:
    found = blamed("p.\n:- p.\n1 { a; b; c } 2.\na.\nb.\n")
    assert [each.rule.text for each in found.constraints] == [":- p."]


def test_each_blamed_instance_is_explained_in_an_answer_set_where_it_fires() -> None:
    found = blamed("{ a }.\n:- a.\n:- not a.\n")
    witnessed = {
        each.rule.text: Literal("a") in each.explanation.counterexample.answer_set.atoms
        for each in found.constraints
        if each.explanation is not None
    }
    assert witnessed == {":- a.": True, ":- not a.": False}


def test_the_witness_keeps_the_constraints_not_blamed() -> None:
    found = blamed("{ a }.\n{ c }.\n:- a.\n:- not a.\nd :- c.\n:- not d.\n")
    witnessed = [each.explanation for each in found.constraints if each.explanation is not None]
    assert witnessed
    assert all(Literal("d") in each.counterexample.answer_set.atoms for each in witnessed)


def test_a_choice_within_its_bounds_is_not_blamed_for_rules_that_leave_no_answer_set() -> None:
    assert why(Program("1 { a; b; c } 2.\na.\nb.\nq :- not q.\n"), None, index=1) == NoAssumptions()


def test_enough_candidates_too_few_of_which_hold_say_how_many_hold() -> None:
    assert needs(Bounds(2, 3, 2, 1)) == "needs 2..3, 1 of 2 candidates hold"


def test_a_negated_body_literal_of_a_blamed_constraint_is_explained_as_an_absence() -> None:
    (each,) = blamed("p.\n:- p, not q.\n").constraints
    assert each.explanation is not None
    absent = {node.atom: node.holds for node in each.explanation.nodes}
    assert absent == {"p": True, "q": False}
