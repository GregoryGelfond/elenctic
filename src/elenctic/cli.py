"""The command line: a thin client over the library, one subcommand per kind of inquiry."""

import argparse
import io
import os
import re
import signal
import socket
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import IntEnum, StrEnum, auto
from fnmatch import fnmatch
from functools import cache, partial
from importlib import import_module
from math import inf
from pathlib import Path
from shutil import get_terminal_size
from types import MappingProxyType
from typing import Final, override

from elenctic.about import VersionExit, package
from elenctic.check import check
from elenctic.determination import Range, Refutation, Truncation, option
from elenctic.engine import common_root, held_root, loaded_libraries, shared_root
from elenctic.explanation import (
    Contradiction,
    Explanation,
    Explanations,
    Handle,
    Outranked,
    RuledOut,
)
from elenctic.human import (
    Argument,
    Format,
    Rendered,
    deprecated,
    internal_error,
    paged,
    refused,
    render_ask,
    render_run,
    render_why,
    reserved,
    source_lines,
    version,
)
from elenctic.inquiry import Ask, AskExit, Index, WhyExit, ask, why
from elenctic.json_view import inquiry_json, to_json
from elenctic.legend import SHOWN_ATOMS, Question, conjoined, signed
from elenctic.literals import Literal, Scenario, Symbol
from elenctic.mermaid_view import Chart, mermaid, of_answer_set, of_run, of_warrant
from elenctic.patterns import Pattern
from elenctic.presentation import (
    Environment,
    Pager,
    Presentation,
    Stream,
    Style,
    When,
    interactive,
    pager_of,
    resolve,
)
from elenctic.program import Fault, Locus, Program, regular_text
from elenctic.queries import read_query
from elenctic.query import All, Answered, AnswerMode, Not, Warrant, instance_of, variables_of
from elenctic.reader import suggestion
from elenctic.report import Entry, Exit, Internal, Run
from elenctic.search import Interrupt, Limit, Limits
from elenctic.session import ONE_BINDING, Session, evidenced, session
from elenctic.spans import (
    Diagnostic,
    Parsed,
    Severity,
    Span,
    failure,
    first_unlexable,
    note,
    unreadable,
)
from elenctic.syntax import binding_shape, read_asked, read_binding, read_scenario
from elenctic.tags import is_case, near_misses
from elenctic.theory import loaded_solvers
from elenctic.verdicts import Ended, Finding, Report
from elenctic.writer import queried

DEFAULT_MAX_SECONDS: Final = 30.0
DEFAULT_MAX_ANSWER_SETS: Final = 100_000


DEFAULT_MAX_DEPTH: Final = 3


DECIDED: Final = frozenset({"test", "explain", "why", "ask", "version"})
"""The subcommands that are built: a first argument that names one is a command, not a path."""
VERSION_FLAGS: Final = ("-V", "--version")
"""The option of the main parser that asks for `version`: valid before the command, never after."""
BARE: Final = frozenset({*VERSION_FLAGS, "-h", "--help"})
"""The options of the main parser that take no value."""

RESERVED = {"repl": "start an interactive session over a live program"}
"""The subcommands kept for later; each exits as a fault, with a note, until it is built."""


def _parsed_or_none[N: (int, float)](read: Callable[[str], N], text: str) -> N | None:
    try:
        return read(text)
    except ValueError:
        return None


def _limit_reader[N: (int, float)](
    read: Callable[[str], N], expected: str
) -> Callable[[str], N | Limit]:
    """Make the reader of a limit: `all`, or what is `expected` when positive."""

    def parse(text: str) -> N | Limit:
        if text == Limit.UNBOUNDED.value:
            return Limit.UNBOUNDED
        number = _parsed_or_none(read, text)
        if number is None or not 0 < number < inf:
            message = f"{text!r} is not {expected} or `all`"
            raise argparse.ArgumentTypeError(message)
        return number

    return parse


def _path_reader(*, directory: bool, otherwise: str) -> Callable[[str], Path]:
    """Make the reader of a path that is a `directory`, or is not one; else it is `otherwise`."""

    def parse(text: str) -> Path:
        path = _path(text)
        if path.is_dir() is not directory:
            message = f"`{text}` {otherwise}"
            raise argparse.ArgumentTypeError(message)
        return path

    return parse


_file = _path_reader(directory=False, otherwise="is a directory, not a `.lp` file")
"""Read the `PATH` of `why` and `ask`: one program, so not a directory."""
_directory = _path_reader(directory=True, otherwise="is not a directory")
"""Read the value of `--root`: a directory that exists."""


_seconds_limit = _limit_reader(float, "a positive number of seconds")
_answer_sets_limit = _limit_reader(int, "a positive integer")
_depth_limit = _limit_reader(int, "a positive integer")


def _index(text: str) -> int | Index:
    """Read an index of an answer set: a positive integer, or `all` for every one."""
    if text == Index.EVERY.value:
        return Index.EVERY
    number = _parsed_or_none(int, text)
    if number is None or number < 1:
        message = f"{text!r} is not a positive integer or `all`"
        raise argparse.ArgumentTypeError(message)
    return number


class _Parser(argparse.ArgumentParser):
    """A parser that knows its options, and the commands that read a query among its own."""

    asking: Mapping[str, _Parser] = MappingProxyType({})

    def takes(self, argument: str) -> bool:
        """Say whether `argument` is one of this parser's options, `--name` or `--name=value`."""
        name = argument.split("=", 1)[0]
        return any(name in action.option_strings for action in self._actions)


def _output_options(*, defaults: bool) -> _Parser:
    """Make the parser of the options that decide how output looks.

    The main parser and every command take them. Only the main parser holds the defaults: a
    command that sets nothing leaves what stands before it, and one that does override it.
    """
    options = _Parser(add_help=False)
    options.add_argument(
        "--color",
        choices=list(When),
        default=When.AUTO if defaults else argparse.SUPPRESS,
        metavar="WHEN",
        help="color output: auto (on a terminal), always or never (default: auto)",
    )
    options.add_argument(
        "--icons",
        nargs="?",
        choices=list(When),
        const=When.AUTO,
        default=When.NEVER if defaults else argparse.SUPPRESS,
        metavar="WHEN",
        help="show Nerd Font glyphs: auto (on a terminal), always or never; "
        "`--icons` alone is `--icons=auto`, a value is given as `--icons=WHEN` "
        "(default: never)",
    )
    return options


class View(StrEnum):
    """How a command writes what it found: `--format`."""

    TEXT = auto()
    JSON = auto()
    TUI = auto()
    """The interactive view, from the optional `elenctic[tui]` extra."""
    MERMAID = auto()
    """The explanations as a Mermaid flowchart: `explain` and `why`."""


DEPRECATED: Final = {"full": "--format text", "short": "--format text --short"}
"""The values of `--format` that 1.0 took, which 1.x still accepts with a note and 2.0 removes."""
INTERACTIVE: Final = "tui on a terminal when elenctic[tui] is installed, else text"
"""The default of `--format` for the commands that show evidence."""
CASE_OR_LIBRARY_HELP: Final = "name a case as a path, and a library with `--with`"
"""The help of a refusal that mixes up a case and a library."""


def _view(text: str) -> str:
    """Read the value of `--format`: a view, or a value 1.x still accepts."""
    if text in set(View) or text in DEPRECATED:
        return text
    message = f"{text!r} is not text, json, tui or mermaid"
    raise argparse.ArgumentTypeError(message)


def _written(command: argparse.ArgumentParser, written: str, default: str) -> None:
    """Give a command the options that choose how what it found is written."""
    command.add_argument(
        "--format",
        type=_view,
        metavar="text|json|tui|mermaid",
        help=f"how to write {written}: text, JSON, tui, the interactive view, or, for `explain` "
        f"and `why`, their explanations as a Mermaid flowchart (default: {default})",
    )
    command.add_argument(
        "--short",
        action="store_true",
        help="write each diagnostic on one line, `path:line:col: level: message` (text only)",
    )
    command.add_argument(
        "--json", action="store_true", help=f"write {written} as JSON (same as --format json)"
    )
    command.add_argument(
        "--no-pager",
        action="store_true",
        help="write text that fills the terminal all at once, not through a pager "
        "(`$PAGER`, else `less`)",
    )


