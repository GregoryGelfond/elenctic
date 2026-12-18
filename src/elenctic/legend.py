"""The legend of the output: how each thing a view shows is marked, styled, worded and ordered.

One table for every view, as one representation of what elenctic found. The text view paints its
phrases, the JSON view lists sets in its order, and a later view reads the same entries: a view
decides only where things go.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum, auto
from shlex import join
from typing import Final, TypeIs, cast

from elenctic.branches import Again, Also, Line, More, Step
from elenctic.determination import (
    AnswerSet,
    NotThese,
    Range,
    Refutation,
    These,
    Truncation,
    Valuation,
    option,
)
from elenctic.explanation import (
    Aggregate,
    Blamed,
    Blocked,
    Bounds,
    Chosen,
    Contradiction,
    Correction,
    Counterexample,
    Derived,
    Disjunct,
    Explanation,
    Extremum,
    Fact,
    Minimality,
    Node,
    NoRule,
    NotChosen,
    Outranked,
    Paid,
    Reason,
    Rule,
    RuledOut,
    Sense,
    Support,
    TheoryAtom,
    Unexpanded,
    Unexplained,
    Uninstantiated,
    Unsupported,
)
from elenctic.glyphs import Glyph
from elenctic.literals import Assumption, Literal, Symbol
from elenctic.paint import Phrase, Piece, Role
from elenctic.query import (
    ANSWERS,
    REFUTED,
    All,
    Answer,
    Answered,
    Answers,
    Held,
    Query,
    Taken,
    Truth,
    Unreached,
    Warrant,
    stream,
)
from elenctic.report import Run
from elenctic.search import Limit
from elenctic.spans import Severity, Span
from elenctic.substitution import Substitution
from elenctic.verdicts import Ended, Finding, Report, Verdict
from elenctic.writer import bound, braces

MARKS: Final[Mapping[Verdict, Glyph]] = {
    verdict: Glyph(nerd, f"[{verdict.name}]")
    for verdict, nerd in (
        (Verdict.PASS, "\uf058"),
        (Verdict.FAIL, "\uf057"),
        (Verdict.UNDECIDED, "\uf059"),
    )
}
"""The mark of a verdict on a claim: Nerd Fonts 3.5.1 `fa-check_circle`, `fa-times_circle`,
`fa-question_circle`."""

COPYRIGHT: Final = Glyph("\uf1f9", "\u00a9")
"""The mark of the copyright line: Nerd Fonts 3.5.1 `fa-copyright`, and the copyright sign."""

VERDICT_ROLES: Final[Mapping[Verdict, Role]] = {
    Verdict.PASS: Role.NOTE,
    Verdict.FAIL: Role.ERROR,
    Verdict.UNDECIDED: Role.WARNING,
}
SEVERITY_ROLES: Final[Mapping[Severity, Role]] = {
    Severity.ERROR: Role.ERROR,
    Severity.WARNING: Role.WARNING,
    Severity.NOTE: Role.NOTE,
    Severity.HELP: Role.HELP,
}
CUT_WORDS: Final[Mapping[Truncation, str]] = {
    Truncation.MAX_ANSWER_SETS: f"answer-set limit reached ({option(Truncation.MAX_ANSWER_SETS)})",
    Truncation.MAX_SECONDS: f"time limit reached ({option(Truncation.MAX_SECONDS)})",
    Truncation.INTERRUPTED: "interrupted",
}


def ended(cut: Ended) -> str:
    """Word what cut a search short."""
    unproven = "no optimum proven: " if cut.optimum_unproven else ""
    return f"{unproven}search ended: {CUT_WORDS[cut.cut]}"


def reported(report: Report) -> Phrase:
    """Word the heading of a source's findings: the source and its verdict."""
    return (
        Piece(report.source, Role.EMPHASIS),
        Piece(" — "),
        Piece(report.verdict.name, VERDICT_ROLES[report.verdict]),
    )


FAULTED: Final = "ERROR"
"""The verdict a source is shown with when it could not be checked."""


def faulted(source: str, diagnostics: int) -> Phrase:
    """Word the heading of a source that could not be checked: the source, and how many reasons."""
    return (
        Piece(source, Role.EMPHASIS),
        Piece(" — "),
        Piece(FAULTED, Role.ERROR),
        Piece(f" ({_plural(diagnostics, 'diagnostic')})", Role.REFERENCE),
    )


def judged(finding: Finding) -> Phrase:
    """Word a finding after its mark: its claim, the claim's line, and what was found."""
    detail = finding.detail
    span = finding.claim.span  # a claim is written in its case's own source
    return (
        Piece(f"{finding.claim_text} "),
        Piece(f"({_line(span, span.source)})", Role.MARGIN),
        Piece(f": {ended(detail) if isinstance(detail, Ended) else detail}"),
    )


def tally(run: Run) -> Phrase:
    """Word the summary of a run: how many sources passed, then how many did not, and why."""
    reports = [entry.result for entry in run.entries if isinstance(entry.result, Report)]
    counts = {v: sum(r.verdict is v for r in reports) for v in Verdict}
    faults = len(run.entries) - len(reports)
    rest = [
        Piece(f"{counts[v]} {v.value}", VERDICT_ROLES[v])
        for v in (Verdict.FAIL, Verdict.UNDECIDED)
        if counts[v]
    ]
    rest += [Piece(f"{faults} error", Role.ERROR)] if faults else []
    passed = Piece(f"{counts[Verdict.PASS]}/{len(run.entries)} passed", Role.EMPHASIS)
    return (passed, *(each for piece in rest for each in (Piece(", "), piece)))


