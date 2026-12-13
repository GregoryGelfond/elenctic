"""Why the optima lack an atom, or hold it: the objective can be the reason."""

from pathlib import Path

import pytest

from elenctic.cli import main
from elenctic.contract import Solver
from elenctic.determination import Range, Truncation
from elenctic.explanation import Explanation, Outranked, RuledOut, Sense
from elenctic.human import render_ask, render_why
from elenctic.inquiry import WhyExit, why
from elenctic.legend import Question, sought
from elenctic.literals import Assumption, Literal, Symbol
from elenctic.patterns import Pattern
from elenctic.presentation import PLAIN
from elenctic.program import Fault, Locus, Program
from elenctic.query import All, Answer, Answered, AnswerMode, Not, Query, Warrant
from elenctic.search import Interrupt
from elenctic.session import Session, session
from elenctic.terms import Variable
from elenctic.verdicts import Ended

A, B, C = Literal("a"), Literal("b"), Literal("c")
RANKED = "1 { a; b } 1. #minimize { 1 : a; 2 : b }."
"""The optimum is `a`, which costs 1; `b` costs 2."""
TIED = "1 { a; b; c } 1. #minimize { 1 : a; 1 : b; 2 : c }."
"""Two optima, `a` and `b`; `c` costs more."""


def opened(text: str) -> Session:
    made = session(Program(text, "t.lp"), Solver.CLINGO)
    assert isinstance(made, Session), made
    return made


def over_the_optima(text: str, asked: Literal | Not, index: int = 1) -> object:
    return why(Program(text, "t.lp"), asked, index=index, over=Range.OPTIMAL)


def ranked(text: str, asked: Literal | Not, index: int = 1) -> Outranked:
    found = over_the_optima(text, asked, index)
    assert isinstance(found, Outranked), found
    return found


def explained(text: str, asked: Literal | Not, index: int = 1) -> Explanation:
    found = over_the_optima(text, asked, index)
    assert isinstance(found, Explanation), found
    return found


# Asking for what the optima lack.


def test_an_atom_only_a_worse_answer_set_has_is_outranked() -> None:
    found = ranked(RANKED, B)
    assert found.literals == {B}
    assert (found.optimum, found.assuming) == ((1,), (2,))
    assert WhyExit.of(found) is WhyExit.EXPLAINED


def test_an_outranked_atom_is_explained_as_absent_from_the_optimum() -> None:
    found = ranked(RANKED, B)
    assert found.explanation.counterexample.answer_set.atoms == {A}
    assert found.explanation.roots == ("1/not b",)


def test_an_atom_the_optimum_has_is_explained() -> None:
    assert explained(RANKED, A).roots == ("1/a",)


@pytest.mark.parametrize("atom", [A, B])
def test_an_atom_another_optimum_has_is_explained_where_it_is_absent(atom: Literal) -> None:
    assert explained(TIED, atom).roots in {(f"1/{atom}",), (f"1/not {atom}",)}


def test_an_atom_a_constraint_keeps_from_every_answer_set_is_ruled_out_not_outranked() -> None:
    found = over_the_optima(f"{RANKED} :- b.", B)
    assert isinstance(found, RuledOut), found
    assert [each.rule.text for each in found.constraints] == [":- b."]


def test_an_atom_the_program_never_mentions_is_explained_not_outranked() -> None:
    assert explained(RANKED, C).roots == ("1/not c",)


def test_a_program_without_an_objective_has_no_optima_to_ask_over() -> None:
    refused = over_the_optima("1 { a; b } 1.", B)
    assert isinstance(refused, Fault)
    assert refused.locus is Locus.REQUEST


def test_over_all_the_answer_sets_an_absent_atom_is_explained_not_outranked() -> None:
    found = why(Program(RANKED, "t.lp"), B, index=1)
    assert isinstance(found, Explanation)


def test_the_optimum_asked_for_is_the_one_the_ranking_explains() -> None:
    first, second = (ranked(TIED, C, index=at) for at in (1, 2))
    assert second.explanation.counterexample.index == 2
    assert (
        first.explanation.counterexample.answer_set != second.explanation.counterexample.answer_set
    )
    assert (second.optimum, second.assuming) == ((1,), (2,))


def test_the_weak_constraints_paid_differently_are_those_of_the_optimum_asked_for() -> None:
    for at in (1, 2):
        found = ranked(TIED, C, index=at)
        (held,) = found.explanation.counterexample.answer_set.atoms
        assert [p.rule.text for p in found.optimum_only] == [f"1 : {held}"]


