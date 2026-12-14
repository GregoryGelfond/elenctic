"""The human view of a run: text for a terminal, verdicts and summary apart from diagnostics.

Everything a program contributes is made legible before it is styled, so no program can steer the
terminal, and the styling that follows is never escaped.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path
from typing import Final

from elenctic.about import Package, Solvers
from elenctic.determination import Range, Refutation
from elenctic.display import legible
from elenctic.evidence_view import ask_lines, evidence_lines, warrant_lines, why_lines
from elenctic.explanation import (
    Contradiction,
    Explanation,
    Explanations,
    Outranked,
    RuledOut,
)
from elenctic.inquiry import Ask
from elenctic.legend import (
    COPYRIGHT,
    MARKS,
    SEVERITY_ROLES,
    VERDICT_ROLES,
    Question,
    judged,
    reported,
    tally,
    underlined,
)
from elenctic.paint import Role, paint
from elenctic.patterns import Pattern
from elenctic.presentation import Presentation, Style
from elenctic.program import Fault
from elenctic.query import All, Answered, Warrant
from elenctic.report import Entry, Internal, Run
from elenctic.spans import Child, Diagnostic, Position, Severity, Span, split_lines
from elenctic.verdicts import Ended, Finding, Report, Verdict


class Format(StrEnum):
    """How diagnostics are written for a human."""

    FULL = auto()
    SHORT = auto()


@dataclass(frozen=True, slots=True)
class Rendered:
    """A run as text, each line ending in a newline: verdicts and summary, and diagnostics."""

    stdout: str
    stderr: str


def _say(style: Style, role: Role, text: str) -> str:
    """Untrusted `text`, made legible and then styled; styling is never escaped."""
    return paint(style.color, role, legible(text))


def _line(finding: Finding, style: Style) -> str:
    verdict = finding.verdict
    mark = paint(style.color, VERDICT_ROLES[verdict], MARKS[verdict].shown(style.glyphs))
    return f"  {mark} {style.text(judged(finding))}"


def _header(diagnostic: Diagnostic, style: Style) -> str:
    severity = paint(style.color, SEVERITY_ROLES[diagnostic.severity], diagnostic.severity.value)
    return f"{severity}: {_say(style, Role.EMPHASIS, diagnostic.message)}"


def _short(diagnostic: Diagnostic, style: Style, source: str | None = None) -> str:
    """Today's one-line form: `path:l:c-c: level: message` when located."""
    severity = paint(style.color, SEVERITY_ROLES[diagnostic.severity], diagnostic.severity.value)
    message = legible(diagnostic.message)
    if diagnostic.span is None:
        if source:
            return f"{_say(style, Role.EMPHASIS, legible(source))}: {severity}: {message}"
        return f"{severity}: {message}"
    where = _say(style, Role.EMPHASIS, str(diagnostic.span))
    return f"{where}: {severity}: {message}"


def _margin(style: Style, text: str) -> str:
    return paint(style.color, Role.MARGIN, text)


def _caret_line(span: Span, label: str, style: Style, role: Role) -> str:
    pad, carets = underlined(span)
    marked = f"{pad}{paint(style.color, role, carets)}"
    if not label:
        return f"{_margin(style, '  |')} {marked}"
    return f"{_margin(style, '  |')} {marked} {legible(label)}"


@dataclass(frozen=True, slots=True)
class Argument:
    """The text an argument was given, which a span names by the argument's name, as `QUERY`."""

    name: str
    text: str


def _file_text(span: Span, text: str | Argument | None) -> str | None:
    """Return text for `span.source`: an argument's own, else the file on disk, else `text`.

    An argument is never read from a file, whatever the working directory holds.
    """
    if isinstance(text, Argument):
        if span.source == text.name:
            return text.text
        text = None
    try:
        path = Path(span.source)
        if path.is_file():
            return path.read_text(encoding="utf-8", newline="")
    except OSError:
        pass
    return text


def _snippet(diagnostic: Diagnostic, text: str | Argument | None, style: Style) -> list[str]:
    span = diagnostic.span
    if span is None:
        return []
    arrow = _margin(style, f" --> {legible(span.source)}:{span.start.line}:{span.start.column}")
    source_text = _file_text(span, text)
    if source_text is None:
        return [arrow]
    lines = split_lines(source_text)
    if not (1 <= span.start.line <= len(lines)):
        return [arrow]
    source_line, shown = _window(lines[span.start.line - 1], span)
    number = str(span.start.line)
    gutter = _margin(style, f"{number} |")
    role = SEVERITY_ROLES[diagnostic.severity]
    return [
        arrow,
        _margin(style, "  |"),
        f"{gutter} {legible(source_line)}",
        _caret_line(shown, diagnostic.label, style, role),
    ]


_WINDOW: Final = 160
"""The most characters of a line a snippet quotes; a longer line is cut around its span."""
_BEFORE: Final = 40
"""How many characters before a span a cut line keeps."""
_CUT: Final = "…"


