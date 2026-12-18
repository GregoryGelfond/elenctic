"""Why an atom holds or not in an answer set of a program, and what a query comes to over them."""

from collections.abc import Callable
from pathlib import Path
from typing import override

import pytest

from elenctic.determination import NoAssumptions, Range, These, Truncation
from elenctic.explanation import Aggregate, Contradiction, Explanation, Outranked
from elenctic.inquiry import AskExit, WhyExit, ask, why
from elenctic.literals import Assumption, Function, Literal, Number, Symbol
from elenctic.patterns import Pattern
from elenctic.program import Fault, Locus, Program
from elenctic.query import All, Answer, Answered, AnswerMode, Any, Not, Query, Unreached, Warrant
from elenctic.report import Internal
from elenctic.search import Interrupt, Limits
from elenctic.terms import Variable
from elenctic.verdicts import Ended

CHAIN = "edge(a,b). edge(b,c). reach(a). reach(Y) :- reach(X), edge(X,Y).\n"


def test_why_explains_an_atom_in_the_first_answer_set() -> None:
    explained = why(Program(CHAIN, "chain.lp"), Literal.parse("reach(c)"), index=1)
    assert isinstance(explained, Explanation)
    assert explained.counterexample.index == 1
    assert explained.roots
    assert WhyExit.of(explained) is WhyExit.EXPLAINED


@pytest.mark.parametrize(
    ("body", "value"),
    [
        ("0 <= #sum {2147483647; 1}", 2**31 - 1),
        ("0 <= #sum+ {2147483647; 1; -5}", 2**31 - 1),
        ("#sum {-2147483647; -2} < 0", -(2**31)),
        ("#sum {2147483647; 1} = 2147483647", 2**31 - 1),
        ("#sum {2147483647; 2; -3} = 2147483646", 2**31 - 2),
        ("#sum {2147483647; 1} > (-2147483647-1)", 2**31 - 1),
        ("#sum {2147483647; 1} < a", 2**31 - 1),
        ("#sum {1} < a", 1),
        ("#inf < #sum {1} < #sup", 1),
        ("V = #sum {2147483647; 1}", -(2**31)),
        ("#sum {2147483647,a; 2147483647,b; 2,c} = V", 0),
        ("V = #sum {2147483647; 1}, V < 0", -(2**31)),
        ("V = #sum {2147483647; 1}, V = Y", -(2**31)),
        ("V = #sum {2147483647,a; 2147483647,b; 2,c}, V = #count {1:a}", 0),
        ("V = Y, Y = #count {1:a}, V = #sum {2147483647,a; 2147483647,b; 2,c}", 0),
        ("V = #sum+ {2147483647; 2}", -(2**31) + 1),
        ("V = #sum {-2147483647; -2}", 2**31 - 1),
        ("V = 2147483647, V = #sum {2147483647; 1}", 2**31 - 1),
    ],
)
def test_why_gives_the_sum_that_satisfies_the_guard(body: str, value: int) -> None:
    explained = why(Program(f"p :- {body}."), Literal("p"), index=1)
    assert isinstance(explained, Explanation)
    assert Literal("p") in explained.counterexample.answer_set.atoms
    (node,) = [n for n in explained.nodes if "#sum" in n.atom]
    assert node.holds
    assert isinstance(node.reason, Aggregate)
    assert node.reason.value == value


@pytest.mark.parametrize(
    "guard",
    [
        "0 = {}",
        "{} = 0",
        "V = 0, V = {}",
        "d(V), {} = V",
        "V = {}, V = Y, d(Y)",
        "V = {}, 0 <= V <= 1",
        "V = #count {{1:a}}, V = {}",
        "V = {}, d(V), Z > 0, Z = #count {{1:c}}",
    ],
)
def test_a_sum_compared_with_its_wrapped_value_blocks_the_rule(guard: str) -> None:
    total = "#sum {2147483647,a:not b; 2147483647,b:not b; 2,c:not b}"
    program = Program(f"c. d(0). b :- not c. p :- {guard.format(total)}.")
    explained = why(program, Literal("p"), index=1)
    assert isinstance(explained, Explanation)
    assert Literal("p") not in explained.counterexample.answer_set.atoms
    (block,) = [n for n in explained.nodes if "#sum" in n.atom]
    assert not block.holds
    assert isinstance(block.reason, Aggregate)
    assert block.reason.value == 2**31 - 1


