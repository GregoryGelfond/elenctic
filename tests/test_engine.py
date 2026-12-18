import threading
from pathlib import Path
from typing import get_type_hints

import pytest
from clingo import Control, Function
from hypothesis import given, settings
from hypothesis import strategies as st

from elenctic import search
from elenctic.determination import (
    AnswerSet,
    AnswerSets,
    Assignment,
    Consequences,
    Consistent,
    Cost,
    Exhausted,
    Inconclusive,
    Inconsistent,
    Incumbent,
    Mode,
    NoAssumptions,
    NotThese,
    Optimum,
    Range,
    These,
    Truncation,
    WorldView,
    optimal_view,
    world_view,
)
from elenctic.engine import ground, solve
from elenctic.facts import Shown
from elenctic.literals import Assumption, Atoms, Literal, Scenario, Signature
from elenctic.program import Fault, Locus, Program
from elenctic.search import Interrupt, Limit, Limits, Request, Run, Seen, optimized

P, Q = Literal("p"), Literal("q")


def answer_sets(text: str, scenario: Scenario = frozenset()) -> set[frozenset[Literal]]:
    found = solve(Program(text), scenario)
    assert isinstance(found, Consistent), found
    assert found.conclusion is Exhausted.EXHAUSTED
    return {m.atoms for m in found.evidence.all}


def test_every_answer_set_is_found_and_none_twice() -> None:
    assert answer_sets("{p;q}.") == {
        frozenset(),
        frozenset({P}),
        frozenset({Q}),
        frozenset({P, Q}),
    }


def test_an_objective_does_not_narrow_the_answer_sets() -> None:
    assert len(answer_sets("{p}. #minimize { 1 : p }.")) == 2


def test_an_answer_set_carries_what_it_shows_apart_from_what_it_holds() -> None:
    found = solve(Program("p. q. #show p/0."))
    assert isinstance(found, Consistent)
    assert (found.evidence.first.atoms, found.evidence.first.shown) == (
        frozenset({P, Q}),
        frozenset({P}),
    )


def test_a_program_with_no_answer_set_is_inconsistent_with_nothing_to_blame() -> None:
    assert solve(Program("p. :- p.")) == Inconsistent(NoAssumptions())


def test_a_scenario_that_holds_restricts_the_answer_sets() -> None:
    assert answer_sets("{p;q}.", frozenset({Assumption(P)})) == {
        frozenset({P}),
        frozenset({P, Q}),
    }


def test_a_scenario_that_fails_restricts_the_answer_sets() -> None:
    assert answer_sets("{p;q}.", frozenset({Assumption(P, holds=False)})) == {
        frozenset(),
        frozenset({Q}),
    }


def test_an_unsatisfiable_scenario_is_refuted_by_the_assumptions_that_clash() -> None:
    clash = frozenset({Assumption(P), Assumption(Q)})
    found = solve(Program("{p;q}. :- p, q."), clash)
    assert isinstance(found, Inconsistent)
    assert found.refutation == These(clash)


def test_assuming_an_atom_no_rule_derives_is_refuted_by_it_alone() -> None:
    absent = Assumption(Literal("absent"))
    found = solve(Program("{p}."), frozenset({Assumption(P), absent}))
    assert found == Inconsistent(These(frozenset({absent})))


def test_assuming_such_an_atom_false_is_no_restriction() -> None:
    assert answer_sets("{p}.", frozenset({Assumption(Literal("absent"), holds=False)}))


def test_assuming_a_fact_false_is_refuted() -> None:
    fact_denied = Assumption(P, holds=False)
    found = solve(Program("p."), frozenset({fact_denied}))
    assert found == Inconsistent(These(frozenset({fact_denied})))


def test_a_strongly_negated_literal_can_be_assumed() -> None:
    computed = answer_sets("{-p}.", frozenset({Assumption(P.contrary)}))
    assert computed == {frozenset({P.contrary})}


def test_the_answer_set_limit_truncates_without_claiming_to_have_finished() -> None:
    found = solve(Program("{p(1..5)}."), limits=Limits(max_answer_sets=3))
    assert isinstance(found, Consistent)
    assert found.conclusion is Truncation.MAX_ANSWER_SETS
    assert len(found.evidence.all) == 3