def _limited(command: argparse.ArgumentParser) -> None:
    """Give a command that searches the limits of each search."""
    command.add_argument(
        option(Truncation.MAX_SECONDS),
        type=_seconds_limit,
        default=DEFAULT_MAX_SECONDS,
        metavar="SECONDS|all",
        help=f"time allowed per search, or `all` for no limit (default: {DEFAULT_MAX_SECONDS:g})",
    )
    command.add_argument(
        option(Truncation.MAX_ANSWER_SETS),
        type=_answer_sets_limit,
        default=DEFAULT_MAX_ANSWER_SETS,
        metavar="N|all",
        help="most answer sets read per search, or `all` for no limit (default: %(default)s)",
    )


def _checking(command: argparse.ArgumentParser, written: str, default: str) -> None:
    """Give a command that checks programs the options of `test`."""
    command.add_argument(
        "paths", nargs="+", type=Path, help=".lp files, or directories searched for them"
    )
    _written(command, written, default)
    command.add_argument("--verbose", "-v", action="store_true", help="list the claims that passed")
    _program_options(command, held=_CHECKED_ROOT, loaded="every case")
    _limited(command)


_CHECKED_ROOT: Final = (
    "with `--with`, the directory that holds every path and library; else each directory "
    "searched, or a named file's own directory"
)
_ASKED_ROOT: Final = (
    "with `--with`, the directory that holds PATH and every library; else PATH's own directory"
)


def _program_options(command: argparse.ArgumentParser, *, held: str, loaded: str) -> None:
    """Give a command that loads programs its root, the default `held`, and libraries.

    Each library is loaded with `loaded`: every case `test` checks, or the program asked.
    """
    command.add_argument(
        "--root",
        type=_directory,
        metavar="DIR",
        help="the directory every path, `--with` file and `#include` must lie under "
        f"(default: {held})",
    )
    command.add_argument(
        "--with",
        action="append",
        type=_path,
        default=[],
        dest="libraries",
        metavar="FILE",
        help=f"a library loaded with {loaded}, such as a base encoding; may be repeated",
    )
    command.add_argument(
        "--allow-python",
        action="store_true",
        help="run `#script (python)` blocks, each grounding's in a namespace of its own; they run "
        "code in elenctic's process (default: refused)",
    )


def _depth(command: argparse.ArgumentParser) -> None:
    """Give a command that explains the options of how deep and how fully it shows the tree."""
    command.add_argument(
        "--max-depth",
        type=_depth_limit,
        default=DEFAULT_MAX_DEPTH,
        metavar="N|all",
        help=(
            "how many absent atoms deep an explanation goes, or `all` for no limit "
            f"(default: {DEFAULT_MAX_DEPTH})"
        ),
    )
    command.add_argument(
        "--spans",
        action="store_true",
        help="show each rule as written, its place and its substitution, beneath its instance",
    )
    command.add_argument(
        "--shown-only",
        action="store_true",
        help="in the text and interactive views, draw only the atoms `#show` selects, those "
        "beneath a hidden atom in its place; atoms that do not hold, and aggregates, are drawn",
    )


def _asking(command: argparse.ArgumentParser, written: str) -> None:
    """Give a command that asks about one program its path and the options of its search."""
    command.add_argument("path", type=_file, metavar="PATH", help="the .lp file asked about")
    _written(command, written, INTERACTIVE)
    _program_options(command, held=_ASKED_ROOT, loaded="the program")
    command.add_argument(
        "--over",
        choices=list(Range),
        type=Range,
        default=Range.ALL,
        help="all the answer sets, or only the optimal ones (default: all)",
    )
    command.add_argument(
        "--assuming",
        type=_literal,
        metavar="L,...",
        help="literals assumed, `p` or `not p`, as `assuming { ... }` writes them",
    )
    _limited(command)


QUERY_HELP: Final = (
    "literals, `not` before any, `{ a, not -b }`, with variables `{ p(X), not q(X) }`, as "
    "`@query`; a full stop may end it"
)
"""The help of the `QUERY` that `ask` and `why` take."""


def _mode(command: argparse.ArgumentParser, default: AnswerMode | None) -> None:
    """Give a command that answers a query the `--mode` it answers in.

    A `default` of `None` lets the command tell the option given from one left out.
    """
    command.add_argument(
        "--mode",
        choices=list(AnswerMode),
        type=AnswerMode,
        default=default,
        help="default: the Gelfond\N{EN DASH}Kahl three-valued semantics, yes if true in every "
        "answer set, no if false in every one, else unknown; cautious: yes if true in every one, "
        "else not entailed; brave: yes if true in some, else none holds (default: default)",
    )


def _parser() -> _Parser:
    """Make the parser; its help and usage are colored as `argparse` does by default."""
    parser = _Parser(
        prog="elenctic",
        parents=[_output_options(defaults=True)],
        description="Test, debug and analyze answer set programs. "
        "With no command, the paths are tested: `elenctic PATH...` is `elenctic test PATH...`. "
        "`elenctic --version` and `elenctic -V` are `elenctic version`; they stand before "
        "the command, which does not take them.",
    )
    parser.add_argument(
        *VERSION_FLAGS,
        dest="show_version",
        action="store_true",
        help="print the version, as `version` does, and exit",
    )
    options = [_output_options(defaults=False)]
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    test = commands.add_parser(
        "test", parents=options, help="check programs against their contracts"
    )
    _checking(test, "the run", View.TEXT)
    explain = commands.add_parser(
        "explain", parents=options, help="check programs, and show why each failed claim fails"
    )
    _checking(explain, "the run, with the evidence", INTERACTIVE)
    _depth(explain)
    why = commands.add_parser(
        "why",
        parents=options,
        allow_abbrev=False,
        help="show what warrants a query's answer, or why an atom holds, or not, in an answer set",
    )
    _asking(why, "the warrant or the explanation")
    why.add_argument(
        "query",
        nargs="?",
        type=_literal,
        metavar="QUERY",
        help=f"{QUERY_HELP}; with --answer-set, one ground literal, `p(a)`, `not -p`, or none "
        "for the atoms the answer set shows",
    )
    why.add_argument(
        "--answer-set",
        type=_index,
        metavar="K|all",
        help="explain QUERY in the K-th answer set, counted from 1 among those --over reads, or "
        "in each with `all`, rather than warrant its answer; --mode and --binding are refused "
        "with it",
    )
    _mode(why, None)
    why.add_argument(
        "--binding",
        metavar="'X = V,...'",
        help="the binding of a query with variables whose answer is warranted, as `ask` writes "
        "it: `X = a, Y = 1`",
    )
    _depth(why)
    ask = commands.add_parser(
        "ask", parents=options, allow_abbrev=False, help="answer one query over the answer sets"
    )
    _asking(ask, "the answer")
    ask.add_argument("query", type=_literal, metavar="QUERY", help=QUERY_HELP)
    _mode(ask, AnswerMode.DEFAULT)
    ask.add_argument(
        "--unknown",
        action="store_true",
        help="show the bindings whose answer is unknown too, not only their count",
    )
    commands.add_parser(
        "version",
        parents=options,
        help="print the version, the license and the versions of clingo and clingcon",
    )
    for name, what in RESERVED.items():
        commands.add_parser(name, parents=options, help=f"{what} (reserved)").add_argument(
            "rest", nargs=argparse.REMAINDER
        )
    parser.asking = MappingProxyType({"why": why, "ask": ask})
    return parser


_LITERAL: Final = re.compile(r"-[a-z_(]")
"""How a classical literal starts, `-p(X)`, or a term in parentheses, `-(p)`: argparse would take
either for an option."""


