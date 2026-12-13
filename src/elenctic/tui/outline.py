"""The rows of the interactive view, built from what the library returned, as the text view's lines.

Each row is a phrase from the legend, as the text view writes it, beneath the row it belongs to. A
row knows what it shows (a step, a step shown above, an answer set), so the view can act on it; it
knows nothing of Textual.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import cast

from elenctic.branches import Line, grow
from elenctic.determination import Range, Refutation
from elenctic.evidence_view import same_instances
from elenctic.explanation import (
    Blamed,
    Contradiction,
    Correction,
    Explanation,
    Explanations,
    Outranked,
    RuledOut,
)
from elenctic.glyphs import Glyphs
from elenctic.legend import (
    ASK,
    BLAMED,
    DROPPED,
    EVIDENCE,
    EVIDENCE_HEADING,
    MARKS,
    OUTRANKED,
    VERDICT_ROLES,
    WHY,
    Charge,
    Mark,
    Question,
    alone_of,
    answering,
    blamed,
    blaming,
    charges,
    conjoined,
    corrected_above,
    correcting,
    counterexample,
    cut_short,
    depict,
    faulted,
    guaranteed,
    heading,
    helped,
    instance,
    judged,
    overturned,
    paying,
    ranking,
    reported,
    rootless,
    ruling_out,
    said,
    shows_why,
    streamed,
    taken,
    unfound,
    unreached,
    warranted,
)
from elenctic.literals import Literal
from elenctic.paint import Phrase, Piece, Role
from elenctic.patterns import Pattern
from elenctic.program import Fault
from elenctic.query import All, Answer, Answered, Answers, Taken, Warrant
from elenctic.report import Entry, Internal
from elenctic.spans import Span
from elenctic.verdicts import Ended, Finding, Report, Verdict
from elenctic.writer import queried

type Unfound = Refutation | Ended
"""Why there is nothing to explain: no answer set, or a search that ended first."""
type Answering = Answered | Refutation | Ended
"""What `ask` comes to when it was asked."""

type Lines = Callable[[Span], Sequence[str] | None]
"""The lines of the source a span is in, or `None` if it cannot be read."""


@dataclass(frozen=True, slots=True)
class Drawn:
    """A row that draws a line of an explanation's tree, in the block `block`."""

    line: Line
    block: int


@dataclass(frozen=True, slots=True)
class Block:
    """A row whose children are the evidence block `block`; with none, they are found on opening."""

    block: int


@dataclass(frozen=True, slots=True)
class Asking:
    """A row naming an answer set a query was answered in, which `why` can explain."""

    literal: Literal
    index: int


@dataclass(frozen=True, slots=True)
class Paying:
    """A row of how the objective ranks a claim: the weak-constraint instances it is about.

    Each is paid by one side only.
    """

    charges: tuple[Charge, ...]


@dataclass(frozen=True, slots=True)
class Source:
    """A row heading what one source came to; `failed` says it did not pass."""

    failed: bool


type About = Drawn | Block | Asking | Paying | Source
"""What a row shows, when the view can act on it."""


def _none() -> list[Row]:
    return []


@dataclass(slots=True)
class Row:
    """One line of the view: its lead, unescaped (a glyph or a margin), then its phrase.

    A step's `words` follow its label after a gap. A row with `ansi` shows that text as it is: a
    diagnostic the text view already wrote.
    """

    lead: Phrase
    phrase: Phrase
    words: Phrase = ()
    children: list[Row] = field(default_factory=_none)
    opened: bool = True
    about: About | None = None
    ansi: str | None = None


def _glyph(kind: Mark, glyphs: Glyphs) -> Phrase:
    shown = EVIDENCE[kind].shown(glyphs)
    return (Piece(f"{shown} "),) if shown else ()


def _answer_set(phrase: Phrase, glyphs: Glyphs) -> tuple[Phrase, Phrase]:
    """Split a line naming an answer set into its lead, the margin and the glyph, and its phrase."""
    return (Piece("=", Role.MARGIN), Piece(" "), *_glyph(Mark.COUNTEREXAMPLE, glyphs)), phrase