def refuted(refutation: Refutation) -> str:
    """Word which assumptions clash, or that none is to blame."""
    match refutation:
        case These(core, minimal):
            shown = ", ".join(map(str, sorted(core)))
            caveat = "" if minimal else "; the search was truncated, so the core may not be minimal"
            return f"no answer set satisfies the assumptions ({shown}){caveat}"
        case NotThese():
            return "the program has no answer set, whatever is assumed"
        case _:
            return "the program has no answer set, and nothing is assumed"


def _is_row(value: object) -> TypeIs[tuple[Symbol, ...]]:
    """Say whether a value is a row of bindings: a tuple of symbols."""
    return isinstance(value, tuple) and all(
        isinstance(term, Symbol) for term in cast("tuple[object, ...]", value)
    )


def listed[T](items: Iterable[T]) -> list[T] | None:
    """List a set in its elements' own order, which every view lists it in; `None` if it has none.

    Literals and valuations have one: their symbols', so `p(2)` comes before `p(10)`; assumptions
    are ordered by literal, then sign, as a claim writes them; bindings by their symbols, in turn.
    """
    found = list(items)
    if found and all(_is_row(each) for each in found):
        return cast("list[T]", sorted(cast("list[tuple[Symbol, ...]]", found)))
    for kind in (Literal, Valuation, Assumption):
        if all(isinstance(each, kind) for each in found):
            return cast("list[T]", sorted(cast("list[Literal]", found)))
    return None


class Mark(StrEnum):
    """The kind of a line of evidence, which its glyph marks."""

    FACT = auto()
    DERIVED = auto()
    CHOSEN = auto()
    DISJUNCT = auto()
    MORE = auto()
    ABSENT = auto()
    AGGREGATE = auto()
    THEORY_ATOM = auto()
    SHARED = auto()
    UNEXPANDED = auto()
    OUTRANKED = auto()
    COUNTEREXAMPLE = auto()


EVIDENCE: Final[Mapping[Mark, Glyph]] = {
    mark: Glyph(nerd, plain)
    for mark, nerd, plain in (
        (Mark.FACT, "\uf1c0", ""),
        (Mark.DERIVED, "\uea8c", ""),
        (Mark.CHOSEN, "\uf074", ""),
        (Mark.DISJUNCT, "\uf126", ""),
        (Mark.MORE, "\uf055", ""),
        (Mark.ABSENT, "\uf05e", ""),
        (Mark.AGGREGATE, "\U000f04a0", ""),
        (Mark.THEORY_ATOM, "\uf1ec", ""),
        (Mark.SHARED, "\ueb36", "^"),
        (Mark.UNEXPANDED, "\uf141", "..."),
        (Mark.OUTRANKED, "\uf24e", ""),
        (Mark.COUNTEREXAMPLE, "\uf06e", ""),
    )
}
"""The mark of each kind of line of evidence: Nerd Fonts 3.5.1 `fa-database`, `cod-symbol_method`,
`fa-random`, `fa-code_fork`, `fa-plus_circle`, `fa-ban`, `md-sigma`, `fa-calculator`,
`cod-references`, `fa-ellipsis_h`, `fa-balance_scale`, `fa-eye`. Most plain forms are empty: the
words say it."""

_MARK_OF: Final[Mapping[type[Reason], Mark]] = {
    Derived: Mark.DERIVED,
    Chosen: Mark.CHOSEN,
    NotChosen: Mark.CHOSEN,
    Disjunct: Mark.DISJUNCT,
    Fact: Mark.FACT,
    Aggregate: Mark.AGGREGATE,
    Extremum: Mark.AGGREGATE,
    TheoryAtom: Mark.THEORY_ATOM,
    Unexpanded: Mark.UNEXPANDED,
}
"""The mark of each kind of reason; every other kind is marked absent."""


def mark(node: Node) -> Mark:
    """Name the mark a node's line starts with."""
    return _MARK_OF.get(type(node.reason), Mark.ABSENT)


def signed(atom: object, *, negated: bool) -> str:
    """Write an atom, or its default negation: as a step writes it, and as `why` was asked it."""
    return f"not {atom}" if negated else str(atom)


def _sign(node: Node) -> str:
    """Write a node's atom, or its negation if it does not hold."""
    return signed(node.atom, negated=not node.holds)


def _signed(node: Node) -> Piece:
    return Piece(_sign(node), Role.EMPHASIS if node.holds else Role.ERROR)