def _literals(arguments: list[str], parser: _Parser) -> list[str]:
    """Keep a query given to `why` or `ask`, such as `-p(X)` or `--a`, from being read as an option.

    argparse reads an argument with a space in it as positional, so each one after the command
    that starts as a classical literal does, or with `--` and names none of the command's options
    (which take no abbreviation), gets a trailing space; the `_literal` type drops it again.
    """
    at = next((i for i, a in enumerate(arguments) if a in DECIDED), len(arguments))
    command = parser.asking.get(arguments[at]) if at < len(arguments) else None
    if command is None:
        return arguments
    ended = arguments.index("--") if "--" in arguments else len(arguments)
    return [
        f"{argument} " if at < index < ended and _queried(argument, command) else argument
        for index, argument in enumerate(arguments)
    ]


def _queried(argument: str, command: _Parser) -> bool:
    """Say whether an argument is a query though it starts as an option does."""
    if argument in BARE | {"--"} or command.takes(argument):
        return False
    return argument.startswith("--") or bool(_LITERAL.match(argument))


def _literal(text: str) -> str:
    """Take a literal as it was written, without the space `_literals` gave it."""
    return text.removesuffix(" ")


def _path(text: str) -> Path:
    """Take a path as it was written: one that starts as a literal does was given a space too."""
    return Path(_literal(text))


_EXACT: Final = frozenset({"why", "ask"})
"""The commands that take an option only by its full name."""


def _icons(argument: str, *, exact: bool) -> bool:
    """Say whether `argument` is a bare `--icons`, or, where abbreviations are taken, one of it."""
    if exact:
        return argument == "--icons"
    return argument.startswith("--i") and "--icons".startswith(argument)


def _command_at(arguments: Sequence[str]) -> int:
    """Find where the command stands: after the main parser's options, each with its value."""
    at = 0
    while at < len(arguments):
        argument = arguments[at]
        if argument in BARE or argument.startswith(("--color=", "--icons=")):
            at += 1
        elif argument == "--color":
            at += 2
        elif _icons(argument, exact=False):
            at += 1
        else:
            break
    return at


def _explicit_icons(argv: Iterable[str]) -> list[str]:
    """Name the value of a bare `--icons`, so it cannot take the next path.

    The main parser, `test` and `explain` take an abbreviation of it too; `why` and `ask` do not.
    """
    arguments = list(argv)
    ended = arguments.index("--") if "--" in arguments else len(arguments)
    at = _command_at(arguments)
    exact = at < len(arguments) and arguments[at] in _EXACT
    return [
        "--icons=auto"
        if index < ended and _icons(argument, exact=exact and index > at)
        else argument
        for index, argument in enumerate(arguments)
    ]


def _normalized(argv: Sequence[str]) -> list[str]:
    """Name the command: `test` unless one stands after the main parser's options."""
    arguments = _explicit_icons(argv)
    at = _command_at(arguments)
    if at >= len(arguments) or arguments[at] in {*DECIDED, *RESERVED}:
        return arguments
    return [*arguments[:at], "test", *arguments[at:]]


type _Source = tuple[Path, bool, Path]
"""A `.lp` path to check, whether the user named it, and its root."""


def _plan(
    paths: Sequence[Path], boundary: Path | None, libraries: Sequence[Path] = ()
) -> list[_Source | Entry]:
    """Return each path's sources in the order given; a path outside `boundary` is refused instead.

    So is a file named both as a path and as a library.
    """
    shared = {library.resolve() for library in libraries}
    return [item for path in paths for item in _placed(path, boundary, shared)]


def _placed(path: Path, boundary: Path | None, shared: set[Path]) -> list[_Source | Entry]:
    refusal = _misplaced(path, boundary, shared)
    return [*_sources(path, boundary)] if refusal is None else [refusal]


def _misplaced(path: Path, boundary: Path | None, shared: set[Path]) -> Entry | None:
    """Refuse a path outside `boundary`, or a file named with `--with` as well."""
    if boundary is not None and not path.resolve().is_relative_to(boundary):
        return _outside(path, boundary)
    if path.resolve() in shared:
        return _twice(path)
    return None


def _twice(path: Path) -> Entry:
    problem = failure(
        None,
        f"`{path}` is named both as a path and with `--with`",
        help=(CASE_OR_LIBRARY_HELP,),
    )
    return Entry(str(path), Fault(Locus.REQUEST, (problem,)))


def _boundary(
    paths: Sequence[Path], libraries: Sequence[Path], root: Path | None, home: Path | None
) -> Path | Entry | None:
    """Return the root every source is held to (`shared_root`), or its refusal as an entry."""
    held = shared_root(paths, libraries, root, home)
    if isinstance(held, Fault):
        return Entry(str(common_root(paths, libraries)), held)
    return held


def _refused_library(library: Path, boundary: Path | None) -> Entry | None:
    """Refuse a `--with` file outside the root, unreadable, or carrying a contract tag."""
    if boundary is not None and not library.resolve().is_relative_to(boundary):
        return _outside(library, boundary)
    program = _read(library)
    if isinstance(program, Fault):
        return Entry(str(library), program)
    if not is_case(program.text):
        return None
    problem = failure(
        None,
        f"`{library}` carries a contract tag",
        notes=("a `--with` file is a library: its claims would not be checked",),
        help=(CASE_OR_LIBRARY_HELP,),
    )
    return Entry(str(library), Fault(Locus.REQUEST, (problem,)), program.text)


def _planned(
    paths: Sequence[Path], libraries: Sequence[Path], root: Path | None, home: Path | None
) -> tuple[list[Entry], list[_Source | Entry]]:
    """Return the refusals of the root and the `--with` files, which stop the run, else its plan."""
    boundary = _boundary(paths, libraries, root, home)
    if isinstance(boundary, Entry):
        return [boundary], []
    refusals = [
        refusal
        for library in libraries
        if (refusal := _refused_library(library, boundary)) is not None
    ]
    return refusals, ([] if refusals else _plan(paths, boundary, libraries))


def _sources(path: Path, boundary: Path | None) -> list[_Source | Entry]:
    """Return the `.lp` files of `path` with their root: `boundary`, else the path's own.

    A directory the walk cannot read is refused where it stands, in the order of the paths: what
    it holds would otherwise go unchecked.
    """
    root = held_root(path, boundary)
    if not path.is_dir():
        return [(path, True, root)]
    found: dict[Path, _Source | Entry] = {}
    for at, error in _walked(path):
        if error is None:
            found[at] = (at, False, root)
        else:
            found[at] = Entry(str(at), Fault(Locus.REQUEST, (unreadable(str(at), error),)))
    return [found[at] for at in sorted(found)]


def _walked(path: Path) -> Iterator[tuple[Path, OSError | None]]:
    """Yield each `.lp` under `path`, as `rglob` finds it, and each directory it cannot read."""
    errors: list[OSError] = []
    for directory, folders, files in os.walk(path, onerror=errors.append):
        for name in (*folders, *files):
            if fnmatch(name, "*.lp"):
                yield Path(directory, name), None
        for error in errors:
            yield Path(error.filename or directory), error
        errors.clear()
    for error in errors:
        yield Path(error.filename or path), error


def _outside(path: Path, root: Path) -> Entry:
    problem = failure(
        None,
        f"`{path}` is outside the root {root}",
        help=("name paths under the root, or choose a root that holds them",),
    )
    return Entry(str(path), Fault(Locus.REQUEST, (problem,)))


def _read(path: Path, libraries: Sequence[Path] = ()) -> Program | Fault:
    """Read the program at `path`, loaded with `libraries`, or refuse it as unreadable."""
    try:
        return Program.read(path, libraries)
    except (OSError, UnicodeDecodeError) as error:
        return Fault(Locus.REQUEST, (unreadable(str(path), error),))


def _mistaken(text: str) -> tuple[str, tuple[str, ...]] | None:
    """Say which `@tag`s of `text` are not tags, with what each likely means; `None` if none."""
    missed = tuple(dict.fromkeys(near_misses(text)))
    if not missed:
        return None
    shown = ", ".join(f"`@{name}`" for name in missed)
    verb = "is not a tag" if len(missed) == 1 else "are not tags"
    return f"{shown} {verb}", tuple(tip for name in missed for tip in suggestion(name))


