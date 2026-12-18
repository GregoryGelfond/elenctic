"""The interactive view: the same rows as the text view, the keys, and the choice of `--format`."""

import asyncio
import os
import re
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Iterator
from importlib.metadata import version
from pathlib import Path
from typing import Final

import pytest
from clingo import Number
from hypothesis import given, settings
from hypothesis import strategies as st
from rich.style import Style as Look

from elenctic import cli
from elenctic.branches import Again, Step
from elenctic.cli import main
from elenctic.contract import Solver
from elenctic.determination import Consistent
from elenctic.evidence_view import explanation_lines
from elenctic.explanation import Counterexample
from elenctic.glyphs import Glyphs
from elenctic.human import source_lines
from elenctic.inquiry import AskExit, WhyExit
from elenctic.legend import (
    BENEATH,
    CANCELLED,
    FOOTER_PRIORITY,
    KEYS,
    NO_STEP,
    NOTHING_DEEPER,
    NOTHING_TO_EXPAND,
    OUTRANKED,
    PAID,
    PENDING,
    PRESSED,
    SEARCHING,
    SUMS,
)
from elenctic.literals import Literal
from elenctic.paint import Color, Piece, Role, plain
from elenctic.presentation import Style
from elenctic.program import Program
from elenctic.report import Entry, Exit, Internal
from elenctic.search import Limit
from elenctic.session import Session, session
from runs import BOTH_MIXED, DUPLICATED, LEVELS, MAXIMIZED, MIXED, NEGATIVE
from test_explain_properties import ATOMS, RULES

textual = pytest.importorskip("textual")

from textual.dom import DOMNode  # noqa: E402
from textual.pilot import Pilot  # noqa: E402
from textual.widget import Widget  # noqa: E402
from textual.widgets import Footer, Static  # noqa: E402
from textual.widgets._footer import FooterKey  # noqa: E402

from elenctic import tui  # noqa: E402
from elenctic.tui import outline  # noqa: E402
from elenctic.tui.app import PANE, Keys, Outline, View, Viewer, Viewing, fit  # noqa: E402
from elenctic.tui.calls import Calls, call  # noqa: E402
from elenctic.tui.outline import Asking, Block, Drawn, Row  # noqa: E402
from elenctic.tui.rows import painted  # noqa: E402
from elenctic.tui.theme import NAME as THEME  # noqa: E402
from elenctic.tui.theme import _colored, theme  # noqa: E402

ROOT = Path(__file__).parent.parent
EXAMPLES = Path("docs/examples")
PLAIN = Style(Color.OFF, Glyphs.PLAIN)
EVIDENCE = ("absent.lp", "chain.lp", "laptop.lp", "late.lp", "team.lp")
GUIDES = re.compile(r"[│├└─]")


@pytest.fixture(autouse=True)
def _at_the_root(monkeypatch: pytest.MonkeyPatch) -> None:
    """Paths are named as the documentation names them, so each row reads the same anywhere."""
    monkeypatch.chdir(ROOT)


@pytest.fixture(autouse=True)
def _a_pager_is_installed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Put a `less` first on the path, so a text view that pages does so on every host alike."""
    stub = tmp_path / "bin" / "less"
    stub.parent.mkdir()
    stub.write_text("#!/bin/sh\ncat > /dev/null\n", encoding="utf-8")
    stub.chmod(0o755)
    monkeypatch.delenv("PAGER", raising=False)
    monkeypatch.setenv("PATH", f"{stub.parent}{os.pathsep}{os.environ['PATH']}")


def viewed(monkeypatch: pytest.MonkeyPatch, *argv: str) -> tuple[int, View, Style]:
    """Run a command with `--format tui` on a terminal, keeping the view it would show."""
    shown: list[tuple[View, Style]] = []
    with monkeypatch.context() as on_a_terminal:
        on_a_terminal.setattr(cli, "interactive", lambda *_a, **_k: True)
        on_a_terminal.setattr(tui, "show", lambda view, style: shown.append((view, style)))
        code = main([*argv, "--format", "tui"])
    ((view, style),) = shown
    return int(code), view, style


def flat(rows: list[Row]) -> Iterator[Row]:
    pending = list(reversed(rows))
    while pending:
        row = pending.pop()
        yield row
        pending.extend(reversed(row.children))


def _normal(line: str) -> str:
    return " ".join(GUIDES.sub(" ", line).split())


def follows_the_text_view(rows: list[Row], style: Style, text: str) -> bool:
    """Say whether each row, in order, is a line of the text view, its guides and gaps aside."""
    lines = iter(_normal(line) for line in text.splitlines())
    return all(any(_normal(painted(row, style)) == line for line in lines) for row in flat(rows))


def drive(
    view: View,
    style: Style,
    act: Callable[[Pilot[None]], Awaitable[None]],
    size: tuple[int, int] = (120, 40),
) -> Viewer:
    """Run the app headless on a view, once what it finds at the start is shown, and act on it."""
    app = Viewer(view, style)

    async def run() -> None:
        async with app.run_test(size=size) as pilot:
            await settled(pilot)
            await act(pilot)

    asyncio.run(run())
    return app


async def settled(pilot: Pilot[None]) -> None:
    """Wait until each library call the view made is applied and drawn."""
    await pilot.pause()
    await pilot.app.workers.wait_for_complete()
    await pilot.pause()


def loaded(view: View) -> list[Row]:
    """Find the evidence of each claim the view opens at the start, as the view finds it."""
    for row in flat(view.rows):
        if row.opened and isinstance(row.about, Block) and not row.children:
            row.children = view.evidence(row.about.block, view.max_depth, frozenset())
    return view.rows


def outline_of(app: Viewer) -> Outline:
    return app.screen.query_one(Outline)


def selected(app: Viewer) -> Row:
    node = outline_of(app).cursor_node
    assert node is not None
    assert node.data is not None
    return node.data


COMMANDS = [
    ("explain", str(EXAMPLES / "chain.lp")),
    ("explain", str(EXAMPLES / "laptop.lp")),
    ("explain", str(EXAMPLES / "why-not.lp")),
    ("explain", str(EXAMPLES / "consequences.lp")),
    ("why", str(EXAMPLES / "absent.lp"), "not access(ann,db)", "--answer-set", "1"),
    ("why", str(EXAMPLES / "chain.lp"), "reach(d)", "--answer-set", "1"),
    ("ask", str(EXAMPLES / "team.lp"), "team(ann)"),
    ("ask", str(EXAMPLES / "team.lp"), "{ team(X) }"),
    ("ask", str(EXAMPLES / "team.lp"), "{ team(ann), team(bob) }"),
    ("ask", str(EXAMPLES / "team.lp"), "{ nobody(X) }"),
    ("ask", str(EXAMPLES / "team.lp"), "team(ann)", "--max-answer-sets", "2"),
    ("why", str(EXAMPLES / "team.lp"), "balanced"),
    ("why", str(EXAMPLES / "team.lp"), "{ team(X) }", "--binding", "X = ann", "--mode", "brave"),
    ("why", str(EXAMPLES / "team.lp"), "zz", "--mode", "brave"),
    ("why", str(EXAMPLES / "team.lp"), "zz"),
    ("why", str(EXAMPLES / "team.lp"), "{ team(ann), not balanced }", "--mode", "brave"),
    ("why", str(EXAMPLES / "team.lp"), "balanced", "--assuming", "team(bob), team(cy)"),
]


# One source: each row is the text view's line.


@pytest.mark.parametrize("argv", COMMANDS)
@pytest.mark.parametrize("icons", ["never", "always"])
def test_every_row_is_the_text_views_line(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: tuple[str, ...],
    icons: str,
) -> None:
    code, view, style = viewed(monkeypatch, f"--icons={icons}", *argv)
    capsys.readouterr()
    assert main([f"--icons={icons}", *argv, "--format", "text"]) == code
    assert follows_the_text_view(loaded(view), style, capsys.readouterr().out)


@pytest.mark.parametrize("name", ["chain.lp", "team.lp", "late.lp"])
def test_every_claim_test_lists_is_a_row(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    _, view, style = viewed(monkeypatch, "test", str(EXAMPLES / name))
    capsys.readouterr()
    main(["test", str(EXAMPLES / name), "--verbose"])
    text = capsys.readouterr().out
    assert follows_the_text_view(view.rows, style, text)
    assert len(list(flat(view.rows))) == text.count("[PASS]") + text.count("[FAIL]") + 1


def test_a_warrants_witness_holds_its_derivation(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "why", str(EXAMPLES / "team.lp"), "balanced")
    (top,) = view.rows
    witness = top.children[1]
    assert _normal(painted(witness, style)).startswith("= neither balanced nor -balanced in")
    assert _normal(painted(witness.children[0], style)).startswith("not balanced no rule fires")


def test_a_ground_answer_cut_short_has_a_row_saying_what_cut_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    argv = ("ask", str(EXAMPLES / "consequences.lp"), "{ not p(1), not p(2) }", "--mode", "brave")
    _, view, style = viewed(monkeypatch, *argv, "--max-answer-sets", "1")
    rows = [painted(row, style) for row in flat(view.rows)]
    assert rows[-1] == "= search ended: answer-set limit reached (--max-answer-sets)"


def test_a_pattern_nothing_binds_still_says_it_has_no_yes_bindings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "ask", str(EXAMPLES / "team.lp"), "{ nobody(X) }")
    rows = [painted(row, style) for row in flat(view.rows)]
    assert rows == [
        "ask: { nobody(X) }",
        "= bindings: 0 yes, 0 no, 0 unknown",
        "= no more bindings",
    ]


def test_a_source_that_could_not_be_checked_starts_closed_with_its_one_reason() -> None:
    reason = "elenctic: internal error: ValueError: boom"
    row = outline.entry(
        Entry("x.lp", Internal("ValueError", "boom")),
        PLAIN,
        source_lines(None),
        lambda _refusal, _text, _source: reason,
        lambda _finding: 0,
        every=True,
        opened=True,
    )
    assert plain(row.phrase) == "x.lp — ERROR (1 diagnostic)"
    assert not row.opened
    assert [child.ansi for child in row.children] == [reason]


def _explained(rules: list[str]) -> tuple[Session, Counterexample] | None:
    opened = session(Program("\n".join(rules), "t.lp"), Solver.CLINGO)
    assert isinstance(opened, Session)
    found = opened.solve()
    if not isinstance(found, Consistent):
        return None
    return opened, Counterexample(found.evidence.first, 1, None)


@settings(max_examples=40, deadline=None)
@given(
    st.lists(st.sampled_from(RULES), min_size=1, max_size=8, unique=True),
    st.sampled_from([1, 2, Limit.UNBOUNDED]),
    st.sampled_from(list(Glyphs)),
)
def test_every_row_of_any_explanation_is_the_text_views_line(
    rules: list[str], depth: int | Limit, glyphs: Glyphs
) -> None:
    explained = _explained(rules)
    if explained is None:
        return
    opened, found = explained
    explanation = opened.explain(ATOMS, found, max_depth=depth)
    style = Style(Color.OFF, glyphs)
    text = "\n".join(explanation_lines(explanation, style, spans=False, own="t.lp"))
    rows = outline.explained(explanation, style, 0, own="t.lp", over=None)
    assert follows_the_text_view(rows, style, text)


EXTREMA: Final = (
    "{ q(1..3) }. :- not q(3). p :- #min { X: q(X) } = 2. r :- not #max { X: q(X) } < 1.",
    "{ q(1); q(9) }. :- q(_). p :- #max { X: q(X) } > 5. r :- #min { X: q(X) } > 5.",
)


@pytest.mark.parametrize("text", EXTREMA)
@pytest.mark.parametrize("glyphs", list(Glyphs))
def test_every_row_of_an_extremum_s_explanation_is_the_text_views_line(
    text: str, glyphs: Glyphs
) -> None:
    opening = session(Program(text, "t.lp"), Solver.CLINGO)
    assert isinstance(opening, Session)
    found = opening.solve()
    assert isinstance(found, Consistent)
    counterexample = Counterexample(found.evidence.first, 1, None)
    explanation = opening.explain([Literal("p"), Literal("r")], counterexample)
    style = Style(Color.OFF, glyphs)
    lines = explanation_lines(explanation, style, spans=False, own="t.lp")
    rows = outline.explained(explanation, style, 0, own="t.lp", over=None)
    assert follows_the_text_view(rows, style, "\n".join(lines))
    painted_rows = [painted(row, style) for row in flat(rows)]
    assert sum("aggregate, line 1: is " in row for row in painted_rows) == 2


DISJUNCTIONS: Final = (
    "q. a ; b :- q. :- b.",
    "a ; b. a :- b. b :- a.",
    "r(1..2). p(X) : r(X). :- p(1).",
)


@pytest.mark.parametrize("text", DISJUNCTIONS)
@pytest.mark.parametrize("glyphs", list(Glyphs))
def test_every_row_of_a_disjunction_s_explanation_is_the_text_views_line(
    text: str, glyphs: Glyphs
) -> None:
    opening = session(Program(text, "t.lp"), Solver.CLINGO)
    assert isinstance(opening, Session)
    found = opening.solve()
    assert isinstance(found, Consistent)
    counterexample = Counterexample(found.evidence.first, 1, None)
    roots = [Literal("a"), Literal("b"), *(Literal("p", (Number(i),)) for i in (1, 2))]
    explanation = opening.explain(roots, counterexample)
    style = Style(Color.OFF, glyphs)
    lines = explanation_lines(explanation, style, spans=False, own="t.lp")
    rows = outline.explained(explanation, style, 0, own="t.lp", over=None)
    assert follows_the_text_view(rows, style, "\n".join(lines))
    painted_rows = [painted(row, style) for row in flat(rows)]
    assert any("disjunct, line 1 (" in row for row in painted_rows)
    assert not any("chosen" in row for row in painted_rows)


UNDERIVABLE: Final = (
    "a :- b. b :- a.",
    "n(1..2). a :- n(X), X > 5. b :- c(X), n(X).",
)


@pytest.mark.parametrize("text", UNDERIVABLE)
@pytest.mark.parametrize("glyphs", list(Glyphs))
def test_every_row_of_an_atom_no_instance_derives_is_the_text_views_line(
    text: str, glyphs: Glyphs
) -> None:
    opening = session(Program(text, "t.lp"), Solver.CLINGO)
    assert isinstance(opening, Session)
    found = opening.solve()
    assert isinstance(found, Consistent)
    counterexample = Counterexample(found.evidence.first, 1, None)
    explanation = opening.explain([Literal("a"), Literal("b")], counterexample)
    style = Style(Color.OFF, glyphs)
    lines = explanation_lines(explanation, style, spans=False, own="t.lp")
    rows = outline.explained(explanation, style, 0, own="t.lp", over=None)
    assert follows_the_text_view(rows, style, "\n".join(lines))
    painted_rows = [painted(row, style) for row in flat(rows)]
    assert sum(": no instance, " in row and " never holds" in row for row in painted_rows) == 2


def test_a_row_that_is_not_the_text_views_line_is_caught() -> None:
    row = Row((), ())
    row.ansi = "not a line"
    assert not follows_the_text_view([row], PLAIN, "a line\n")


# Choosing the view.


def test_tui_is_a_fault_off_a_terminal(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["explain", str(EXAMPLES / "chain.lp"), "--format", "tui"])
    err = capsys.readouterr().err
    assert code == Exit.FAULT
    assert err.splitlines()[0] == "error: `--format tui` needs a terminal on stdin and stdout"
    assert "= help: write `--format text` to a pipe or a file" in err


VIEWING = ("elenctic.tui", "elenctic.tui.app", "elenctic.tui.rows", "elenctic.tui.theme")
"""The view's package and its modules that import Textual or Rich.