def label(node: Node) -> Phrase:
    """Write what a node's line starts with: its ground rule instance, or its atom."""
    match node.reason:
        case Derived(instance=instance) | Chosen(instance=instance):
            return (Piece(instance, Role.EMPHASIS),)
        case Disjunct(instance=instance) if node.holds:
            return (Piece(instance, Role.EMPHASIS),)
        case (
            Blocked(instance=instance)
            | NotChosen(instance=instance)
            | Disjunct(instance=instance)
            | Uninstantiated(instance=instance)
        ):
            return (Piece(instance),)
        case Fact():
            return (Piece(node.atom, Role.EMPHASIS),)
        case Unexpanded():
            return (Piece(_sign(node), Role.ERROR),)
        case _:
            return (_signed(node),)


def shared(node: Node) -> tuple[Phrase, Phrase]:
    """Write the label and the words of a node shown a second time."""
    return (_signed(node),), (Piece(f"shown above [{node.handle}]", Role.HELP),)


def _line(span: Span, own: str) -> str:
    """Name the line a span starts on: `line N` in the case's `own` source, else `file:N`."""
    line = span.start.line
    return f"line {line}" if span.source == own else f"{span.source}:{line}"


def _bounds(lower: int | None, upper: int | None) -> str:
    return f"{'' if lower is None else lower}..{'' if upper is None else upper}"


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


type _Founded = Support | NotChosen
"""A reason an atom holds by, or a choice that could have had it and did not."""


def _founded(reason: _Founded, own: str, *, holds: bool) -> Phrase:
    """Word a reason of a rule instance: a fact, or what the instance of a rule does."""
    match reason:
        case Fact(rule):
            return (Piece(f"fact, {_line(rule.span, own)}", Role.REFERENCE),)
        case Derived(rule):
            return (Piece(_line(rule.span, own), Role.REFERENCE),)
        case Chosen() | NotChosen() | Disjunct():
            return _unforced(reason, _line(reason.rule.span, own), holds=holds)


def words(node: Node, own: str) -> Phrase:
    """Word what a node's line says of it, after its label; `own` names the case's source."""
    match node.reason:
        case Fact() | Derived() | Chosen() | NotChosen() | Disjunct():
            return _founded(node.reason, own, holds=node.holds)
        case Aggregate(rule, _, _, _, value, guard) | Extremum(rule, _, _, _, value, guard):
            return (
                Piece(f"aggregate, {_line(rule.span, own)}:", Role.REFERENCE),
                Piece(" "),
                Piece(f"is {value}, needs {guard}", Role.ASIDE),
            )
        case TheoryAtom(_, assignment):
            verb = "holds" if node.holds else "fails"
            return (
                Piece(f"the theory {verb} under", Role.REFERENCE),
                Piece(" "),
                Piece(bound(assignment), Role.ASIDE),
            )
        case Blocked() | Uninstantiated():
            return _failing(node.reason, own)
        case _:
            return (_unfounded(node.reason, own),)


def _failing(reason: Blocked | Uninstantiated, own: str) -> Phrase:
    """Word an instance a literal blocks, or a rule no instance of which comes about."""
    where = Piece(f"{_line(reason.rule.span, own)}:", Role.REFERENCE)
    literal = Piece(reason.literal, Role.ERROR)
    if isinstance(reason, Blocked):
        return (where, Piece(" blocked by "), literal)
    return (where, Piece(" no instance, "), literal, Piece(" never holds"))


def _unforced(reason: Chosen | NotChosen | Disjunct, line: str, *, holds: bool) -> Phrase:
    """Word a choice or a disjunction that has the atom, or could have and has not."""
    if isinstance(reason, Disjunct):
        return _disjunct(line, reason.held, holds=holds)
    return _choice(reason, line)


def _choice(reason: Chosen | NotChosen, line: str) -> Phrase:
    """Word a choice made, or one that could have made the atom and did not."""
    bounded = reason.lower is not None or reason.upper is not None
    of = f" of {_bounds(reason.lower, reason.upper)}" if bounded else ""
    counted = Piece(f"({reason.chosen}{of} chosen)", Role.ASIDE)
    if isinstance(reason, Chosen):
        return (
            Piece(f"chosen, {line}", Role.REFERENCE),
            Piece(" "),
            counted,
        )
    return (
        Piece(f"{line}:", Role.REFERENCE),
        Piece(" "),
        Piece("not chosen", Role.WARNING),
        Piece(" "),
        counted,
    )


def _disjunct(line: str, held: int, *, holds: bool) -> Phrase:
    """Word a disjunct that holds, or one another disjunct of the same head holds in place of."""
    counted = Piece(f"({held} {'holds' if held == 1 else 'hold'})", Role.ASIDE)
    if holds:
        return (Piece(f"disjunct, {line}", Role.REFERENCE), Piece(" "), counted)
    return (
        Piece(f"{line}:", Role.REFERENCE),
        Piece(" "),
        Piece("another disjunct holds", Role.WARNING),
        Piece(" "),
        counted,
    )


def _unfounded(reason: Unsupported | NoRule | Unexpanded | Unexplained, own: str) -> Piece:
    """Word an atom no instance derives, or one the explanation stops at."""
    match reason:
        case Unsupported(candidates):
            return Piece(f"no rule fires ({_plural(candidates, 'candidate')})", Role.REFERENCE)
        case NoRule():
            return Piece("no rule instance can derive it", Role.REFERENCE)
        case Unexpanded(depth):
            return Piece(f"not expanded (depth {depth}); {_FURTHER}", Role.WARNING)
        case Unexplained(rule):
            where = "" if rule is None else f", {_line(rule.span, own)}"
            return Piece(f"not explained: no reason covers its rule yet{where}", Role.WARNING)


