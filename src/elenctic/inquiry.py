"""Questions asked of one program: why an atom holds or not, and what a query comes to.

`why` explains an atom in one answer set, picked by its index, or, given none, shows what warrants
a query's answer; `ask` answers a query over every answer set. Each opens the program as `check`
does: contained under its root, and run by the solver its contract names, if it has one.
"""

from dataclasses import dataclass, replace
from enum import Enum, IntEnum
from pathlib import Path
from typing import TypedDict, Unpack, overload

from elenctic.determination import Range, Refutation
from elenctic.engine import containment
from elenctic.explanation import (
    Contradiction,
    Counterexample,
    Explanation,
    Explanations,
    Handle,
    Outranked,
    RuledOut,
)
from elenctic.gates import hidden_in, lacks_objective, theoretical
from elenctic.literals import Literal, Scenario, Symbol
from elenctic.program import Fault, Locus, Program
from elenctic.query import Answered, AnswerMode, Not, Query, Warrant, unanswerable
from elenctic.reader import read_solver
from elenctic.report import Internal
from elenctic.search import Interrupt, Limit, Limits
from elenctic.session import Session, session
from elenctic.spans import Span, failure
from elenctic.verdicts import Ended

type Why = (
    Explanation
    | Outranked
    | RuledOut
    | Explanations
    | Warrant
    | Contradiction
    | Refutation
    | Ended
    | Fault
)
"""What `why` comes to: the explanation, or the ranking that outranks what was asked, or the
constraints that rule it out, or those of every answer set, or the warrant, or why there is none:
the constraints to blame, if any are."""
type Ask = Answered | Refutation | Ended | Fault
"""What `ask` comes to: the answer, or why there is none."""


class WhyExit(IntEnum):
    """The status `elenctic why` exits with; the values are fixed."""

    EXPLAINED = 0
    """The atom was explained, or the answer warranted."""
    ENDED = 1
    """The search ended before it reached the answer set, or before it read them all."""
    FAULT = 2
    """The program, the query, the index or the binding was refused, or there is no answer set."""
    INTERNAL_ERROR = 3
    """elenctic itself failed."""

    @classmethod
    def of(cls, result: Why | Internal) -> WhyExit:
        """Name the status a result exits with."""
        match result:
            case Explanation() | Outranked() | RuledOut() | Warrant():
                return cls.EXPLAINED
            case Contradiction():
                return cls.FAULT
            case Explanations():
                return cls.EXPLAINED if result.cut is None else cls.ENDED
            case Ended():
                return cls.ENDED
            case Internal():
                return cls.INTERNAL_ERROR
            case _:
                return cls.FAULT


class AskExit(IntEnum):
    """The status `elenctic ask` exits with, whatever the answer is; the values are fixed."""

    ANSWERED = 0
    """The query was answered."""
    ENDED = 1
    """The search ended before it read every answer set."""
    FAULT = 2
    """The program or the query was refused, or there is no answer set to answer over."""
    INTERNAL_ERROR = 3
    """elenctic itself failed."""

    @classmethod
    def of(cls, result: Ask | Internal) -> AskExit:
        """Name the status a result exits with: `why`'s, with an answer for the explanation."""
        if isinstance(result, Answered):
            return cls.ENDED if result.cut is not None else cls.ANSWERED
        return cls(WhyExit.of(result))


def _opened(  # noqa: PLR0913
    program: Program,
    over: Range,
    *,
    limits: Limits = Limits(),
    interrupt: Interrupt | None = None,
    root: Path | None = None,
    allow_python: bool = False,
) -> Session | Fault:
    """Open `program` as `check` would: contained under `root`, by the solver it declares.

    It needs no contract beyond that. Its theory is refused where the solver cannot read the
    answer sets by it, and its optimal answer sets, as an optimal claim is, when nothing ranks them.
    """
    if (refused := containment(program, root)) is not None:
        return refused
    solver, misdeclared = read_solver(program.text, program.source)
    if misdeclared:
        return Fault(Locus.REQUEST, tuple(misdeclared))
    opened = session(program, solver, limits=limits, interrupt=interrupt, allow_python=allow_python)
    if not isinstance(opened, Session):
        return opened
    if theory := theoretical(solver, opened.facts):
        return Fault(Locus.REQUEST, tuple(theory))
    if over is Range.OPTIMAL and not opened.facts.optimizes:
        where = Span.whole("over", Range.OPTIMAL.value)
        return Fault(
            Locus.REQUEST, (lacks_objective(where, "the optimal answer sets are asked for"),)
        )
    return opened