Dropping only these makes importing the view meet Textual and Rich again, while the modules kept
are not made twice, so no class of theirs has a second copy once the test ends.
"""


def _unimported(monkeypatch: pytest.MonkeyPatch) -> None:
    """Import as if the view had not been imported yet."""
    for name in VIEWING:
        monkeypatch.delitem(sys.modules, name)


def _without(monkeypatch: pytest.MonkeyPatch, package: str) -> None:
    """Import as if `package` were not installed, and the view not yet imported."""
    _unimported(monkeypatch)
    for name in list(sys.modules):
        if name.startswith(f"{package}.") or name == package:
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, package, None)


@pytest.mark.parametrize(
    ("argv", "fault"),
    [
        (("explain", str(EXAMPLES / "chain.lp")), Exit.FAULT),
        (("why", str(EXAMPLES / "chain.lp"), "reach(d)", "--answer-set", "1"), WhyExit.FAULT),
        (("ask", str(EXAMPLES / "chain.lp"), "reach(d)"), AskExit.FAULT),
    ],
)
def test_tui_without_the_extra_is_a_fault_naming_it(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: tuple[str, ...],
    fault: int,
) -> None:
    _without(monkeypatch, "textual")
    monkeypatch.setattr(cli, "interactive", lambda *_a, **_k: True)
    assert main([*argv, "--format", "tui"]) == fault
    err = capsys.readouterr().err
    assert err.splitlines()[0] == "error: `--format tui` needs the optional `elenctic[tui]` extra"
    assert "= help: pip install 'elenctic[tui]'" in err


def test_without_the_extra_the_default_is_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _without(monkeypatch, "rich")
    monkeypatch.setattr(cli, "interactive", lambda *_a, **_k: True)
    assert main(["explain", str(EXAMPLES / "chain.lp"), "--no-pager"]) == Exit.CLAIM_UNMET
    assert "evidence: @query no { reach(c), reach(d) }" in capsys.readouterr().out


def test_an_import_error_of_elenctic_itself_is_not_taken_for_a_missing_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _unimported(monkeypatch)
    monkeypatch.setitem(sys.modules, "elenctic.tui.rows", None)
    with pytest.raises(ModuleNotFoundError):
        cli._installed()  # noqa: SLF001


@pytest.mark.parametrize("command", ["explain", "why", "ask"])
def test_on_a_terminal_with_the_extra_the_evidence_commands_default_to_tui(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    shown: list[View] = []
    monkeypatch.setattr(cli, "interactive", lambda *_a, **_k: True)
    monkeypatch.setattr(tui, "show", lambda view, _style: shown.append(view))
    rest = {"explain": [], "why": ["reach(d)"], "ask": ["reach(d)"]}[command]
    main([command, str(EXAMPLES / "chain.lp"), *rest])
    assert len(shown) == 1


def test_test_defaults_to_text_even_on_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "interactive", lambda *_a, **_k: True)
    assert main(["test", str(EXAMPLES / "chain.lp")]) == Exit.CLAIM_UNMET
    assert capsys.readouterr().out.endswith("0/1 passed, 1 fail\n")


@pytest.mark.parametrize(
    ("stdin", "stdout", "term", "expected"),
    [
        (True, True, "xterm", True),
        (False, True, "xterm", False),
        (True, False, "xterm", False),
        (True, True, "dumb", False),
    ],
)
def test_a_view_takes_the_terminal_only_when_stdin_and_stdout_are_live_ones(
    stdin: bool, stdout: bool, term: str, expected: bool
) -> None:
    from elenctic.presentation import Environment, Stream, interactive  # noqa: PLC0415

    def stream(tty: bool) -> Stream:
        return Stream.TERMINAL if tty else Stream.REDIRECTED

    environment = Environment.of({"TERM": term})
    assert interactive(environment, stdin=stream(stdin), stdout=stream(stdout)) is expected


@pytest.mark.parametrize(("old", "new"), [("full", ()), ("short", ("--short",))])
def test_a_format_1_0_took_is_its_new_spelling_with_a_note(
    capsys: pytest.CaptureFixture[str], old: str, new: tuple[str, ...]
) -> None:
    path = str(EXAMPLES / "no-objective.lp")
    main(["test", path, "--format", "text", *new])
    expected = capsys.readouterr()
    main(["test", path, "--format", old])
    found = capsys.readouterr()
    assert found.out == expected.out
    spelled = "--format text" + (" --short" if new else "")
    note = f"warning: `--format {old}` is deprecated and removed in 2.0; write `{spelled}`\n"
    assert found.err == note + expected.err


def test_short_writes_one_line_per_diagnostic(capsys: pytest.CaptureFixture[str]) -> None:
    main(["test", str(EXAMPLES / "no-objective.lp"), "--short"])
    err = capsys.readouterr().err
    assert err.splitlines()[0].startswith("docs/examples/no-objective.lp:4:3-14: error:")
    assert "  |" not in err


def test_a_format_that_is_none_of_them_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["test", str(EXAMPLES / "chain.lp"), "--format", "html"])
    assert "'html' is not text, json, tui or mermaid" in capsys.readouterr().err


def test_help_names_only_the_new_formats(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["explain", "--help"])
    out = capsys.readouterr().out
    assert "text|json|tui" in out
    assert "full" not in out


# The keys.


def test_the_command_exits_with_its_own_code_after_the_view(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code, _, _ = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    assert code == Exit.CLAIM_UNMET


def test_q_quits(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))

    async def act(pilot: Pilot[None]) -> None:
        await pilot.press("q")

    app = drive(view, style, act)
    assert not app.is_running


def test_moving_opening_and_closing(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    seen: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("j", "j")
        seen.append(painted(selected(app), style))
        await pilot.press("h")
        await pilot.pause()
        seen.append(painted(selected(app), style))
        node = outline_of(app).cursor_node
        assert node is not None
        await pilot.press("h")
        await pilot.pause()
        seen.append(str(node.is_expanded))
        await pilot.press("l")
        await pilot.pause()
        seen.append(str(node.is_expanded))
        await pilot.press("k")
        seen.append(painted(selected(app), style))

    drive(view, style, act)
    assert seen[0] == "evidence: @query no { reach(c), reach(d) }"
    assert seen[1].startswith("[FAIL] @query no")
    assert seen[2:4] == ["False", "True"]
    assert seen[4] == "docs/examples/chain.lp — FAIL"


def _cursor_to(app: Viewer, wanted: Callable[[Row], bool]) -> None:
    tree = outline_of(app)
    node = next(n for n in tree.shown() if n.data is not None and wanted(n.data))
    tree.reach(node)


def test_enter_on_a_step_shown_above_goes_to_its_first_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    at: list[Row] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: _draws(row, Again))
        await pilot.pause()
        assert _draws(selected(app), Again)
        await pilot.press("enter")
        await pilot.pause()
        at.append(selected(app))

    drive(view, style, act)
    (row,) = at
    assert _shows(row) == ("step", "1/reach(c)")


def _counting(view: View) -> list[tuple[int, int | Limit]]:
    calls: list[tuple[int, int | Limit]] = []
    found = view.evidence

    def counted(block: int, depth: int | Limit, opened: frozenset[str]) -> list[Row]:
        calls.append((block, depth))
        return found(block, depth, opened)

    view.evidence = counted
    return calls


def test_plus_asks_the_library_one_step_deeper(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "deep.lp"
    path.write_text("{ x }.\na :- b.\nb :- c.\nc :- x.\n")
    _, view, style = viewed(
        monkeypatch, "why", str(path), "a", "--answer-set", "1", "--max-depth", "1"
    )
    calls = _counting(view)
    texts: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: _draws(row, Step))
        await pilot.pause()
        await pilot.press("plus")
        await pilot.pause()
        texts.extend(_normal(painted(n.data, style)) for n in outline_of(app).shown() if n.data)

    drive(view, style, act)
    assert calls == [(0, 2)]
    assert "not b no rule fires (1 candidate)" in texts
    assert "... not c not expanded (depth 2); `--max-depth` goes further" in texts


@pytest.mark.parametrize("name", EVIDENCE)
@pytest.mark.parametrize("depth", [1, 2])
def test_going_deeper_shows_what_the_text_view_shows_a_step_deeper(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str, depth: int
) -> None:
    """`+` asks again a step deeper: the same counterexample, the text view's rows at that depth."""
    argv = ("explain", str(EXAMPLES / name))
    _, view, style = viewed(monkeypatch, *argv, "--max-depth", str(depth))
    blocks = [row.about.block for row in flat(view.rows) if isinstance(row.about, Block)]
    deeper = [
        row
        for block in blocks
        for row in (
            view.evidence(block, depth, frozenset()),
            view.evidence(block, depth + 1, frozenset()),
        )[1]
    ]
    capsys.readouterr()
    main([*argv, "--max-depth", str(depth + 1), "--format", "text"])
    text = capsys.readouterr().out
    assert follows_the_text_view(deeper, style, text)
    assert [
        _normal(painted(row, style)) for row in flat(deeper) if "answer set" in painted(row, style)
    ] == [_normal(line) for line in text.splitlines() if "answer set" in line]