@pytest.mark.parametrize("guard", ["not V =", "V !="])
def test_a_sum_does_not_bind_a_variable_in_a_negation_or_an_inequality(guard: str) -> None:
    total = "#sum {2147483647,a; 2147483647,b; 2,c}"
    program = Program(f"p :- {guard} {total}, V = #count {{1:a}}.")
    explained = why(program, Literal("p"), index=1)
    assert isinstance(explained, Explanation)
    (node,) = [n for n in explained.nodes if "#sum" in n.atom]
    assert isinstance(node.reason, Aggregate)
    assert node.reason.value == 2**31 - 1


@pytest.mark.parametrize(
    ("body", "expected", "guard"),
    [
        ("V = {} >= 1", 2**31 - 1, ">= 1, assigns V = 0"),
        ("1 <= {} = X", 2**31 - 1, ">= 1, assigns X = 0"),
        ("V = {} = 2147483647", 2**31 - 1, "= 2147483647, assigns V = 0"),
        ("2147483647 = {} = V", 2**31 - 1, "= 2147483647, assigns V = 0"),
        ("V = {} = W", 0, "= 0, = 0"),
        ("V = {} < a", 2**31 - 1, "< a, assigns V = 0"),
        ("V = {} <= 2147483647, V = 2147483647", 2**31 - 1, "= 2147483647, <= 2147483647"),
        ("1 <= {} <= 2147483647", 2**31 - 1, ">= 1, <= 2147483647"),
        ("V = #sum {{-2147483647; -2}} < 0", -(2**31), "< 0, assigns V = 2147483647"),
        ("V = #sum {{9; 1}} > 1", 10, "= 10, > 1"),
        ("V = #sum {{2147483647}} >= 1", 2**31 - 1, "= 2147483647, >= 1"),
        ("V = #sum {{-2147483647; -1}} < 0", -(2**31), "= -2147483648, < 0"),
    ],
)
def test_a_sum_with_two_guards_distinguishes_the_comparison_from_the_assignment(
    body: str, expected: int, guard: str
) -> None:
    total = "#sum {2147483647,a; 2147483647,b; 2,c}"
    program = Program(f"p :- {body.format(total)}.")
    explained = why(program, Literal("p"), index=1)
    assert isinstance(explained, Explanation)
    root, node = explained.nodes
    assert root.holds
    assert node.holds
    assert isinstance(node.reason, Aggregate)
    assert (node.reason.value, node.reason.guard) == (expected, guard)


def test_a_failed_sum_assignment_reports_the_value_it_would_bind() -> None:
    program = Program("c. b :- not c. p(V) :- V = #sum {2147483647; 1:not b}.")
    explained = why(program, Literal.parse("p(2147483647)"), index=1)
    assert isinstance(explained, Explanation)
    (block,) = [n for n in explained.nodes if isinstance(n.reason, Aggregate)]
    assert not block.holds
    assert isinstance(block.reason, Aggregate)
    assert block.reason.value == -(2**31)


def test_why_reports_the_guard_that_compares_a_sum_its_other_guard_assigned() -> None:
    program = Program("c. b :- not c. p(V) :- V = #sum {2147483647:not b; 1:not b} = V.")
    explained = why(program, Literal.parse("p(0)"), index=1)
    assert isinstance(explained, Explanation)
    (block,) = [n for n in explained.nodes if isinstance(n.reason, Aggregate)]
    assert not block.holds
    assert isinstance(block.reason, Aggregate)
    assert (block.reason.value, block.reason.guard) == (
        2**31 - 1,
        "= 0, assigns V = -2147483648",
    )