class Index(Enum):
    """An index besides a number: every answer set the search reads."""

    EVERY = "all"


class _Searched(TypedDict, total=False):
    """How either form of `why` searches the program, and how deep it explains an answer set."""

    scenario: Scenario
    over: Range
    limits: Limits
    interrupt: Interrupt | None
    root: Path | None
    max_depth: int | Limit
    allow_python: bool


class _Explaining(_Searched, total=False):
    """The atoms that hold whose conditions `why` explains in an answer set too."""

    expanded: frozenset[Handle]


@dataclass(frozen=True, slots=True)
class _Reach:
    """How far an answer set is explained: how many absences deep, and which conditions too."""

    max_depth: int | Limit
    expanded: frozenset[Handle]


class _Warranted(_Searched, total=False):
    """The answer, and the binding, that `why` warrants."""

    values: tuple[Symbol, ...]
    mode: AnswerMode


@overload
def why(
    program: Program, asked: Literal | Not | None, *, index: int, **given: Unpack[_Explaining]
) -> Explanation | Outranked | RuledOut | Contradiction | Refutation | Ended | Fault: ...
@overload
def why(
    program: Program, asked: Literal | Not | None, *, index: Index, **given: Unpack[_Explaining]
) -> Explanations | Contradiction | Refutation | Ended | Fault: ...
@overload
def why(
    program: Program,
    asked: Literal | Not | None,
    *,
    index: int | Index,
    **given: Unpack[_Explaining],
) -> (
    Explanation | Outranked | RuledOut | Explanations | Contradiction | Refutation | Ended | Fault
): ...
@overload
def why(
    program: Program, asked: Query, *, index: None = None, **given: Unpack[_Warranted]
) -> Warrant | Contradiction | Refutation | Ended | Fault: ...
def why(  # noqa: PLR0913
    program: Program,
    asked: Query | None,
    *,
    index: int | Index | None = None,
    values: tuple[Symbol, ...] = (),
    mode: AnswerMode = AnswerMode.DEFAULT,
    scenario: Scenario = frozenset(),
    over: Range = Range.ALL,
    limits: Limits = Limits(),
    interrupt: Interrupt | None = None,
    max_depth: int | Limit = Limit.UNBOUNDED,
    root: Path | None = None,
    allow_python: bool = False,
    expanded: frozenset[Handle] = frozenset(),
) -> Why:
    """Explain why a ground literal holds, or not, in the `index`-th answer set of `scenario`.

    Given no literal, the roots are the atoms the answer set shows. `Index.EVERY` explains them
    in each answer set the search reads.

    Given no `index`, show what warrants the answer `asked` comes to as `ask` answers it in
    `mode`, or the answer of its binding to `values`, with its derivation in each witness. `over`
    counts all the answer sets or only the optima; `max_depth` bounds how many absences deep an
    answer set is explained, and the conditions of the atoms `expanded` names are explained too,
    as `Session.expand` explains them. Past the last one is a fault. An index of anything but a
    literal, or its negation, or none, is a `TypeError`, as is no query and no index. A Python
    script in the program is refused unless `allow_python`.

    Over the optima, a literal the answer set lacks, or a negation it falsifies, that a worse
    answer set satisfies is `Outranked`, unless some optimum satisfies it too. Over either, one the
    answer set fails that no answer set satisfies, but some would without constraints or choice
    bounds, is `RuledOut`.
    """
    inside = None if index is None else (index, _signed(asked))
    if asked is not None and (refused := _unanswerable(asked)) is not None:
        return refused
    session_ = _opened(
        program, over, limits=limits, interrupt=interrupt, root=root, allow_python=allow_python
    )
    if isinstance(session_, Fault):
        return session_
    if inside is None:
        if asked is None:
            message = "a query is asked of the answer sets, or an index names one"
            raise TypeError(message)
        answered = session_.answer(asked, scenario, over=over, mode=mode)
        return _noted(asked, session_, _warranted(session_, answered, values, scenario, max_depth))
    at, signed = inside
    reach = _Reach(max_depth, expanded)
    if at is Index.EVERY:
        return _in_each(session_, signed, scenario, over, reach)
    return _in_one(session_, at, signed, (scenario, over), reach)