_FURTHER: Final = "`--max-depth` goes further"


def cited(reason: Reason) -> tuple[Rule, str] | None:
    """Name the rule a reason cites, and its substitution if it binds anything."""
    match reason:
        case (
            Derived(rule, substitution)
            | Chosen(rule, substitution)
            | NotChosen(rule, substitution)
            | Disjunct(rule, substitution)
            | Blocked(rule, substitution)
            | Uninstantiated(rule, substitution)
            | Aggregate(rule, substitution)
            | Extremum(rule, substitution)
        ):
            return rule, "" if not substitution.bindings else str(substitution)
        case Fact(rule):
            return rule, ""
        case _:
            return None


def cites(line: Line) -> tuple[Rule, str] | None:
    """Name the rule a line of the tree cites, and its substitution if it binds anything."""
    match line:
        case Step(node):
            return cited(node.reason)
        case Also(_, support):
            return cited(support)
        case Again() | More():
            return None


def depict(line: Line, own: str) -> tuple[Mark, Phrase, Phrase]:
    """Say how a line of the tree shows what it is: its mark, its label and its words.

    The one place a view learns what a kind of line looks like; `own` names the case's source.
    """
    match line:
        case Step(node):
            return mark(node), label(node), words(node, own)
        case Again(node):
            return Mark.SHARED, *shared(node)
        case Also(atom, support):
            held = atom if isinstance(support, Fact) else support.instance
            head = (Piece("also: ", Role.ASIDE), Piece(held, Role.EMPHASIS))
            return _MARK_OF[type(support)], head, _founded(support, own, holds=True)
        case More(count):
            more = Piece(f"and {count} more alternative{'' if count == 1 else 's'}", Role.ASIDE)
            return Mark.MORE, (more,), ()


def answer_set(index: int, read: int | None, over: Range = Range.ALL) -> str:
    """Name an answer set by its index among those read, of all or of the optima."""
    of = f" of {read}" if read is not None else ""
    return f"{'optimal ' if over is Range.OPTIMAL else ''}answer set {index}{of}"


def _shown(head: str, found: AnswerSet) -> Phrase:
    """Word an answer set after its name: what it shows, and the assignment it carries."""
    phrase = (Piece(head, Role.EMPHASIS), Piece(f": {braces(found.shown)}"))
    if not found.assignment:
        return phrase
    return (*phrase, Piece(" "), Piece(f"where {bound(found.assignment)}", Role.ASIDE))


def counterexample(found: Counterexample, over: Range | None) -> Phrase:
    """Word the answer set explained: one asked for `over` a range, else one a claim fails in."""
    named = answer_set(found.index, found.read, Range.ALL if over is None else over)
    return _shown(named if over is not None else f"counterexample: {named}", found.answer_set)


WHY: Final = "why"
"""The heading of what `why` explains."""
ASK: Final = "ask"
"""The heading of what `ask` answers."""
ANSWER: Final = "answer"

KEYS: Final[Mapping[str, str]] = {
    "up": "up",
    "down": "down",
    "open": "open",
    "close": "close",
    "go": "go to",
    "spans": "spans",
    "deeper": "deeper",
    "expand": "conditions",
    "shown": "shown only",
    "find": "find",
    "next": "next",
    "failures": "failures only",
    "every": "explain all",
    "keys": "keys",
    "back": "back",
    "quit": "quit",
}
"""The words of the interactive view's keys, by the action each one takes."""
FOOTER_PRIORITY: Final = (
    "quit",
    "back",
    "keys",
    "find",
    "deeper",
    "expand",
    "spans",
    "failures",
    "every",
    "next",
    "go",
    "open",
    "close",
    "shown",
)
"""The keys of the interactive view's footer, the one that matters most first: those a narrow
terminal keeps."""
PRESSED: Final[Mapping[str, str]] = {
    "up": "↑ k",
    "down": "↓ j",
    "open": "→ l",
    "close": "← h",
    "go": "enter",
    "spans": "s",
    "deeper": "+",
    "expand": "x",
    "shown": "o",
    "find": "/",
    "next": "n",
    "failures": "f",
    "every": "e",
    "keys": "?",
    "back": "esc",
    "quit": "q",
}
"""The keys of the interactive view as they are shown, by the action each one takes."""
CHROME: Final[Mapping[str, Role]] = {
    "frame": Role.MARGIN,
    "key": Role.HELP,
}
"""The roles of the interactive view's own parts: the pane's border, and a key. The guides are
drawn as the text view draws them, plain. The selected row takes no role: it is shown reversed, as
a terminal shows a selection, so each of its pieces reads as well as it does unselected and keeps
its own role's colour. The scrollbars are drawn quietly, in the terminal's grey."""


def titled(command: str, subject: str) -> Phrase:
    """Word the title of the interactive view: the command, and what it was asked of."""
    return (Piece(f"elenctic {command}", Role.EMPHASIS), Piece(f" · {subject}"))


