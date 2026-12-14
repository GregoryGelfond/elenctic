"""The text view of evidence: a counterexample and its tree, a refutation, a ranking, an answer.

Layout only: every mark, role and word comes from the legend, and every value from the model.
Each step of the tree shows its ground rule instance; `spans` adds the rule as written and its
substitution beneath it.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final, cast

from elenctic.branches import Branch, Line, grow
from elenctic.determination import Range, Refutation
from elenctic.display import legible
from elenctic.explanation import (
    Blamed,
    Contradiction,
    Correction,
    Explanation,
    Explanations,
    Outranked,
    RuledOut,
)
from elenctic.legend import (
    ASK,
    BLAMED,
    DROPPED,
    EVIDENCE,
    EVIDENCE_HEADING,
    OUTRANKED,
    WHY,
    Mark,
    Question,
    alone_of,
    answering,
    blamed,
    blaming,
    charges,
    cites,
    conjoined,
    corrected_above,
    correcting,
    counterexample,
    cut_short,
    depict,
    guaranteed,
    heading,
    helped,
    instance,
    overturned,
    paying,
    ranking,
    rootless,
    ruling_out,
    said,
    shows_why,
    streamed,
    taken,
    unfound,
    unreached,
    warranted,
    written,
)
from elenctic.paint import Phrase, Role, paint, plain
from elenctic.patterns import Pattern
from elenctic.presentation import Style
from elenctic.query import All, Answer, Answered, Answers, Warrant
from elenctic.spans import Span
from elenctic.verdicts import Ended, Finding
from elenctic.writer import queried

_WIDTH: Final = 34
"""The column the words of a short line start at."""

type Lines = Callable[[Span], Sequence[str] | None]
"""The lines of the source a span is in, or `None` if it cannot be read."""


@dataclass(frozen=True, slots=True)
class _Pen:
    style: Style

    def __call__(self, role: Role, text: str) -> str:
        """Make untrusted `text` legible, then style it."""
        return paint(self.style.color, role, legible(text)) if text else ""

    def phrase(self, phrase: Phrase) -> str:
        return self.style.text(phrase)

    def glyph(self, kind: Mark) -> str:
        shown = EVIDENCE[kind].shown(self.style.glyphs)
        return f"{shown} " if shown else ""

    def margin(self, text: str) -> str:
        return paint(self.style.color, Role.MARGIN, text)

    def line(self, phrase: Phrase) -> str:
        """Write a line of the block, beneath its heading."""
        return f"  {self.phrase(phrase)}"

    def answer_set(self, phrase: Phrase) -> str:
        """Write a line naming an answer set, marked as one."""
        return f"  {self.margin('=')} {self.glyph(Mark.COUNTEREXAMPLE)}{self.phrase(phrase)}"

    def heading(self, role: Role, word: str, subject: str, where: str) -> list[str]:
        """Write the opening of a block: what it is about, and where."""
        return [
            self.phrase(heading(role, word, subject)),
            self.margin(f" --> {legible(where)}"),
            self.margin("  |"),
        ]


@dataclass(slots=True)
class _Tree:
    """The lines of an explanation's tree, drawn from its roots."""

    pen: _Pen
    spans: bool
    own: str
    lines: list[str]

    def draw(self, roots: list[Branch]) -> list[str]:
        """Draw each branch of the tree and what lies beneath it."""
        pending = [(branch, "", "") for branch in reversed(roots)]
        while pending:
            branch, prefix, below = pending.pop()
            kind, head, said = depict(branch.line, self.own)
            self._line(prefix, kind, head, said)
            hanging = bool(branch.branches) and not branch.chained
            self._spans(branch.line, below + ("│   " if hanging else "    "))
            pending.extend(_beneath(branch, below))
        return self.lines

    def _line(self, prefix: str, kind: Mark, head: Phrase, said: Phrase) -> None:
        """Add a line, its words starting at `_WIDTH` if its head is short."""
        pen = self.pen
        glyph = pen.glyph(kind)
        gap = " " * max(2, _WIDTH - len(prefix) - len(glyph) - len(legible(plain(head))))
        words = f"{gap}{pen.phrase(said)}" if said else ""
        self.lines.append(f"  {pen.margin(prefix)}{glyph}{pen.phrase(head)}{words}")

    def _spans(self, line: Line, guide: str) -> None:
        """Add the rule a line cites as written, and its substitution, if `spans` asks for it."""
        named = cites(line)
        if not self.spans or named is None:
            return
        self.lines.append(f"  {self.pen.margin(guide)}{self.pen.phrase(written(*named))}")