def test_a_limit_equal_to_the_number_of_answer_sets_is_still_exhausted() -> None:
    found = solve(Program("{p;q}."), limits=Limits(max_answer_sets=4))
    assert isinstance(found, Consistent)
    assert (found.conclusion, len(found.evidence.all)) == (Exhausted.EXHAUSTED, 4)


def test_a_search_cut_by_the_time_limit_keeps_the_answer_sets_it_found() -> None:
    found = solve(Program("{p(1..40)}."), limits=Limits(max_seconds=0.2))
    assert isinstance(found, Consistent)
    assert found.conclusion is Truncation.MAX_SECONDS


def test_a_time_limit_spent_before_any_answer_set_is_inconclusive_not_inconsistent() -> None:
    assert solve(Program("{p;q}."), limits=Limits(max_seconds=0)) == Inconclusive(
        Truncation.MAX_SECONDS
    )


def test_a_time_limit_is_spent_at_the_very_moment_it_runs_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(search, "monotonic", lambda: 100.0)
    cut = Request(frozenset(), Limits(max_seconds=0)).cutter()
    assert cut() is Truncation.MAX_SECONDS


def test_an_interrupt_pulled_from_another_thread_ends_the_search() -> None:
    interrupt = Interrupt()
    threading.Timer(0.1, interrupt.pull).start()
    found = solve(Program("{p(1..40)}."), interrupt=interrupt)
    assert isinstance(found, Consistent)
    assert found.conclusion is Truncation.INTERRUPTED


def test_an_interrupt_already_pulled_stops_before_the_search() -> None:
    interrupt = Interrupt()
    interrupt.pull()
    assert solve(Program("p."), interrupt=interrupt) == Inconclusive(Truncation.INTERRUPTED)


def test_a_search_is_unbounded_unless_limited() -> None:
    assert Limits() == Limits(max_seconds=Limit.UNBOUNDED, max_answer_sets=Limit.UNBOUNDED)


def test_a_limit_is_not_negative() -> None:
    with pytest.raises(ValueError, match="negative"):
        Limits(max_seconds=-1)


def test_a_syntax_error_is_a_fault_of_the_program_placed_in_it() -> None:
    found = solve(Program("p(1.\nq.", source="a.lp"))
    assert isinstance(found, Fault)
    assert found.locus is Locus.PROGRAM
    assert str(found.diagnostics[0].span) == "a.lp:1:4-5"


def test_an_unsafe_rule_is_a_fault_of_the_program() -> None:
    found = solve(Program("p(X) :- q(Y).", source="a.lp"))
    assert isinstance(found, Fault)
    assert "unsafe" in found.diagnostics[0].message


def test_a_program_is_read_from_a_path_given_as_text_or_as_a_path(tmp_path: Path) -> None:
    (tmp_path / "main.lp").write_text("p.\n", encoding="utf-8")
    from_path = Program.read(tmp_path / "main.lp")
    assert Program.read(str(tmp_path / "main.lp")) == from_path
    assert from_path.path == tmp_path / "main.lp"
    assert from_path.source == str(tmp_path / "main.lp")


def test_a_theory_atom_with_no_theory_defined_is_said_to_have_none() -> None:
    fault = ground(Program("p.\n&sum { x } >= 1 :- p.\n", "t.lp"))
    assert isinstance(fault, Fault)
    (diagnostic,) = fault.diagnostics
    assert diagnostic.span is not None
    assert diagnostic.span.start.line == 2
    assert diagnostic.message == "theory atom `&sum/0` has no `#theory` definition"
    assert diagnostic.children[-1].message == (
        "define the theory, or declare `% @elenctic solver clingcon` for clingcon's"
    )


def test_a_program_read_from_a_file_resolves_its_includes_beside_it(tmp_path: Path) -> None:
    (tmp_path / "inc.lp").write_text("p.\n")
    (tmp_path / "main.lp").write_text('#include "inc.lp".\n')
    found = solve(Program.read(tmp_path / "main.lp"))
    assert isinstance(found, Consistent)
    assert found.evidence.first.atoms == {P}


def test_the_cautious_consequences_are_what_every_answer_set_shares() -> None:
    grounded = ground(Program("{q}. p."))
    assert not isinstance(grounded, Fault)
    assert grounded.consequences(Mode.CAUTIOUS) == Consistent(
        Consequences(Mode.CAUTIOUS, frozenset({P})), Exhausted.EXHAUSTED
    )
    assert grounded.consequences(Mode.BRAVE) == Consistent(
        Consequences(Mode.BRAVE, frozenset({P, Q})), Exhausted.EXHAUSTED
    )