FIND: Final = "find a literal"
"""The prompt of the interactive view's search."""
NOT_FOUND: Final = "not found"
NOTHING_DEEPER: Final = "no branch stops at its depth: there is nothing deeper"
NOTHING_TO_EXPAND: Final = "the selected step has no `not` condition left to explain"
"""What the interactive view says when asked to go deeper than a complete explanation."""
BENEATH: Final = "first step beneath:"
"""What the pane says above a rule cited below the selected row, when that row cites none."""
NO_STEP: Final = "no rule is cited here or beneath"
SEARCHING: Final = "searching"
"""What the interactive view shows while the library looks for more, until it finds it or `esc`."""
CANCELLED: Final = "search cancelled"
PENDING: Final[Phrase] = (
    Piece(SEARCHING, Role.ASIDE),
    Piece(" · "),
    Piece(PRESSED["back"], CHROME["key"]),
    Piece(" cancels"),
)
"""The title's note while the library looks for more: what it does, and the key that stops it."""


def keyed(actions: Sequence[str]) -> tuple[Phrase, ...]:
    """Word the keys of the interactive view, a line for each action: its key, then what it does."""
    width = max((len(PRESSED[action]) for action in actions), default=0)
    return tuple(
        (Piece(f"{PRESSED[action]:<{width}}", CHROME["key"]), Piece(f"  {KEYS[action]}"))
        for action in actions
    )


def answering(answer: Answer) -> Phrase:
    """Word the answer a query comes to over the answer sets."""
    return (Piece(ANSWER, Role.EMPHASIS), Piece(f": {worded(answer)}"))


def worded(answer: Answer) -> str:
    """Word an answer as it is said, `not entailed`, not as JSON names it."""
    return answer.value.replace("_", " ")


def taken(found: Taken, query: All, answered: Answered | Warrant) -> Phrase:
    """Word an answer a query takes in one answer set alone, and the first that gives it."""
    named = answer_set(found.index, answered.read, answered.over)
    return _shown(f"{_valued(found.answer, query)} in {named}", found.answer_set)


def unreached(found: Unreached, query: All) -> Phrase:
    """Word an answer a query takes in some answer set alone, past those the search read."""
    return (
        Piece(
            f"{_valued(found.answer, query)} in an answer set past the {found.read} read",
            Role.EMPHASIS,
        ),
        Piece(": "),
        Piece(ended(Ended(found.cut)), Role.WARNING),
    )


def cut_short(result: Answered) -> tuple[Phrase, ...]:
    """Word what cut the search, unless an answer past what it read already says so."""
    return () if result.cut is None or result.unreached else (unfound(Ended(result.cut)),)


_KEPT: Final[Mapping[tuple[Truth, Held], str]] = {
    (Truth.TRUE, Held.EVERYWHERE): "not true",
    (Truth.FALSE, Held.EVERYWHERE): "not false",
    (Truth.TRUE, Held.NOWHERE): "true",
}
"""What a query is in the answer sets that would overturn an answer every answer set must give."""


def overturned(warrant: Warrant) -> Phrase | None:
    """Word what shows that no answer set overturns an answer every one must give; else `None`.

    Over all of them it is the refutation of the program kept to those that would; over the
    optima, the search that read them all.
    """
    needed = REFUTED.get((warrant.mode, warrant.answer))
    if needed is None:
        return None
    if warrant.refutation is None:
        count = "" if warrant.read is None else f"{warrant.read} "
        return said((Piece(READ, Role.EMPHASIS), Piece(f": all {count}optimal answer sets")))
    kept = f"kept to the answer sets where it is {_KEPT[needed]}"
    return said(
        (Piece(REFUTATION, Role.EMPHASIS), Piece(f": {kept}, {refuted(warrant.refutation)}"))
    )


def conjoined(query: Query) -> All:
    """Take a ground query as the conjunction a block writes: itself, or of its one part."""
    return query if isinstance(query, All) else All((query,))


def alone_of(query: All) -> Literal | None:
    """Return the literal a query is of alone, if it is of one; `why` explains only such a query."""
    match query.parts:
        case (Literal() as alone,):
            return alone
        case _:
            return None


def _valued(answer: Answer, query: All) -> str:
    """Word the truth that gives `answer` in one answer set: of the query's literal, if alone."""
    alone = alone_of(query)
    match answer:
        case Answer.YES:
            return "true"
        case Answer.NO:
            return "false"
        case _ if alone is not None:
            return f"neither {alone} nor {alone.contrary}"
        case _:
            return "neither true nor false"


def streamed(result: Answered, found: Answers, *, unknown: bool) -> list[Phrase]:
    """Word a query's bindings as `stream` yields them: how many give each answer, then each.

    The last line says the stream ended, or what cut the search before it read every answer set.
    """
    if result.cut is not None:
        counts = f"{found.count(Answer.YES)} yes so far"
    else:
        counts = ", ".join(f"{found.count(each)} {worded(each)}" for each in ANSWERS[result.mode])
    hidden = not unknown and found.count(Answer.UNKNOWN) > 0
    aside = " (`--unknown` shows them)" if hidden else ""
    lines = [said((Piece("bindings", Role.EMPHASIS), Piece(f": {counts}{aside}")))]
    for each in stream(result, unknown=unknown):
        named = zip(found.variables, each.values, strict=True)
        values = ", ".join(f"{name} = {value}" for name, value in named)
        lines.append(said((Piece(worded(each.answer), Role.EMPHASIS), Piece(f": {values}"))))
    end = NO_MORE if result.cut is None else unfound(Ended(result.cut))
    return [*lines, end]