def test_plus_keeps_the_counterexample_it_deepens(monkeypatch: pytest.MonkeyPatch) -> None:
    """team.lp stops at depth 1; after `+` its counterexample is still answer set 1."""
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "team.lp"), "--max-depth", "1")
    shown: list[list[str]] = []

    def counterexamples(app: Viewer) -> list[str]:
        rows = (_normal(painted(n.data, style)) for n in outline_of(app).shown() if n.data)
        return [row for row in rows if "counterexample" in row]

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        shown.append(counterexamples(app))
        _cursor_to(app, lambda row: "not expanded" in painted(row, style))
        await pilot.pause()
        await pilot.press("plus")
        await settled(pilot)
        shown.append(counterexamples(app))

    drive(view, style, act)
    assert shown == [["= counterexample: answer set 1: { team(cy), team(dee) }"]] * 2


def _draws(row: Row, kind: type[Step | Again]) -> bool:
    """Say whether a row draws a line of that kind of the tree."""
    return isinstance(row.about, Drawn) and isinstance(row.about.line, kind)


def _shows(row: Row) -> tuple[str, object]:
    """Say what a row shows: a step by its handle, as its first row or again; else its text."""
    about = row.about
    match about.line if isinstance(about, Drawn) else None:
        case Step(node):
            return "step", node.handle
        case Again(node):
            return "again", node.handle
        case _:
            return "row", plain(row.phrase)


DEEP = "{ x }.\ne :- b.\ne :- c.\nb :- c.\nc :- x.\n"
"""Two branches that stop at depth 1; a step deeper, the first comes to `not c` too."""


@pytest.mark.parametrize(
    ("argv", "last", "stops"),
    [
        (("explain", str(EXAMPLES / "team.lp")), False, False),
        (("why", "DEEP", "e", "--answer-set", "1"), False, False),
        # The second `not c` still stops a step deeper; the cursor stays on it, not on the first.
        (("why", "DEEP", "e", "--answer-set", "1"), True, True),
        (("why", "DEEP", "b", "--answer-set", "1"), False, False),
    ],
)
def test_plus_keeps_the_cursor_on_the_step_it_deepens_with_its_rows_beneath(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    argv: tuple[str, ...],
    *,
    last: bool,
    stops: bool,
) -> None:
    path = tmp_path / "deep.lp"
    path.write_text(DEEP)
    named = tuple(str(path) if each == "DEEP" else each for each in argv)
    _, view, style = viewed(monkeypatch, *named, "--max-depth", "1")
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        tree = outline_of(app)
        stops = [n for n in tree.shown() if n.data and "not expanded" in painted(n.data, style)]
        tree.reach(stops[-1 if last else 0])
        await pilot.pause()
        before = _shows(selected(app))
        ahead = _ahead(app)
        rows = _texts(app)
        await pilot.press("plus")
        await settled(pilot)
        node = outline_of(app).cursor_node
        assert node is not None
        assert node.data is not None
        seen.extend([_shows(node.data) == before, _ahead(app) == ahead, _texts(app) != rows])
        seen.append("not expanded" in painted(node.data, style))
        shown = _pane(app)
        screen = app.screen
        assert isinstance(screen, Viewing)
        screen.cited(node.data)
        seen.append(shown == _pane(app))

    drive(view, style, act, size=(142, 37))
    assert seen == [True, True, True, stops, True]


def _ahead(app: Viewer) -> object:
    """Say what the row just above the cursor shows."""
    shown = [node for node in outline_of(app).shown() if node.line >= 0]
    at = outline_of(app).cursor_node
    above = shown[shown.index(at) - 1] if at in shown else None
    return None if above is None or above.data is None else _shows(above.data)


def _held(monkeypatch: pytest.MonkeyPatch, gate: Gate, *argv: str) -> tuple[View, Style]:
    """Keep the view's evidence from coming in until `gate` lets it through, with a row more."""
    _, view, style = viewed(monkeypatch, *argv)

    def evidence(block: int, depth: int | Limit, _opened: frozenset[str]) -> list[Row]:
        return [*gate.evidence(block, depth, frozenset()), Row((), (Piece("more"),))]

    view.evidence = evidence
    return view, style


def _later(monkeypatch: pytest.MonkeyPatch, gate: Gate, *argv: str) -> tuple[View, Style]:
    """Find what the view opens with at once; keep what is asked after until `gate` lets it."""
    _, view, style = viewed(monkeypatch, *argv)
    found = view.evidence
    first = [True]

    def evidence(block: int, depth: int | Limit, _opened: frozenset[str]) -> list[Row]:
        if first:
            first.clear()
        else:
            gate.evidence(block, depth, frozenset())
        return found(block, depth, _opened)

    view.evidence = evidence
    return view, style


def test_the_cursor_stays_on_its_row_while_rows_arrive_above_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(EXAMPLES)
    gate = Gate(heeds=True)
    view, style = _held(monkeypatch, gate, "test", "chain.lp", "absent.lp")
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("l", "j", "j", "l")
        await _started(gate)
        _cursor_to(app, lambda row: plain(row.phrase).startswith("absent.lp"))
        await pilot.pause()
        at = outline_of(app).cursor_node
        line = outline_of(app).cursor_line
        gate.through.set()
        await settled(pilot)
        seen.extend([outline_of(app).cursor_node is at, outline_of(app).cursor_line == line + 1])
        seen.append("found" in _texts(app))

    drive(view, style, act)
    assert seen == [True, True, True]


def test_a_cursor_moved_above_the_claim_while_plus_goes_deeper_is_left_there(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = Gate(heeds=True)
    view, style = _later(
        monkeypatch, gate, "explain", str(EXAMPLES / "team.lp"), "--max-depth", "1"
    )
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: "not expanded" in painted(row, style))
        await pilot.pause()
        await pilot.press("plus")
        await _started(gate)
        await pilot.press("home")
        at = outline_of(app).cursor_node
        gate.through.set()
        await settled(pilot)
        seen.extend([outline_of(app).cursor_node is at, outline_of(app).cursor_line])

    drive(view, style, act)
    assert seen == [True, 0]


@pytest.mark.parametrize("moved", ["searching", "= note"])
def test_a_cursor_moved_beneath_the_claim_to_a_row_not_of_a_step_goes_to_the_claim(
    monkeypatch: pytest.MonkeyPatch, moved: str
) -> None:
    gate = Gate(heeds=True)
    view, style = _later(
        monkeypatch, gate, "explain", str(EXAMPLES / "team.lp"), "--max-depth", "1"
    )
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: "not expanded" in painted(row, style))
        await pilot.pause()
        await pilot.press("plus")
        await _started(gate)
        tree = outline_of(app)
        tree.reach(next(n for n in tree.shown() if str(n.label).startswith(moved)))
        await pilot.pause()
        gate.through.set()
        await settled(pilot)
        seen.append(selected(app).about)

    drive(view, style, act)
    assert seen == [Block(0)]


THREE = ("optimum.lp", "absent.lp", "chain.lp")


@pytest.mark.parametrize(
    ("order", "at", "keys", "then"),
    [
        (THREE, "chain.lp", (), "chain.lp"),
        (THREE, "absent.lp", (), "absent.lp"),
        (THREE, "optimum.lp", (), "absent.lp"),
        (THREE, "optimum.lp", ("l", "j"), "absent.lp"),
        (("absent.lp", "chain.lp", "optimum.lp"), "optimum.lp", (), "chain.lp"),
        (("absent.lp", "chain.lp", "optimum.lp"), "optimum.lp", ("l", "j"), "chain.lp"),
    ],
)
def test_f_keeps_the_cursor_on_its_source_or_moves_it_to_the_next_that_failed(
    monkeypatch: pytest.MonkeyPatch,
    order: tuple[str, ...],
    at: str,
    keys: tuple[str, ...],
    then: str,
) -> None:
    monkeypatch.chdir(EXAMPLES)
    _, view, style = viewed(monkeypatch, "test", *order)
    seen: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: plain(row.phrase).startswith(at))
        await pilot.pause()
        await pilot.press(*keys)
        await pilot.press("f")
        await pilot.pause()
        seen.append(plain(selected(app).phrase).split()[0])
        await pilot.press("f")
        await pilot.pause()
        seen.append(plain(selected(app).phrase).split()[0])

    drive(view, style, act)
    assert seen == [then, then]


def test_e_keeps_the_cursor_on_its_row_as_every_claim_is_found_and_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(EXAMPLES)
    _, view, style = viewed(monkeypatch, "test", *THREE)
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: plain(row.phrase).startswith("chain.lp"))
        await pilot.pause()
        at = outline_of(app).cursor_node
        await pilot.press("e")
        await settled(pilot)
        seen.extend([outline_of(app).cursor_node is at, outline_of(app).cursor_line])
        seen.append(sum(1 for node in outline_of(app).shown() if node.is_expanded) > len(THREE))

    drive(view, style, act)
    assert seen[0] is True
    assert seen[2] is True
    assert isinstance(seen[1], int)
    assert seen[1] > len(THREE) - 1


def test_plus_on_a_complete_explanation_says_there_is_nothing_deeper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(
        monkeypatch, "why", str(EXAMPLES / "chain.lp"), "reach(d)", "--answer-set", "1"
    )
    calls = _counting(view)

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: _draws(row, Step))
        await pilot.pause()
        await pilot.press("plus")
        await pilot.pause()

    app = drive(view, style, act)
    assert calls == []
    assert app._notifications  # noqa: SLF001


def test_test_finds_a_claims_evidence_only_when_it_is_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "test", str(EXAMPLES / "chain.lp"))
    calls = _counting(view)
    before: list[int] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("l", "j", "j")
        before.append(len(calls))
        assert isinstance(selected(app).about, Block)
        await pilot.press("l")
        await pilot.pause()

    drive(view, style, act)
    claim = next(row for row in flat(view.rows) if isinstance(row.about, Block))
    assert isinstance(claim.about, Block)
    assert before == [0]
    assert calls == [(claim.about.block, cli.DEFAULT_MAX_DEPTH)]
    assert painted(claim.children[0], style) == "evidence: @query no { reach(c), reach(d) }"


def test_e_finds_every_failed_claims_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "test", str(EXAMPLES))
    calls = _counting(view)

    async def act(pilot: Pilot[None]) -> None:
        await pilot.press("e")
        await settled(pilot)

    drive(view, style, act)
    claims = [row.about.block for row in flat(view.rows) if isinstance(row.about, Block)]
    assert sorted(block for block, _ in calls) == claims
    assert len(claims) > 1