def test_consequences_are_read_among_the_shown_atoms() -> None:
    grounded = ground(Program("{q}. p. #show p/0."))
    assert not isinstance(grounded, Fault)
    assert grounded.consequences(Mode.BRAVE) == Consistent(
        Consequences(Mode.BRAVE, frozenset({P})), Exhausted.EXHAUSTED
    )


def test_consequences_of_an_inconsistent_program_are_inconsistent() -> None:
    grounded = ground(Program("p. :- p."))
    assert not isinstance(grounded, Fault)
    assert grounded.consequences(Mode.CAUTIOUS) == Inconsistent(NoAssumptions())


def test_a_truncated_consequence_search_claims_nothing() -> None:
    grounded = ground(Program("{p(1..40)}."))
    assert not isinstance(grounded, Fault)
    assert grounded.consequences(Mode.BRAVE, limits=Limits(max_seconds=0)) == Inconclusive(
        Truncation.MAX_SECONDS
    )


def test_one_grounding_serves_many_scenarios() -> None:
    grounded = ground(Program("{p;q}."))
    assert not isinstance(grounded, Fault)
    with_p = grounded.solve(frozenset({Assumption(P)}))
    without_p = grounded.solve(frozenset({Assumption(P, holds=False)}))
    assert isinstance(with_p, Consistent)
    assert isinstance(without_p, Consistent)
    assert all(P in m.atoms for m in with_p.evidence.all)
    assert all(P not in m.atoms for m in without_p.evidence.all)


programs = st.lists(
    st.sampled_from(
        [
            "{a}.",
            "{b}.",
            "c :- a.",
            "d :- not a.",
            ":- a, b.",
            "e :- c, d.",
            "{f} :- b.",
            "-g :- a.",
        ]
    ),
    min_size=1,
    max_size=6,
).map(" ".join)


@settings(max_examples=40, deadline=None)
@given(programs, st.sampled_from(Mode))
def test_the_native_consequences_equal_those_derived_from_the_enumerated_answer_sets(
    text: str, mode: Mode
) -> None:
    grounded = ground(Program(text))
    assert not isinstance(grounded, Fault)
    enumerated = grounded.solve()
    native = grounded.consequences(mode)
    match enumerated:
        case Consistent(each, Exhausted.EXHAUSTED):
            view = world_view(Consistent(each, Exhausted.EXHAUSTED))
            assert not isinstance(view, Truncation)
            expected = view.cautious if mode is Mode.CAUTIOUS else view.brave
            assert native == Consistent(Consequences(mode, expected), Exhausted.EXHAUSTED)
        case Inconsistent():
            assert native == enumerated
        case _:
            pytest.fail("a small program must be decided")


def test_a_show_of_numbers_and_strings_selects_no_literal() -> None:
    found = solve(Program('{p}. q. #show 42 : p. #show "s" : p. #show q : p. #show q/0.'))
    assert isinstance(found, Consistent)
    assert {m.shown for m in found.evidence.all} == {frozenset({Literal("q")})}


def test_a_refutation_is_minimal_not_merely_sufficient() -> None:
    scenario = frozenset({Assumption(P), Assumption(Q), Assumption(Literal("r"))})
    found = solve(Program("{p;q;r}. :- p, q."), scenario)
    assert found == Inconsistent(These(frozenset({Assumption(P), Assumption(Q)})))


def test_assumptions_are_not_to_blame_when_the_program_has_no_answer_set_of_its_own() -> None:
    assert solve(Program("p. :- p."), frozenset({Assumption(Q)})) == Inconsistent(NotThese())


def test_a_refutation_cut_short_by_the_time_limit_is_not_called_minimal() -> None:
    grounded = ground(Program("{p;q;r}. :- p, q."))
    assert not isinstance(grounded, Fault)
    core = frozenset({Assumption(P), Assumption(Q), Assumption(Literal("r"))})
    cut = grounded.refute(core, Request(core, Limits(max_seconds=0)))
    assert cut == These(core, minimal=False)


def test_a_refutation_among_many_assumptions_is_the_few_that_clash() -> None:
    names = [f"a{i}" for i in range(12)]
    scenario = frozenset(Assumption(Literal(n)) for n in names)
    found = solve(Program("{" + ";".join(names) + "}. :- a3, a7, a10."), scenario)
    wanted = frozenset(Assumption(Literal(n)) for n in ("a3", "a7", "a10"))
    assert found == Inconsistent(These(wanted))