def test_why_binds_two_variables_of_a_sum_outside_the_integer_range() -> None:
    atom = Literal.parse("p(-2147483648,-2147483648)")
    explained = why(Program("p(V,W) :- V = #sum {2147483647; 1} = W."), atom, index=1)
    assert isinstance(explained, Explanation)
    (node,) = [n for n in explained.nodes if isinstance(n.reason, Aggregate)]
    assert node.holds
    assert isinstance(node.reason, Aggregate)
    assert (node.reason.value, node.reason.guard) == (-(2**31), "= -2147483648, = -2147483648")


def test_a_negated_equality_does_not_assign_the_sum() -> None:
    program = Program("p :- not #sum {2147483647; 1} = (-2147483647-1).")
    explained = why(program, Literal("p"), index=1)
    assert isinstance(explained, Explanation)
    root, total = explained.nodes
    assert root.holds
    assert not total.holds
    assert isinstance(total.reason, Aggregate)
    assert total.reason.value == 2**31 - 1


def test_why_explains_the_answer_set_asked_for_by_its_index() -> None:
    explained = why(Program("{ a; b }.", "t.lp"), Literal("a"), index=3)
    assert isinstance(explained, Explanation)
    assert (explained.counterexample.index, explained.counterexample.read) == (3, None)


def test_why_counts_the_optima_under_optimal() -> None:
    program = Program("1 { a; b; c } 1. #minimize { 1 : a; 1 : b; 2 : c }.", "t.lp")
    outranked = why(program, Literal("c"), index=2, over=Range.OPTIMAL)
    assert isinstance(outranked, Outranked)
    counterexample = outranked.explanation.counterexample
    assert (counterexample.index, counterexample.read) == (2, 2)
    assert Literal("c") not in counterexample.answer_set.atoms


def test_why_past_the_last_answer_set_is_a_fault_naming_how_many_there_are() -> None:
    refused = why(Program("{ a }.", "t.lp"), Literal("a"), index=3)
    assert isinstance(refused, Fault)
    assert refused.locus is Locus.REQUEST
    assert refused.diagnostics[0].message == "there is no answer set 3: the search read 2"
    assert WhyExit.of(refused) is WhyExit.FAULT


def test_a_fault_in_a_parameter_of_why_or_ask_is_placed_at_the_parameter() -> None:
    program = Program("{ p(1) }.", "t.lp")
    past = why(program, Literal("p", (Number(1),)), index=3)
    unbound = why(program, Pattern("p", (Variable("X"),)), values=(Number(2),))
    optimal = ask(program, All((Literal("p", (Number(1),)),)), over=Range.OPTIMAL)
    found = [
        each.diagnostics[0].span.source
        if isinstance(each, Fault) and each.diagnostics[0].span
        else None
        for each in (past, unbound, optimal)
    ]
    assert found == ["index", "values", "over"]
    assert isinstance(past, Fault)
    assert [child.message for child in past.diagnostics[0].children] == [
        "`index` counts from 1 to 2"
    ]


def test_why_without_answer_sets_gives_the_refutation() -> None:
    blamed = why(Program("a. :- a.", "t.lp"), Literal("a"))
    assert isinstance(blamed, Contradiction)
    assert blamed.refutation == NoAssumptions()
    clash = frozenset({Assumption(Literal("a")), Assumption(Literal("a"), holds=False)})
    refuted = why(Program("{ a }.", "t.lp"), Literal("a"), scenario=clash)
    assert isinstance(refuted, These)
    assert WhyExit.of(refuted) is WhyExit.FAULT


def test_why_on_a_search_that_stops_short_has_ended() -> None:
    ended = why(
        Program("{ a; b }.", "t.lp"), Literal("a"), index=3, limits=Limits(max_answer_sets=1)
    )
    assert ended == Ended(Truncation.MAX_ANSWER_SETS)
    assert WhyExit.of(ended) is WhyExit.ENDED