@dataclass(frozen=True, slots=True)
class Question:
    """The file a question was put to, and its `--with`, `--root` and `--assuming` options."""

    source: str
    options: tuple[str, ...] = ()


def shows_why(question: Question, literal: Literal, found: Taken, over: Range) -> str:
    """Word the help on asking `why` of the answer set a query was answered in, for a shell.

    It reads the program as the query's was read, so the answer set is the same one.
    """
    optimal = ("--over", "optimal") if over is Range.OPTIMAL else ()
    words = (
        "elenctic",
        "why",
        question.source,
        str(literal),
        "--answer-set",
        str(found.index),
        *optimal,
        *question.options,
    )
    return f"`{join(words)}` shows why"


EXPECTS_NONE: Final = "the program has this answer set, and the claim expects none"
SHOWS_NONE: Final = "the answer set shows no atom"
SHOWN_ATOMS: Final = "the atoms it shows"
"""What `why` explains in an answer set, given no literal."""


def rootless(over: Range | None) -> str:
    """Word an explanation of no root: a claim's, that expects no answer set, or `why`'s."""
    return EXPECTS_NONE if over is None else SHOWS_NONE


GUARANTEE: Final[Mapping[Minimality, str]] = {
    Minimality.NONE: "support is sound, not minimal",
    Minimality.SHORTEST: "support is sound and of least depth",
}
"""How an explanation's note words what it guarantees about its size."""


def stopped(max_depth: int | Limit) -> str:
    """Word the note on an explanation whose branches stop at its depth."""
    return f"some branches stop at depth {max_depth}; {_FURTHER}"


def guaranteed(explanation: Explanation) -> list[Phrase]:
    """Word the notes on an explanation: what its support guarantees, and where its branches stop.

    One that shows no support, as for `@expect unsat`, guarantees nothing of it, nor one with a
    step it could not explain.
    """
    unexplained = any(isinstance(each.reason, Unexplained) for each in explanation.nodes)
    notes = [GUARANTEE[explanation.minimality]] if explanation.nodes and not unexplained else []
    return [
        noted(each)
        for each in notes + ([] if explanation.complete else [stopped(explanation.max_depth)])
    ]


def warranted(warrant: Warrant, query: All) -> list[Phrase]:
    """Word the notes on a warrant: those on its derivations, each once, and on a lone witness.

    One answer set witnesses an `unknown` when the query is neither true nor false in it.
    """
    notes = dict.fromkeys(note for each in warrant.derivations for note in guaranteed(each))
    if warrant.answer is not Answer.UNKNOWN or len(warrant.witnesses) != 1:
        return list(notes)
    alone = alone_of(query)
    unsettled = (
        "the query is neither true nor false in it"
        if alone is None
        else f"nothing derives {alone} or {alone.contrary} in it"
    )
    return [*notes, noted(f"one answer set shows both: {unsettled}")]


def heading(role: Role, word: str, subject: str) -> Phrase:
    """Word the opening of a block: what kind it is, in `role`, and what it is about."""
    return (Piece(word, role), Piece(": "), Piece(subject, Role.EMPHASIS))


def said(phrase: Phrase) -> Phrase:
    """Word a line that says something of the whole block."""
    return (Piece("=", Role.MARGIN), Piece(" "), *phrase)


def noted(words: str) -> Phrase:
    """Word a note on a block."""
    return (Piece(f"= {Severity.NOTE.value}:", Role.NOTE), Piece(f" {words}"))


def helped(words: str) -> Phrase:
    """Word a help on a block: what to run or write next."""
    return (Piece(f"= {Severity.HELP.value}:", Role.HELP), Piece(f" {words}"))


def unfound(result: Refutation | Ended) -> Phrase:
    """Word why there is nothing to show: the search ended, or there is no answer set."""
    if isinstance(result, Ended):
        return said((Piece(ended(result), Role.WARNING),))
    return said((Piece(REFUTATION, Role.EMPHASIS), Piece(f": {refuted(result)}")))


def written(rule: Rule, substitution: str) -> Phrase:
    """Word a rule as written, on one line, after its place, and the substitution of a step."""
    where = Piece(f"= {rule.span.source}:{rule.span.start.line}:", Role.REFERENCE)
    phrase = (where, Piece(f" {' '.join(rule.text.split())}"))
    return (*phrase, Piece(" "), Piece(substitution, Role.ASIDE)) if substitution else phrase


EVIDENCE_HEADING: Final = "evidence"
REFUTATION: Final = "refutation"
READ: Final = "read"
NO_MORE: Final = said((Piece("no more bindings", Role.ASIDE),))
"""The line that ends a query's bindings; Prolog's `false.` there would read as `no`."""
OUTRANKED: Final = "outranked: the objective ranks it below the optimum"
BLAMED: Final = "blamed"
RULED_OUT: Final = "ruled out"
CUT: Final = "; the search was cut, so they may not be minimal"
"""The caveat on constraints blamed by a search cut before it could shrink them."""