PIGEONS = "p(1..14). h(1..13). 1 { in(P,H) : h(H) } 1 :- p(P), y. :- in(P,H), in(Q,H), P < Q."


def test_a_refutation_whose_shrinking_the_time_limit_cuts_is_sufficient_and_says_so() -> None:
    program = f"{{x;y}}. :- x, y. {PIGEONS}"
    scenario = frozenset({Assumption(Literal("x")), Assumption(Literal("y"))})
    found = solve(Program(program), scenario, limits=Limits(max_seconds=0.3))
    assert found == Inconsistent(These(scenario, minimal=False))
    exact = solve(
        Program(program), frozenset({Assumption(Literal("y"))}), limits=Limits(max_seconds=0.3)
    )
    assert exact == Inconclusive(Truncation.MAX_SECONDS)


scenarios = st.frozensets(
    st.builds(
        Assumption,
        st.sampled_from([Literal(name) for name in "abcdef"]),
        st.booleans(),
    ),
    max_size=5,
)


@settings(max_examples=60, deadline=None)
@given(programs, scenarios)
def test_every_refutation_clashes_and_every_proper_part_of_it_is_satisfiable(
    text: str, scenario: frozenset[Assumption]
) -> None:
    grounded = ground(Program(text))
    assert not isinstance(grounded, Fault)
    found = grounded.solve(scenario)
    if not isinstance(found, Inconsistent) or not isinstance(found.refutation, These):
        return
    core = found.refutation.core
    assert core <= scenario
    assert found.refutation.minimal
    assert isinstance(grounded.solve(core), Inconsistent)
    assert all(isinstance(grounded.solve(core - {a}), Consistent) for a in core)


def test_the_optimum_is_the_cost_of_the_optimal_answer_sets_and_those_are_all_found() -> None:
    grounded = ground(Program("{p;q}. :- not p, not q. #minimize { 1,p : p; 1,q : q }."))
    assert not isinstance(grounded, Fault)
    found = grounded.optimize()
    assert isinstance(found, Consistent)
    assert found.conclusion is Exhausted.EXHAUSTED
    assert isinstance(found.evidence, Optimum)
    assert found.evidence.cost == (1,)
    assert {m.atoms for m in found.evidence.answer_sets.all} == {frozenset({P}), frozenset({Q})}


def test_a_maximized_level_is_reported_as_the_minimized_sum_clingo_reports() -> None:
    grounded = ground(Program("{p;q}. #maximize { 1,p : p; 1,q : q }."))
    assert not isinstance(grounded, Fault)
    found = grounded.optimize()
    assert isinstance(found, Consistent)
    assert isinstance(found.evidence, Optimum)
    assert found.evidence.cost == (-2,)


def test_levels_are_ordered_highest_priority_first() -> None:
    grounded = ground(Program("{p;q}. #minimize { 1@2 : p }. #minimize { 1@1 : q }."))
    assert not isinstance(grounded, Fault)
    found = grounded.optimize(frozenset({Assumption(Q)}))
    assert isinstance(found, Consistent)
    assert isinstance(found.evidence, Optimum)
    assert found.evidence.cost == (0, 1)


def test_with_no_objective_every_answer_set_is_optimal() -> None:
    grounded = ground(Program("{p;q}."))
    assert not isinstance(grounded, Fault)
    found = grounded.optimize()
    assert isinstance(found, Consistent)
    assert isinstance(found.evidence, Optimum)
    assert (found.evidence.cost, len(found.evidence.answer_sets.all)) == ((), 4)


def test_the_answer_set_limit_of_an_optimization_counts_optimal_answer_sets_only() -> None:
    grounded = ground(Program("{p;q}. :- not p, not q. #minimize { 1,p : p; 1,q : q }."))
    assert not isinstance(grounded, Fault)
    found = grounded.optimize(limits=Limits(max_answer_sets=1))
    assert isinstance(found, Consistent)
    assert found.conclusion is Truncation.MAX_ANSWER_SETS
    assert isinstance(found.evidence, Optimum)
    assert len(found.evidence.answer_sets.all) == 1