def _window(line: str, span: Span) -> tuple[str, Span]:
    """Cut a long `line` to the part around where `span` starts, marking each cut with `…`.

    The span is moved with the text it marks, and ends where the part shown does.
    """
    if len(line) <= _WINDOW:
        return line, span
    first = max(0, min(span.start.column - 1 - _BEFORE, len(line) - _WINDOW))
    last = first + _WINDOW
    shown = (_CUT if first else "") + line[first:last] + (_CUT if last < len(line) else "")
    shift = first - (1 if first else 0)
    start = Position(span.start.line, span.start.column - shift)
    reach = len(shown) + 1 - (1 if last < len(line) else 0)
    one_line = span.end.line == span.start.line
    end = Position(span.end.line, min(span.end.column - shift, reach)) if one_line else span.end
    return shown, Span(span.source, start, end)


def _child_lines(children: tuple[Child, ...], style: Style) -> list[str]:
    lines: list[str] = []
    for child in children:
        role = SEVERITY_ROLES[child.severity]
        label = paint(style.color, role, f"= {child.severity.value}:")
        lines.append(f"{_margin(style, '  |')}")
        lines.append(f"  {label} {legible(child.message)}")
    return lines


def _full(
    diagnostic: Diagnostic, text: str | Argument | None, style: Style, source: str | None = None
) -> list[str]:
    """Render the rustc multi-line form: header, location, snippet, notes and help."""
    lines = [_header(diagnostic, style)]
    if diagnostic.span is not None:
        lines.extend(_snippet(diagnostic, text, style))
    elif source:
        lines.append(_margin(style, f" --> {legible(source)}"))
    lines.extend(_child_lines(diagnostic.children, style))
    return lines


def _diagnostic_lines(
    diagnostic: Diagnostic,
    text: str | Argument | None,
    style: Style,
    form: Format,
    source: str | None = None,
) -> list[str]:
    if form is Format.SHORT:
        return [_short(diagnostic, style, source)]
    return _full(diagnostic, text, style, source)


def _fault(
    fault: Fault,
    text: str | Argument | None,
    style: Style,
    form: Format,
    source: str | None = None,
) -> list[str]:
    lines = [
        line
        for diagnostic in fault.diagnostics
        for line in _diagnostic_lines(diagnostic, text, style, form, source)
    ]
    return lines or [str(fault.locus)]


def source_lines(text: str | None) -> Callable[[Span], Sequence[str] | None]:
    """Read the lines of the source a span is in: its file on disk, else `text`."""

    def lines_of(span: Span) -> Sequence[str] | None:
        found = _file_text(span, text)
        return None if found is None else split_lines(found)

    return lines_of


def _entry(entry: Entry, style: Style, *, verbose: bool, spans: bool) -> list[str]:
    match entry.result:
        case Report(findings=findings) as report if verbose or report.verdict is not Verdict.PASS:
            shown = [f for f in findings if verbose or f.verdict is not Verdict.PASS]
            lines_of = source_lines(entry.text)
            evidence = [
                line
                for finding in shown
                for line in evidence_lines(finding, style, lines_of, spans=spans)
            ]
            return [
                style.text(reported(report)),
                *(_line(finding, style) for finding in shown),
                "",
                *evidence,
            ]
        case _:
            return []


def _summary(run: Run, style: Style) -> str:
    return style.text(tally(run))


def _lines(lines: list[str]) -> str:
    return "".join(f"{line}\n" for line in lines)


def _report_notes(run: Run, style: Style, form: Format) -> list[str]:
    """Lines for per-report lints and run-level notes."""
    lines = [
        line
        for entry in run.entries
        if isinstance(entry.result, Report)
        for lint in entry.result.lints
        for line in _diagnostic_lines(lint, entry.text, style, form)
    ]
    return lines + [
        line
        for diagnostic in run.notes
        for line in _diagnostic_lines(diagnostic, None, style, form)
    ]


def _fault_lines(run: Run, style: Style, form: Format) -> list[str]:
    """Lines for per-entry faults."""
    return [
        line
        for entry in run.entries
        if isinstance(entry.result, Fault)
        for line in _fault(entry.result, entry.text, style, form, entry.source)
    ]


def _internal_lines(run: Run, style: Style) -> list[str]:
    """One-line reports for failures of elenctic itself."""
    return [
        internal_error(entry.result, style).rstrip("\n")
        for entry in run.entries
        if isinstance(entry.result, Internal)
    ]