def blaming(contradiction: Contradiction) -> tuple[Phrase, Phrase]:
    """Word why there is no answer set, then that the constraints beneath are to blame."""
    caveat = "" if contradiction.minimal else CUT
    words = f": these constraints together leave no answer set{caveat}"
    return unfound(contradiction.refutation), said((Piece(BLAMED, Role.ERROR), Piece(words)))


def ruling_out(ruled: RuledOut) -> Phrase:
    """Word what no answer set has, and that the constraints beneath together keep it out."""
    caveat = "" if ruled.minimal else CUT
    words = f": no answer set has {sought(ruled)}; these constraints together keep it out"
    return said((Piece(RULED_OUT, Role.ERROR), Piece(words + caveat)))


def needs(bounds: Bounds) -> str:
    """Word a choice instance's bounds and how its elements fall short of them, or exceed them.

    "needs 1..1, 0 candidates"; "needs 2..3, only 1 candidate"; "needs ..1, 2 of 3 candidates hold".
    """
    lower = "" if bounds.lower is None else str(bounds.lower)
    upper = "" if bounds.upper is None else str(bounds.upper)
    count, held = bounds.candidates, bounds.held
    noun = "candidate" if count == 1 else "candidates"
    if held is None or count == 0:
        found = f"{count} {noun}"
    elif isinstance(bounds.lower, int) and count < bounds.lower:
        found = f"only {count} {noun}"
    else:
        found = f"{held} of {count} {noun} hold"
    return f"needs {lower}..{upper}, {found}"


DROPPED: Final = "dropped"
"""What a correction does to its instances, as blamed ones are blamed: the word for their firing."""
CORRECTION: Final = "correction"
OPTIMAL: Final = ": dropping these together is enough, with the fewest constraints, then instances"
FEWER: Final = ": dropping these together is enough; the search was cut, so fewer may be enough"
UNCORRECTED: Final = ": none found; the search was cut first"
SAME: Final = ": dropping the constraints blamed together is enough"
SAME_FEWER: Final = SAME + "; the search was cut, so fewer may be enough"
ABOVE: Final = "explained above"
"""The pointer under a corrected instance whose body was explained where it was blamed."""


def blamed(each: Blamed, without: str = BLAMED) -> tuple[Phrase, ...]:
    """Word a blamed instance: its rule and binding, its bounds, and whether it is shown firing.

    It fires where the instances it is `without`, blamed or dropped, are.
    """
    bindings = str(each.substitution) if each.substitution.bindings else ""
    phrases: list[Phrase] = [written(each.rule, bindings)]
    if each.bounds is not None:
        phrases.append((Piece("  "), Piece(needs(each.bounds), Role.EMPHASIS)))
    shown = (
        f"no answer set without the constraints {without} shows it firing"
        if each.explanation is None
        else f"its body holds where it fires, without the constraints {without}:"
    )
    phrases.append((Piece("  "), Piece(shown, Role.ASIDE)))
    return tuple(phrases)


def corrected_above(each: Blamed) -> tuple[Phrase, ...]:
    """Word a corrected instance explained where it was blamed: its line, then a pointer there."""
    rule, *rest = blamed(each, DROPPED)
    return (rule, *rest[:-1], (Piece("  "), Piece(ABOVE, Role.ASIDE)))


def instance(each: Blamed) -> tuple[Rule, Substitution, str]:
    """Name an instance by its rule, binding and ground text, to tell whether it was blamed as well.

    The text tells apart the instances of a pool, or an interval, that share a rule and binding.
    """
    return each.rule, each.substitution, each.instance


def correcting(correction: Correction | None, *, same: bool = False) -> Phrase:
    """Word what to drop for an answer set: the fewest constraints, then instances, if proven.

    When it is the `same` instances as those blamed, it says so, and lists none of them again.
    """
    match correction:
        case None:
            words = UNCORRECTED
        case Correction(optimal=True):
            words = SAME if same else OPTIMAL
        case _:
            words = SAME_FEWER if same else FEWER
    return said((Piece(CORRECTION, Role.NOTE), Piece(words)))


COST: Final = "cost"
OPTIMUM: Final = "optimum"


def assuming(literals: str) -> str:
    """Name the row of costs under the literals an objective outranks."""
    return f"assuming {literals}"


def priority(level: int) -> str:
    """Name a priority of an objective."""
    return f"priority {level}"


def possible(literals: str) -> str:
    """Word that some answer set has the literals an objective outranks."""
    return f"{literals} is possible: some answer set has it, the objective aside"


def differs(level: int) -> str:
    """Word the priority at which two costs first differ."""
    return f"first differs at {priority(level)}"


BOTH: Final = "#maximize and #minimize"
SUMS: Final = "clingo's minimized sums"
PAID: Final = "weak constraints paid differently:"


def mixing(levels: Sequence[int]) -> str:
    """Word that levels of an objective mix `#maximize` and `#minimize`, so show clingo's sums."""
    if len(levels) == 1:
        return f"{priority(levels[0])} mixes {BOTH}: its costs are {SUMS}"
    return f"priorities {', '.join(map(str, levels))} mix {BOTH}: their costs are {SUMS}"