def test_esc_closes_the_find_box_and_then_quits(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    states: list[tuple[bool, bool]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        await pilot.press("slash", "escape")
        await pilot.pause()
        states.append((app.is_running, app.screen.query_one("#find").display))
        await pilot.press("escape")
        await pilot.pause()
        states.append((app.is_running, False))

    drive(view, style, act)
    assert states == [(True, False), (False, False)]


def test_f_and_e_are_offered_only_where_the_rows_are_claims(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(
        monkeypatch, "why", str(EXAMPLES / "absent.lp"), "access(ann,db)", "--answer-set", "1"
    )
    offered: list[set[str]] = []
    counts: list[int] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        offered.append({binding.action for _, binding, *_ in app.active_bindings.values()})
        counts.append(len(list(outline_of(app).shown())))
        await pilot.press("f", "e")
        await pilot.pause()
        counts.append(len(list(outline_of(app).shown())))

    drive(view, style, act)
    assert not offered[0] & {"failures", "every"}
    assert {"spans", "find"} <= offered[0]
    assert counts[0] == counts[1]


def test_f_shows_only_the_sources_that_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "test", str(EXAMPLES))
    counts: list[int] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        for _ in range(2):
            counts.append(len(outline_of(app).root.children))
            await pilot.press("f")
            await pilot.pause()
        counts.append(len(outline_of(app).root.children))

    drive(view, style, act)
    passed = sum(1 for row in view.rows if painted(row, style).endswith("PASS"))
    assert counts == [len(view.rows), len(view.rows) - passed, len(view.rows)]


def test_slash_finds_a_literal_and_n_the_next(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    found: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("slash", *"edge(", "enter")
        await pilot.pause()
        found.append(painted(selected(app), style))
        await pilot.press("n")
        await pilot.pause()
        found.append(painted(selected(app), style))

    drive(view, style, act)
    assert found[0].startswith("open(a,b) :- edge(a,b)")
    assert found[1].startswith("edge(a,b)")


def test_a_needle_found_nowhere_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))

    async def act(pilot: Pilot[None]) -> None:
        await pilot.press("slash", *"zzz", "enter")
        await pilot.pause()

    assert drive(view, style, act)._notifications  # noqa: SLF001


@pytest.mark.parametrize(("width", "shown"), [(99, False), (100, True)])
def test_the_pane_shows_from_100_columns_and_s_toggles_it(
    monkeypatch: pytest.MonkeyPatch, width: int, shown: bool
) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    states: list[bool] = []

    async def act(pilot: Pilot[None]) -> None:
        pane = pilot.app.screen.query_one("#pane")
        states.append(pane.display)
        await pilot.press("s")
        states.append(pane.display)

    drive(view, style, act, size=(width, 30))
    assert states == [shown, not shown]


def test_the_pane_shows_the_selected_steps_rule_as_written(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    content: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: _draws(row, Step))
        await pilot.pause()
        content.append(_pane(app))

    drive(view, style, act)
    assert content[0] == [
        "= docs/examples/chain.lp:8: reach(Y) :- reach(X), open(X,Y). {X=b, Y=c}",
        "  |",
        "8 | reach(Y) :- reach(X), open(X,Y).",
        "  | ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^",
    ]


def _pane(app: Viewer) -> list[str]:
    """Read the pane: the rule as written, then its line quoted."""
    parts = (app.screen.query_one(f"#{part}", Static) for part in ("cited", "quote"))
    return [line for part in parts for line in str(part.render()).splitlines()]


def _spans_line(capsys: pytest.CaptureFixture[str], *argv: str) -> list[str]:
    """Write the evidence as the text view does with `--spans`, keeping each rule as written."""
    capsys.readouterr()
    main([*argv, "--spans", "--format", "text"])
    return [
        line.split("= ", 1)[1] for line in capsys.readouterr().out.splitlines() if " = " in line
    ]


def test_the_pane_on_a_step_is_the_rule_the_text_view_writes_beneath_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ("why", str(EXAMPLES / "absent.lp"), "not access(ann,db)", "--answer-set", "1")
    _, view, style = viewed(monkeypatch, *argv)
    seen: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: _draws(row, Step) and "blocked" in plain(row.words))
        await pilot.pause()
        seen.append(_pane(app))

    drive(view, style, act)
    (content,) = seen
    written = next(line for line in _spans_line(capsys, *argv) if line.startswith("docs/"))
    rule = "access(U,R) :- role(U,X), permits(X,R), not suspended(U)."
    assert content == [f"= {written}", "  |", f"6 | {rule}", f"  | {'^' * len(rule)}"]


def _lines_of(tmp_path: Path, program: str) -> Path:
    path = tmp_path / "alternatives.lp"
    path.write_text(program)
    return path