def render_run(
    run: Run,
    presentation: Presentation,
    *,
    verbose: bool = False,
    form: Format = Format.FULL,
    spans: bool = False,
) -> Rendered:
    """Write a run as text: each source that did not pass, with its claims that did not.

    The faults, which keep a source from being checked, are the diagnostics. Notes on queries
    that read a hidden literal are diagnostics too, and do not change the exit. `form` chooses
    the rustc multi-line form or today's one-line short form. A finding's evidence follows its
    source's verdicts; `spans` adds each rule as written beneath its instance.
    """
    stdout, stderr = presentation.stdout, presentation.stderr
    shown = [
        line
        for entry in run.entries
        for line in _entry(entry, stdout, verbose=verbose, spans=spans)
    ]
    stderr_lines = _report_notes(run, stderr, form) + _fault_lines(run, stderr, form)
    stderr_lines += _internal_lines(run, stderr)
    return Rendered(_lines([*shown, _summary(run, stdout)]), _lines(stderr_lines))


def refused(
    result: Fault | Internal,
    presentation: Presentation,
    *,
    form: Format = Format.FULL,
    source: str | None = None,
    text: str | Argument | None = None,
) -> Rendered:
    """Write why a question could not be answered, as diagnostics: a fault, or an internal error."""
    style = presentation.stderr
    if isinstance(result, Internal):
        return Rendered("", internal_error(result, style))
    return Rendered("", _lines(_fault(result, text, style, form, source)))


def render_why(  # noqa: PLR0913
    source: str,
    asked: str,
    result: Explanation
    | Outranked
    | RuledOut
    | Explanations
    | Contradiction
    | Refutation
    | Ended
    | Fault
    | Internal,
    presentation: Presentation,
    *,
    form: Format = Format.FULL,
    spans: bool,
    over: Range = Range.ALL,
    text: str | Argument | None = None,
) -> Rendered:
    """Write what `why` found, headed by what was `asked`, or why it could not look."""
    if isinstance(result, Fault | Internal):
        return refused(result, presentation, form=form, source=source, text=text)
    lines_of = source_lines(text if isinstance(text, str) else None)
    shown = why_lines(source, asked, result, presentation.stdout, lines_of, spans=spans, over=over)
    return Rendered(_lines(shown), "")


def render_ask(  # noqa: PLR0913
    question: Question,
    query: All | Pattern,
    result: Ask | Warrant | Internal,
    presentation: Presentation,
    *,
    form: Format = Format.FULL,
    text: str | Argument | None = None,
    unknown: bool = False,
    spans: bool = False,
) -> Rendered:
    """Write what `ask` found, or `why`'s warrant, or, as diagnostics, why it could not look."""
    if isinstance(result, Fault | Internal):
        return refused(result, presentation, form=form, source=question.source, text=text)
    style = presentation.stdout
    lints = result.lints if isinstance(result, Answered | Warrant) else ()
    noted = [
        line for each in lints for line in _diagnostic_lines(each, None, presentation.stderr, form)
    ]
    if isinstance(result, Warrant):
        lines_of = source_lines(text if isinstance(text, str) else None)
        shown = warrant_lines(question.source, result, style, lines_of, spans=spans)
    else:
        shown = ask_lines(question, query, result, style, unknown=unknown)
    return Rendered(_lines(shown), _lines(noted))


def reserved(command: str, style: Style) -> str:
    """Write the note on a command kept for later."""
    return (
        paint(style.color, Role.HELP, f"elenctic: `{command}` is reserved and not yet built") + "\n"
    )


def deprecated(old: str, new: str, style: Style) -> str:
    """Write the note on a spelling 1.x still accepts and 2.0 removes."""
    severity = paint(style.color, SEVERITY_ROLES[Severity.WARNING], Severity.WARNING.value)
    return f"{severity}: `{old}` is deprecated and removed in 2.0; write `{new}`\n"


def paged(style: Style) -> str:
    """Write the note that a long text went through a pager, and what else shows it."""
    severity = paint(style.color, SEVERITY_ROLES[Severity.NOTE], Severity.NOTE.value)
    return (
        f"{severity}: paged long output; `--format tui` (`elenctic[tui]`) browses it better, "
        "`--no-pager` writes it all\n"
    )


def internal_error(error: Exception | Internal, style: Style) -> str:
    """Write the one line for a failure of elenctic itself."""
    if isinstance(error, Internal):
        name, message = error.error_type, error.message
    else:
        name, message = type(error).__name__, str(error)
    return _say(style, Role.ERROR, f"elenctic: internal error: {name}: {message}") + "\n"


def version(package: Package, solvers: Solvers, style: Style) -> str:
    """Write the version text: the package and its copyright line, then the solvers loaded.

    The fields are made legible and the glyph is added after, as it would not survive that. The
    text is plain: it names no role, so `--color` leaves it alone.
    """
    mark = COPYRIGHT.shown(style.glyphs)
    holder = f"{mark} {package.year} {legible(package.holder)}"
    clingcon = "not installed" if solvers.clingcon is None else legible(solvers.clingcon)
    return _lines(
        [
            f"elenctic {legible(package.version)} | {holder} | {legible(package.license)}",
            f"clingo {legible(solvers.clingo)} | clingcon {clingcon}",
        ]
    )