def as_written(value: int, sense: Sense) -> int:
    """Give a cost as its level shows it: negated where the level is maximized, as written."""
    return -value if sense is Sense.MAXIMIZE else value


@dataclass(frozen=True, slots=True)
class Charge:
    """A weak-constraint instance one side of a ranking pays and the other does not.

    `more` is paid by the outranked side, rather than the optimum; `sense` is the level's.
    """

    payment: Paid
    more: bool
    sense: Sense

    @property
    def change(self) -> int:
        """What the instance adds to the outranked side's cost beyond the optimum's, as shown."""
        weight = self.payment.weight
        return as_written(weight if self.more else -weight, self.sense)


def charges(outranked: Outranked) -> tuple[Charge, ...]:
    """List what each side of a ranking pays that the other does not, the outranked side first."""
    sides = ((outranked.assuming_only, True), (outranked.optimum_only, False))
    return tuple(
        Charge(payment, more, outranked.sense_at(payment.priority))
        for payments, more in sides
        for payment in payments
    )


def paid(charge: Charge) -> Phrase:
    """Word a weak-constraint instance paid by one side only, by how much it moves the cost."""
    payment = charge.payment
    phrase = (Piece(f"{charge.change:+d} at {priority(payment.priority)}"),)
    if not payment.substitution.bindings:
        return phrase
    return (*phrase, Piece(" "), Piece(str(payment.substitution), Role.ASIDE))


_CELL: Final = 12
"""The width of a column of the table of costs."""


def sought(found: Outranked | RuledOut) -> str:
    """Name what is outranked, or ruled out: the literals to hold, then those that must not."""
    held = map(str, listed(found.literals) or ())
    lacked = (f"not {each}" for each in listed(found.lacking) or ())
    return ", ".join((*held, *lacked))


def ranking(outranked: Outranked) -> tuple[Phrase, ...]:
    """Word how the objective ranks what is sought: that it is possible, then the costs compared.

    The costs are a table: one column per priority, the one they first differ at in color.
    """
    literals = sought(outranked)
    pad = len(assuming(literals)) + 2
    cells = "".join(f"{priority(p):>{_CELL}}" for p in outranked.priorities)

    def row(name: str, cost: tuple[int, ...], role: Role) -> Phrase:
        cost_cells = (
            Piece(
                f"{as_written(v, s):>{_CELL}}", role if p == outranked.priority else Role.EMPHASIS
            )
            for p, s, v in zip(outranked.priorities, outranked.senses, cost, strict=False)
        )
        return (Piece(f"  {name:<{pad}}"), *cost_cells)

    mixed = [
        p for p, s in zip(outranked.priorities, outranked.senses, strict=True) if s is Sense.MIXED
    ]
    return (
        (Piece("1", Role.MARGIN), Piece(f" {possible(literals)}")),
        (Piece("2", Role.MARGIN), Piece(f" {COST:<{pad}}{cells}")),
        row(assuming(literals), outranked.assuming, Role.ERROR),
        (
            *row(OPTIMUM, outranked.optimum, Role.NOTE),
            Piece("  "),
            Piece(differs(outranked.priority), Role.ASIDE),
        ),
        *(((Piece("  "), Piece(mixing(mixed), Role.ASIDE)),) if mixed else ()),
        (Piece("3", Role.MARGIN), Piece(f" {PAID}")),
    )


def _located(span: Span) -> Phrase:
    """Word where a span starts, as an arrow to it."""
    return (Piece(f" --> {span.source}:{span.start.line}:{span.start.column}", Role.MARGIN),)


def quoted(span: Span, lines: Sequence[str], role: Role, said: Phrase = ()) -> tuple[Phrase, ...]:
    """Quote the line a span starts on, with carets in `role` under the span, and what is `said`.

    Nothing if the line is not among `lines`.
    """
    if not 1 <= span.start.line <= len(lines):
        return ()
    number = str(span.start.line)
    pad = " " * len(number)
    after = (Piece(" "), *said) if said else ()
    before, carets = underlined(span)
    return (
        (Piece(f"{pad} |", Role.MARGIN),),
        (Piece(f"{number} |", Role.MARGIN), Piece(f" {lines[span.start.line - 1]}")),
        (Piece(f"{pad} |", Role.MARGIN), Piece(f" {before}"), Piece(carets, role), *after),
    )


def underlined(span: Span) -> tuple[str, str]:
    """Underline the line a span starts on: the spaces before its carets, and the carets.

    A span over several lines is marked by one caret where it starts.
    """
    width = max(1, span.end.column - span.start.column) if span.end.line == span.start.line else 1
    return " " * (span.start.column - 1), "^" * width


def paying(charge: Charge, lines: Sequence[str] | None) -> tuple[Phrase, ...]:
    """Word a weak-constraint instance one side pays: where its rule is, quoted when it can be."""
    payment = charge.payment
    span = payment.rule.span
    said = paid(charge)
    found = quoted(span, lines or (), Role.ERROR if charge.more else Role.NOTE, said)
    if found:
        return (_located(span), *found)
    return (
        _located(span),
        (Piece("  "), Piece("|", Role.MARGIN), Piece(f" {payment.rule.text} "), *said),
    )