def test_the_pane_on_an_alternative_shows_its_rule_and_the_row_does_not_open(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = _lines_of(tmp_path, "a.\nb :- a.\np :- b.\np :- a.\n")
    _, view, style = viewed(monkeypatch, "why", str(path), "p", "--answer-set", "1")
    seen: list[tuple[list[str], bool, int]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: plain(row.phrase).startswith("also: "))
        await pilot.pause()
        before = len(list(outline_of(app).shown()))
        await pilot.press("enter", "plus")
        await settled(pilot)
        node = outline_of(app).cursor_node
        assert node is not None
        seen.append((_pane(app), node.allow_expand, len(list(outline_of(app).shown())) - before))

    drive(view, style, act)
    ((pane, expandable, grown),) = seen
    assert pane[0] == f"= {path}:3: p :- b."
    assert (expandable, grown) == (False, 0)


def test_the_row_of_the_alternatives_left_out_cites_no_rule(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = _lines_of(tmp_path, "q(1..9).\nr :- q(X).\n")
    _, view, style = viewed(monkeypatch, "why", str(path), "r", "--answer-set", "1")
    seen: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: "more alternatives" in plain(row.phrase))
        await pilot.pause()
        seen.append(_pane(app))

    drive(view, style, act)
    assert seen == [[NO_STEP]]


def test_plus_on_an_alternative_asks_the_library_nothing_where_a_step_asks_for_a_step_deeper(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = _lines_of(
        tmp_path,
        "q.\nq :- a.\na.\nz :- not q.\nz :- y.\ny :- x.\nx :- w.\nw :- v.\nv :- u.\nu :- t.\n"
        "{ t }.\n",
    )
    _, view, style = viewed(monkeypatch, "why", str(path), "not z", "--answer-set", "1")
    calls = _counting(view)
    seen: list[list[tuple[int, int | Limit]]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: plain(row.phrase).startswith("also: "))
        await pilot.pause()
        await pilot.press("plus")
        await settled(pilot)
        seen.append(list(calls))
        _cursor_to(app, lambda row: _draws(row, Step))
        await pilot.pause()
        await pilot.press("plus")
        await settled(pilot)
        seen.append(list(calls))

    drive(view, style, act)
    assert seen == [[], [(0, 4)]]


def test_the_pane_on_a_heading_shows_the_first_rule_cited_beneath_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    seen: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        seen.append(_pane(app))
        _cursor_to(app, lambda row: plain(row.phrase).startswith("= note"))
        await pilot.pause()
        seen.append(_pane(app))

    drive(view, style, act)
    content, below = seen
    assert content[:2] == [
        BENEATH,
        "= docs/examples/chain.lp:8: reach(Y) :- reach(X), open(X,Y). {X=b, Y=c}",
    ]
    assert below == [NO_STEP]


def _starting(word: str) -> Callable[[Row], bool]:
    """Pick the row whose phrase starts with `word`, after any number it is listed by."""
    return lambda row: re.match(rf"[\d ]*{re.escape(word)}", plain(row.phrase)) is not None


def test_the_pane_on_how_the_objective_ranks_a_claim_quotes_the_weak_constraints_it_pays(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The cost rows cite no rule: the pane quotes each weak constraint paid, as the text does."""
    argv = ("explain", str(EXAMPLES / "laptop.lp"))
    _, view, style = viewed(monkeypatch, *argv)
    capsys.readouterr()
    main([*argv, "--format", "text"])
    text = capsys.readouterr().out.splitlines()
    start = next(at for at, line in enumerate(text) if line.strip().endswith(PAID))
    quotes = text[start + 1 : start + 9]
    seen: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        for wanted in ("cost", "optimum", "-->"):
            _cursor_to(app, _starting(wanted))
            await pilot.pause()
            seen.append(_pane(app))

    drive(view, style, act, size=(160, 40))
    cost, optimum, first = seen
    assert cost == optimum == [PAID, *(line.rstrip() for line in quotes)]
    assert first == [PAID, *(line.rstrip() for line in quotes[:4])]


def test_the_pane_takes_in_the_evidence_once_it_is_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = Gate(heeds=True)
    _, view, style = viewed(monkeypatch, "test", str(EXAMPLES / "chain.lp"))
    found = view.evidence

    def evidence(block: int, depth: int | Limit, _opened: frozenset[str]) -> list[Row]:
        gate.started.set()
        gate.through.wait(5)
        return found(block, depth, _opened)

    view.evidence = evidence
    seen: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("l", "j", "j", "l")
        await _started(gate)
        seen.append(_pane(app)[0])
        gate.through.set()
        await settled(pilot)
        seen.append(_pane(app)[1])

    drive(view, style, act)
    assert seen[0] == NO_STEP
    assert seen[1].startswith("= docs/examples/chain.lp:8: reach(Y)")


def test_enter_on_an_answer_set_asks_why_and_escape_comes_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "ask", str(EXAMPLES / "team.lp"), "team(ann)")
    titles: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("j", "j", "enter")
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, Viewing)
        titles.append(_normal(painted(screen.view.rows[0], style)))
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, Viewing)
        titles.append(_normal(painted(app.screen.view.rows[0], style)))

    drive(view, style, act)
    assert titles == ["why: team(ann)", "ask: { team(ann) }"]


def test_enter_on_an_optimal_answer_set_that_lacks_the_atom_asked_shows_it_outranked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "optima.lp"
    path.write_text(OPTIMA[0][0], encoding="utf-8")
    _, view, style = viewed(monkeypatch, "ask", str(path), "b", "--over", "optimal")
    seen: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("j", "j", "enter")
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, Viewing)
        seen.extend(_normal(painted(row, style)) for row in flat(screen.view.rows))

    drive(view, style, act)
    assert seen[0] == "why: b"
    assert any(OUTRANKED in line for line in seen)


@pytest.mark.parametrize("command", ["why", "ask"])
def test_enter_on_an_answer_set_keeps_the_assumptions(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    argv = (command, str(EXAMPLES / "team.lp"), "team(ann)", "--assuming", "not team(dee)")
    _, view, style = viewed(monkeypatch, *argv)
    seen: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("j", "j", "enter")
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, Viewing)
        seen.extend(_normal(painted(row, style)) for row in flat(screen.view.rows))

    drive(view, style, act)
    assert seen[0] == "why: team(ann)"
    answer_sets = [line for line in seen if "answer set" in line]
    assert answer_sets
    assert all("team(dee)" not in line for line in answer_sets)


@pytest.mark.parametrize(
    ("argv", "absent"),
    [
        (("explain", str(EXAMPLES / "chain.lp")), {"x"}),
        (("why", str(EXAMPLES / "absent.lp"), "access(ann,db)", "--answer-set", "1"), {"f", "e"}),
        (("ask", str(EXAMPLES / "team.lp"), "team(ann)"), {"f", "e", "s", "+", "x", "o"}),
    ],
)
def test_question_mark_shows_the_keys_that_apply_in_the_legends_words(
    monkeypatch: pytest.MonkeyPatch, argv: tuple[str, ...], absent: set[str]
) -> None:
    _, view, style = viewed(monkeypatch, *argv)
    shown: list[list[str]] = []
    keys: list[set[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("question_mark")
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, Keys)
        lines = str(screen.query_one("#keys", Static).render()).splitlines()
        keys.append({line[: max(len(key) for key in PRESSED.values())].strip() for line in lines})
        shown.append([line.split("  ", 1)[1].strip() for line in lines])
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, Viewing)

    drive(view, style, act)
    offered = [action for action in KEYS if PRESSED[action] not in absent]
    assert shown == [[KEYS[action] for action in offered]]
    assert keys == [{PRESSED[action] for action in offered}]


def test_the_window_is_titled_by_the_command_and_its_file(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    titles: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        titles.extend([pilot.app.title, pilot.app.screen.title or ""])

    drive(view, style, act)
    assert titles == ["elenctic explain · docs/examples/chain.lp"] * 2


def test_the_window_is_titled_by_the_view_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "ask", str(EXAMPLES / "team.lp"), "team(ann)")
    titles: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        await pilot.press("j", "j", "enter")
        await settled(pilot)
        titles.append(pilot.app.title)
        await pilot.press("escape")
        await pilot.pause()
        titles.append(pilot.app.title)

    drive(view, style, act)
    assert titles == [
        "elenctic why · docs/examples/team.lp",
        "elenctic ask · docs/examples/team.lp",
    ]


def test_q_quits_from_the_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))

    async def act(pilot: Pilot[None]) -> None:
        await pilot.press("question_mark", "q")

    assert not drive(view, style, act).is_running


@pytest.mark.parametrize(
    ("color", "quiet"), [(Color.ON, "ansi_bright_black"), (Color.OFF, "ansi_default")]
)
def test_the_views_own_parts_take_the_legends_roles(color: Color, quiet: str) -> None:
    built = theme(color)
    assert built.ansi, "the view keeps the terminal's own palette, as the text view does"
    assert built.variables["footer-key-foreground"] == (
        "ansi_cyan" if color is Color.ON else "ansi_default"
    )
    assert built.variables["border"] == ("ansi_blue" if color is Color.ON else "ansi_default")
    assert built.variables["scrollbar"] == quiet
    assert (built.error, built.warning, built.success) == (
        ("ansi_red", "ansi_yellow", "ansi_green") if color is Color.ON else ("ansi_default",) * 3
    )


def test_each_role_takes_the_colour_the_text_view_paints_it_in() -> None:
    assert {role: _colored(role) for role in Role} == {
        Role.ERROR: "ansi_red",
        Role.WARNING: "ansi_yellow",
        Role.NOTE: "ansi_green",
        Role.HELP: "ansi_cyan",
        Role.MARGIN: "ansi_blue",
        Role.EMPHASIS: "ansi_default",
        Role.ASIDE: "ansi_default",
        Role.REFERENCE: "ansi_default",
    }


def test_the_app_wears_the_legends_theme(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "--color", "always", "explain", str(EXAMPLES / "chain.lp"))
    themes: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        themes.append(pilot.app.theme)

    drive(view, style, act)
    assert themes == [THEME]


def test_f_keeps_the_rows_it_does_not_hide_as_they_are(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "test", str(EXAMPLES))
    kept: list[bool] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        tree = outline_of(app)
        failed = next(n for n in tree.root.children if n.data and n.data.opened is False)
        failed.expand()
        await pilot.pause()
        before = list(tree.root.children)
        await pilot.press("f", "f")
        await pilot.pause()
        after = list(tree.root.children)
        kept.append(failed in after and failed.is_expanded)
        kept.append([n.data for n in before] == [n.data for n in after])

    drive(view, style, act)
    assert kept == [True, True]


# The library calls, off the UI thread.


class Gate:
    """A library call that takes as long as the test says: until it is let through, or stopped."""

    def __init__(self, *, heeds: bool) -> None:
        self.through = threading.Event()
        self.started = threading.Event()
        self.ended = threading.Event()
        self.heeds = heeds
        """Whether the call ends when it is stopped, as a search does, or only when let through."""
        self.calls = 0

    def evidence(self, _block: int, _depth: int | Limit, _opened: frozenset[str]) -> list[Row]:
        self.calls += 1
        self.started.set()
        while not self.through.wait(0.01):
            if self.heeds and Calls().pulled:
                break
        self.ended.set()
        return [Row((), (Piece("found"),))]


async def _started(gate: Gate) -> None:
    await asyncio.to_thread(gate.started.wait)


def _gated(monkeypatch: pytest.MonkeyPatch, gate: Gate) -> tuple[View, Style]:
    _, view, style = viewed(monkeypatch, "test", str(EXAMPLES / "chain.lp"))
    view.evidence = gate.evidence
    return view, style


def _texts(app: Viewer) -> list[str]:
    return [str(node.label) for node in outline_of(app).shown()]


def test_the_keys_answer_while_the_library_is_finding(monkeypatch: pytest.MonkeyPatch) -> None:
    gate = Gate(heeds=True)
    view, style = _gated(monkeypatch, gate)
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("l", "j", "j", "l")
        await _started(gate)
        line = outline_of(app).cursor_line
        await pilot.press("k")
        seen.extend([outline_of(app).cursor_line == line - 1, gate.ended.is_set()])
        seen.append(SEARCHING in _texts(app))
        seen.append(plain(PENDING) in str(app.screen.query_one("#title", Static).render()))
        gate.through.set()
        await settled(pilot)
        seen.append("found" in _texts(app))
        seen.append(SEARCHING in _texts(app))

    drive(view, style, act)
    assert seen == [True, False, True, True, True, False]


def test_esc_cancels_the_call_and_nothing_it_found_is_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = Gate(heeds=True)
    view, style = _gated(monkeypatch, gate)
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("l", "j", "j", "l")
        await _started(gate)
        await pilot.press("escape")
        await settled(pilot)
        seen.extend([app.is_running, gate.ended.is_set(), gate.through.is_set()])
        seen.extend([any(t in _texts(app) for t in ("found", SEARCHING)), app.searches])
        seen.append([n.message for n in app._notifications])  # noqa: SLF001

    drive(view, style, act)
    assert seen == [True, True, False, False, [], [CANCELLED]]
    claim = next(row for row in flat(view.rows) if isinstance(row.about, Block))
    assert claim.children == []


def test_a_call_cancelled_before_it_ends_is_never_applied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = Gate(heeds=False)
    view, style = _gated(monkeypatch, gate)
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("l", "j", "j", "l")
        await _started(gate)
        await pilot.press("escape")
        await pilot.pause()
        gate.through.set()
        await settled(pilot)
        seen.extend([gate.ended.is_set(), "found" in _texts(app)])
        await pilot.press("l")
        await settled(pilot)
        seen.extend([gate.calls, "found" in _texts(app)])

    drive(view, style, act)
    assert seen == [True, False, 2, True]


def test_a_call_finishing_after_its_view_is_popped_touches_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = Gate(heeds=False)
    view, style = _gated(monkeypatch, gate)
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("l", "j", "j", "l")
        await _started(gate)
        await app.pop_screen()
        gate.through.set()
        await asyncio.to_thread(gate.ended.wait)
        await app.workers.wait_for_complete()
        await pilot.pause()
        seen.extend([app.is_running, app.searches])

    drive(view, style, act)
    assert seen == [True, []]


def test_a_call_running_when_its_view_is_popped_is_stopped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = Gate(heeds=True)
    view, style = _gated(monkeypatch, gate)
    seen: list[bool] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("l", "j", "j", "l")
        await _started(gate)
        await app.pop_screen()
        try:
            seen.append(await asyncio.to_thread(gate.ended.wait, 5))
        finally:
            gate.through.set()

    drive(view, style, act)
    assert seen == [True]


def test_a_cancelled_call_still_running_ends_with_its_view(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = Gate(heeds=False)
    view, style = _gated(monkeypatch, gate)
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("l", "j", "j", "l")
        await _started(gate)
        await pilot.press("escape")
        await app.pop_screen()
        gate.through.set()
        await asyncio.to_thread(gate.ended.wait)
        await app.workers.wait_for_complete()
        await pilot.pause()
        seen.extend([app.is_running, app.searches])

    drive(view, style, act)
    assert seen == [True, []]


def test_a_call_finishing_as_the_app_closes_touches_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = Gate(heeds=False)
    view, style = _gated(monkeypatch, gate)
    pruning = Viewer._prune  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]

    async def prune(app: Viewer, *nodes: Widget, parent: DOMNode | None = None) -> None:
        """Let the call finish just after a view is pruned, before the app is done closing."""
        await pruning(app, *nodes, parent=parent)
        if any(isinstance(node, Viewing) for node in nodes):
            gate.through.set()
            await asyncio.to_thread(gate.ended.wait)
            await app.workers.wait_for_complete()

    monkeypatch.setattr(Viewer, "_prune", prune)

    async def act(pilot: Pilot[None]) -> None:
        await pilot.press("l", "j", "j", "l")
        await _started(gate)

    app = drive(view, style, act)
    assert (gate.ended.is_set(), app.searches) == (True, [])


def test_ctrl_c_quits_while_the_library_is_finding(monkeypatch: pytest.MonkeyPatch) -> None:
    gate = Gate(heeds=True)
    view, style = _gated(monkeypatch, gate)

    async def act(pilot: Pilot[None]) -> None:
        await pilot.press("l", "j", "j", "l")
        await _started(gate)
        await pilot.press("ctrl+c")

    started = time.monotonic()
    app = drive(view, style, act)
    assert not app.is_running
    assert gate.ended.wait(1)
    assert not gate.through.is_set()
    assert time.monotonic() - started < 5


def test_explain_finds_the_evidence_of_each_claim_it_opens_once_it_is_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    claim = next(row for row in flat(view.rows) if isinstance(row.about, Block))
    assert claim.children == []
    calls = _counting(view)

    async def act(pilot: Pilot[None]) -> None:
        del pilot

    drive(view, style, act)
    assert calls == [(0, cli.DEFAULT_MAX_DEPTH)]
    assert painted(claim.children[0], style) == "evidence: @query no { reach(c), reach(d) }"


def test_explain_finds_evidence_with_the_libraries_the_case_was_checked_with(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The view finds evidence again; it must load what `--with` loaded, as the check did."""
    lines = (EXAMPLES / "chain.lp").read_text().splitlines(keepends=True)
    base, case = tmp_path / "base.lp", tmp_path / "case.lp"
    base.write_text("".join(lines[:-2]))
    case.write_text("".join(lines[-2:]))
    shown: list[list[str]] = []
    for argv in (
        ["explain", str(case), "--with", str(base)],
        ["explain", str(EXAMPLES / "chain.lp")],
    ):
        _, view, style = viewed(monkeypatch, *argv)
        claim = next(row for row in flat(view.rows) if isinstance(row.about, Block))

        async def act(pilot: Pilot[None]) -> None:
            del pilot

        drive(view, style, act)
        shown.append([painted(row, style) for row in flat(claim.children)])
    with_base, whole = shown
    assert with_base == [re.sub(r"\bline (\d+)", rf"{base}:\1", line) for line in whole]
    assert "reach(c) :- reach(b), open(b,c).  line 8" in whole
    assert f"reach(c) :- reach(b), open(b,c).  {base}:8" in with_base


def test_why_from_an_answer_finds_it_with_the_libraries_and_root_ask_was_given(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = tmp_path / "project"
    (project / "encodings").mkdir(parents=True)
    (project / "scenarios").mkdir()
    (tmp_path / "shared.lp").write_text("big :- num(2).\n")
    base = project / "encodings" / "base.lp"
    base.write_text("num(1..2).\n")
    case = project / "scenarios" / "case.lp"
    case.write_text('#include "../../shared.lp".\n')
    argv = ["ask", str(case), "num(2)", "--with", str(base), "--root", str(tmp_path)]
    _, view, style = viewed(monkeypatch, *argv)
    made = view.why
    assert made is not None
    explained = made(Asking(Literal.parse("num(2)"), 1))
    shown = [painted(row, style) for row in flat(explained.rows)]
    assert f"num(2)  fact, {base}:1" in shown, shown


def test_enter_again_while_why_is_being_found_asks_nothing_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "ask", str(EXAMPLES / "team.lp"), "team(ann)")
    made = view.why
    assert made is not None
    gate = threading.Event()
    asked: list[Asking] = []

    def slow(asking: Asking) -> View:
        asked.append(asking)
        gate.wait(5)
        return made(asking)

    view.why = slow
    screens: list[int] = []

    async def act(pilot: Pilot[None]) -> None:
        await pilot.press("j", "j", "enter", "enter")
        gate.set()
        await settled(pilot)
        screens.append(len(pilot.app.screen_stack))
        await pilot.press("escape")
        await pilot.pause()
        screens.append(len(pilot.app.screen_stack))
        await pilot.press("enter")
        await settled(pilot)
        screens.append(len(pilot.app.screen_stack))

    drive(view, style, act)
    assert len(asked) == 2
    assert screens == [3, 2, 3]


def test_a_call_stops_only_the_search_its_own_thread_makes() -> None:
    interrupt = Calls()
    stop = threading.Event()
    seen: list[bool] = []

    def asked() -> None:
        seen.append(interrupt.pulled)

    stop.set()
    call(asked, stop)
    asked()
    worker = threading.Thread(target=call, args=(asked, threading.Event()))
    worker.start()
    worker.join()
    interrupt.pull()
    asked()
    assert seen == [True, False, False, True]


# The layout, as snapshots.

SNAPSHOTS = [
    *(("explain", str(EXAMPLES / name)) for name in EVIDENCE),
    ("why", str(EXAMPLES / "absent.lp"), "not access(ann,db)", "--answer-set", "1"),
    ("ask", str(EXAMPLES / "team.lp"), "team(ann)"),
]
"""The five examples of evidence, and a `why` and an `ask`."""


WRITTEN_BY: Final = (1, 1)
"""The pytest-textual-snapshot that wrote the snapshots. PyPI's 1.1 pins syrupy 4.8, which predates
pytest 9, so uv resolves 1.0, which names and writes snapshots its own way; conda-forge has 1.1."""


@pytest.mark.skipif(
    tuple(map(int, version("pytest-textual-snapshot").split(".")[:2])) < WRITTEN_BY,
    reason="the snapshots are written by pytest-textual-snapshot 1.1",
)
@pytest.mark.parametrize("argv", SNAPSHOTS, ids=lambda argv: "-".join(argv[:2]).replace("/", "_"))
@pytest.mark.parametrize("color", ["never", "always"])
def test_the_layout_is_unchanged(
    monkeypatch: pytest.MonkeyPatch,
    snap_compare: Callable[..., bool],
    argv: tuple[str, ...],
    color: str,
) -> None:
    if argv[1].endswith("late.lp"):
        pytest.importorskip("clingcon")
    _, view, style = viewed(monkeypatch, "--color", color, *argv)
    if color == "never":
        monkeypatch.setenv("NO_COLOR", "1")
    assert snap_compare(Viewer(view, style), terminal_size=(110, 32), run_before=settled)


@pytest.mark.skipif(
    tuple(map(int, version("pytest-textual-snapshot").split(".")[:2])) < WRITTEN_BY,
    reason="the snapshots are written by pytest-textual-snapshot 1.1",
)
def test_the_pane_on_a_step_is_unchanged(
    monkeypatch: pytest.MonkeyPatch, snap_compare: Callable[..., bool]
) -> None:
    _, view, style = viewed(
        monkeypatch, "--color", "always", "explain", str(EXAMPLES / "laptop.lp")
    )

    async def on_a_step(pilot: Pilot[None]) -> None:
        await settled(pilot)
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: _draws(row, Step) and "chosen" in plain(row.words))
        await pilot.pause()

    assert snap_compare(Viewer(view, style), terminal_size=(140, 32), run_before=on_a_step)


# What each key leaves behind.

PASSES = "p.\n% @expect sat\n"
FAILS = "p.\n% @expect unsat\n"


def _sources(tmp_path: Path, programs: dict[str, str]) -> Path:
    for name, program in programs.items():
        (tmp_path / name).write_text(program)
    return tmp_path


def _messages(app: Viewer) -> list[str]:
    return [str(each.message) for each in app._notifications]  # noqa: SLF001


def test_plus_brings_the_deeper_rows_to_the_block_they_belong_to(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "deep.lp"
    path.write_text("{ x }.\na :- b.\nb :- c.\nc :- x.\n")
    _, view, style = viewed(
        monkeypatch, "why", str(path), "a", "--answer-set", "1", "--max-depth", "1"
    )
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: _draws(row, Step))
        await pilot.pause()
        before = _shows(selected(app))
        await pilot.press("plus")
        await settled(pilot)
        seen.extend([_shows(selected(app)) == before, _messages(app)])
        (top,) = outline_of(app).root.children
        seen.append(
            [child.data for child in top.children] == top.data.children if top.data else None
        )

    drive(view, style, act)
    assert seen == [True, [], True]


def test_plus_again_while_the_library_goes_deeper_asks_it_nothing_more(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "deep.lp"
    path.write_text("{ x }.\na :- b.\nb :- c.\nc :- x.\n")
    _, view, style = viewed(
        monkeypatch, "why", str(path), "a", "--answer-set", "1", "--max-depth", "1"
    )
    gate = Gate(heeds=True)
    view.evidence = gate.evidence
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: _draws(row, Step))
        await pilot.pause()
        await pilot.press("plus")
        await _started(gate)
        await pilot.press("plus")
        await pilot.pause()
        seen.extend([gate.calls, _messages(app)])
        gate.through.set()
        await settled(pilot)

    drive(view, style, act)
    assert seen == [1, []]


def test_plus_where_no_step_is_selected_says_there_is_nothing_deeper(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    passing = str(_sources(tmp_path, {"a.lp": PASSES}))
    for argv, keys in (
        (("why", str(EXAMPLES / "chain.lp"), "reach(d)", "--answer-set", "1"), ("plus",)),
        (("test", passing), ("f", "plus")),
    ):
        _, view, style = viewed(monkeypatch, *argv)
        calls = _counting(view)
        said: list[list[str]] = []

        async def act(
            pilot: Pilot[None], keys: tuple[str, ...] = keys, said: list[list[str]] = said
        ) -> None:
            app = pilot.app
            assert isinstance(app, Viewer)
            await pilot.press(*keys)
            await pilot.pause()
            said.append(_messages(app))

        drive(view, style, act)
        assert (calls, said) == ([], [[NOTHING_DEEPER]])


def test_h_on_a_closed_source_stays_on_it(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        await pilot.press("h", "h")
        await pilot.pause()
        seen.extend([outline_of(app).cursor_line, painted(selected(app), style)])

    drive(view, style, act)
    assert seen == [0, "docs/examples/chain.lp — FAIL"]


def test_e_leaves_a_step_closed_where_it_was_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    seen: list[bool] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: _draws(row, Step) and bool(row.children))
        await pilot.pause()
        await pilot.press("h")
        await pilot.pause()
        node = outline_of(app).cursor_node
        assert node is not None
        await pilot.press("e")
        await settled(pilot)
        seen.append(node.is_expanded)

    drive(view, style, act)
    assert seen == [False]


def test_f_twice_puts_back_each_source_in_its_place_open_or_closed_as_it_was(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    names = {"a.lp": PASSES, "b.lp": PASSES, "c.lp": FAILS, "d.lp": PASSES, "e.lp": PASSES}
    _, view, style = viewed(monkeypatch, "test", str(_sources(tmp_path, names)))
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        tree = outline_of(app)
        first, second = tree.root.children[0], tree.root.children[1]
        await pilot.press("l", "j", "j", "l")
        await pilot.pause()
        await pilot.press("h")
        await pilot.pause()
        seen.append([first.is_expanded, second.is_expanded])
        await pilot.press("f", "f")
        await pilot.pause()
        seen.append([n.data for n in tree.root.children] == view.rows)
        again = tree.root.children
        seen.append([again[0].is_expanded, again[1].is_expanded])

    drive(view, style, act)
    assert seen == [[True, False], True, [True, False]]


def test_the_find_box_closes_once_its_needle_is_given(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    shown: list[bool] = []

    async def act(pilot: Pilot[None]) -> None:
        await pilot.press("slash")
        shown.append(pilot.app.screen.query_one("#find").display)
        await pilot.press(*"edge(", "enter")
        await pilot.pause()
        shown.append(pilot.app.screen.query_one("#find").display)

    drive(view, style, act)
    assert shown == [True, False]


def test_a_click_selects_a_row_and_leaves_opening_it_to_the_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "test", str(EXAMPLES / "chain.lp"))
    seen: list[bool] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        (source,) = outline_of(app).root.children
        seen.append(source.is_expanded)
        await pilot.click(Outline, offset=(12, 0))
        await pilot.pause()
        seen.append(source.is_expanded)

    drive(view, style, act)
    assert seen == [False, False]


def _pane_width(view: View, style: Style, size: tuple[int, int]) -> int:
    widths: list[int] = []

    async def act(pilot: Pilot[None]) -> None:
        width = pilot.app.screen.query_one("#pane").styles.width
        assert width is not None
        widths.append(int(width.value))

    drive(view, style, act, size=size)
    return widths[0]


def test_the_pane_is_at_most_its_widest_on_a_wide_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "laptop.lp"))
    assert _pane_width(view, style, (160, 40)) == PANE.stop - 1


@pytest.mark.parametrize(
    ("name", "pane"), [("h" * 63 + ".lp", 120 - 73 - 4), ("h" * 150 + ".lp", PANE.start)]
)
def test_the_pane_gives_way_to_a_long_heading_down_to_its_least(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, pane: int
) -> None:
    monkeypatch.chdir(tmp_path)
    Path(name).write_text(FAILS)
    _, view, style = viewed(monkeypatch, "explain", name)
    assert [len(painted(row, style)) for row in view.rows] == [len(name) + len(" — FAIL")]
    assert _pane_width(view, style, (120, 40)) == pane


def test_a_narrow_title_keeps_a_space_before_its_status(monkeypatch: pytest.MonkeyPatch) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "laptop.lp"))
    titles: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        titles.append(str(pilot.app.screen.query_one("#title", Static).render()))

    drive(view, style, act, size=(50, 20))
    assert titles[0].endswith("… 0/1 passed, 1 fail")