def _not_a_case(path: Path, text: str) -> Fault:
    """Refuse a named path that carries no contract tag."""
    if (refused := first_unlexable(text, str(path))) is not None:
        return Fault(Locus.PROGRAM, (refused,))
    mistaken = _mistaken(text)
    notes, helps = (
        ((), ("a contract-free `.lp` is a library; name a case, or walk a directory",))
        if mistaken is None
        else ((mistaken[0],), mistaken[1])
    )
    problem = failure(None, f"`{path}` carries no contract tag", notes=notes, help=helps)
    return Fault(Locus.REQUEST, (problem,))


def _walked_notes(sources: list[_Source]) -> tuple[Diagnostic, ...]:
    """Return notes for walked libraries whose `@tag` looks misspelled (forgotten cases)."""
    found: list[Diagnostic] = []
    for path, named, _root in sources:
        if named:
            continue
        try:
            text = regular_text(path)
        except OSError, UnicodeDecodeError:
            continue
        if is_case(text):
            continue
        if (mistaken := _mistaken(text)) is None:
            continue
        shown, helps = mistaken
        found.append(note(None, f"`{path}` carries no contract tag; {shown}", help=helps))
    return tuple(found)


@dataclass(frozen=True, slots=True)
class _Checking:
    """How each case of a run is checked: its search, its libraries, and the depth to explain to."""

    limits: Limits
    interrupt: Interrupt
    libraries: tuple[Path, ...]
    max_depth: int | Limit | None
    allow_python: bool


def _entry(path: Path, checking: _Checking, *, named: bool, root: Path) -> Entry | None:
    limits, interrupt, max_depth = checking.limits, checking.interrupt, checking.max_depth
    program = _read(path, checking.libraries)
    if isinstance(program, Fault):
        return Entry(str(path), program)
    if not is_case(program.text):
        if named:
            return Entry(program.source, _not_a_case(path, program.text), program.text)
        return None
    try:
        allow_python = checking.allow_python
        result = check(
            program, limits=limits, interrupt=interrupt, root=root, allow_python=allow_python
        )
        if isinstance(result, Report) and max_depth is not None:
            result = evidenced(
                result,
                program,
                limits=limits,
                interrupt=interrupt,
                max_depth=max_depth,
                allow_python=allow_python,
            )
    except Exception as error:  # noqa: BLE001
        return _recorded(program, Internal.of(error))
    return None if result is None else _recorded(program, result)


def _recorded(program: Program, result: Report | Fault | Internal) -> Entry:
    """Record what checking `program` came to, with what `_program` needs to read it again."""
    loaded = tuple(str(library) for library in loaded_libraries(program))
    return Entry(program.source, result, program.text, loaded)


def _program(entry: Entry) -> Program:
    """Return the program an entry was checked as: its text, loaded with its libraries."""
    path = Path(entry.source)
    return Program(entry.text or "", entry.source, path, tuple(map(Path, entry.libraries)))


def _checked(item: _Source | Entry, checking: _Checking) -> Entry | None:
    """Check a planned source, and explain it if a depth is given; a refusal stands as it is."""
    if isinstance(item, Entry):
        return item
    path, named, root = item
    return _entry(path, checking, named=named, root=root)


def _presentation(
    arguments: argparse.Namespace, environment: Environment, pager: Pager | None
) -> Presentation:
    """Decide once how each stream is written, and through which pager.

    `Stream.of` asks each stream. It governs elenctic's own report and diagnostics; the
    parser's help and usage are its own.
    """
    resolved = resolve(
        When(arguments.color),
        When(arguments.icons),
        environment,
        stdout=Stream.of(sys.stdout),
        stderr=Stream.of(sys.stderr),
    )
    shown_only = getattr(arguments, "shown_only", False)
    paging = not getattr(arguments, "no_pager", False) and interactive(
        environment, stdin=Stream.of(sys.stdin), stdout=Stream.of(sys.stdout)
    )
    return replace(
        resolved,
        stdout=replace(resolved.stdout, shown_only=shown_only),
        paging=pager if paging else None,
    )


@cache
def _deliveries() -> tuple[socket.socket, socket.socket]:
    """Open what counts each signal the process is sent, as it is sent.

    Python runs a handler only between its own steps: two SIGINTs sent while clingo grounds come
    to one call. The interpreter writes a byte here for each, so the handler can count them all.
    """
    reader, writer = socket.socketpair()
    reader.settimeout(0)
    writer.settimeout(0)
    signal.set_wakeup_fd(writer.fileno(), warn_on_full_buffer=False)
    return reader, writer


def _sent(reader: socket.socket) -> int:
    """Count the SIGINTs sent since the last count: at least the one being handled."""
    received = b""
    while True:
        try:
            chunk = reader.recv(256)
        except BlockingIOError:
            break
        if not chunk:
            break
        received += chunk
    return max(1, received.count(signal.SIGINT.to_bytes()))


def _sigint(interrupt: Interrupt) -> Callable[[int, object], None]:
    """First SIGINT asks the search to stop; a second restores the default handler and re-raises.

    Two sent before the handler runs, as while clingo grounds, are the second too.
    """
    reader, _ = _deliveries()

    def handle(_signum: int, _frame: object) -> None:
        if interrupt.pulled or _sent(reader) > 1:
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            signal.raise_signal(signal.SIGINT)
            return
        interrupt.pull()

    return handle


def _searching(arguments: argparse.Namespace) -> tuple[Limits, Interrupt]:
    """Take the limits of each search, and the interrupt the first SIGINT pulls.

    The interactive view's interrupt also stops the one call it cancels.
    """
    limits = Limits(max_seconds=arguments.max_seconds, max_answer_sets=arguments.max_answer_sets)
    interrupt = _calls() if arguments.view is View.TUI else Interrupt()
    signal.signal(signal.SIGINT, _sigint(interrupt))
    return limits, interrupt


def _calls() -> Interrupt:
    from elenctic.tui.calls import Calls  # noqa: PLC0415

    return Calls()


def _diagnosed(style: Style) -> Callable[[Fault | Internal, str | None, str], str]:
    """Write a refusal for the interactive view as the text view writes it, in its style."""
    shown = Presentation(style, style)

    def write(refusal: Fault | Internal, text: str | None, source: str) -> str:
        return refused(refusal, shown, source=source, text=text).stderr

    return write


type _Evidenced = Callable[[Entry, Finding, int | Limit], Finding | Fault | Internal]
"""Find a failed claim's evidence at a depth, the callable the interactive view is given."""


def _evidence_of(limits: Limits, interrupt: Interrupt, *, allow_python: bool) -> _Evidenced:
    """Find a failed claim's evidence for the interactive view, one session for each source."""
    opened: dict[str, Session | Fault] = {}

    def found(entry: Entry, finding: Finding, depth: int | Limit) -> Finding | Fault | Internal:
        try:
            if entry.source not in opened:
                program = _program(entry)
                solver = entry.result.solver if isinstance(entry.result, Report) else None
                opened[entry.source] = session(
                    program,
                    *(() if solver is None else (solver,)),
                    limits=limits,
                    interrupt=interrupt,
                    allow_python=allow_python,
                )
            each = opened[entry.source]
            if isinstance(each, Fault):
                return each
            return replace(finding, evidence=each.evidence(finding, max_depth=depth))
        except Exception as error:  # noqa: BLE001
            return Internal.of(error)

    return found