def test_why_on_a_program_that_does_not_ground_is_a_fault() -> None:
    refused = why(Program("p(X) :- q.", "t.lp"), Literal("p"))
    assert isinstance(refused, Fault)
    assert WhyExit.of(Internal("ValueError", "x")) is WhyExit.INTERNAL_ERROR


def test_why_refuses_an_include_outside_the_root(tmp_path: Path) -> None:
    (tmp_path / "in").mkdir()
    (tmp_path / "out.lp").write_text("a.\n")
    path = tmp_path / "in" / "p.lp"
    path.write_text('#include "../out.lp".\n')
    refused = why(Program.read(path), Literal("a"))
    assert isinstance(refused, Fault)


def test_why_takes_the_solver_a_contract_names() -> None:
    late = Path(__file__).parent.parent / "docs" / "examples" / "late.lp"
    explained = why(Program.read(late), Literal("late"), index=1)
    assert isinstance(explained, Explanation)
    assert explained.counterexample.answer_set.assignment


def test_ask_answers_a_query_over_every_answer_set() -> None:
    answered = ask(Program("{ a; b }.", "t.lp"), All((Literal("a"),)))
    assert isinstance(answered, Answered)
    assert answered.answer is Answer.UNKNOWN
    assert AskExit.of(answered) is AskExit.ANSWERED


def test_ask_answers_no_whatever_the_answer_is() -> None:
    answered = ask(Program("-b.", "t.lp"), All((Literal("b"),)))
    assert isinstance(answered, Answered)
    assert (answered.answer, AskExit.of(answered)) == (Answer.NO, AskExit.ANSWERED)


def test_ask_without_answer_sets_and_on_a_cut_search_does_not_answer() -> None:
    refuted = ask(Program("a. :- a.", "t.lp"), All((Literal("a"),)))
    assert refuted == NoAssumptions()
    assert AskExit.of(refuted) is AskExit.FAULT
    both = All((Literal("a"), Literal("b")))
    ended = ask(Program("{ a; b }.", "t.lp"), both, limits=Limits(max_answer_sets=1))
    assert AskExit.of(ended) is AskExit.ENDED
    assert AskExit.of(Internal("ValueError", "x")) is AskExit.INTERNAL_ERROR


def test_a_brave_answer_found_before_the_search_was_cut_exits_as_cut() -> None:
    pattern = Pattern("p", (Variable("X"),))
    program = Program("p(1). { p(2) }.", "t.lp")
    found = ask(program, pattern, mode=AnswerMode.BRAVE, limits=Limits(max_answer_sets=1))
    assert isinstance(found, Answered)
    assert (found.cut, AskExit.of(found)) == (Truncation.MAX_ANSWER_SETS, AskExit.ENDED)


def test_why_without_an_answer_set_warrants_the_answer_of_a_query() -> None:
    found = why(Program("{ a }. b.", "t.lp"), All((Literal("b"),)))
    assert isinstance(found, Warrant)
    assert (found.answer, [each.answer for each in found.witnesses]) == (Answer.YES, [Answer.YES])
    assert (found.refutation, found.mode, found.over, found.read) == (
        NoAssumptions(),
        AnswerMode.DEFAULT,
        Range.ALL,
        None,
    )
    assert WhyExit.of(found) is WhyExit.EXPLAINED


def test_why_warrants_the_answer_its_mode_gives() -> None:
    found = why(Program("{ a }. -b.", "t.lp"), All((Literal("b"),)), mode=AnswerMode.BRAVE)
    assert isinstance(found, Warrant)
    assert (found.answer, found.witnesses, found.refutation, found.mode) == (
        Answer.NONE_HOLDS,
        (),
        NoAssumptions(),
        AnswerMode.BRAVE,
    )


def test_why_warrants_one_binding_of_a_query_with_variables() -> None:
    reach = All((Pattern("r", (Variable("X"),)), Not(Pattern("c", (Variable("X"),)))))
    program = Program("r(a). r(b). { c(b) }. c(c).", "t.lp")
    found = why(program, reach, values=(Function("a"),))
    assert isinstance(found, Warrant)
    assert found.query == All((Literal("r", (Function("a"),)), Not(Literal("c", (Function("a"),)))))
    assert found.answer is Answer.YES


