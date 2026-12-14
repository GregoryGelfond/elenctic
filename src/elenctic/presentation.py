"""How output looks: color and glyphs, decided once per stream from flags and environment."""

import os
import re
import shlex
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum, StrEnum, auto
from typing import Final, Protocol, Self, runtime_checkable

from elenctic.display import legible
from elenctic.glyphs import Glyphs
from elenctic.paint import Color, Phrase, paint


class When(StrEnum):
    """The choice `--color` and `--icons` ask for."""

    AUTO = auto()
    """On a terminal, unless `NO_COLOR` or `TERM=dumb` says otherwise."""
    ALWAYS = auto()
    NEVER = auto()


@runtime_checkable
class _Tty(Protocol):
    """The one thing elenctic asks of an output stream: whether it is a terminal."""

    def isatty(self) -> bool: ...


class Stream(Enum):
    """Where output goes."""

    TERMINAL = "terminal"
    REDIRECTED = "redirected"
    """A file or a pipe."""

    @classmethod
    def of(cls, stream: _Tty) -> Stream:
        return Stream.TERMINAL if stream.isatty() else Stream.REDIRECTED


@dataclass(frozen=True, slots=True)
class Environment:
    """Color cues from the environment."""

    no_color: bool
    """`NO_COLOR` is not empty."""
    dumb: bool
    """`TERM` is `dumb`."""

    @classmethod
    def of(cls, variables: Mapping[str, str]) -> Self:
        return cls(
            no_color=bool(variables.get("NO_COLOR")),
            dumb=variables.get("TERM") == "dumb",
        )


@dataclass(frozen=True, slots=True)
class Style:
    """How one stream is written."""

    color: Color
    glyphs: Glyphs
    shown_only: bool = False
    """An explanation's tree draws only the atoms its answer set shows, as `grow` hides them."""

    def text(self, phrase: Phrase) -> str:
        """Write a phrase for this stream: each piece made legible, then styled by its role."""
        return "".join(
            legible(piece.text)
            if piece.role is None
            else paint(self.color, piece.role, legible(piece.text))
            for piece in phrase
            if piece.text
        )


@dataclass(frozen=True, slots=True)
class Pager:
    """A program that shows text a screen at a time, run as git runs its pager."""

    command: tuple[str, ...]
    environment: Mapping[str, str]
    """What it runs with: the environment, and `LESS=FRX` unless `LESS` is set, so that `less` quits
    on one screen, keeps colors and leaves the text on screen."""


def pager_of(variables: Mapping[str, str]) -> Pager | None:
    """Name the pager the environment asks for: `PAGER`, else `less`; none for `cat` or nothing."""
    try:
        command = tuple(shlex.split(variables.get("PAGER", "less")))
    except ValueError:
        return None
    if command in {(), ("cat",)}:
        return None
    return Pager(command, {"LESS": "FRX", **variables})


@dataclass(frozen=True, slots=True)
class Presentation:
    """How both streams are written. Resolved once; a renderer reads nothing but this."""

    stdout: Style
    stderr: Style
    paging: Pager | None = None
    """The pager for text that fills the terminal: stdin and stdout are terminals,
    and `--no-pager` is not given."""

    def pager_for(self, text: str, screen: os.terminal_size) -> Pager | None:
        """Name the pager `text` goes through: it fills `screen`, leaving no row for the prompt."""
        return self.paging if _rows(text, screen.columns) >= screen.lines else None


_STYLING: Final = re.compile(r"\x1b\[[0-9;]*m")
"""A styling escape sequence, the only kind `paint` writes."""


def _rows(text: str, columns: int) -> int:
    """Count the rows `text` takes on a screen `columns` wide, a long line wrapping onto more."""
    return sum(_wrapped(_STYLING.sub("", line), columns) for line in text.splitlines())


def _wrapped(line: str, columns: int) -> int:
    """Count the rows a line takes as a terminal wraps it: a wide one that does not fit wraps."""
    rows, used = 1, 0
    for cells in map(_cells, line):
        if used + cells > columns:
            rows, used = rows + 1, 0
        used += cells
    return rows


_WIDE: Final = frozenset({"W", "F"})
"""The East Asian widths a terminal gives two cells."""
_UNSPACED: Final = frozenset({"Mn", "Me", "Cf"})
"""The categories a terminal gives no cell: marks that combine, and format characters."""


def _cells(character: str) -> int:
    """Count the cells a terminal gives a character: none, one, or two for a wide one.

    An ambiguous width counts one, as a terminal outside East Asian locales shows it.
    """
    if unicodedata.category(character) in _UNSPACED:
        return 0
    return 2 if unicodedata.east_asian_width(character) in _WIDE else 1


PLAIN: Final = Presentation(Style(Color.OFF, Glyphs.PLAIN), Style(Color.OFF, Glyphs.PLAIN))


def _color(when: When, stream: Stream, environment: Environment) -> Color:
    """Decide color: the choice, else `NO_COLOR`, `TERM=dumb`, then the stream."""
    if when is not When.AUTO:
        return Color.ON if when is When.ALWAYS else Color.OFF
    if environment.no_color or environment.dumb:
        return Color.OFF
    return Color.ON if stream is Stream.TERMINAL else Color.OFF


def _glyphs(when: When, stream: Stream) -> Glyphs:
    """Glyphs follow `--icons` and the stream alone; the environment does not touch them."""
    shown = when is When.ALWAYS or (when is When.AUTO and stream is Stream.TERMINAL)
    return Glyphs.NERD if shown else Glyphs.PLAIN


def interactive(environment: Environment, *, stdin: Stream, stdout: Stream) -> bool:
    """Say whether an app may take the terminal: stdin and stdout are terminals, not dumb ones."""
    return not environment.dumb and stdin is Stream.TERMINAL and stdout is Stream.TERMINAL


def resolve(
    color: When, icons: When, environment: Environment, *, stdout: Stream, stderr: Stream
) -> Presentation:
    """Decide how each stream is written."""

    def style(stream: Stream) -> Style:
        return Style(_color(color, stream, environment), _glyphs(icons, stream))

    return Presentation(style(stdout), style(stderr))