@pytest.mark.parametrize(
    ("asked", "heading"),
    [("not access(ann,db)", "why: not access(ann,db)"), ("access(ann,db)", "why: access(ann,db)")],
)
def test_why_is_headed_by_the_atom_as_it_was_asked(
    monkeypatch: pytest.MonkeyPatch, asked: str, heading: str
) -> None:
    _, view, style = viewed(
        monkeypatch, "why", str(EXAMPLES / "absent.lp"), asked, "--answer-set", "1"
    )
    assert painted(view.rows[0], style) == heading


@pytest.mark.parametrize("color", ["always", "never"])
def test_the_selected_row_is_reversed_and_each_piece_keeps_its_roles_colour(
    monkeypatch: pytest.MonkeyPatch, color: str
) -> None:
    """A bar of one colour hid a piece of that colour; reversed, each reads as it did."""
    _, view, style = viewed(monkeypatch, "--color", color, "explain", str(EXAMPLES / "chain.lp"))
    found: list[tuple[str, str | None, bool | None]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        outline = outline_of(app)
        node = outline.cursor_node
        assert node is not None
        selected = outline.get_component_rich_style("tree--cursor", partial=False)
        label = outline.render_label(node, Look(), selected)
        found.extend(
            (each.text, each.style.color and each.style.color.name, each.style.reverse)
            for each in label.render(app.console)
            if each.text.strip() and each.style is not None
        )

    drive(view, style, act)
    pieces = {text: (hue, reverse) for text, hue, reverse in found if text != "▼ "}
    assert pieces
    assert all(reverse for _, reverse in pieces.values())
    painted_in = {hue for hue, _ in pieces.values()}
    assert painted_in == ({"default", "color(1)"} if color == "always" else {"default"})


FIVE = ("chain.lp", "absent.lp", "laptop.lp", "team.lp", "optimum.lp")


@pytest.mark.parametrize("width", [20, 30, 60, 78, 142])
def test_a_title_too_long_is_cut_short_and_the_tally_kept_whole(
    monkeypatch: pytest.MonkeyPatch, width: int
) -> None:
    monkeypatch.chdir(EXAMPLES)
    _, view, style = viewed(monkeypatch, "test", *FIVE)
    titles: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        titles.append(str(pilot.app.screen.query_one("#title", Static).render()))

    drive(view, style, act, size=(width, 20))
    (title,) = titles
    whole = "elenctic test · " + " ".join(FIVE)
    tally = "1/5 passed, 4 fail"
    assert title.endswith(f" {tally}")
    assert len(title) == width
    head = title.removesuffix(tally).rstrip()
    assert head == whole if len(whole) + 1 + len(tally) <= width else head.endswith("…")
    assert whole.startswith(head.removesuffix("…"))


@pytest.mark.parametrize("width", [12, 19])
def test_a_title_with_no_room_beside_the_tally_is_left_out(
    monkeypatch: pytest.MonkeyPatch, width: int
) -> None:
    monkeypatch.chdir(EXAMPLES)
    _, view, style = viewed(monkeypatch, "test", *FIVE)
    titles: list[str] = []

    async def act(pilot: Pilot[None]) -> None:
        titles.append(str(pilot.app.screen.query_one("#title", Static).render()))

    drive(view, style, act, size=(width, 20))
    assert [title.strip() for title in titles] == ["1/5 passed, 4 fail"]


SENSED = [
    (MAXIMIZED, ["+2 at priority 0", "-3 at priority 0"]),
    (MIXED, ["+1 at priority 0", "+3 at priority 0"]),
    (NEGATIVE, ["-2 at priority 1", "+3 at priority 1"]),
    (LEVELS, ["+1 at priority 1", "-3 at priority 2"]),
    (DUPLICATED, ["+2 at priority 0"]),
    (BOTH_MIXED, ["+1 at priority 2", "+3 at priority 2", "+1 at priority 1", "+3 at priority 1"]),
]


OPTIMA = [
    ("1 { a; b } 1. #minimize { 1 : a; 2 : b }.", "b"),
    ("1 { a; b } 1. #minimize { 1 : a; 2 : b }.", "not a"),
    ("1 { a; b } 1. #minimize { 1 : a; 2 : b }.", "a"),
    ("1 { a; b } 1. #maximize { 3 : a; 2 : b }.", "b"),
    ("1 { a; b } 1. #maximize { 3 : a }. #minimize { 1 : b }.", "b"),
    ("1 { a; b } 1. #minimize { 1@2 : a; 1@2 : b }. #minimize { 1@1 : a; 4@1 : b }.", "b"),
]


def _over_the_optima(
    tmp_path: Path, text: str, asked: str, *, answer_set: bool = True
) -> tuple[str, ...]:
    path = tmp_path / "optima.lp"
    path.write_text(text, encoding="utf-8")
    which = ("--answer-set", "1") if answer_set else ()
    return ("why", str(path), asked, *which, "--over", "optimal")


@pytest.mark.parametrize("answer_set", [True, False])
@pytest.mark.parametrize("case", OPTIMA)
def test_why_over_the_optima_has_the_tui_rows_of_the_text_views_lines(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    case: tuple[str, str],
    *,
    answer_set: bool,
) -> None:
    argv = _over_the_optima(tmp_path, *case, answer_set=answer_set)
    code, view, style = viewed(monkeypatch, *argv)
    capsys.readouterr()
    assert main([*argv, "--format", "text"]) == code
    assert follows_the_text_view(loaded(view), style, capsys.readouterr().out)


@pytest.mark.parametrize("answer_set", [True, False])
def test_why_over_the_optima_ranks_an_outranked_atom_in_rows_the_pane_quotes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, answer_set: bool
) -> None:
    argv = _over_the_optima(tmp_path, OPTIMA[0][0], "b", answer_set=answer_set)
    _, view, _ = viewed(monkeypatch, *argv)
    rows = [each for each in flat(loaded(view)) if isinstance(each.about, outline.Paying)]
    assert [plain(row.phrase) for row in rows if "priority 0" in plain(row.phrase)] != []
    assert any(OUTRANKED in plain(row.phrase) for row in flat(view.rows))