def steps(explanation: Explanation, glyphs: Glyphs, block: int, own: str) -> list[Row]:
    """Build the rows of an explanation's tree, as the text view draws it, each root first.

    Each row is a line of the tree, which `grow` decides; a chained branch follows
    its step at its indent, as a row beside it.
    """
    top: list[Row] = []
    pending = [(branch, top) for branch in reversed(grow(explanation))]
    while pending:
        branch, into = pending.pop()
        kind, head, said = depict(branch.line, own)
        row = Row(_glyph(kind, glyphs), head, said, about=Drawn(branch.line, block))
        into.append(row)
        beneath = into if branch.chained else row.children
        pending.extend((each, beneath) for each in reversed(branch.branches))
    return top


def explained(
    explanation: Explanation, glyphs: Glyphs, block: int, *, own: str, over: Range | None
) -> list[Row]:
    """Build the rows of an explanation: the answer set explained, its tree and its notes.

    As the text view's: the answer set is one asked for `over` a range, else a counterexample.
    """
    found = counterexample(explanation.counterexample, over)
    rows = [Row(*_answer_set(found, glyphs))]
    if not explanation.roots:
        rows.append(Row((), (Piece(rootless(over), Role.ASIDE),)))
    rows += steps(explanation, glyphs, block, own)
    return rows + [Row((), note) for note in guaranteed(explanation)]


def _payments(ranked: Paying, lines_of: Lines) -> list[Row]:
    rows: list[Row] = []
    for charge in ranked.charges:
        one = Paying((charge,))
        arrow, *quote = paying(charge, lines_of(charge.payment.rule.span))
        rows.append(
            Row((), arrow, children=[Row((), each, about=one) for each in quote], about=one)
        )
    return rows


def outranking(  # noqa: PLR0913
    outranked: Outranked,
    glyphs: Glyphs,
    lines_of: Lines,
    block: int,
    *,
    own: str,
    over: Range | None,
) -> list[Row]:
    """Build the rows of how the objective ranks the literals below the optimum, and why.

    As the text view's: the optimum is one asked for `over` a range, else a counterexample.
    """
    rows = ranking_rows(outranked, glyphs, lines_of)
    return rows + explained(outranked.explanation, glyphs, block, own=own, over=over)


def ranking_rows(outranked: Outranked, glyphs: Glyphs, lines_of: Lines) -> list[Row]:
    """Build the rows of how the objective ranks the literals below the optimum, and its weights."""
    ranked = Paying(charges(outranked))
    mark = _glyph(Mark.OUTRANKED, glyphs)
    rows = [Row(mark, (Piece(OUTRANKED, Role.EMPHASIS),), about=ranked)]
    rows += [Row((), phrase, about=ranked) for phrase in ranking(outranked)]
    return rows + _payments(ranked, lines_of)


def contradicted(
    contradiction: Contradiction, glyphs: Glyphs, block: int, *, own: str
) -> list[Row]:
    """Build the rows of why there is no answer set, and of each constraint instance to blame.

    As the text view's: beneath each, the steps of why its body holds where it fires.
    """
    refuted, blame = blaming(contradiction)
    rows = [Row((), refuted), Row((), blame)]
    rows += _blamed_rows(contradiction.constraints, glyphs, block, own)
    return rows + _correction_rows(
        contradiction.correction, contradiction.constraints, glyphs, block, own
    )


def ruled(ruled_out: RuledOut, glyphs: Glyphs, block: int, *, own: str) -> list[Row]:
    """Build the rows of what no answer set has, and of each constraint instance that rules it out.

    As the text view's: beneath each, the steps of why its body holds where it fires.
    """
    rows = [Row((), ruling_out(ruled_out))]
    rows += _blamed_rows(ruled_out.constraints, glyphs, block, own)
    return rows + _correction_rows(ruled_out.correction, ruled_out.constraints, glyphs, block, own)


def _correction_rows(
    correction: Correction | None,
    blamed: tuple[Blamed, ...],
    glyphs: Glyphs,
    block: int,
    own: str,
) -> list[Row]:
    """Build the rows of what to drop for an answer set, as the text view writes them.

    When the correction is the same instances as those blamed, one row says so. Otherwise each
    instance is a row; one whose body was explained where it was blamed keeps its line and points
    there, and only the others have the steps of why their bodies hold below them.
    """
    above = [instance(each) for each in blamed if each.explanation is not None]
    same = correction is not None and same_instances(correction.constraints, blamed)
    rows = [Row((), correcting(correction, same=same))]
    if correction is None or same:
        return rows
    for each in correction.constraints:
        if instance(each) in above:
            rule, *rest = corrected_above(each)
            rows.append(Row((), rule, children=[Row((), phrase) for phrase in rest]))
        else:
            rows += _blamed_rows((each,), glyphs, block, own, DROPPED)
    return rows


