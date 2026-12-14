"""The pager: text that fills the terminal goes through one, as git runs its pager."""

import io
import os
import signal
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import override

import pytest

from elenctic import cli
from elenctic.cli import main
from elenctic.presentation import PLAIN, Pager, Presentation, pager_of
from paging import CHAIN, MISSING, SCRIPT, command

NOTE = (
    "note: paged long output; `--format tui` (`elenctic[tui]`) browses it better, "
    "`--no-pager` writes it all\n"
)

COMMANDS = {
    "test": ["test", CHAIN],
    "explain": ["explain", CHAIN, "--format", "text"],
    "why": ["why", CHAIN, "reach(d)", "--format", "text"],
    "ask": ["ask", CHAIN, "reach(d)", "--format", "text"],
}


class Terminal(io.StringIO):
    """A stream that is a terminal."""

    @override
    def isatty(self) -> bool:
        return True


class Shown:
    """What a tiny pager, a script that writes its input to a file, was shown and run with."""

    def __init__(self, out: Path) -> None:
        self.out = out

    @property
    def text(self) -> str | None:
        """What the pager was shown; none if it never ran."""
        return self.out.read_text(encoding="utf-8") if self.out.exists() else None

    @property
    def less(self) -> str | None:
        """The §LESS§ it ran with, or §<unset>§."""
        less = Path(f"{self.out}.less")
        return less.read_text(encoding="utf-8") if less.exists() else None


@pytest.fixture
def shown(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Shown:
    """Make a tiny pager the §PAGER§, and §LESS§ unset."""
    script = tmp_path / "pager.py"
    script.write_text(SCRIPT, encoding="utf-8")
    out = tmp_path / "shown"
    monkeypatch.setenv("PAGER", command(sys.executable, script, out))
    monkeypatch.delenv("LESS", raising=False)
    return Shown(out)


def test_these_tests_import_where_there_is_no_pseudo_terminal(tmp_path: Path) -> None:
    blocked = "import sys; sys.modules.update(termios=None, fcntl=None); import test_pager"
    here = Path(__file__).parent
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(here), str(here.parent / "scripts")])}
    found = subprocess.run(  # noqa: S603
        [sys.executable, "-c", blocked], cwd=tmp_path, env=env, capture_output=True, check=False
    )
    assert (found.returncode, found.stderr) == (0, b"")


def on_screen(monkeypatch: pytest.MonkeyPatch, rows: int, *, terminal: bool = True) -> None:
    """Make the terminal §rows§ tall and too wide to wrap; §terminal§ is stdin and stdout."""
    monkeypatch.setattr(cli, "get_terminal_size", lambda: os.terminal_size((1000, rows)))
    if terminal:
        monkeypatch.setattr(cli, "interactive", lambda *_a, **_k: True)