def test_the_rows_of_an_outranked_atoms_explanation_belong_to_the_block_that_deepens(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _, view, _ = viewed(monkeypatch, *_over_the_optima(tmp_path, OPTIMA[0][0], "b"))
    drawn = [
        row.about for row in flat(view.evidence(0, 0, frozenset())) if isinstance(row.about, Drawn)
    ]
    assert drawn
    assert {each.block for each in drawn} == {0}


def test_plus_on_an_outranked_atom_explains_the_optimum_one_step_deeper(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    text = "1 { a; b } 1. b :- c. { c }. #minimize { 1 : a; 2 : b }."
    _, view, _ = viewed(monkeypatch, *_over_the_optima(tmp_path, text, "b"))
    shallow = [plain(row.phrase) for row in flat(view.evidence(0, 0, frozenset()))]
    deep = [plain(row.phrase) for row in flat(view.evidence(0, Limit.UNBOUNDED, frozenset()))]
    assert any(OUTRANKED in line for line in shallow)
    assert len(deep) > len(shallow)


@pytest.mark.parametrize("asked", ["b", "not a"])
def test_plus_on_an_outranked_literal_keeps_the_ranking_whether_it_was_asked_held_or_negated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, asked: str
) -> None:
    _, view, _ = viewed(monkeypatch, *_over_the_optima(tmp_path, OPTIMA[0][0], asked))
    deep = [plain(row.phrase) for row in flat(view.evidence(0, Limit.UNBOUNDED, frozenset()))]
    assert any(OUTRANKED in line for line in deep)


def _weighed(tmp_path: Path, text: str) -> tuple[str, ...]:
    path = tmp_path / "weighed.lp"
    path.write_text(text, encoding="utf-8")
    return ("explain", str(path))


@pytest.mark.parametrize(("text", "changes"), SENSED)
def test_the_tui_rows_are_the_text_views_lines_with_each_weight_in_its_sense(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    text: str,
    changes: list[str],
) -> None:
    argv = _weighed(tmp_path, text)
    _, view, style = viewed(monkeypatch, *argv)
    capsys.readouterr()
    main([*argv, "--format", "text"])
    rows = loaded(view)
    assert follows_the_text_view(rows, style, capsys.readouterr().out)
    shown = [plain(row.phrase) for row in flat(rows)]
    assert [sum(change in line for line in shown) for change in changes] == [1] * len(changes)


@pytest.mark.parametrize(
    ("text", "noted"),
    [(MAXIMIZED, False), (NEGATIVE, False), (LEVELS, False), (MIXED, True), (BOTH_MIXED, True)],
)
def test_the_tui_says_a_level_is_clingos_sum_where_both_senses_write_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str, *, noted: bool
) -> None:
    _, view, _ = viewed(monkeypatch, *_weighed(tmp_path, text))
    shown = [plain(row.phrase) for row in flat(loaded(view))]
    assert any(SUMS in line for line in shown) == noted


def test_the_pane_quotes_each_weight_in_the_sense_the_text_view_does(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    argv = _weighed(tmp_path, MAXIMIZED)
    _, view, style = viewed(monkeypatch, *argv)
    capsys.readouterr()
    main([*argv, "--format", "text"])
    text = capsys.readouterr().out.splitlines()
    start = next(at for at, line in enumerate(text) if line.strip().endswith(PAID))
    quotes = [line.rstrip() for line in text[start + 1 : start + 9]]
    seen: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, _starting("optimum"))
        await pilot.pause()
        seen.append(_pane(app))

    drive(view, style, act, size=(160, 40))
    assert seen == [[PAID, *quotes]]
    assert any("+2 at priority 0" in line for line in quotes)
    assert any("-3 at priority 0" in line for line in quotes)


ABSENT = ("why", str(EXAMPLES / "absent.lp"), "access(ann,db)", "--answer-set", "1")
"""`suspended(ann)` holds by a rule whose condition is `not cleared(ann)`."""


def _steps_on(atom: str) -> Callable[[Row], bool]:
    return lambda row: (
        isinstance(row.about, Drawn)
        and (isinstance(row.about.line, Step) and row.about.line.node.atom == atom)
    )


def _lines(app: Viewer, style: Style) -> list[str]:
    return [_normal(painted(n.data, style)) for n in outline_of(app).shown() if n.data]


def test_evidence_with_a_step_expanded_explains_its_conditions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, *ABSENT)
    rows = view.evidence(0, view.max_depth, frozenset())
    step = next(row for row in flat(rows) if _steps_on("suspended(ann)")(row))
    assert isinstance(step.about, Drawn)
    assert isinstance(step.about.line, Step)
    opened = frozenset({step.about.line.node.handle})

    def said(rows: list[Row]) -> list[str]:
        return [line for row in flat(rows) if (line := _normal(painted(row, style)))]

    assert not any(line.startswith("not cleared(ann)") for line in said(rows))
    assert any(
        line.startswith("not cleared(ann)")
        for line in said(view.evidence(0, view.max_depth, opened))
    )


GUARDED = "w.\nv :- w.\nq :- v.\nt :- z.\np :- q, not t.\n"
"""`p` holds by a rule with the condition `not t`, and `q` stops at depth 1."""


def test_x_explains_the_selected_steps_conditions_and_plus_keeps_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "guarded.lp"
    path.write_text(GUARDED)
    argv = ("why", str(path), "p", "--answer-set", "1", "--max-depth", "1")
    _, view, style = viewed(monkeypatch, *argv)
    calls = _counting(view)
    seen: list[list[str]] = []
    said: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        seen.append(_lines(app, style))
        for keys in (("x",), ("plus",)):
            _cursor_to(app, _steps_on("p"))
            await pilot.pause()
            await pilot.press(*keys)
            await settled(pilot)
            seen.append(_lines(app, style))
        _cursor_to(app, _steps_on("p"))
        await pilot.pause()
        await pilot.press("x")
        await pilot.pause()
        said.append(_messages(app))

    drive(view, style, act)
    absent = [[line for line in texts if line.startswith("not t ")] for texts in seen]
    assert [len(each) for each in absent] == [0, 1, 1]
    assert calls == [(0, 1), (0, 2)]
    assert said == [[NOTHING_TO_EXPAND]]


def test_x_on_a_step_with_no_not_condition_says_there_is_nothing_to_expand(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "guarded.lp"
    path.write_text(GUARDED)
    _, view, style = viewed(monkeypatch, "why", str(path), "p", "--answer-set", "1")
    calls = _counting(view)
    said: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        for wanted in (_steps_on("q"), _steps_on("w"), lambda row: isinstance(row.about, Block)):
            _cursor_to(app, wanted)
            await pilot.pause()
            await pilot.press("x")
            await pilot.pause()
            said.append(_messages(app))

    drive(view, style, act)
    assert (calls, said) == ([], [[NOTHING_TO_EXPAND] * n for n in (1, 2, 3)])


def test_x_in_a_why_an_answer_set_opens_explains_the_steps_conditions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "guarded.lp"
    path.write_text(GUARDED)
    _, view, style = viewed(monkeypatch, "ask", str(path), "p")
    seen: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, lambda row: isinstance(row.about, Asking))
        await pilot.pause()
        await pilot.press("enter")
        await settled(pilot)
        screen = app.screen
        assert isinstance(screen, Viewing)
        outline = screen.query_one(Outline)
        for keys in ((), ("x",)):
            line = next(n for n in outline.shown() if n.data and _steps_on("p")(n.data))
            outline.reach(line)
            await pilot.pause()
            await pilot.press(*keys)
            await settled(pilot)
            seen.append([_normal(painted(n.data, style)) for n in outline.shown() if n.data])

    drive(view, style, act)
    assert [[line for line in each if line.startswith("not t ")] != [] for each in seen] == [
        False,
        True,
    ]