def _blamed_rows(
    constraints: tuple[Blamed, ...], glyphs: Glyphs, block: int, own: str, without: str = BLAMED
) -> list[Row]:
    """Build a row for each blamed instance; below it, the steps of why its body holds."""
    rows: list[Row] = []
    for each in constraints:
        rule, *rest = blamed(each, without)
        below = [Row((), phrase) for phrase in rest]
        if each.explanation is not None:
            below += steps(each.explanation, glyphs, block, own)
        rows.append(Row((), rule, children=below))
    return rows


def evidence(finding: Finding, glyphs: Glyphs, lines_of: Lines, block: int) -> list[Row]:
    """Build the rows of a failed claim's evidence, under a heading naming it; none without any."""
    if finding.evidence is None:
        return []
    rows = [Row((), heading(Role.ERROR, EVIDENCE_HEADING, finding.claim_text))]
    own = finding.claim.span.source
    match finding.evidence:
        case Explanation() as explanation:
            rows += explained(explanation, glyphs, block, own=own, over=None)
        case Outranked() as outranked:
            rows += outranking(outranked, glyphs, lines_of, block, own=own, over=None)
        case Contradiction() as contradiction:
            rows += contradicted(contradiction, glyphs, block, own=own)
        case RuledOut() as ruled_out:
            rows += ruled(ruled_out, glyphs, block, own=own)
        case found:
            rows.append(Row((), unfound(found)))
    return rows


def finding(found: Finding, glyphs: Glyphs, lines_of: Lines, block: int, *, opened: bool) -> Row:
    """Build a claim's row: its mark and what was found; beneath it, its evidence.

    A failed claim with no evidence yet has it found when it is opened, at the start if `opened`.
    """
    verdict = found.verdict
    lead = (Piece(MARKS[verdict].shown(glyphs), VERDICT_ROLES[verdict]), Piece(" "))
    if verdict is not Verdict.FAIL:
        return Row(lead, judged(found))
    below = evidence(found, glyphs, lines_of, block)
    return Row(lead, judged(found), children=below, opened=opened, about=Block(block))


def refused(written: str) -> list[Row]:
    """Show a refusal the text view wrote, a line to a row."""
    return [Row((), (), ansi=line) for line in written.rstrip("\n").split("\n")]


type Diagnosed = Callable[[Fault | Internal, str | None, str], str]
"""Write a refusal as the text view does: the fault or internal error, the text, the source."""


def entry(  # noqa: PLR0913
    found: Entry,
    glyphs: Glyphs,
    lines_of: Lines,
    diagnosed: Diagnosed,
    blocks: Callable[[Finding], int],
    *,
    every: bool,
    opened: bool,
) -> Row:
    """Build a source's row: its verdict, then each claim, or what kept it from being checked.

    `every` lists the claims that passed too, as `--verbose` does; `blocks` numbers each claim's
    evidence block; `opened` opens a source that did not pass, and its failed claims.
    """
    match found.result:
        case Report() as report:
            failed = report.verdict is not Verdict.PASS
            claims = [
                finding(each, glyphs, lines_of, blocks(each), opened=opened)
                for each in report.findings
                if every or each.verdict is not Verdict.PASS
            ]
            return Row(
                (),
                reported(report),
                children=claims,
                opened=failed and opened,
                about=Source(failed),
            )
        case refusal:
            lines = refused(diagnosed(refusal, found.text, found.source))
            count = len(refusal.diagnostics) if isinstance(refusal, Fault) else 1
            return Row(
                (),
                faulted(found.source, count),
                children=lines,
                opened=False,
                about=Source(failed=True),
            )