def test_an_optimization_of_an_inconsistent_program_is_inconsistent() -> None:
    grounded = ground(Program("p. :- p. #minimize { 1 : p }."))
    assert not isinstance(grounded, Fault)
    assert grounded.optimize() == Inconsistent(NoAssumptions())


def test_an_optimization_under_a_scenario_optimizes_among_the_answer_sets_it_admits() -> None:
    grounded = ground(Program("{p;q}. #minimize { 1@2 : p }. #minimize { 1@1 : q }."))
    assert not isinstance(grounded, Fault)
    found = grounded.optimize(frozenset({Assumption(P)}))
    assert isinstance(found, Consistent)
    assert isinstance(found.evidence, Optimum)
    assert found.evidence.cost == (1, 0)


def test_an_interrupted_optimization_is_inconclusive() -> None:
    grounded = ground(Program("{p}. #minimize { 1 : p }."))
    assert not isinstance(grounded, Fault)
    stop = Interrupt()
    stop.pull()
    assert grounded.optimize(interrupt=stop) == Inconclusive(Truncation.INTERRUPTED)


def test_the_unproven_best_so_far_is_an_incumbent_and_closes_no_optimal_view() -> None:
    found = Consistent(Incumbent(AnswerSet(frozenset(), frozenset())), Truncation.MAX_SECONDS)
    assert optimal_view(found) is Truncation.MAX_SECONDS
    with pytest.raises(ValueError, match="proven"):
        optimal_view(
            Consistent(Incumbent(AnswerSet(frozenset(), frozenset())), Exhausted.EXHAUSTED)
        )


KNAPSACK = "{ a; b }. :- a, b. #maximize { 3,a : a; 2,b : b }.\n"


def test_the_exhausted_optimum_closes_a_view_of_the_optimal_answer_sets() -> None:
    grounded = ground(Program(KNAPSACK))
    assert not isinstance(grounded, Fault)
    found = grounded.optimize()
    assert isinstance(found, Consistent)
    view = optimal_view(found)
    assert view == WorldView(frozenset({frozenset({Literal("a")})}), Range.OPTIMAL)


def test_no_answer_set_proven_optimal_leaves_the_last_one_as_the_incumbent() -> None:
    first, middle, last = (_seen(atom, proven=False) for atom in "pqr")
    assert optimized([first, middle, last]) == Incumbent(last.answer_set)
    proven = _seen("r", proven=True)
    assert optimized([first, proven]) == Optimum(proven.cost, AnswerSets(proven.answer_set))


def _seen(atom: str, *, proven: bool) -> Seen:
    symbol = Function(atom)
    return Seen((symbol,), (symbol,), frozenset(), (), proven=proven)


IMPROVING = "{ p(1..6) }. #maximize { 1,X : p(X) }.\n"


def clingo_reports(text: str) -> int:
    control = Control(["0", "--opt-mode=optN", "--warn=none"])
    control.add("base", [], text)
    control.ground([("base", [])])
    reported: list[int] = []
    control.solve(on_model=lambda _: reported.append(1))
    return len(reported)


def test_only_the_answer_sets_an_optimization_keeps_are_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built: list[Atoms] = []

    def counting(atoms: Atoms, shown: Atoms, *, assignment: Assignment, cost: Cost) -> AnswerSet:
        built.append(atoms)
        return AnswerSet(atoms, shown, assignment=assignment, cost=cost)

    monkeypatch.setattr(search, "AnswerSet", counting)
    grounded = ground(Program(IMPROVING))
    assert not isinstance(grounded, Fault)
    found = grounded.optimize()
    assert isinstance(found, Consistent)
    assert isinstance(found.evidence, Optimum)
    kept = len(found.evidence.answer_sets.all)
    assert clingo_reports(IMPROVING) > kept
    assert len(built) == kept


def test_a_show_of_a_term_names_the_signature_when_the_show_has_no_body() -> None:
    grounded = ground(Program("{ -p; q; r(1) }. #show -p. #show s. #show r(1).\n"))
    assert not isinstance(grounded, Fault)
    shown = grounded.facts.shown
    assert shown.signatures == {
        Signature("p", 0, positive=False),
        Signature("s", 0),
        Signature("r", 1),
    }


objectives = st.sampled_from(
    [
        "#minimize { 1,a : a; 2,b : b }.",
        "#maximize { 2,a : a; 1,b : b; 1,f : f }.",
        "#minimize { 1@2,a : a }. #maximize { 1@1,b : b; 1,c : c }.",
        ":~ c. [3@1]",
    ]
)