@pytest.mark.parametrize(
    ("query", "values", "message"),
    [
        (
            Pattern("p", (Variable("X"),)),
            (),
            "a query with variables is warranted one binding at a time",
        ),
        (Pattern("p", (Variable("X"),)), (Number(2),), "the query has no binding to X = 2"),
        (
            Pattern("p", (Variable("X"),)),
            (Number(1), Number(2)),
            "expected a value for each of X, found 2",
        ),
        (
            Pattern("q", (Variable("X"), Variable("Y"))),
            (Number(1),),
            "expected a value for each of X, Y, found 1",
        ),
        (
            All((Literal("p", (Number(1),)),)),
            (Number(1),),
            "a query without variables has no binding to warrant",
        ),
    ],
)
def test_why_refuses_a_binding_the_query_does_not_have(
    query: Pattern | All, values: tuple[Symbol, ...], message: str
) -> None:
    refused = why(Program("p(1). q(1,2).", "t.lp"), query, values=values)
    assert isinstance(refused, Fault)
    assert (refused.locus, refused.diagnostics[0].message) == (Locus.REQUEST, message)
    assert WhyExit.of(refused) is WhyExit.FAULT


def test_why_of_a_binding_a_cut_brave_search_did_not_read_says_it_was_cut() -> None:
    program, p = Program("{ p(1..3) }.", "t.lp"), Pattern("p", (Variable("X"),))
    brave, cut = AnswerMode.BRAVE, Limits(max_answer_sets=2)
    found = why(program, p, values=(Number(2),), mode=brave, limits=cut)
    assert isinstance(found, Warrant)
    assert found.answer is Answer.YES
    unread = why(program, p, values=(Number(3),), mode=brave, limits=cut)
    assert unread == Ended(Truncation.MAX_ANSWER_SETS)
    assert WhyExit.of(unread) is WhyExit.ENDED


def test_why_explains_an_answer_set_only_of_one_ground_literal() -> None:
    untyped: Callable[..., object] = why
    with pytest.raises(TypeError, match="one ground literal"):
        untyped(Program("a.", "t.lp"), All((Literal("a"),)), index=1)


def test_why_warrants_over_the_optima_by_the_search_that_read_them_all() -> None:
    program = Program("1 { a; b; c } 1. #minimize { 1 : a; 1 : b; 2 : c }.", "t.lp")
    found = why(program, All((Not(Literal("c")),)), over=Range.OPTIMAL)
    assert isinstance(found, Warrant)
    assert (found.answer, found.refutation, found.over, found.read) == (
        Answer.YES,
        None,
        Range.OPTIMAL,
        2,
    )


def test_why_names_the_witness_a_cut_search_did_not_reach() -> None:
    program = Program("{ a; -a } = 1.", "t.lp")
    found = why(program, All((Literal("a"),)), limits=Limits(max_answer_sets=1))
    assert isinstance(found, Warrant)
    assert found.answer is Answer.UNKNOWN
    assert len(found.witnesses) == 1
    assert [type(each) for each in found.unreached] == [Unreached]
    assert found.unreached[0].answer is not found.witnesses[0].answer


def test_why_of_a_query_without_answer_sets_or_cut_short_gives_no_warrant() -> None:
    blamed = why(Program("a. :- a.", "t.lp"), All((Literal("a"),)))
    assert isinstance(blamed, Contradiction)
    assert blamed.refutation == NoAssumptions()
    both = All((Literal("a"), Literal("b")))
    ended = why(Program("{ a; b }.", "t.lp"), both, limits=Limits(max_answer_sets=1))
    assert ended == Ended(Truncation.MAX_ANSWER_SETS)


class _FirstCheckOnly(Interrupt):
    """An interrupt pulled at its first check only, as a deadline that cuts only the first probe."""

    def __init__(self) -> None:
        super().__init__()
        self.checks = 0

    @property
    @override
    def pulled(self) -> bool:
        self.checks += 1
        return self.checks == 1