def _beneath(branch: Branch, below: str) -> list[tuple[Branch, str, str]]:
    """Name the branches beneath one to draw next, last first, each with its prefix and guide."""
    if branch.chained:
        return [(branch.branches[0], below, below)]
    last = len(branch.branches) - 1
    return [
        (
            each,
            below + ("└── " if at == last else "├── "),
            below + ("    " if at == last else "│   "),
        )
        for at, each in reversed(list(enumerate(branch.branches)))
    ]


def explanation_lines(
    explanation: Explanation,
    style: Style,
    *,
    spans: bool,
    own: str,
    over: Range | None = None,
) -> list[str]:
    """Write the answer set explained, the tree of why each root holds or not, and its guarantee.

    The answer set is one asked for `over` a range, else a counterexample to a failed claim. A
    rule from a file other than the case's `own` is placed by its file as well as its line.
    """
    pen = _Pen(style)
    found = counterexample(explanation.counterexample, over)
    lines = [pen.answer_set(found), pen.margin("  |")]
    if not explanation.roots:
        lines.append(f"  {pen(Role.ASIDE, rootless(over))}")
    lines += _tree(pen, explanation, spans=spans, own=own)
    notes = list(map(pen.line, guaranteed(explanation)))
    return [*lines, pen.margin("  |"), *notes] if notes else lines


def _tree(pen: _Pen, explanation: Explanation, *, spans: bool, own: str) -> list[str]:
    """Draw an explanation's tree from its roots."""
    roots = grow(explanation, shown_only=pen.style.shown_only)
    return _Tree(pen, spans, own, []).draw(roots)


def outranked_lines(  # noqa: PLR0913
    outranked: Outranked,
    style: Style,
    lines_of: Lines,
    *,
    spans: bool,
    own: str,
    over: Range | None = None,
) -> list[str]:
    """Write how the objective ranks the literals below the optimum, and why it lacks them.

    The optimum is one asked for `over` a range, else a counterexample to a failed claim.
    """
    lines = ranking_lines(outranked, style, lines_of)
    return lines + explanation_lines(outranked.explanation, style, spans=spans, own=own, over=over)


def ranking_lines(outranked: Outranked, style: Style, lines_of: Lines) -> list[str]:
    """Write how the objective ranks the literals below the optimum, and the weak constraints."""
    pen = _Pen(style)
    lines = [
        f"  {pen.glyph(Mark.OUTRANKED)}{pen(Role.EMPHASIS, OUTRANKED)}",
        *(pen.line(phrase) for phrase in ranking(outranked)),
    ]
    for charge in charges(outranked):
        lines += map(pen.phrase, paying(charge, lines_of(charge.payment.rule.span)))
    return [*lines, pen.margin("  |")]


def contradiction_lines(
    contradiction: Contradiction, style: Style, *, spans: bool, own: str
) -> list[str]:
    """Write why there is no answer set, and each constraint instance to blame for it.

    Beneath each, the tree of why its body holds where it fires, if an answer set shows it.
    """
    pen = _Pen(style)
    refuted, blame = blaming(contradiction)
    lines = [pen.line(refuted), pen.margin("  |"), pen.line(blame)]
    lines += _blamed_lines(pen, contradiction.constraints, spans=spans, own=own)
    return lines + _correction_lines(
        pen, contradiction.correction, contradiction.constraints, spans=spans, own=own
    )