def _test(arguments: argparse.Namespace, presentation: Presentation, home: Path | None) -> Exit:
    """Check the paths; for `explain`, give each failed claim its evidence."""
    limits, interrupt = _searching(arguments)
    libraries = tuple(arguments.libraries)
    refusals, plan = _planned(arguments.paths, libraries, arguments.root, home)
    explaining = arguments.command == "explain"
    max_depth = arguments.max_depth if explaining and arguments.view is not View.TUI else None
    checking = _Checking(limits, interrupt, libraries, max_depth, arguments.allow_python)
    entries = [*refusals, *(_checked(item, checking) for item in plan)]
    run = Run(
        tuple(entry for entry in entries if entry is not None),
        notes=_walked_notes([item for item in plan if not isinstance(item, Entry)]),
    )
    if arguments.view is View.JSON:
        sys.stdout.write(to_json(run))
        return run.exit_code
    rendered = render_run(
        run,
        presentation,
        verbose=arguments.verbose,
        form=arguments.form,
        spans=getattr(arguments, "spans", False),
    )
    if arguments.view is View.MERMAID:
        _charted(of_run(run), rendered)
        return run.exit_code
    if arguments.view is View.TUI:
        evidence = _evidence_of(limits, interrupt, allow_python=arguments.allow_python)
        _show_run(run, arguments, presentation, evidence)
        sys.stderr.write(rendered.stderr)
        return run.exit_code
    _write(rendered, presentation)
    return run.exit_code


def _show_run(
    run: Run, arguments: argparse.Namespace, presentation: Presentation, evidence: _Evidenced
) -> None:
    """Show a run in the interactive view, which finds a claim's evidence when it is opened.

    `explain` opens each failed claim at the start.
    """
    from elenctic import tui  # noqa: PLC0415

    explaining = arguments.command == "explain"
    style = presentation.stdout
    shown = tui.run_view(
        run,
        style,
        command=arguments.command,
        subject=" ".join(map(str, arguments.paths)),
        lines_of=source_lines(None),
        diagnosed=_diagnosed(style),
        evidence=evidence,
        max_depth=arguments.max_depth if explaining else DEFAULT_MAX_DEPTH,
        every=not explaining or arguments.verbose,
        opened=explaining,
    )
    tui.show(shown, style)


_UNENCODABLE: Final = "backslashreplace"
"""How the output streams, and the pager's, write what their encoding cannot hold: escaped."""


def _write(rendered: Rendered, presentation: Presentation) -> None:
    """Write a text report: diagnostics, then the report, through a pager if it fills the terminal.

    A paged report is followed by a note on stderr, so that the note stays on the terminal. A
    pager that cannot start leaves the report to stdout, whole.
    """
    sys.stderr.write(rendered.stderr)
    pager = presentation.pager_for(rendered.stdout, get_terminal_size())
    if pager is not None and _paged(rendered.stdout, pager):
        sys.stderr.write(paged(presentation.stderr))
    else:
        sys.stdout.write(rendered.stdout)


def _paged(text: str, pager: Pager) -> bool:
    """Show text through the pager and say whether it ran.

    While it runs, `SIGPIPE` and `SIGINT` are ignored, as git ignores them: quitting the pager
    early is no signal to die of, nor an error, and `Ctrl-C` is the pager's to take.
    """
    try:
        child = subprocess.Popen(  # noqa: S603
            pager.command,
            stdin=subprocess.PIPE,
            env=dict(pager.environment),
            encoding=sys.stdout.encoding or "utf-8",
            errors=_UNENCODABLE,
        )
    except OSError:
        return False
    ignored = [signal.SIGINT, *([signal.SIGPIPE] if hasattr(signal, "SIGPIPE") else [])]
    before = {each: signal.signal(each, signal.SIG_IGN) for each in ignored}
    try:
        child.communicate(text)
    finally:
        for each, handler in before.items():
            signal.signal(each, handler)
    return True


def _charted(chart: Chart, rendered: Rendered) -> None:
    """Write explanations as a Mermaid flowchart; with none, it is empty, and the text is beside it.

    What the text view wrote to stdout says why there is nothing to draw: it goes to stderr. Beside
    a chart, a line on stderr notices each result it leaves out.
    """
    sys.stderr.write(rendered.stderr)
    sys.stdout.write(mermaid(chart.drawings))
    if not chart.drawings:
        sys.stderr.write(rendered.stdout)
        return
    sys.stderr.writelines(f"{each}\n" for each in chart.undrawn)


def _refuse[Outcome: IntEnum](
    command: str,
    refusal: Fault | Diagnostic,
    arguments: argparse.Namespace,
    presentation: Presentation,
    *,
    outcome: Outcome,
) -> Outcome:
    """Write the refusal of an argument, showing it as it was given, and exit `outcome`."""
    fault = refusal if isinstance(refusal, Fault) else Fault(Locus.REQUEST, (refusal,))
    if arguments.view is View.JSON:
        sys.stdout.write(_inquiry_json(command, fault, outcome, arguments))
        return outcome
    fault, text = _at_argument(arguments, fault, None)
    source = str(arguments.path)
    _write(
        refused(fault, presentation, form=arguments.form, source=source, text=text), presentation
    )
    return outcome


_OPTIONS: Final = {"over": "--over", "values": "--binding", "index": "--answer-set"}
"""The option that gives each parameter of `why` and `ask` the library places a fault at."""


def _optioned[Result](result: Result) -> Result:
    """Place a fault the library places at a parameter at the option that gives it."""
    if not isinstance(result, Fault):
        return result
    return replace(result, diagnostics=tuple(map(_at_option, result.diagnostics)))


def _at_option(diagnostic: Diagnostic) -> Diagnostic:
    """Place a diagnostic at the option for its parameter, and name the option in its help."""
    if diagnostic.span is None or diagnostic.span.source not in _OPTIONS:
        return diagnostic
    parameter, option = diagnostic.span.source, _OPTIONS[diagnostic.span.source]
    children = tuple(
        replace(child, message=child.message.replace(f"`{parameter}`", f"`{option}`"))
        if child.severity is Severity.HELP
        else child
        for child in diagnostic.children
    )
    return replace(diagnostic, span=replace(diagnostic.span, source=option), children=children)


_GIVEN: Final = {
    "QUERY": "query",
    "--binding": "binding",
    "--assuming": "assuming",
    "--answer-set": "answer_set",
    "--over": "over",
    "--mode": "mode",
}
"""The arguments a fault can be placed at, by their names in the arguments."""


def _given(arguments: argparse.Namespace, fault: Fault) -> tuple[str, str] | None:
    """Name the one argument every placed diagnostic of a fault is at, and the text it was given."""
    sources = {each.span.source for each in fault.diagnostics if each.span is not None}
    source = sources.pop() if len(sources) == 1 else None
    name = None if source is None else _GIVEN.get(source)
    value = None if name is None else getattr(arguments, name, None)
    return None if source is None or value is None else (source, str(value))


def _widened(arguments: argparse.Namespace, fault: Fault) -> tuple[Fault, Argument | None]:
    """Place a fault at the argument it is about, if it is about one, and give its text.

    A span that covers nothing names the argument a fault is about, by one who did not know the
    text it was given as: it is widened to all of it.
    """
    if (found := _given(arguments, fault)) is None:
        return fault, None
    source, given = found
    diagnostics = tuple(
        replace(each, span=Span.whole(each.span.source, given))
        if each.span is not None and each.span.start == each.span.end
        else each
        for each in fault.diagnostics
    )
    return Fault(fault.locus, diagnostics), Argument(source, given)


def _at_argument[Text: str | None](
    arguments: argparse.Namespace, fault: Fault, text: Text
) -> tuple[Fault, Argument | Text]:
    """Show a fault placed at an argument with the argument's text, else with `text`."""
    widened, given = _widened(arguments, fault)
    return widened, text if given is None else given


def _inquiry_json(
    command: str, result: object, outcome: IntEnum, arguments: argparse.Namespace
) -> str:
    """Write what `ask` or `why` found as JSON, a fault at an argument placed as the text is."""
    placed = _widened(arguments, result)[0] if isinstance(result, Fault) else result
    return inquiry_json(command, placed, outcome)


def _inquired(
    arguments: argparse.Namespace, home: Path | None
) -> tuple[Program, Path] | list[Entry]:
    """Read the program a question is about, planned as `test` plans a path; else the refusals."""
    path, libraries = arguments.path, arguments.libraries
    refusals, plan = _planned([path], libraries, arguments.root, home)
    refusals += [item for item in plan if isinstance(item, Entry)]
    if refusals:
        return refusals
    program = _read(path, libraries)
    if isinstance(program, Fault):
        return [Entry(str(path), program)]
    _, _, root = next(item for item in plan if not isinstance(item, Entry))  # the file, read
    return program, root