def _in_one(
    session_: Session,
    at: int,
    signed: tuple[Literal, bool] | None,
    searched: tuple[Scenario, Range],
    reach: _Reach,
) -> Explanation | Outranked | RuledOut | Contradiction | Refutation | Ended | Fault:
    """Explain the literal, or what it shows, in the `at`-th answer set; past the last, a fault.

    A literal it fails that constraints rule out of every answer set is ruled out instead.
    """
    scenario, over = searched
    found = session_.counterexample(at, scenario, over=over)
    if not isinstance(found, Counterexample):
        if found is None:
            return _past(session_, at, scenario, over)
        return _blamed(session_, found, scenario, reach)
    if signed is not None and _fails(signed, found):
        ruled = _ruled_out(session_, signed, scenario, reach)
        if ruled is not None:
            return ruled
    return _in(session_, signed, found, searched, reach)


def _in_each(
    session_: Session,
    signed: tuple[Literal, bool] | None,
    scenario: Scenario,
    over: Range,
    reach: _Reach,
) -> Explanations | RuledOut | Contradiction | Refutation | Ended:
    """Explain the literal, or what each shows, in every answer set the search reads.

    A literal each fails that constraints rule out of every answer set is ruled out instead.
    """
    read = session_.counterexamples(scenario, over=over)
    if not isinstance(read, tuple):
        return _blamed(session_, read, scenario, reach)
    found, cut = read
    if signed is not None and all(_fails(signed, one) for one in found):
        ruled = _ruled_out(session_, signed, scenario, reach)
        if ruled is not None:
            return ruled
    each = [_in(session_, signed, one, (scenario, over), reach) for one in found]
    ended = next((one for one in each if isinstance(one, Ended)), None)
    if ended is not None:
        return ended
    return Explanations(tuple(one for one in each if not isinstance(one, Ended)), cut)


def _fails(signed: tuple[Literal, bool], found: Counterexample) -> bool:
    """Say whether the answer set `found` fails the signed literal."""
    return (signed[0] in found.answer_set.atoms) is not signed[1]


def _ruled_out(
    session_: Session, signed: tuple[Literal, bool], scenario: Scenario, reach: _Reach
) -> RuledOut | Ended | None:
    """Rule the signed literal out of every answer set, if constraints keep it out."""
    held, lacking = _sides(signed)
    return session_.rule_out(
        held, scenario, lacking=lacking, max_depth=reach.max_depth, expanded=reach.expanded
    )


def _in(
    session_: Session,
    signed: tuple[Literal, bool] | None,
    found: Counterexample,
    searched: tuple[Scenario, Range],
    reach: _Reach,
) -> Explanation | Outranked | Ended:
    """Explain the literal in the answer set `found`, or, given none, each atom it shows."""
    scenario, over = searched
    if signed is None:
        shown = found.answer_set
        roots = sorted(shown.shown & shown.atoms)
    elif over is Range.OPTIMAL:
        return _in_an_optimum(session_, signed, found, scenario, reach)
    else:
        roots = [signed[0]]
    return session_.explain(roots, found, max_depth=reach.max_depth, expanded=reach.expanded)


def _signed(asked: Query | None) -> tuple[Literal, bool] | None:
    """Read the ground literal an answer set is explained for, and whether it is asked to hold."""
    match asked:
        case None:
            return None
        case Literal():
            return asked, True
        case Not(Literal() as part):
            return part, False
        case _:
            message = "an answer set is explained for one ground literal, or its negation"
            raise TypeError(message)