@pytest.mark.parametrize("mode", AnswerMode)
def test_why_of_a_literal_whose_only_truth_a_cut_probe_left_unsettled_ends(
    mode: AnswerMode,
) -> None:
    found = why(
        Program("p. {q}.", "t.lp"), All((Literal("p"),)), mode=mode, interrupt=_FirstCheckOnly()
    )
    assert found == Ended(Truncation.INTERRUPTED)


_CLINGCON_OBJECTIVE = (
    "% @elenctic solver clingcon\n&dom { 0..3 } = x.\n{ big }.\n"
    "&sum { x } >= 2 :- big.\n&sum { x } <= 1 :- not big.\n&minimize { x }.\n"
)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "#theory t { c { }; &k/0 : c, any }.\n{ big }. &k { 1 }.\n",
            "clingo ignores theory atoms",
        ),
        (_CLINGCON_OBJECTIVE, "theory objective is not seen by the cost"),
    ],
)
@pytest.mark.parametrize("mode", AnswerMode)
def test_a_theory_the_solver_cannot_read_answer_sets_by_is_refused_as_a_contract_is(
    text: str, message: str, mode: AnswerMode
) -> None:
    program = Program(text, "t.lp")
    query = All((Literal("big"),))
    for found in (ask(program, query, mode=mode), why(program, query, mode=mode)):
        assert isinstance(found, Fault)
        assert found.locus is Locus.REQUEST
        assert [each.message for each in found.diagnostics] == [message]


def test_a_clingcon_program_without_a_theory_objective_is_asked() -> None:
    program = Program("% @elenctic solver clingcon\n&dom { 0..3 } = x.\n{ big }.\n", "t.lp")
    found = ask(program, All((Literal("big"),)))
    assert isinstance(found, Answered)
    assert found.answer is Answer.UNKNOWN


HIDING = Program("{ a }. b.\n#show a/0.\n", "t.lp")


@pytest.mark.parametrize("mode", AnswerMode)
def test_ask_and_why_note_a_literal_the_program_derives_and_does_not_show(mode: AnswerMode) -> None:
    hidden = "reads `b/0`, which the program can derive and does not `#show`"
    query = All((Literal("b"),))
    asked = ask(HIDING, query, mode=mode)
    warranted = why(HIDING, query, mode=mode)
    assert isinstance(asked, Answered)
    assert isinstance(warranted, Warrant)
    assert asked.answer is warranted.answer
    assert [each.message for each in asked.lints] == [hidden]
    assert [each.message for each in warranted.lints] == [hidden]


@pytest.mark.parametrize(
    ("program", "query"),
    [
        (HIDING, All((Not(Literal("a")),))),
        (Program("a. #show b : a."), All((Literal("a"),))),
        (Program("a. #show b."), All((Literal("a"),))),
    ],
)
def test_ask_notes_nothing_of_a_literal_the_program_shows(program: Program, query: All) -> None:
    asked = ask(program, query)
    assert isinstance(asked, Answered)
    assert asked.lints == ()


X_ = Variable("X")


@pytest.mark.parametrize(
    ("query", "message"),
    [
        (
            All((Not(Pattern("p", (X_,))),)),
            "variable `X` occurs only under `not`, so no part binds it",
        ),
        (
            Any((Pattern("p", (X_,)), Pattern("q", (X_,)))),
            "a disjunction with variables has no bindings to give",
        ),
        (
            Pattern("p", (Variable("_"),)),
            "`p(_)` has an anonymous variable, which no binding can name",
        ),
    ],
)
def test_ask_and_why_refuse_a_query_with_neither_an_answer_nor_bindings_as_a_fault(
    query: Query, message: str
) -> None:
    program = Program("p(1). q(2).", "t.lp")
    for found in (ask(program, query), why(program, query)):
        assert isinstance(found, Fault)
        assert (found.locus, found.diagnostics[0].message) == (Locus.REQUEST, message)