def _refused_all[Outcome: IntEnum](
    command: str,
    refusals: list[Entry],
    arguments: argparse.Namespace,
    presentation: Presentation,
    outcome: Outcome,
) -> Outcome:
    """Write the refusals of what a question was asked about, each of its own file."""
    faults = [(entry, entry.result) for entry in refusals if isinstance(entry.result, Fault)]
    if arguments.view is View.JSON:
        fault = Fault(Locus.REQUEST, tuple(d for _, each in faults for d in each.diagnostics))
        sys.stdout.write(inquiry_json(command, fault, outcome))
        return outcome
    for entry, fault in faults:
        form, text = arguments.form, entry.text
        _write(
            refused(fault, presentation, form=form, source=entry.source, text=text), presentation
        )
    return outcome


_WARRANTING: Final = {"mode": "--mode", "binding": "--binding"}
"""The options only a query's warrant takes, by their names in the arguments."""


def _unused(arguments: argparse.Namespace) -> Diagnostic | None:
    """Refuse an option of a query's warrant given with `--answer-set`, where it does nothing."""
    if arguments.answer_set is None:
        return None
    found = next((f for k, f in _WARRANTING.items() if getattr(arguments, k) is not None), None)
    if found is None:
        return None
    message, where = f"`{found}` has no effect with `--answer-set`", Span.whole(found, "")
    return failure(
        where,
        message,
        label="no effect",
        help=(f"drop `{found}`, which only a query's warrant takes",),
    )


def _scenario(assumed: str | None) -> Parsed[Scenario]:
    """Read the assumptions shared by `ask` and `why`."""
    return frozenset() if assumed is None else read_scenario(assumed, "--assuming")


def _why(arguments: argparse.Namespace, presentation: Presentation, home: Path | None) -> WhyExit:
    """Warrant a query's answer, or explain an atom in the answer set asked for.

    The CLI only reads and writes.
    """
    inquired = _inquired(arguments, home)
    if isinstance(inquired, list):
        return _refused_all("why", inquired, arguments, presentation, WhyExit.FAULT)
    scenario = _scenario(arguments.assuming)
    if isinstance(scenario, Diagnostic):
        return _refuse("why", scenario, arguments, presentation, outcome=WhyExit.FAULT)
    unused = _unused(arguments)
    if unused is not None:
        return _refuse("why", unused, arguments, presentation, outcome=WhyExit.FAULT)
    if arguments.query is None and arguments.answer_set is None:
        return _refuse("why", _UNASKED, arguments, presentation, outcome=WhyExit.FAULT)
    if arguments.answer_set is None:
        return _warrant(arguments, presentation, inquired, scenario)
    return _explain(arguments, presentation, inquired, scenario)


_UNASKED: Final = failure(
    None,
    "`why` asks of a QUERY, or of an answer set `--answer-set` names",
    help=("give a QUERY, or explain the atoms an answer set shows with `--answer-set K|all`",),
)
"""The refusal of `why` given neither a query nor an answer set."""


def _explain(
    arguments: argparse.Namespace,
    presentation: Presentation,
    inquired: tuple[Program, Path],
    scenario: Scenario,
) -> WhyExit:
    """Explain an atom, or what the answer set shows, in the answer set asked for, or in each."""
    program, root = inquired
    read = _asked(arguments.query)
    if isinstance(read, Diagnostic):
        return _refuse("why", read, arguments, presentation, outcome=WhyExit.FAULT)
    wanted, asked = read
    explained = _Explaining(
        program, root, scenario, arguments.over, _searching(arguments), arguments.allow_python
    )
    result = explained(wanted, arguments.answer_set, arguments.max_depth)
    outcome = WhyExit.of(result)
    if arguments.view is View.JSON:
        sys.stdout.write(_inquiry_json("why", result, outcome, arguments))
        return outcome
    source = str(arguments.path)
    if arguments.view is View.MERMAID and not isinstance(result, Fault | Internal):
        shown = render_why(source, asked, result, presentation, spans=False, over=arguments.over)
        _charted(of_answer_set(asked, result, source, arguments.over), shown)
        return outcome
    if arguments.view is View.TUI and not isinstance(result, Fault | Internal):
        deeper = partial(explained, wanted, arguments.answer_set)
        _why_view(arguments, presentation, explained, _Found(asked, result, deeper))
        return outcome
    form, spans, over = arguments.form, arguments.spans, arguments.over
    text: str | Argument = program.text
    if isinstance(result, Fault):
        result, text = _at_argument(arguments, result, program.text)
    written = render_why(
        source, asked, result, presentation, form=form, spans=spans, over=over, text=text
    )
    _write(written, presentation)
    return outcome


def _asked(query: str | None) -> tuple[Literal | Not | None, str] | Diagnostic:
    """Read the literal `why` explains in an answer set, and its heading; none, for its atoms."""
    if query is None:
        return None, SHOWN_ATOMS
    read = read_asked(query, "QUERY")
    if isinstance(read, Diagnostic):
        return read
    atom, negated = read
    return (Not(atom) if negated else atom), signed(atom, negated=negated)


@dataclass(frozen=True, slots=True)
class _Explaining:
    """What explains a literal of `program` in one answer set, as `why --answer-set` does."""

    program: Program
    root: Path
    scenario: Scenario
    over: Range
    searching: tuple[Limits, Interrupt]
    allow_python: bool

    def __call__(
        self,
        literal: Literal | Not | None,
        index: int | Index,
        depth: int | Limit,
        expanded: frozenset[Handle] = frozenset(),
    ) -> (
        Explanation
        | Outranked
        | RuledOut
        | Explanations
        | Contradiction
        | Refutation
        | Ended
        | Fault
        | Internal
    ):
        """Explain `literal`, or what is shown, in the `index`-th answer set, `depth` deep.

        The conditions of the atoms `expanded` names are explained too.
        """
        limits, interrupt = self.searching
        try:
            return _optioned(
                why(
                    self.program,
                    literal,
                    index=index,
                    scenario=self.scenario,
                    over=self.over,
                    limits=limits,
                    interrupt=interrupt,
                    max_depth=depth,
                    root=self.root,
                    allow_python=self.allow_python,
                    expanded=expanded,
                )
            )
        except Exception as error:  # noqa: BLE001
            return Internal.of(error)


def _answer_view(
    arguments: argparse.Namespace,
    presentation: Presentation,
    query: All | Pattern,
    result: Answered | Warrant | Refutation | Ended,
    explaining: _Explaining,
) -> None:
    """Show what `ask` found, or `why`'s warrant, in the interactive view."""
    from elenctic import tui  # noqa: PLC0415

    style, text = presentation.stdout, explaining.program.text
    shown = tui.ask_view(
        _question(arguments),
        query,
        result,
        style,
        over=arguments.over,
        lines_of=source_lines(text),
        diagnosed=_diagnosed(style),
        why_of=explaining,
        max_depth=arguments.max_depth if arguments.command == "why" else DEFAULT_MAX_DEPTH,
        text=text,
        unknown=arguments.command == "ask" and arguments.unknown,
    )
    tui.show(shown, style)