def test_an_assumption_the_scenario_makes_is_kept_in_the_ranking() -> None:
    found = why(
        Program("{ a; b; c }. #minimize { 1 : a; 1 : b; 2 : c }.", "t.lp"),
        C,
        index=1,
        over=Range.OPTIMAL,
        scenario=frozenset({Assumption(A)}),
    )
    assert isinstance(found, Outranked)
    assert (found.optimum, found.assuming) == ((1,), (3,))


# Asking for what the optima have.


def test_a_negated_atom_every_optimum_has_is_outranked() -> None:
    found = ranked(RANKED, Not(A))
    assert found.literals == frozenset()
    assert found.lacking == {A}
    assert (found.optimum, found.assuming) == ((1,), (2,))


def test_a_negated_atom_is_explained_as_present_in_the_optimum() -> None:
    assert ranked(RANKED, Not(A)).explanation.roots == ("1/a",)


def test_a_negated_atom_the_optimum_lacks_is_explained() -> None:
    assert explained(RANKED, Not(B)).roots == ("1/not b",)


@pytest.mark.parametrize("atom", [A, B])
def test_a_negated_atom_another_optimum_lacks_is_explained_where_it_is_present(
    atom: Literal,
) -> None:
    assert explained(TIED, Not(atom)).roots in {(f"1/{atom}",), (f"1/not {atom}",)}


def test_a_negated_atom_every_answer_set_has_is_explained_not_outranked() -> None:
    assert explained("a. #minimize { 1 : a }.", Not(A)).roots == ("1/a",)


def test_a_negated_atom_over_all_the_answer_sets_is_explained_not_outranked() -> None:
    found = why(Program(RANKED, "t.lp"), Not(A), index=1)
    assert isinstance(found, Explanation)


def test_a_negation_of_a_pattern_is_not_an_atom_to_explain() -> None:
    asked = Not(Pattern("p", (Variable("X"),)))
    with pytest.raises(TypeError):
        why(Program("p(1).", "t.lp"), asked, index=1)


# The objective's sense and levels.


def test_a_maximized_atom_the_optimum_lacks_is_outranked_at_a_maximized_level() -> None:
    found = ranked("1 { a; b } 1. #maximize { 3 : a; 2 : b }.", B)
    assert found.senses == (Sense.MAXIMIZE,)
    assert (found.optimum, found.assuming) == ((-3,), (-2,))


def test_the_priority_an_atom_is_outranked_at_is_the_first_the_costs_differ_at() -> None:
    text = "1 { a; b } 1. #minimize { 1@2 : a; 1@2 : b }. #minimize { 1@1 : a; 4@1 : b }."
    found = ranked(text, B)
    assert found.priority == 1
    assert (found.optimum, found.assuming) == ((1, 1), (1, 4))


def test_levels_of_both_senses_are_mixed_where_they_share_a_priority() -> None:
    found = ranked("1 { a; b } 1. #maximize { 3 : a }. #minimize { 1 : b }.", B)
    assert found.senses == (Sense.MIXED,)


# What the ranking holds beside the atoms.


def test_a_session_ranks_atoms_wanted_and_atoms_lacking_together() -> None:
    found = opened("{ a; b; c }. #minimize { 1 : a; 1 : c }.").outrank(
        frozenset({A}), lacking=frozenset({B, C})
    )
    assert isinstance(found, Outranked)
    assert found.literals == {A}
    assert found.lacking == {B, C}
    assert found.explanation.roots == ("1/not a",)


def test_a_session_ranks_nothing_when_no_answer_set_lacks_the_atoms() -> None:
    assert opened("a. #minimize { 1 : a }.").outrank(frozenset(), lacking=frozenset({A})) is None


# What `elenctic why` writes.

MAXIMIZED = "1 { a; b } 1. #maximize { 3 : a; 2 : b }."
"""The optimum is `a`, which gains 3; `b` gains 2."""


def written(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    program: str,
    query: str,
) -> tuple[int, str]:
    """Run `elenctic why` of `query` in the first optimal answer set of a program."""
    monkeypatch.chdir(tmp_path)
    Path("t.lp").write_text(program, encoding="utf-8")
    code = main(
        ["why", "t.lp", query, "--answer-set", "1", "--over", "optimal", "--color", "never"]
    )
    return code, capsys.readouterr().out