def _in_an_optimum(
    session_: Session,
    signed: tuple[Literal, bool],
    found: Counterexample,
    scenario: Scenario,
    reach: _Reach,
) -> Explanation | Outranked | Ended:
    """Explain the literal in the optimum `found`; where it fails it, how it is outranked."""
    atom, _ = signed
    if _fails(signed, found):
        held, lacking = _sides(signed)
        ranked = session_.outrank(
            held, scenario, lacking=lacking, against=found, max_depth=reach.max_depth
        )
        if ranked is not None:
            return ranked
    return session_.explain((atom,), found, max_depth=reach.max_depth, expanded=reach.expanded)


def _sides(signed: tuple[Literal, bool]) -> tuple[frozenset[Literal], frozenset[Literal]]:
    """Part a signed literal into the literals asked to hold and those asked to lack."""
    atom, holds = signed
    wanted, none = frozenset({atom}), frozenset[Literal]()
    return (wanted, none) if holds else (none, wanted)


def _warranted(
    session_: Session,
    answered: Answered | Refutation | Ended,
    values: tuple[Symbol, ...],
    scenario: Scenario,
    max_depth: int | Limit,
) -> Warrant | Contradiction | Refutation | Ended | Fault:
    """Show what warrants an answer, or its binding to `values`; a refused one is a fault."""
    if not isinstance(answered, Answered):
        return _blamed(session_, answered, scenario, _Reach(max_depth, frozenset()))
    try:
        return session_.warrant(answered, values, scenario, max_depth=max_depth)
    except ValueError as refused:
        where = Span.whole("values", "")
        return Fault(Locus.REQUEST, (failure(where, str(refused)),))


def _blamed(
    session_: Session, found: Refutation | Ended, scenario: Scenario, reach: _Reach
) -> Contradiction | Refutation | Ended:
    """Blame the constraints that leave `scenario` no answer set, if any are to blame."""
    if isinstance(found, Ended):
        return found
    return session_.blame(found, scenario, max_depth=reach.max_depth, expanded=reach.expanded)


def _past(session_: Session, index: int, scenario: Scenario, over: Range) -> Fault:
    """Refuse an index past the last answer set, naming how many the search read."""
    last = session_.counterexample(1, scenario, over=over)
    read = last.read if isinstance(last, Counterexample) else 0
    kind = "optimal answer set" if over is Range.OPTIMAL else "answer set"
    problem = failure(
        Span.whole("index", str(index)),
        f"there is no {kind} {index}: the search read {read}",
        label=f"past the last {kind}",
        help=(f"`index` counts from 1 to {read}",),
    )
    return Fault(Locus.REQUEST, (problem,))


def ask(  # noqa: PLR0913
    program: Program,
    query: Query,
    *,
    scenario: Scenario = frozenset(),
    over: Range = Range.ALL,
    limits: Limits = Limits(),
    interrupt: Interrupt | None = None,
    root: Path | None = None,
    mode: AnswerMode = AnswerMode.DEFAULT,
    allow_python: bool = False,
) -> Ask:
    """Answer `query` as `mode` does over every answer set of `scenario`, or only the optima.

    By default it is answered as `@query` answers it. A Python script in the program is refused
    unless `allow_python`.
    """
    if (refused := _unanswerable(query)) is not None:
        return refused
    session_ = _opened(
        program, over, limits=limits, interrupt=interrupt, root=root, allow_python=allow_python
    )
    if isinstance(session_, Fault):
        return session_
    return _noted(query, session_, session_.answer(query, scenario, over=over, mode=mode))


def _unanswerable(query: Query) -> Fault | None:
    """Refuse a query that has neither an answer nor bindings to give."""
    message = unanswerable(query)
    if message is None:
        return None
    return Fault(Locus.REQUEST, (failure(Span.whole("query", ""), message),))


def _noted[Found](query: Query, session_: Session, found: Found) -> Found:
    """Note on an answer, or a warrant, each literal its query reads that `#show` hides."""
    if isinstance(found, Answered | Warrant):
        return replace(found, lints=hidden_in(query, session_))
    return found