def ruled_out_lines(ruled: RuledOut, style: Style, *, spans: bool, own: str) -> list[str]:
    """Write what no answer set has, and each constraint instance that rules it out.

    Beneath each, the tree of why its body holds where it fires, in an answer set that has it.
    """
    pen = _Pen(style)
    lines = [pen.line(ruling_out(ruled))]
    lines += _blamed_lines(pen, ruled.constraints, spans=spans, own=own)
    return lines + _correction_lines(pen, ruled.correction, ruled.constraints, spans=spans, own=own)


def same_instances(left: tuple[Blamed, ...], right: tuple[Blamed, ...]) -> bool:
    """Say whether two lists name the same instances, each by its rule, binding and text."""
    unmatched = [instance(each) for each in right]
    for each in map(instance, left):
        if each not in unmatched:
            return False
        unmatched.remove(each)
    return not unmatched


def _correction_lines(
    pen: _Pen,
    correction: Correction | None,
    blamed: tuple[Blamed, ...],
    *,
    spans: bool,
    own: str,
) -> list[str]:
    """Write what to drop for an answer set, without repeating what the instances blamed showed.

    When the correction is those same instances, one line says so. Otherwise each instance is
    listed; one whose body was explained where it was blamed keeps its line and points there,
    and only the others show why their bodies hold.
    """
    above = [instance(each) for each in blamed if each.explanation is not None]
    same = correction is not None and same_instances(correction.constraints, blamed)
    lines = [pen.margin("  |"), pen.line(correcting(correction, same=same))]
    if correction is None or same:
        return lines
    for each in correction.constraints:
        if instance(each) in above:
            lines += [pen.line(phrase) for phrase in corrected_above(each)]
        else:
            lines += _blamed_lines(pen, (each,), spans=spans, own=own, without=DROPPED)
    return lines


def _blamed_lines(
    pen: _Pen,
    constraints: tuple[Blamed, ...],
    *,
    spans: bool,
    own: str,
    without: str = BLAMED,
) -> list[str]:
    """Write each blamed instance, and beneath it why its body holds where it fires, if shown."""
    lines: list[str] = []
    for each in constraints:
        lines += [pen.line(phrase) for phrase in blamed(each, without)]
        if each.explanation is not None:
            lines += [f"    {line}" for line in _tree(pen, each.explanation, spans=spans, own=own)]
    return lines


def evidence_lines(finding: Finding, style: Style, lines_of: Lines, *, spans: bool) -> list[str]:
    """Write the block that shows a finding's evidence, or nothing if it has none."""
    evidence = finding.evidence
    if evidence is None:
        return []
    pen = _Pen(style)
    span = finding.claim.span
    where = f"{span.source}:{span.start.line}:{span.start.column}"
    lines = pen.heading(Role.ERROR, EVIDENCE_HEADING, finding.claim_text, where)
    match evidence:
        case Explanation():
            lines += explanation_lines(evidence, style, spans=spans, own=span.source)
        case Outranked():
            lines += outranked_lines(evidence, style, lines_of, spans=spans, own=span.source)
        case Contradiction():
            lines += contradiction_lines(evidence, style, spans=spans, own=span.source)
        case RuledOut():
            lines += ruled_out_lines(evidence, style, spans=spans, own=span.source)
        case _:
            lines.append(pen.line(unfound(evidence)))
    return [*lines, ""]


def why_lines(  # noqa: PLR0913
    source: str,
    asked: str,
    result: Explanation | Outranked | RuledOut | Explanations | Contradiction | Refutation | Ended,
    style: Style,
    lines_of: Lines,
    *,
    spans: bool,
    over: Range,
) -> list[str]:
    """Write the block that shows why an atom holds, or not, in the answer set asked for.

    It is headed by what was `asked`, as it was written: the atom, `not` kept, the atoms an
    answer set shows, or the query that has no warrant. Asked of every answer set, it shows each
    in turn, then what cut the search short, if anything did.
    """
    pen = _Pen(style)
    lines = pen.heading(Role.NOTE, WHY, asked, source)
    match result:
        case Explanation() | Outranked():
            lines += _answered(result, style, lines_of, spans=spans, own=source, over=over)
        case Explanations():
            for at, each in enumerate(result.each):
                lines += [pen.margin("  |")] if at else []
                lines += _answered(each, style, lines_of, spans=spans, own=source, over=over)
            if result.cut is not None:
                lines += [pen.margin("  |"), pen.line(unfound(Ended(result.cut)))]
        case Contradiction():
            lines += contradiction_lines(result, style, spans=spans, own=source)
        case RuledOut():
            lines += ruled_out_lines(result, style, spans=spans, own=source)
        case _:
            lines.append(pen.line(unfound(result)))
    return [*lines, ""]