def test_why_writes_how_the_objective_outranks_an_atom_the_optimum_lacks(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, out = written(capsys, monkeypatch, tmp_path, program=RANKED, query="b")
    assert code == 0
    assert out == (
        "why: b\n"
        " --> t.lp\n"
        "  |\n"
        "  outranked: the objective ranks it below the optimum\n"
        "  1 b is possible: some answer set has it, the objective aside\n"
        "  2 cost          priority 0\n"
        "    assuming b             2\n"
        "    optimum                1  first differs at priority 0\n"
        "  3 weak constraints paid differently:\n"
        " --> t.lp:1:34\n"
        "  |\n"
        "1 | 1 { a; b } 1. #minimize { 1 : a; 2 : b }.\n"
        "  |                                  ^^^^^ +2 at priority 0\n"
        " --> t.lp:1:27\n"
        "  |\n"
        "1 | 1 { a; b } 1. #minimize { 1 : a; 2 : b }.\n"
        "  |                           ^^^^^ -1 at priority 0\n"
        "  |\n"
        "  = optimal answer set 1 of 1: { a }\n"
        "  |\n"
        "  not b                             no rule fires (1 candidate)\n"
        "  └── 1 <= { b; … } <= 1.           line 1: not chosen (1 of 1..1 chosen)\n"
        "  |\n"
        "  = note: support is sound and of least depth\n"
        "\n"
    )


def test_why_writes_how_the_objective_outranks_a_negation_the_optimum_falsifies(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, out = written(capsys, monkeypatch, tmp_path, program=RANKED, query="not a")
    assert code == 0
    assert out.startswith("why: not a\n")
    assert "  1 not a is possible: some answer set has it, the objective aside\n" in out
    assert "    assuming not a             2\n" in out
    assert "  1 <= { a; … } <= 1.               chosen, line 1 (1 of 1..1 chosen)\n" in out


def test_why_writes_an_atom_the_optimum_has_without_a_ranking(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _, out = written(capsys, monkeypatch, tmp_path, program=RANKED, query="a")
    assert "outranked" not in out
    assert "  = optimal answer set 1 of 1: { a }\n" in out


def test_why_writes_the_costs_of_a_maximized_level_as_it_was_written(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, out = written(capsys, monkeypatch, tmp_path, program=MAXIMIZED, query="b")
    assert code == 0
    assert "    assuming b             2\n" in out
    assert "    optimum                3  first differs at priority 0\n" in out
    assert "-3 at priority 0" in out
    assert "+2 at priority 0" in out


def test_why_over_all_the_answer_sets_writes_an_absent_atom_without_a_ranking(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("t.lp").write_text(RANKED, encoding="utf-8")
    assert main(["why", "t.lp", "b", "--answer-set", "1"]) == 0
    assert "outranked" not in capsys.readouterr().out


# Asking why a query has the answer it has over the optima.


def warranted(
    text: str,
    asked: Query,
    *,
    mode: AnswerMode = AnswerMode.DEFAULT,
    values: tuple[Symbol, ...] = (),
) -> Warrant:
    found = why(Program(text, "t.lp"), asked, over=Range.OPTIMAL, mode=mode, values=values)
    assert isinstance(found, Warrant), found
    return found


def test_an_atom_the_optima_lack_is_warranted_with_the_ranking_that_outranks_it() -> None:
    found = warranted(RANKED, B).outranked
    assert isinstance(found, Outranked)
    assert found.literals == {B}
    assert (found.optimum, found.assuming) == ((1,), (2,))


def test_a_negation_the_optima_falsify_is_warranted_with_the_ranking_that_outranks_it() -> None:
    found = warranted(RANKED, Not(A)).outranked
    assert isinstance(found, Outranked)
    assert found.lacking == {A}


def test_an_atom_every_optimum_has_is_warranted_without_a_ranking() -> None:
    assert warranted(RANKED, A).outranked is None


def test_an_atom_some_optimum_has_is_warranted_without_a_ranking() -> None:
    assert warranted(TIED, B).outranked is None


def test_an_atom_no_answer_set_has_is_warranted_without_a_ranking() -> None:
    assert warranted(f"{RANKED} :- b.", B).outranked is None


def test_an_atom_is_ranked_by_the_answer_a_brave_reading_gives_it() -> None:
    found = warranted(RANKED, B, mode=AnswerMode.BRAVE)
    assert found.answer is Answer.NONE_HOLDS
    assert isinstance(found.outranked, Outranked)


def test_a_query_of_several_parts_is_warranted_without_a_ranking() -> None:
    assert warranted(RANKED, All((B, Not(A)))).outranked is None


def test_over_all_the_answer_sets_a_warrant_has_no_ranking() -> None:
    found = why(Program(RANKED, "t.lp"), B)
    assert isinstance(found, Warrant)
    assert found.outranked is None


def warrant_written(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    program: str,
    query: str,
) -> tuple[int, str]:
    """Run `elenctic why` of `query` over the optimal answer sets of a program."""
    monkeypatch.chdir(tmp_path)
    Path("t.lp").write_text(program, encoding="utf-8")
    code = main(["why", "t.lp", query, "--over", "optimal", "--color", "never"])
    return code, capsys.readouterr().out


def test_why_writes_how_the_objective_outranks_the_atom_it_warrants_the_optima_lack(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, out = warrant_written(capsys, monkeypatch, tmp_path, RANKED, "b")
    assert code == 0
    assert out == (
        "why: { b }\n"
        " --> t.lp\n"
        "  |\n"
        "  = answer: unknown\n"
        "  = neither b nor -b in optimal answer set 1 of 1: { a }\n"
        "  |\n"
        "  not b                             no rule fires (1 candidate)\n"
        "  └── 1 <= { b; … } <= 1.           line 1: not chosen (1 of 1..1 chosen)\n"
        "  not -b                            no rule instance can derive it\n"
        "  |\n"
        "  outranked: the objective ranks it below the optimum\n"
        "  1 b is possible: some answer set has it, the objective aside\n"
        "  2 cost          priority 0\n"
        "    assuming b             2\n"
        "    optimum                1  first differs at priority 0\n"
        "  3 weak constraints paid differently:\n"
        " --> t.lp:1:34\n"
        "  |\n"
        "1 | 1 { a; b } 1. #minimize { 1 : a; 2 : b }.\n"
        "  |                                  ^^^^^ +2 at priority 0\n"
        " --> t.lp:1:27\n"
        "  |\n"
        "1 | 1 { a; b } 1. #minimize { 1 : a; 2 : b }.\n"
        "  |                           ^^^^^ -1 at priority 0\n"
        "  |\n"
        "  = note: support is sound and of least depth\n"
        "  = note: one answer set shows both: nothing derives b or -b in it\n"
        "\n"
    )


def test_why_writes_how_the_objective_outranks_the_negation_it_warrants_the_optima_falsify(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _, out = warrant_written(capsys, monkeypatch, tmp_path, RANKED, "not a")
    assert "  = answer: no\n" in out
    assert "  1 not a is possible: some answer set has it, the objective aside\n" in out
    assert out.index("chosen, line 1") < out.index("outranked: the objective")


def test_why_writes_an_answer_the_optimum_gives_without_a_ranking(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _, out = warrant_written(capsys, monkeypatch, tmp_path, RANKED, "a")
    assert "outranked" not in out


def test_a_warrant_the_search_ends_before_ranking_has_ended() -> None:
    interrupt = Interrupt()
    made = session(Program(RANKED, "t.lp"), interrupt=interrupt)
    assert isinstance(made, Session)
    answered = made.answer(All((B,)), over=Range.OPTIMAL)
    assert isinstance(answered, Answered)
    interrupt.pull()
    assert made.warrant(answered) == Ended(Truncation.INTERRUPTED)


def test_what_an_objective_outranks_is_named_held_literals_first_then_the_lacking() -> None:
    found = opened(RANKED).outrank(frozenset({B}), lacking=frozenset({A, C}))
    assert isinstance(found, Outranked)
    assert sought(found) == "b, not a, not c"


def test_why_quotes_the_weak_constraints_from_the_text_when_its_file_is_not_on_disk() -> None:
    found = why(Program(RANKED, "nowhere.lp"), B, index=1, over=Range.OPTIMAL)
    assert isinstance(found, Outranked)
    written = render_why(
        "nowhere.lp", "b", found, PLAIN, spans=False, over=Range.OPTIMAL, text=RANKED
    ).stdout
    assert "^^^^^ +2 at priority 0" in written


def test_a_warrant_quotes_the_weak_constraints_from_the_text_when_its_file_is_not_on_disk() -> None:
    found = why(Program(RANKED, "nowhere.lp"), B, over=Range.OPTIMAL)
    assert isinstance(found, Warrant)
    written = render_ask(
        Question("nowhere.lp"), All(()), found, PLAIN, text=RANKED, spans=False
    ).stdout
    assert "^^^^^ +2 at priority 0" in written