def whole(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    """Run a command that is never paged: its exit code, stdout and stderr."""
    code = int(main([*argv, "--no-pager"]))
    out, err = capsys.readouterr()
    return code, out, err


@pytest.mark.parametrize("name", COMMANDS)
def test_text_that_fills_the_terminal_goes_through_the_pager(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown, name: str
) -> None:
    argv = COMMANDS[name]
    code, text, _ = whole(argv, capsys)
    on_screen(monkeypatch, rows=2)
    assert main(argv) == code
    assert (shown.text, capsys.readouterr().out) == (text, "")


def test_text_that_fits_the_terminal_is_written_whole(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    argv = COMMANDS["explain"]
    _, text, _ = whole(argv, capsys)
    on_screen(monkeypatch, rows=len(text.splitlines()) + 1)
    main(argv)
    captured = capsys.readouterr()
    assert (shown.text, captured.out, captured.err) == (None, text, "")


def test_text_as_tall_as_the_terminal_leaves_no_room_for_the_prompt(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    argv = COMMANDS["explain"]
    _, text, _ = whole(argv, capsys)
    on_screen(monkeypatch, rows=len(text.splitlines()))
    main(argv)
    assert shown.text == text


def test_a_stream_that_is_not_a_terminal_is_never_paged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    argv = COMMANDS["explain"]
    _, text, _ = whole(argv, capsys)
    on_screen(monkeypatch, rows=2, terminal=False)
    main(argv)
    captured = capsys.readouterr()
    assert (shown.text, captured.out, captured.err) == (None, text, "")


@pytest.mark.parametrize(
    ("stdin", "stdout", "pages"), [(True, True, True), (False, True, False), (True, False, False)]
)
def test_a_text_is_paged_only_when_stdin_and_stdout_are_both_terminals(
    monkeypatch: pytest.MonkeyPatch, shown: Shown, *, stdin: bool, stdout: bool, pages: bool
) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    on_screen(monkeypatch, rows=2, terminal=False)
    monkeypatch.setattr(sys, "stdin", Terminal() if stdin else io.StringIO())
    monkeypatch.setattr(sys, "stdout", Terminal() if stdout else io.StringIO())
    main(COMMANDS["explain"])
    assert (shown.text is not None) is pages


def test_no_pager_writes_the_text_whole_on_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    argv = COMMANDS["explain"]
    _, text, _ = whole(argv, capsys)
    on_screen(monkeypatch, rows=2)
    main([*argv, "--no-pager"])
    captured = capsys.readouterr()
    assert (shown.text, captured.out, captured.err) == (None, text, "")


@pytest.mark.parametrize("name", ["explain", "why", "ask"])
def test_json_is_never_paged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown, name: str
) -> None:
    on_screen(monkeypatch, rows=2)
    main([*COMMANDS[name][:-2], "--json"])
    captured = capsys.readouterr()
    assert (shown.text, captured.out.startswith("{"), captured.err) == (None, True, "")


def test_the_charted_view_is_never_paged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    on_screen(monkeypatch, rows=2)
    main(["explain", CHAIN, "--format", "mermaid"])
    assert (shown.text, capsys.readouterr().out.startswith("flowchart")) == (None, True)


def test_the_interactive_view_is_never_paged(monkeypatch: pytest.MonkeyPatch, shown: Shown) -> None:
    from elenctic import tui  # noqa: PLC0415

    views: list[object] = []
    monkeypatch.setattr(tui, "show", lambda view, _style: views.append(view))
    on_screen(monkeypatch, rows=2)
    main(["explain", CHAIN])
    assert (shown.text, len(views)) == (None, 1)


def test_the_pager_is_shown_the_styling(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    argv = [*COMMANDS["explain"], "--color", "always"]
    _, styled, _ = whole(argv, capsys)
    on_screen(monkeypatch, rows=2)
    main(argv)
    assert (shown.text, "\x1b[" in styled) == (styled, True)


def test_the_pager_is_shown_no_styling_the_text_would_not_have(
    monkeypatch: pytest.MonkeyPatch, shown: Shown
) -> None:
    on_screen(monkeypatch, rows=2)
    main([*COMMANDS["explain"], "--color", "never"])
    assert "\x1b" not in (shown.text or "\x1b")


def test_less_is_left_alone_when_it_is_set(
    monkeypatch: pytest.MonkeyPatch, shown: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LESS", "-i")
    on_screen(monkeypatch, rows=2)
    main(COMMANDS["explain"])
    capsys.readouterr()
    assert shown.less == "-i"


def test_less_is_left_alone_when_it_is_set_to_nothing(
    monkeypatch: pytest.MonkeyPatch, shown: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LESS", "")
    on_screen(monkeypatch, rows=2)
    main(COMMANDS["explain"])
    capsys.readouterr()
    assert shown.less == ""


def test_less_is_frx_when_it_is_unset_and_only_for_the_pager(
    monkeypatch: pytest.MonkeyPatch, shown: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    on_screen(monkeypatch, rows=2)
    main(COMMANDS["explain"])
    capsys.readouterr()
    assert (shown.less, "LESS" in os.environ) == ("FRX", False)


@pytest.mark.parametrize("pager", ["cat", "", "  ", " cat "])
def test_cat_or_no_pager_at_all_writes_the_text_directly(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown, pager: str
) -> None:
    argv = COMMANDS["explain"]
    _, text, _ = whole(argv, capsys)
    monkeypatch.setenv("PAGER", pager)
    on_screen(monkeypatch, rows=2)
    main(argv)
    captured = capsys.readouterr()
    assert (shown.text, captured.out, captured.err) == (None, text, "")


@pytest.mark.parametrize("pager", ["/nonexistent/pager", '"unbalanced', "/"])
def test_a_pager_that_cannot_start_leaves_the_text_written_whole(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], pager: str
) -> None:
    argv = COMMANDS["explain"]
    code, text, _ = whole(argv, capsys)
    monkeypatch.setenv("PAGER", pager)
    on_screen(monkeypatch, rows=2)
    assert main(argv) == code
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == (text, "")


def test_a_note_follows_a_paged_text_on_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    on_screen(monkeypatch, rows=2)
    main(COMMANDS["explain"])
    captured = capsys.readouterr()
    assert (shown.text is not None, captured.out, captured.err) == (True, "", NOTE)


def test_a_paged_text_leaves_stderr_otherwise_as_it_was(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    argv = ["test", MISSING]
    _, _, bare = whole(argv, capsys)
    on_screen(monkeypatch, rows=1)
    main(argv)
    assert (shown.text is not None, capsys.readouterr().err) == (True, bare + NOTE)


def test_the_note_is_styled_by_the_style_of_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    on_screen(monkeypatch, rows=2)
    main([*COMMANDS["explain"], "--color", "always"])
    assert capsys.readouterr().err.startswith("\x1b[1;32mnote\x1b[0m: paged long output")
    assert shown.text is not None


def test_the_note_is_plain_when_stderr_is_not_a_terminal_though_stdout_is(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    on_screen(monkeypatch, rows=2)
    monkeypatch.setattr(sys, "stdout", Terminal())
    main(COMMANDS["explain"])
    assert (shown.text is not None, capsys.readouterr().err) == (True, NOTE)


def test_the_signals_are_as_they_were_after_the_pager(shown: Shown) -> None:
    pager = pager_of(os.environ)
    assert pager is not None
    handlers = {signal.SIGINT: signal.getsignal(signal.SIGINT)}
    if hasattr(signal, "SIGPIPE"):
        handlers[signal.SIGPIPE] = signal.getsignal(signal.SIGPIPE)
    assert cli._paged("text\n", pager) is True  # noqa: SLF001
    assert shown.text == "text\n"
    assert {each: signal.getsignal(each) for each in handlers} == handlers


def test_what_the_terminal_cannot_show_reaches_the_pager_escaped(
    monkeypatch: pytest.MonkeyPatch, shown: Shown
) -> None:
    class Narrow(Terminal):
        encoding = "ascii"

    on_screen(monkeypatch, rows=2)
    monkeypatch.setattr(sys, "stdout", Narrow())
    main(COMMANDS["explain"])
    text = shown.text or ""
    assert ("\\u2014" in text, "\u2014" in text) == (True, False)


@pytest.mark.skipif(not hasattr(signal, "SIGPIPE"), reason="SIGPIPE is not on this platform")
def test_sigpipe_is_as_it_was_after_the_pager(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    on_screen(monkeypatch, rows=2)
    before = signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    try:
        main(COMMANDS["explain"])
        after = signal.getsignal(signal.SIGPIPE)
    finally:
        signal.signal(signal.SIGPIPE, before)
    capsys.readouterr()
    assert (shown.text is not None, after) == (True, signal.SIG_DFL)


def test_a_platform_without_sigpipe_pages_all_the_same(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shown: Shown
) -> None:
    argv = COMMANDS["explain"]
    _, text, _ = whole(argv, capsys)
    on_screen(monkeypatch, rows=2)
    monkeypatch.delattr(signal, "SIGPIPE", raising=False)
    main(argv)
    assert (shown.text, capsys.readouterr().err) == (text, NOTE)


@pytest.mark.parametrize(
    ("variables", "expected"),
    [
        ({}, ("less",)),
        ({"PAGER": "less -R"}, ("less", "-R")),
        ({"PAGER": "more"}, ("more",)),
        ({"PAGER": '"my pager" -x'}, ("my pager", "-x")),
    ],
)
def test_the_pager_is_pager_else_less(variables: dict[str, str], expected: tuple[str, ...]) -> None:
    pager = pager_of(variables)
    assert pager is not None
    assert pager.command == expected


@pytest.mark.parametrize("pager", ["cat", "", "  ", " cat ", '"unbalanced'])
def test_there_is_no_pager_for_cat_nothing_or_what_does_not_read(pager: str) -> None:
    assert pager_of({"PAGER": pager}) is None


@pytest.mark.parametrize(
    ("variables", "less"), [({}, "FRX"), ({"LESS": "-i"}, "-i"), ({"LESS": ""}, "")]
)
def test_the_pager_runs_with_less_as_set_else_frx(variables: dict[str, str], less: str) -> None:
    pager = pager_of(variables)
    assert pager is not None
    assert pager.environment["LESS"] == less


def test_the_pager_runs_with_the_environment_it_is_given() -> None:
    pager = pager_of({"HOME": "/home/a", "PAGER": "more"})
    assert pager is not None
    assert dict(pager.environment) == {"HOME": "/home/a", "PAGER": "more", "LESS": "FRX"}


SCREEN = os.terminal_size((10, 4))
LESS: Mapping[str, str] = {}
PAGING = Presentation(PLAIN.stdout, PLAIN.stderr, paging=Pager(("less",), LESS))


@pytest.mark.parametrize(
    ("text", "pages"),
    [
        ("a\nb\n", False),
        ("a\nb\nc\n", False),
        ("a\nb\nc\nd\n", True),
        ("a\n" * 100, True),
        ("", False),
        ("0123456789\n", False),
        ("0123456789a\nb\nc\n", True),
        ("\x1b[1;31m012345\x1b[0m\nb\nc\n", False),
        ("\n\n\n\n", True),
    ],
)
def test_text_is_paged_when_its_rows_leave_no_line_for_the_prompt(
    text: str, *, pages: bool
) -> None:
    assert (PAGING.pager_for(text, SCREEN) is not None) is pages


@pytest.mark.parametrize(
    ("text", "pages"),
    [
        ("界界界界界界\nb\nc\n", True),
        ("界界界界界\nb\nc\n", False),
        ("012345678界\nb\nc\n", True),
        ("e\u0301" * 10 + "\nb\nc\n", False),
        ("0123456789\u200b\nb\nc\n", False),
        ("01234567890123456789\nb\n", False),
    ],
)
def test_rows_are_counted_in_the_cells_a_terminal_gives_each_character(
    text: str, *, pages: bool
) -> None:
    assert (PAGING.pager_for(text, SCREEN) is not None) is pages


def test_a_presentation_without_a_pager_never_pages() -> None:
    assert Presentation(PLAIN.stdout, PLAIN.stderr).pager_for("a\n" * 100, SCREEN) is None


@pytest.mark.parametrize("name", COMMANDS)
def test_the_help_names_no_pager(capsys: pytest.CaptureFixture[str], name: str) -> None:
    with pytest.raises(SystemExit):
        main([name, "--help"])
    assert "--no-pager" in capsys.readouterr().out


def test_a_command_that_writes_no_report_has_no_pager_flag(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["version", "--no-pager"])
    assert "unrecognized arguments: --no-pager" in capsys.readouterr().err
