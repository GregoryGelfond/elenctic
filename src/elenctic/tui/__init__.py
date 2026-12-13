"""The interactive view of `explain`, `why`, `ask` and `test`: the optional `elenctic[tui]` extra.

The one package that imports Textual and Rich. It shows what the library returned and asks the
library, through the callables it is given, for anything more.
"""

from collections.abc import Callable
from itertools import count

from elenctic.determination import Range
from elenctic.explanation import (
    Contradiction,
    Explanation,
    Explanations,
    Handle,
    Outranked,
    RuledOut,
)
from elenctic.legend import ASK, WHY, Question, tally, titled
from elenctic.literals import Literal
from elenctic.patterns import Pattern
from elenctic.presentation import Style
from elenctic.program import Fault
from elenctic.query import All, Not, Warrant
from elenctic.report import Entry, Internal, Run
from elenctic.search import Limit
from elenctic.tui import outline
from elenctic.tui.app import View, Viewer
from elenctic.tui.outline import Asking, Diagnosed, Lines, Row
from elenctic.verdicts import Finding

type Depth = int | Limit
type Evidenced = Callable[[Entry, Finding, Depth], Finding | Fault | Internal]
"""Find a failed claim's evidence at a depth, or say why it cannot be found."""
type Found = Explanation | Outranked | RuledOut | Explanations | Contradiction | outline.Unfound
"""What `why` finds for an atom: its explanation, how an objective outranks it, the constraints
that rule it out, or why none of these."""
type Explained = Callable[[Depth, frozenset[Handle]], Found | Fault | Internal]
"""Find why an atom holds, or not, at a depth, the conditions of some atoms that hold explained
too, or say why there is nothing to explain."""


def _refused(
    diagnosed: Diagnosed, refusal: Fault | Internal, text: str | None, source: str
) -> list[Row]:
    return outline.refused(diagnosed(refusal, text, source))


def run_view(  # noqa: PLR0913
    run: Run,
    style: Style,
    *,
    command: str,
    subject: str,
    lines_of: Lines,
    diagnosed: Diagnosed,
    evidence: Evidenced,
    max_depth: Depth,
    every: bool,
    opened: bool,
) -> View:
    """Make the view of a run: each source, its claims, and each failed claim's evidence.

    A claim's evidence is found when it is opened, and `opened` opens each failed claim at the
    start; `every` lists the claims that passed too.
    """
    claims: dict[int, tuple[Entry, Finding]] = {}
    numbers = count()

    def numbered(entry: Entry) -> Callable[[Finding], int]:
        def block(finding: Finding) -> int:
            number = next(numbers)
            claims[number] = (entry, finding)
            return number

        return block

    rows = [
        outline.entry(
            entry, style, lines_of, diagnosed, numbered(entry), every=every, opened=opened
        )
        for entry in run.entries
    ]

    def found(block: int, depth: Depth, _expanded: frozenset[Handle]) -> list[Row]:
        entry, finding = claims[block]
        result = evidence(entry, finding, depth)
        if isinstance(result, Finding):
            return outline.evidence(result, style, lines_of, block)
        return _refused(diagnosed, result, entry.text, entry.source)

    def again(made: Style) -> View:
        return run_view(
            run,
            made,
            command=command,
            subject=subject,
            lines_of=lines_of,
            diagnosed=diagnosed,
            evidence=evidence,
            max_depth=max_depth,
            every=every,
            opened=opened,
        )

    return View(
        titled(command, subject),
        tally(run),
        rows,
        lines_of,
        max_depth,
        found,
        claims=True,
        again=again if command == "explain" else None,
    )


def why_view(  # noqa: PLR0913
    source: str,
    asked: str,
    result: Found,
    style: Style,
    *,
    over: Range,
    lines_of: Lines,
    diagnosed: Diagnosed,
    explained: Explained,
    max_depth: Depth,
    text: str | None,
) -> View:
    """Make the view of what `why` found, headed by what was `asked`; deeper explains it again."""

    def found(_block: int, depth: Depth, expanded: frozenset[Handle]) -> list[Row]:
        again = explained(depth, expanded)
        if isinstance(again, Fault | Internal):
            return _refused(diagnosed, again, text, source)
        return outline.explaining(again, style, lines_of, own=source, over=over)

    rows = outline.why(asked, result, style, lines_of, own=source, over=over)

    def remade(made: Style) -> View:
        return why_view(
            source,
            asked,
            result,
            made,
            over=over,
            lines_of=lines_of,
            diagnosed=diagnosed,
            explained=explained,
            max_depth=max_depth,
            text=text,
        )

    return View(
        titled(WHY, source), (), rows, lines_of, max_depth, found, expands=True, again=remade
    )


def ask_view(  # noqa: PLR0913
    question: Question,
    query: All | Pattern,
    result: outline.Answering | Warrant,
    style: Style,
    *,
    over: Range,
    lines_of: Lines,
    diagnosed: Diagnosed,
    why_of: Callable[
        [Literal | Not | None, int, Depth, frozenset[Handle]], Found | Fault | Internal
    ],
    max_depth: Depth,
    text: str | None,
    unknown: bool = False,
) -> View:
    """Make the view of what `ask` found, or the warrant `why` found for a query.

    An answer set it names opens `why` on its literal.
    """
    source = question.source

    def why(asking: Asking) -> View:
        first = why_of(asking.literal, asking.index, max_depth, frozenset())
        if isinstance(first, Fault | Internal):
            rows = _refused(diagnosed, first, text, source)
            return View(titled(WHY, source), (), rows, lines_of, max_depth, lambda _b, _d, _e: rows)
        return why_view(
            source,
            str(asking.literal),
            first,
            style,
            over=over,
            lines_of=lines_of,
            diagnosed=diagnosed,
            explained=lambda depth, expanded: why_of(asking.literal, asking.index, depth, expanded),
            max_depth=max_depth,
            text=text,
        )

    rows = outline.ask(question, query, result, style, lines_of, unknown=unknown)
    command = WHY if isinstance(result, Warrant) else ASK

    def again(made: Style) -> View:
        return ask_view(
            question,
            query,
            result,
            made,
            over=over,
            lines_of=lines_of,
            diagnosed=diagnosed,
            why_of=why_of,
            max_depth=max_depth,
            text=text,
            unknown=unknown,
        )

    return View(
        titled(command, source),
        (),
        rows,
        lines_of,
        max_depth,
        lambda _b, _d, _e: [],
        why,
        steps=False,
        again=again if isinstance(result, Warrant) else None,
    )


def show(view: View, style: Style) -> None:
    """Run the app on a view until the user quits it."""
    Viewer(view, style).run()


__all__ = ["View", "ask_view", "run_view", "show", "why_view"]