def _warrant(
    arguments: argparse.Namespace,
    presentation: Presentation,
    inquired: tuple[Program, Path],
    scenario: Scenario,
) -> WhyExit:
    """Show what warrants a query's answer, or that of one binding, as `ask` answers it."""
    program, root = inquired
    query = read_query(arguments.query, "QUERY")
    if isinstance(query, Diagnostic):
        return _refuse("why", query, arguments, presentation, outcome=WhyExit.FAULT)
    values = _binding(arguments, query)
    if isinstance(values, Diagnostic):
        return _refuse("why", values, arguments, presentation, outcome=WhyExit.FAULT)
    explaining = _Explaining(
        program, root, scenario, arguments.over, _searching(arguments), arguments.allow_python
    )
    limits, interrupt = explaining.searching
    mode = AnswerMode.DEFAULT if arguments.mode is None else arguments.mode
    try:
        result: Warrant | Contradiction | Refutation | Ended | Fault | Internal = _optioned(
            why(
                program,
                query,
                values=values,
                mode=mode,
                scenario=scenario,
                over=arguments.over,
                limits=limits,
                interrupt=interrupt,
                max_depth=arguments.max_depth,
                root=root,
                allow_python=arguments.allow_python,
            )
        )
    except Exception as error:  # noqa: BLE001
        result = Internal.of(error)
    outcome = WhyExit.of(result)
    asked = conjoined(instance_of(query, values)) if values else query
    if arguments.view is View.JSON:
        sys.stdout.write(_inquiry_json("why", result, outcome, arguments))
    elif arguments.view is View.MERMAID and not isinstance(result, Fault | Internal):
        _chart_warrant(arguments, asked, result, presentation)
    else:
        _show_warrant(arguments, presentation, asked, result, explaining)
    return outcome


def _binding(arguments: argparse.Namespace, query: All | Pattern) -> Parsed[tuple[Symbol, ...]]:
    """Read the values of the binding `--binding` names, in the order of the query's variables."""
    variables = tuple(each.name for each in variables_of(query))
    text = arguments.binding
    if text is None and variables:
        name = f"name one with `--binding '{binding_shape(variables)}'`, as `ask` writes it"
        where = Span.whole("QUERY", "")
        return failure(where, ONE_BINDING, label="has variables", help=(name,))
    if text is None:
        return ()
    return read_binding(text, variables, "--binding")


def _show_warrant(
    arguments: argparse.Namespace,
    presentation: Presentation,
    query: All | Pattern,
    result: Warrant | Contradiction | Refutation | Ended | Fault | Internal,
    explaining: _Explaining,
) -> None:
    """Show `why`'s warrant as `ask`'s answer is shown, or why there is none as `why` shows it."""
    source, text, form = str(arguments.path), explaining.program.text, arguments.form
    interactive = arguments.view is View.TUI
    match result:
        case Warrant() if interactive:
            _answer_view(arguments, presentation, query, result, explaining)
        case Warrant():
            spans = arguments.spans
            shown = Question(source)
            _write(
                render_ask(shown, query, result, presentation, form=form, text=text, spans=spans),
                presentation,
            )
        case Fault():
            fault, given = _at_argument(arguments, result, text)
            _write(refused(fault, presentation, form=form, source=source, text=given), presentation)
        case Internal():
            _write(refused(result, presentation, form=form, source=source, text=text), presentation)
        case _ if interactive:
            unfound = _Found(queried(query), result, lambda _depth, _expanded: result)
            _why_view(arguments, presentation, explaining, unfound)
        case _:
            asked = queried(query)
            _write(
                render_why(
                    source, asked, result, presentation, form=form, spans=arguments.spans, text=text
                ),
                presentation,
            )


def _chart_warrant(
    arguments: argparse.Namespace,
    query: All | Pattern,
    result: Warrant | Contradiction | Refutation | Ended,
    presentation: Presentation,
) -> None:
    """Chart the derivations of a warrant; any other result has none, and its text goes beside."""
    source, form = str(arguments.path), arguments.form
    if isinstance(result, Warrant):
        text = render_ask(Question(source), query, result, presentation, form=form)
        _charted(of_warrant(result, source), text)
        return
    _charted(
        Chart(()),
        render_why(source, queried(query), result, presentation, form=form, spans=arguments.spans),
    )


type _Explained = (
    Explanation | Outranked | RuledOut | Explanations | Contradiction | Refutation | Ended
)
"""What `why` finds in an answer set, or in each, or why there is none."""


@dataclass(frozen=True, slots=True)
class _Found:
    """What `why` found for what was `asked`, and how to explain it `deeper`."""

    asked: str
    result: _Explained
    deeper: Callable[[int | Limit, frozenset[Handle]], _Explained | Fault | Internal]


def _why_view(
    arguments: argparse.Namespace,
    presentation: Presentation,
    explaining: _Explaining,
    found: _Found,
) -> None:
    """Show what `why` found in the interactive view: an explanation, or why there is none."""
    from elenctic import tui  # noqa: PLC0415

    style, text = presentation.stdout, explaining.program.text
    shown = tui.why_view(
        str(arguments.path),
        found.asked,
        found.result,
        style,
        over=explaining.over,
        lines_of=source_lines(text),
        diagnosed=_diagnosed(style),
        explained=found.deeper,
        max_depth=arguments.max_depth,
        text=text,
    )
    tui.show(shown, style)


def _asked_query(arguments: argparse.Namespace) -> Parsed[All | Pattern]:
    """Read the query `ask` was given; `--unknown` needs one with variables, in the default mode.

    Only the default mode answers `unknown`.
    """
    query = read_query(arguments.query, "QUERY")
    if isinstance(query, Diagnostic) or not arguments.unknown:
        return query
    if arguments.mode is not AnswerMode.DEFAULT:
        return failure(
            Span.whole("--mode", ""),
            f"the {arguments.mode} mode answers no binding `unknown`",
            label="not the default mode",
            help=("drop `--unknown`, which shows the unknown bindings of the default mode",),
        )
    if variables_of(query):
        return query
    return failure(
        Span.whole("QUERY", ""),
        "a query without variables has no unknown bindings to show",
        label="has no variables",
        help=("drop `--unknown`, which shows the unknown bindings of a query with variables",),
    )


def _ask(arguments: argparse.Namespace, presentation: Presentation, home: Path | None) -> AskExit:
    """Answer a query over the answer sets; the CLI only reads and writes."""
    inquired = _inquired(arguments, home)
    if isinstance(inquired, list):
        return _refused_all("ask", inquired, arguments, presentation, AskExit.FAULT)
    program, root = inquired
    scenario = _scenario(arguments.assuming)
    if isinstance(scenario, Diagnostic):
        return _refuse("ask", scenario, arguments, presentation, outcome=AskExit.FAULT)
    query = _asked_query(arguments)
    if isinstance(query, Diagnostic):
        return _refuse("ask", query, arguments, presentation, outcome=AskExit.FAULT)
    limits, interrupt = _searching(arguments)
    try:
        result: Ask | Internal = _optioned(
            ask(
                program,
                query,
                scenario=scenario,
                mode=arguments.mode,
                over=arguments.over,
                limits=limits,
                interrupt=interrupt,
                root=root,
                allow_python=arguments.allow_python,
            )
        )
    except Exception as error:  # noqa: BLE001
        result = Internal.of(error)
    outcome = AskExit.of(result)
    if arguments.view is View.JSON:
        sys.stdout.write(_inquiry_json("ask", result, outcome, arguments))
        return outcome
    if arguments.view is View.TUI and not isinstance(result, Fault | Internal):
        explaining = _Explaining(
            program, root, scenario, arguments.over, (limits, interrupt), arguments.allow_python
        )
        _answer_view(arguments, presentation, query, result, explaining)
        return outcome
    form, question = arguments.form, _question(arguments)
    text: str | Argument = program.text
    if isinstance(result, Fault):
        result, text = _at_argument(arguments, result, program.text)
    rendered = render_ask(
        question, query, result, presentation, form=form, text=text, unknown=arguments.unknown
    )
    _write(rendered, presentation)
    return outcome


def _question(arguments: argparse.Namespace) -> Question:
    """Name the file and the `--with`, `--root` and `--assuming` options needed to ask it again."""
    libraries = [("--with", str(each)) for each in arguments.libraries]
    root = [] if arguments.root is None else [("--root", str(arguments.root))]
    assumed = [] if arguments.assuming is None else [("--assuming", arguments.assuming)]
    options = tuple(word for pair in libraries + root + assumed for word in pair)
    return Question(str(arguments.path), options)


def _version(presentation: Presentation) -> VersionExit:
    sys.stdout.write(version(package(), loaded_solvers(), presentation.stdout))
    return VersionExit.REPORTED


def _reserved(arguments: argparse.Namespace, presentation: Presentation) -> Exit:
    sys.stderr.write(reserved(arguments.command, presentation.stderr))
    return Exit.FAULT