def explaining(
    result: Explanation | Outranked | RuledOut | Explanations | Contradiction | Refutation | Ended,
    glyphs: Glyphs,
    lines_of: Lines,
    *,
    own: str,
    over: Range,
) -> list[Row]:
    """Build the rows of what `why` found, the block numbered 0: why it holds or not, or none."""
    match result:
        case Explanation():
            return explained(result, glyphs, 0, own=own, over=over)
        case Outranked():
            return outranking(result, glyphs, lines_of, 0, own=own, over=over)
        case Explanations():
            rows = [
                row
                for each in result.each
                for row in explaining(each, glyphs, lines_of, own=own, over=over)
            ]
            return rows + ([] if result.cut is None else [Row((), unfound(Ended(result.cut)))])
        case Contradiction():
            return contradicted(result, glyphs, 0, own=own)
        case RuledOut():
            return ruled(result, glyphs, 0, own=own)
        case _:
            return [Row((), unfound(result))]


def why(  # noqa: PLR0913
    asked: str,
    result: Explanation | Outranked | RuledOut | Explanations | Contradiction | Refutation | Ended,
    glyphs: Glyphs,
    lines_of: Lines,
    *,
    own: str,
    over: Range,
) -> list[Row]:
    """Build the rows of what `why` found, beneath its heading: the atom `asked`, as written."""
    below = explaining(result, glyphs, lines_of, own=own, over=over)
    return [Row((), heading(Role.NOTE, WHY, asked), children=below, about=Block(0))]


def ask(  # noqa: PLR0913
    question: Question,
    query: All | Pattern,
    result: Answering | Warrant,
    glyphs: Glyphs,
    lines_of: Lines,
    *,
    unknown: bool = False,
) -> list[Row]:
    """Build the rows of what `ask` found, or of the warrant `why` found, beneath its heading.

    Each answer set that gives a value of a one-literal query can be asked `why`; a query with
    variables has a row for each binding, those `unknown` if asked. A warrant is headed by the
    instance it is of.
    """
    if isinstance(result, Warrant):
        instance = conjoined(result.query)
        top = Row((), heading(Role.NOTE, WHY, queried(instance)))
        top.children = _warranting(question.source, instance, result, glyphs, lines_of)
        return [top]
    top = Row((), heading(Role.NOTE, ASK, queried(query)))
    if not isinstance(result, Answered):
        top.children = [Row((), unfound(result))]
    elif isinstance(result.answer, Answers):
        found = streamed(result, result.answer, unknown=unknown)
        top.children = [Row((), each) for each in found]
    else:
        top.children = _answering(question, cast("All", query), result, result.answer, glyphs)
    return [top]


def _answering(
    question: Question, query: All, result: Answered, answer: Answer, glyphs: Glyphs
) -> list[Row]:
    """Build the rows of a ground query's answer and the answer sets that show it, as the text."""
    shown = result.taken
    rows = [Row((), said(answering(answer))), *_named(query, result, shown, glyphs)]
    rows += [Row(*_answer_set(unreached(past, query), glyphs)) for past in result.unreached]
    rows += [Row((), each) for each in cut_short(result)]
    alone = alone_of(query)
    if alone is not None and shown:
        rows.append(Row((), helped(shows_why(question, alone, shown[0], result.over))))
    return rows


def _warranting(
    source: str, query: All, warrant: Warrant, glyphs: Glyphs, lines_of: Lines
) -> list[Row]:
    """Build the rows of a warrant, as the text: each witness holds its derivation."""
    rows = [Row((), said(answering(warrant.answer)))]
    named = _named(query, warrant, warrant.taken(), glyphs)
    for block, (row, derivation) in enumerate(zip(named, warrant.derivations, strict=True)):
        row.children = steps(derivation, glyphs, block, source)
        rows.append(row)
    rows += [Row(*_answer_set(unreached(past, query), glyphs)) for past in warrant.unreached]
    kept = overturned(warrant)
    rows += [] if kept is None else [Row((), kept)]
    if warrant.outranked is not None:
        rows += ranking_rows(warrant.outranked, glyphs, lines_of)
    if warrant.ruled_out is not None:
        rows += ruled(warrant.ruled_out, glyphs, len(warrant.derivations), own=source)
    return rows + [Row((), note) for note in warranted(warrant, query)]


def _named(
    query: All, result: Answered | Warrant, shown: Sequence[Taken], glyphs: Glyphs
) -> list[Row]:
    """Build a row for each answer set an answer names; `why` explains one of a lone literal's."""
    alone = alone_of(query)
    rows: list[Row] = []
    for each in shown:
        about = None if alone is None else Asking(alone, each.index)
        lead, phrase = _answer_set(taken(each, query, result), glyphs)
        rows.append(Row(lead, phrase, about=about))
    return rows