def cost_of(text: str, atoms: frozenset[Literal]) -> tuple[int, ...]:
    """Cost clingo reports for the one answer set that is exactly `atoms`."""
    control = Control(["--opt-mode=opt", "--warn=none"])
    control.add("base", [], text)
    control.ground([("base", [])])
    held = {Literal.of(atom.symbol) for atom in control.symbolic_atoms} & atoms
    fixed = [(atom.symbol, Literal.of(atom.symbol) in held) for atom in control.symbolic_atoms]
    costs: list[tuple[int, ...]] = []
    control.solve(assumptions=fixed, on_model=lambda m: costs.append(tuple(m.cost)))
    return costs[-1]


@settings(max_examples=60, deadline=None)
@given(programs, objectives, scenarios)
def test_the_optimum_is_the_least_cost_among_all_answer_sets_and_its_answer_sets_are_those_at_it(
    text: str, objective: str, scenario: frozenset[Assumption]
) -> None:
    grounded = ground(Program(f"{text} {objective}"))
    assert not isinstance(grounded, Fault)
    every = grounded.solve(scenario)
    best = grounded.optimize(scenario)
    if not isinstance(every, Consistent):
        assert best == every
        return
    assert isinstance(best, Consistent)
    assert isinstance(best.evidence, Optimum)
    costs = {m.atoms: cost_of(f"{text} {objective}", m.atoms) for m in every.evidence.all}
    least = min(costs.values())
    assert best.evidence.cost == least
    assert {m.atoms for m in best.evidence.answer_sets.all} == {
        atoms for atoms, cost in costs.items() if cost == least
    }


def test_a_run_is_refuted_only_when_it_exhausted_the_space_and_found_nothing() -> None:
    lone = _seen("p", proven=True)
    exhausted, cut = Exhausted.EXHAUSTED, Truncation.MAX_SECONDS
    assert Run((), exhausted, frozenset()).refuted
    assert not Run((lone,), exhausted, frozenset()).refuted
    assert not Run((), cut, frozenset()).refuted


@pytest.mark.parametrize("term", ["q", "q : p", "1", "f(q)", "-q"])
def test_a_term_show_leaves_every_signature_covered(term: str) -> None:
    program = Program(f"p. q. #show {term}.\n")
    found = solve(program)
    assert isinstance(found, Consistent)
    assert P in found.evidence.first.shown
    grounded = ground(program)
    assert not isinstance(grounded, Fault)
    assert grounded.facts.shown.covers(Signature("p", 0))


@pytest.mark.parametrize(
    ("directives", "covered"),
    [("#show q. #show p/0.", True), ("#show p/0. #show q : p.", False)],
)
def test_only_an_unconditional_term_adds_to_the_signatures_shown(
    directives: str, *, covered: bool
) -> None:
    grounded = ground(Program(f"p. q. {directives}\n"))
    assert not isinstance(grounded, Fault)
    assert grounded.facts.shown.covers(Signature("q", 0)) is covered


def test_shown_selections_combine_into_one_that_is_wild_if_any_is() -> None:
    wild = Shown(restricted=True, wild=True)
    plain = Shown(frozenset({Signature("q", 1)}), restricted=True)
    assert (wild | plain).wild
    assert (plain | wild).wild
    assert not (plain | plain).wild


def test_an_exhausted_search_that_found_nothing_without_a_refutation_is_refused() -> None:
    with pytest.raises(ValueError, match="is refuted"):
        search.decide(Run((), Exhausted.EXHAUSTED, frozenset()), None, search.answer_sets)


def test_what_a_search_asks_of_a_handle_is_what_a_real_handle_offers() -> None:
    asked = get_type_hints(search.drain)["handle"]
    with Control().solve(yield_=True, async_=True) as handle:
        assert isinstance(handle, asked)
    assert not isinstance(object(), asked)


def test_a_search_asks_of_a_handle_nothing_more_than_it_drives() -> None:
    class Driven:
        def resume(self) -> None: ...
        def wait(self, timeout: float, /) -> bool:
            return timeout >= 0

        def cancel(self) -> None: ...
        def model(self) -> None: ...
        def get(self) -> None: ...

    assert isinstance(Driven(), get_type_hints(search.drain)["handle"])