def _guarded[Outcome](
    run: Callable[[], Outcome], failed: Outcome, presentation: Presentation
) -> Outcome:
    """Run a command; a failure that no check anticipated is one line on stderr and `failed`."""
    try:
        return run()
    except Exception as error:  # noqa: BLE001
        sys.stderr.write(internal_error(error, presentation.stderr))
        return failed


type Outcome = Exit | VersionExit | WhyExit | AskExit
"""The outcome of a command: each has its own type, and its value is the status to exit with."""

FAULTS: Final[Mapping[str, Outcome]] = {
    "test": Exit.FAULT,
    "explain": Exit.FAULT,
    "why": WhyExit.FAULT,
    "ask": AskExit.FAULT,
}
"""The commands that write what they found, each with the outcome of a refused request."""


def _installed() -> bool:
    """Say whether the interactive view's extra is installed: whether its package imports."""
    try:
        import_module("elenctic.tui")
    except ModuleNotFoundError as error:
        if (error.name or "").partition(".")[0] in {"textual", "rich"}:
            return False
        raise
    return True


def _tui_refused(message: str, tip: str) -> Fault:
    return Fault(Locus.REQUEST, (failure(None, message, help=(tip,)),))


def _chosen(
    arguments: argparse.Namespace, presentation: Presentation, environment: Environment
) -> tuple[View, Format] | Fault:
    """Decide how a command writes what it found, from `--format`, `--json` and `--short`.

    With no `--format`, the commands that show evidence take the interactive view when its extra
    is installed and stdin and stdout are terminals; `test`, and every other case, takes text. A
    value 1.0 took is read as its new spelling, with a note.
    """
    form = Format.SHORT if arguments.short or arguments.format == "short" else Format.FULL
    named = _named(arguments, presentation)
    terminal = interactive(environment, stdin=Stream.of(sys.stdin), stdout=Stream.of(sys.stdout))
    if named is None:
        tui = arguments.command != "test" and terminal and _installed()
        return (View.TUI if tui else View.TEXT), form
    refusal = _refusal(arguments, named, terminal=terminal)
    return (View(named), form) if refusal is None else refusal


def _refusal(arguments: argparse.Namespace, named: str, *, terminal: bool) -> Fault | None:
    """Refuse a view the options ask for twice over, or the interactive view off a terminal."""
    if (conflict := _conflicting(arguments)) is not None:
        return Fault(Locus.REQUEST, (conflict,))
    if named == View.MERMAID and arguments.command in {"test", "ask"}:
        message = f"`--format mermaid` draws explanations, and `{arguments.command}` gives none"
        return Fault(Locus.REQUEST, (failure(None, message, help=(_DRAWN,)),))
    if named in {View.MERMAID, View.JSON} and getattr(arguments, "shown_only", False):
        verb = "draws" if named == View.MERMAID else "includes"
        message = f"`--shown-only` has no effect with `--format {named}`, which {verb} every atom"
        return Fault(Locus.REQUEST, (failure(None, message, help=(_SHOWN,)),))
    return _tui_refusal(terminal=terminal) if named == View.TUI else None


_DRAWN: Final = "use `explain` or `why`, or write `--format text`"
"""The help of a refusal to draw what is no explanation."""


_SHOWN: Final = "drop `--shown-only`, or write `--format text` or `--format tui`"
"""The help when a view includes every atom."""


def _conflicting(arguments: argparse.Namespace) -> Diagnostic | None:
    """Refuse `--short` of JSON, which has no short form, and `--json` with another view.

    1.0 took `--json` with `--format full`, `short` or `json`, and still does.
    """
    if arguments.short and (arguments.json or arguments.format == View.JSON):
        return failure(None, "a JSON document has no short form", help=("drop `--short`",))
    if arguments.json and arguments.format in {View.TEXT, View.TUI, View.MERMAID}:
        message = f"`--json` and `--format {arguments.format}` ask for two views"
        return failure(None, message, help=("drop one of them",))
    return None


def _named(arguments: argparse.Namespace, presentation: Presentation) -> str | None:
    """Name the view `--json` or `--format` asks for; a value 1.0 took is read anew, with a note.

    The note is written beside `--json` too, which 1.0 took with it, and which alone then asks
    for the same.
    """
    named: str | None = arguments.format
    if named in DEPRECATED:
        instead = "--json" if arguments.json else DEPRECATED[named]
        sys.stderr.write(deprecated(f"--format {named}", instead, presentation.stderr))
        named = View.TEXT
    return "json" if arguments.json else named


def _tui_refusal(*, terminal: bool) -> Fault | None:
    """Why `--format tui` cannot be shown: the extra is missing, or there is no terminal."""
    if not _installed():
        return _tui_refused(
            "`--format tui` needs the optional `elenctic[tui]` extra",
            "pip install 'elenctic[tui]'",
        )
    if not terminal:
        return _tui_refused(
            "`--format tui` needs a terminal on stdin and stdout",
            "write `--format text` to a pipe or a file",
        )
    return None


def _runner(
    command: str, arguments: argparse.Namespace, presentation: Presentation, home: Path | None
) -> tuple[Callable[[], Outcome], Outcome]:
    """Name what runs a command, and the outcome of a failure no check anticipated."""
    match command:
        case "test" | "explain":
            return (lambda: _test(arguments, presentation, home)), Exit.INTERNAL_ERROR
        case "why":
            return (lambda: _why(arguments, presentation, home)), WhyExit.INTERNAL_ERROR
        case "ask":
            return (lambda: _ask(arguments, presentation, home)), AskExit.INTERNAL_ERROR
        case "version":
            return (lambda: _version(presentation)), VersionExit.INTERNAL_ERROR
        case _:
            return (lambda: _reserved(arguments, presentation)), Exit.INTERNAL_ERROR


def _home(variables: Mapping[str, str]) -> Path | None:
    """Read the home directory a default root must not hold: `HOME`, resolved; none if unset."""
    home = variables.get("HOME")
    return Path(home).resolve() if home else None


class _Nowhere(io.TextIOBase):
    """A stream that takes what is written and keeps none of it, as the null device does."""

    @override
    def writable(self) -> bool:
        return True

    @override
    def write(self, text: str, /) -> int:
        return len(text)


def _reopened() -> None:
    """Give each standard stream the process started without one that is empty or keeps nothing.

    Python leaves a stream it found closed `None`, which nothing here can read or write. An output
    stream escapes what its encoding cannot hold, as the pager's does, so no verdict is lost to it.
    """
    if sys.stdin is None:
        sys.stdin = io.StringIO()
    if sys.stdout is None:
        sys.stdout = _Nowhere()
    if sys.stderr is None:
        sys.stderr = _Nowhere()
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors=_UNENCODABLE)


def main(argv: Sequence[str] | None = None) -> Outcome:
    """Run a command and return its outcome, which is the status to exit with.

    Run on the process's own command line (`argv` none), a closed stdout ends the process as it
    ends `ls` or `git`: by `SIGPIPE`, quietly, rather than as an error of elenctic's. A standard
    stream closed before it starts reads and writes nothing, and the outcome is the status still.
    """
    if argv is None and hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    _reopened()
    parser = _parser()
    arguments = parser.parse_args(
        _literals(_normalized(sys.argv[1:] if argv is None else argv), parser)
    )
    if arguments.command is None and not arguments.show_version:
        parser.error("the following arguments are required: COMMAND")
    variables = os.environ  # the one place that reads the environment
    environment = Environment.of(variables)
    presentation = _presentation(arguments, environment, pager_of(variables))
    command = "version" if arguments.show_version else str(arguments.command)
    if command in FAULTS:
        chosen = _chosen(arguments, presentation, environment)
        if isinstance(chosen, Fault):
            _write(refused(chosen, presentation), presentation)
            return FAULTS[command]
        arguments.view, arguments.form = chosen
    run, failed = _runner(command, arguments, presentation, _home(variables))
    return _guarded(run, failed, presentation)


if __name__ == "__main__":
    sys.exit(main())
