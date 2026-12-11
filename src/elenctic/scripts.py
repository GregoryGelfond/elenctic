"""Python scripts in a program: refused unless allowed, and each grounding's run apart when allowed.

Clingo's own handler runs every `#script (python)` in `__main__`, shared by every program and
every grounding in the process. Elenctic hands its scripts to a language only it registers, and
runs each grounding's scripts in a fresh namespace of its own: no script sees another file's
definitions, or what an earlier grounding of the same program left behind.
"""

from collections.abc import Callable, Generator, Iterable, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy
from dataclasses import dataclass, field
from traceback import extract_tb, format_exception_only
from typing import Final, cast, override

from clingo.ast import AST, ASTType, Location
from clingo.script import Script, register_script
from clingo.symbol import Symbol

from elenctic.spans import Diagnostic, Position, Span, failure
from elenctic.tree import kind, name, placed, span

PYTHON: Final = "python"
"""The language of the scripts elenctic runs when they are allowed."""
_OWN: Final = "elenctic_python"
"""The language elenctic hands a Python script to, so that clingo's own handler never runs it."""
ALLOW_PYTHON: Final = (
    "allow Python scripts with `--allow-python` on the command line, "
    "`allow_python=True` in the library"
)
"""The help of the refusal of a Python script that was not allowed."""


@dataclass(slots=True)
class Scripting:
    """What the scripts of one grounding define, and the failure of the first that failed."""

    namespace: dict[str, object] = field(default_factory=dict[str, object])
    failed: Diagnostic | None = None


_RUNNING: Final[ContextVar[Scripting | None]] = ContextVar("elenctic_scripting", default=None)
"""The scripting of the grounding under way in this context; `None` when scripts are not allowed."""


def _running() -> Scripting:
    if (running := _RUNNING.get()) is None:
        message = "a Python script reached clingo where scripts are not allowed"
        raise RuntimeError(message)
    return running


def _raised(error: Exception, source: str) -> tuple[str, int | None]:
    """Say what a script raised, and the line of `source` it was raised at, if one is there."""
    if isinstance(error, SyntaxError):
        return f"SyntaxError: {error.msg}", error.lineno if error.filename == source else None
    lines = [frame.lineno for frame in extract_tb(error.__traceback__) if frame.filename == source]
    worded = format_exception_only(error)[-1].strip()
    return worded, lines[-1] if lines else None


def _line(source: str, code: str, line: int | None) -> Span | None:
    """Span line `line` of `code` as clingo would, in UTF-8 bytes; `None` past its end."""
    lines = code.split("\n")
    if line is None or not 1 <= line <= len(lines):
        return None
    return Span(source, Position(line, 1), Position(line, len(lines[line - 1].encode()) + 1))


class _Python(Script):
    """Run Python scripts in the namespace of the grounding under way."""

    @override
    def execute(self, location: Location, code: str) -> None:
        """Run a script's code, placed at the lines it was written on, and refuse a `main`."""
        running = _running()
        source = location.begin.filename
        padded = "\n" * (location.begin.line - 1) + code
        try:
            exec(compile(padded, source, "exec"), running.namespace)  # noqa: S102
        except Exception as error:
            worded, line = _raised(error, source)
            where = _line(source, padded, line) or placed(location)
            running.failed = failure(where, f"the script failed: {worded}", label="raised here")
            raise
        defines_main = callable(running.namespace.get("main"))
        if defines_main:
            running.failed = failure(
                placed(location),
                "a script's `main` is not run",
                label="defines `main`",
                notes=(
                    "elenctic grounds and solves the program itself; it never calls `main(ctl)`",
                ),
                help=("drop `main`, and leave grounding and solving to elenctic",),
            )
            raise RuntimeError(running.failed.message)

    @override
    def call(self, location: Location, name: str, arguments: Iterable[Symbol]) -> Iterable[Symbol]:
        """Call a script's function, and refuse what it returns unless it is a symbol or symbols."""
        running = _running()
        function = running.namespace[name]
        try:
            returned: object = cast("Callable[..., object]", function)(*arguments)
            symbols = _symbols(returned)
        except Exception as error:
            worded, line = _raised(error, location.begin.filename)
            at = f"{location.begin.filename}:{line}"
            notes = () if line is None else (f"raised at {at}",)
            running.failed = failure(
                placed(location), f"`@{name}` failed: {worded}", label="called here", notes=notes
            )
            raise
        return symbols

    @override
    def callable(self, name: str) -> bool:
        """Say whether the scripts of the grounding under way define a function `name`."""
        running = _RUNNING.get()
        return running is not None and callable(running.namespace.get(name))


def _symbols(returned: object) -> list[Symbol]:
    """Return what a function returned as symbols; raise `TypeError` if it is not symbols."""
    returned_type = type(returned).__name__
    if isinstance(returned, Symbol):
        return [returned]
    found = list(cast("Iterable[object]", returned)) if isinstance(returned, Iterable) else None
    symbols = [each for each in found or () if isinstance(each, Symbol)]
    if found is None or len(symbols) != len(found):
        message = f"returned {returned_type}, not a symbol or symbols"
        raise TypeError(message)
    return symbols


register_script(_OWN, _Python())


def unallowed(statements: Sequence[AST]) -> Diagnostic | None:
    """Refuse the first Python script of `statements`: none runs unless scripts are allowed."""
    script = next((each for each in statements if _is_python(each)), None)
    if script is None:
        return None
    return failure(
        span(script),
        "a Python script is not allowed",
        label="not run",
        notes=("a script runs its code in elenctic's own process",),
        help=(ALLOW_PYTHON,),
    )


def _is_python(statement: AST) -> bool:
    return kind(statement) is ASTType.Script and name(statement) == PYTHON


def handed(statement: AST) -> AST:
    """Hand a Python script to elenctic's own language; leave every other statement as it is.

    The script is copied and changed in place, never rebuilt, as `tree.renamed` says why.
    """
    if not _is_python(statement):
        return statement
    script = copy(statement)
    script.name = _OWN
    return script


@contextmanager
def scripting(*, allowed: bool) -> Generator[Scripting]:
    """Ground with a fresh namespace for the scripts, if `allowed`, and none to run in if not.

    The first failure of a scripting within another is the enclosing one's too.
    """
    enclosing = _RUNNING.get()
    running = Scripting()
    token = _RUNNING.set(running if allowed else None)
    try:
        yield running
    finally:
        _RUNNING.reset(token)
        if enclosing is not None and enclosing.failed is None:
            enclosing.failed = running.failed