def _answered(  # noqa: PLR0913
    result: Explanation | Outranked,
    style: Style,
    lines_of: Lines,
    *,
    spans: bool,
    own: str,
    over: Range,
) -> list[str]:
    """Write why the roots hold, or not, in one answer set, or how the objective outranks them."""
    if isinstance(result, Outranked):
        return outranked_lines(result, style, lines_of, spans=spans, own=own, over=over)
    return explanation_lines(result, style, spans=spans, own=own, over=over)


def ask_lines(
    question: Question,
    query: All | Pattern,
    result: Answered | Refutation | Ended,
    style: Style,
    *,
    unknown: bool = False,
) -> list[str]:
    """Write the block that shows a query's answer and the first answer set giving each value.

    A query with variables shows its bindings instead, one a line, those `unknown` if asked.
    """
    pen = _Pen(style)
    lines = pen.heading(Role.NOTE, ASK, queried(query), question.source)
    if not isinstance(result, Answered):
        return [*lines, pen.line(unfound(result)), ""]
    if isinstance(result.answer, Answers):
        found = streamed(result, result.answer, unknown=unknown)
        return [*lines, *(pen.line(each) for each in found), ""]
    return [*lines, *_answering(pen, question, cast("All", query), result, result.answer), ""]


def warrant_lines(
    source: str, warrant: Warrant, style: Style, lines_of: Lines, *, spans: bool
) -> list[str]:
    """Write the block that shows a warrant, headed `why:` and the instance it is of.

    It names the answer sets that witness the answer, each with its derivation, `spans` adding
    each rule as written, and, for an answer every answer set must give, what shows that none
    overturns it; then how the objective ranks what the query asks, if it outranks it.
    """
    pen = _Pen(style)
    instance = conjoined(warrant.query)
    lines = pen.heading(Role.NOTE, WHY, queried(instance), source)
    lines.append(pen.line(said(answering(warrant.answer))))
    for each, derivation in zip(warrant.taken(), warrant.derivations, strict=True):
        lines += [pen.answer_set(taken(each, instance, warrant)), pen.margin("  |")]
        lines += [*_tree(pen, derivation, spans=spans, own=source), pen.margin("  |")]
    lines += [pen.answer_set(unreached(each, instance)) for each in warrant.unreached]
    kept = overturned(warrant)
    lines += [] if kept is None else [pen.line(kept)]
    if warrant.outranked is not None:
        lines += ranking_lines(warrant.outranked, style, lines_of)
    if warrant.ruled_out is not None:
        lines += ruled_out_lines(warrant.ruled_out, style, spans=spans, own=source)
        lines.append(pen.margin("  |"))
    return [*lines, *(pen.line(each) for each in warranted(warrant, instance)), ""]


def _answering(
    pen: _Pen, question: Question, query: All, result: Answered, answer: Answer
) -> list[str]:
    """Write a ground query's answer, the answer sets that show it, and how to ask `why` of one."""
    shown = result.taken
    lines = [pen.line(said(answering(answer)))]
    lines += [pen.answer_set(taken(each, query, result)) for each in shown]
    lines += [pen.answer_set(unreached(each, query)) for each in result.unreached]
    lines += [pen.line(each) for each in cut_short(result)]
    alone = alone_of(query)
    if alone is not None and shown:
        helping = helped(shows_why(question, alone, shown[0], result.over))
        lines += [pen.margin("  |"), pen.line(helping)]
    return lines