def test_x_on_a_step_whose_conditions_only_compare_says_there_is_nothing_to_expand(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "compared.lp"
    path.write_text("n(2).\nb(X) :- n(X), X > 1.\n")
    _, view, style = viewed(monkeypatch, "why", str(path), "b(2)", "--answer-set", "1")
    calls = _counting(view)
    said: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, _steps_on("b(2)"))
        await pilot.pause()
        await pilot.press("x")
        await pilot.pause()
        said.append(_messages(app))

    drive(view, style, act)
    assert (calls, said) == ([], [[NOTHING_TO_EXPAND]])


def _footer(app: Viewer) -> list[tuple[str, int]]:
    """List the keys the footer shows, each with the column it ends at."""
    keys = app.screen.query_one(Footer).query(FooterKey)
    return [(f"{key.key_display} {key.description}", key.region.right) for key in keys]


@pytest.mark.parametrize("width", [30, 40, 60, 80, 100, 110, 140, 200])
@pytest.mark.parametrize(
    "argv",
    [
        ("why", str(EXAMPLES / "absent.lp"), "access(ann,db)", "--answer-set", "1"),
        ("explain", str(EXAMPLES / "chain.lp")),
    ],
)
def test_the_footer_fits_the_terminal_and_keeps_the_keys_that_matter_most(
    monkeypatch: pytest.MonkeyPatch, argv: tuple[str, ...], width: int
) -> None:
    _, view, style = viewed(monkeypatch, *argv)
    shown: list[list[tuple[str, int]]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        shown.append(_footer(app))

    drive(view, style, act, size=(width, 30))
    (keys,) = shown
    words = [word for word, _ in keys]
    assert all(right <= width for _, right in keys)
    assert [PRESSED[a] + " " + KEYS[a] for a in ("keys", "back", "quit")] == [
        word for word in words if word.split()[0] in {"?", "esc", "q"}
    ]
    assert width < 140 or len(keys) == (12 if argv[0] == "why" else 13)


def test_the_footer_shows_every_key_where_there_is_room_and_sheds_the_least_wanted_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "explain", str(EXAMPLES / "chain.lp"))
    seen: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        for width in (200, 110, 60, 30, 200):
            await pilot.resize_terminal(width, 30)
            await settled(pilot)
            seen.append([word for word, _ in _footer(app)])

    drive(view, style, act)
    wide, narrower, narrow, narrowest, again = seen
    assert wide == again
    assert len(wide) == 13
    ranked = [f"{PRESSED[a]} {KEYS[a]}" for a in FOOTER_PRIORITY]
    present = [word for word in ranked if word in wide]
    for fewer in (narrower, narrow, narrowest):
        assert set(fewer) == set(present[: len(fewer)])
    assert len(narrower) > len(narrow) > len(narrowest) >= 3


def test_the_footer_priority_names_each_key_it_shows_once() -> None:
    assert sorted(FOOTER_PRIORITY) == sorted(set(KEYS) - {"up", "down"})


def _key(action: str, key: str, word: str) -> FooterKey:
    """Make a footer key of an action: its key, and its word."""
    return FooterKey(key, key, word, action)


def test_fit_keeps_every_key_where_the_width_is_not_known() -> None:
    keys = [_key("find", "/", "find"), _key("app.quit", "q", "quit")]
    assert fit(keys, 0) == (keys, False)


@pytest.mark.parametrize(("width", "compact"), [(13, False), (12, True), (11, True)])
def test_fit_goes_compact_only_where_the_keys_do_not_fit_as_they_are(
    width: int, *, compact: bool
) -> None:
    keys = [_key("find", "/", "xxx"), _key("app.quit", "q", "yy")]
    assert fit(keys, width) == (keys, compact)


@pytest.mark.parametrize(
    ("width", "kept"),
    [
        (14, ["find", "app.quit"]),
        (10, ["find", "app.quit"]),
        (9, ["app.quit"]),
        (5, ["app.quit"]),
        (4, []),
        (1, []),
    ],
)
def test_fit_sheds_the_keys_that_matter_least_and_keeps_the_rest_in_order(
    width: int, kept: list[str]
) -> None:
    keys = [_key("other", "o", "xx"), _key("find", "/", "xx"), _key("app.quit", "q", "xx")]
    shown, compact = fit(keys, width)
    assert [each.action for each in shown] == kept
    assert compact


HIDING = "a. b :- a. c :- b. d :- c. e :- not d. #show a/0. #show d/0. #show e/0.\n"
"""`b` and `c` are hidden: `d` is shown by `a`, and `e` fails the claim for want of `d`."""


def _hiding(tmp_path: Path) -> list[tuple[str, ...]]:
    path = tmp_path / "hiding.lp"
    path.write_text(f"% @expect sat\n% @brave {{ e }}\n{HIDING}")
    return [
        ("explain", str(path)),
        ("why", str(path), "d", "--answer-set", "1"),
        ("why", str(path), "d"),
    ]


def _text_of(*argv: str, capsys: pytest.CaptureFixture[str]) -> str:
    main([*argv, "--format", "text"])
    return capsys.readouterr().out


@pytest.mark.parametrize("which", range(3))
def test_every_row_is_the_text_views_line_under_shown_only(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    which: int,
) -> None:
    argv = _hiding(tmp_path)[which]
    code, view, style = viewed(monkeypatch, *argv, "--shown-only")
    capsys.readouterr()
    text = _text_of(*argv, "--shown-only", capsys=capsys)
    assert style.shown_only
    assert follows_the_text_view(loaded(view), style, text)
    assert "c :- b." not in text
    assert code == main([*argv, "--shown-only", "--format", "text"])


@pytest.mark.parametrize("which", range(3))
def test_o_toggles_the_view_between_the_text_views_two_forms(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    which: int,
) -> None:
    argv = _hiding(tmp_path)[which]
    _, view, style = viewed(monkeypatch, *argv)
    capsys.readouterr()
    every = _text_of(*argv, capsys=capsys)
    only = _text_of(*argv, "--shown-only", capsys=capsys)
    seen: list[tuple[bool, bool, int]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        for text in (only, every, only):
            await pilot.press("o")
            await settled(pilot)
            screen = app.screen
            assert isinstance(screen, Viewing)
            tops = [n.data for n in outline_of(app).root.children if n.data]
            shown = outline_of(app).style
            rows = list(flat(tops))
            seen.append((shown.shown_only, follows_the_text_view(tops, shown, text), len(rows)))

    drive(view, style, act)
    assert [(a, b) for a, b, _ in seen] == [(True, True), (False, True), (True, True)]
    assert seen[0][2] == seen[2][2] < seen[1][2]


def test_o_keeps_what_plus_and_x_found(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "guarded.lp"
    path.write_text(f"{GUARDED}#show p/0. #show w/0.\n")
    argv = ("why", str(path), "p", "--answer-set", "1", "--max-depth", "1")
    _, view, style = viewed(monkeypatch, *argv)
    seen: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, _steps_on("p"))
        await pilot.pause()
        await pilot.press("x")
        await settled(pilot)
        seen.append(_lines(app, style))
        await pilot.press("o")
        await settled(pilot)
        seen.append(_lines(app, outline_of(app).style))

    drive(view, style, act)
    before, after = seen
    assert any(line.startswith("not t ") for line in before)
    assert any(line.startswith("not t ") for line in after)
    assert len(after) < len(before)
    assert not any(line.startswith(("q ", "v ")) for line in after)


def test_o_is_the_keys_word_and_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _, view, style = viewed(monkeypatch, *_hiding(tmp_path)[1])
    assert (KEYS["shown"], PRESSED["shown"]) == ("shown only", "o")
    assert view.again is not None
    assert not style.shown_only


def test_o_on_a_view_that_draws_no_explanation_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, style = viewed(monkeypatch, "ask", str(EXAMPLES / "team.lp"), "team(ann)")
    seen: list[list[str]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        seen.append(_lines(app, style))
        await pilot.press("o")
        await settled(pilot)
        seen.append(_lines(app, style))
        assert isinstance(app.screen, Viewing)
        app.screen.action_shown()
        await settled(pilot)
        seen.append(_lines(app, style))

    drive(view, style, act)
    assert view.again is None
    assert seen[0] == seen[1] == seen[2]


DEEP_CLAIM = "% @expect sat\n% @brave { e }\na. e :- b. b :- c. c :- z. #show a/0. #show e/0.\n"
"""The claim for `e` fails; the explanation of why `e` is absent has `z` four absences down."""


def test_o_on_a_claims_evidence_keeps_the_depth_and_the_cursor_at_the_top(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "deep.lp"
    path.write_text(DEEP_CLAIM)
    _, view, style = viewed(monkeypatch, "explain", str(path), "--max-depth", "1")
    calls = _counting(view)
    seen: list[tuple[list[str], int, bool]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        _cursor_to(app, _steps_on("e"))
        await pilot.pause()
        await pilot.press("plus")
        await settled(pilot)
        await pilot.press("f")
        await pilot.press("o")
        await settled(pilot)
        screen = app.screen
        assert isinstance(screen, Viewing)
        tree = outline_of(app)
        seen.append((_lines(app, tree.style), tree.cursor_line, screen.failures_only))

    drive(view, style, act)
    ((lines, cursor, failures_only),) = seen
    assert (cursor, failures_only) == (0, False)
    assert any(line.startswith("not b ") for line in lines)
    assert not any(line.startswith("c ") for line in lines)
    assert calls[-1] == (0, 2)


def test_o_stops_the_call_still_finding_and_shows_the_view_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "deep.lp"
    path.write_text(DEEP_CLAIM)
    gate = Gate(heeds=False)
    _, view, style = viewed(monkeypatch, "explain", str(path), "--max-depth", "1")
    seen: list[object] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        view.evidence = gate.evidence
        try:
            _cursor_to(app, _steps_on("e"))
            await pilot.pause()
            await pilot.press("plus")
            await _started(gate)
            pending = list(app.searches)
            await pilot.press("o")
            await pilot.pause()
            seen.extend([len(pending), [s.stop.is_set() for s in pending]])
            seen.append([n.message for n in app._notifications])  # noqa: SLF001
        finally:
            gate.through.set()

    drive(view, style, act)
    assert seen == [1, [True], [CANCELLED]]


def test_o_does_not_offer_itself_where_a_run_draws_no_explanation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, view, _ = viewed(monkeypatch, "test", str(EXAMPLES / "chain.lp"))
    assert view.again is None


def test_o_draws_the_orders_example_with_only_its_shown_atoms(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    argv = ("explain", str(EXAMPLES / "orders.lp"))
    _, view, style = viewed(monkeypatch, *argv)
    capsys.readouterr()
    every = _text_of(*argv, capsys=capsys)
    only = _text_of(*argv, "--shown-only", capsys=capsys)
    seen: list[tuple[bool, bool]] = []

    async def act(pilot: Pilot[None]) -> None:
        app = pilot.app
        assert isinstance(app, Viewer)
        for text in (only, every):
            await pilot.press("o")
            await settled(pilot)
            tops = [n.data for n in outline_of(app).root.children if n.data]
            shown = outline_of(app).style
            seen.append((shown.shown_only, follows_the_text_view(tops, shown, text)))

    drive(view, style, act)
    assert seen == [(True, True), (False, True)]
    assert "labelled(o2) :- order(o2), rush(o2)." in every
    assert "labelled(o2) :- order(o2), rush(o2)." not in only
