"""`--shown-only`: an explanation's tree drawn with only the atoms its answer set shows."""

import threading
from dataclasses import replace
from pathlib import Path

import pytest

from elenctic.branches import Again, Branch, Step, grow
from elenctic.cli import main
from elenctic.explanation import Explanation
from elenctic.inquiry import why
from elenctic.literals import Literal
from elenctic.program import Program
from elenctic.query import Not

type Drawn = tuple[int, str, str]
"""A line of the tree: its depth, `step` or `again`, and its atom."""

CHAIN = "a. b :- a. c :- b. d :- c. #show a/0. #show d/0."


def _explained(
    text: str, asked: Literal | Not, expanded: frozenset[str] = frozenset()
) -> Explanation:
    found = why(Program(text, "t.lp"), asked, index=1, expanded=expanded)
    assert isinstance(found, Explanation)
    return found


def _drawn(roots: list[Branch]) -> list[Drawn]:
    lines: list[Drawn] = []
    pending = [(branch, 0) for branch in reversed(roots)]
    while pending:
        branch, depth = pending.pop()
        line = branch.line
        if isinstance(line, Step | Again):
            lines.append((depth, "again" if isinstance(line, Again) else "step", line.node.atom))
        pending.extend((each, depth + 1) for each in reversed(branch.branches))
    return lines


def _shown(text: str, atom: str) -> list[Drawn]:
    return _drawn(grow(_explained(text, Literal.parse(atom)), shown_only=True))


def test_a_shown_atom_beneath_hidden_ones_is_drawn_in_their_place() -> None:
    assert _shown(CHAIN, "d") == [(0, "step", "d"), (1, "step", "a")]


def test_without_the_filter_every_atom_is_drawn() -> None:
    drawn = _drawn(grow(_explained(CHAIN, Literal.parse("d"))))
    assert [atom for _, _, atom in drawn] == ["d", "c", "b", "a"]


def test_each_hidden_atom_gives_way_to_the_shown_atoms_beneath_it() -> None:
    text = "x. y. h :- x. g :- y. d :- h, g. #show x/0. #show y/0. #show d/0."
    assert _shown(text, "d") == [(0, "step", "d"), (1, "step", "x"), (1, "step", "y")]


def test_a_hidden_subtree_with_no_shown_atom_is_left_out() -> None:
    assert _shown("x. z. y :- x, z. #show y/0.", "y") == [(0, "step", "y")]


def test_with_no_show_the_filter_draws_the_tree_as_it_is() -> None:
    text = "a. b :- a. c :- b, not e. e :- f."
    found = _explained(text, Literal.parse("c"), expanded=frozenset({"1/c"}))
    assert len(_drawn(grow(found))) > 3
    assert _drawn(grow(found, shown_only=True)) == _drawn(grow(found))


def test_an_aggregate_is_drawn_whatever_the_answer_set_shows() -> None:
    text = "a(1). a(2). p :- 1 <= #count { X: a(X) }."
    assert _shown(text, "p") == [
        (0, "step", "p"),
        (1, "step", "1 <= #count { X: a(X) }"),
        (2, "step", "a(1)"),
        (2, "step", "a(2)"),
    ]


def test_a_hidden_atom_an_aggregate_counts_ends_where_it_was_drawn() -> None:
    text = "r :- not not 1 <= #count { 1: r }. :- not r. q :- r. #show q/0."
    drawn: list[list[Drawn]] = []
    worker = threading.Thread(target=lambda: drawn.append(_shown(text, "q")), daemon=True)
    worker.start()
    worker.join(timeout=10)
    assert drawn == [
        [
            (0, "step", "q"),
            (1, "step", "1 <= #count { 1: r }"),
            (2, "again", "1 <= #count { 1: r }"),
        ]
    ]


def test_an_absent_atom_and_the_absent_atoms_beneath_it_are_drawn() -> None:
    found = _explained("p :- q. q :- r. #show p/0.", Not(Literal.parse("p")))
    shown = [atom for _, _, atom in _drawn(grow(found, shown_only=True))]
    assert "q" in shown
    assert shown == [atom for _, _, atom in _drawn(grow(found))]


def test_a_root_the_answer_set_does_not_show_is_drawn() -> None:
    assert _shown("a. b :- a. #show a/0.", "b") == [(0, "step", "b"), (1, "step", "a")]


def test_a_root_met_beneath_another_is_shown_above_not_hidden() -> None:
    found = _explained("a. b :- a. d :- b. #show a/0. #show d/0.", Literal.parse("d"))
    roots = replace(found, roots=("1/b", *found.roots))
    assert _drawn(grow(roots, shown_only=True)) == [
        (0, "step", "b"),
        (1, "step", "a"),
        (0, "step", "d"),
        (1, "again", "b"),
    ]


def test_a_shown_atom_reached_through_two_hidden_ones_is_drawn_once_beneath_them() -> None:
    text = "a. b :- a. c :- a. d :- b, c. #show a/0. #show d/0."
    assert _shown(text, "d") == [(0, "step", "d"), (1, "step", "a")]


def test_a_shown_atom_met_again_with_steps_beneath_is_shown_above() -> None:
    text = (
        "a. b :- a. h :- b. g :- b. e :- g. d :- h, e. #show a/0. #show b/0. #show d/0. #show e/0."
    )
    assert _shown(text, "d") == [
        (0, "step", "d"),
        (1, "step", "b"),
        (2, "step", "a"),
        (1, "step", "e"),
        (2, "again", "b"),
    ]


def test_a_shown_atom_met_again_with_nothing_shown_beneath_is_drawn_again() -> None:
    text = "a. h :- a. b :- h. c :- b. d :- b, c. #show b/0. #show c/0. #show d/0."
    assert _shown(text, "d") == [
        (0, "step", "d"),
        (1, "step", "b"),
        (1, "step", "c"),
        (2, "step", "b"),
    ]


def test_a_step_with_one_shown_atom_beneath_chains_it() -> None:
    text = "a. h :- a. b :- h. x. c :- b, x. d :- c, a. #show a/0. #show b/0. #show c/0. #show d/0."
    (root,) = grow(_explained(text, Literal.parse("d")), shown_only=True)
    first = root.branches[0]
    assert isinstance(first.line, Step)
    assert first.line.node.atom == "c"
    assert first.chained


def _text(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    assert main(["--color", "never", *argv]) == 0
    return capsys.readouterr().out


@pytest.fixture
def chain(tmp_path: Path) -> Path:
    path = tmp_path / "chain.lp"
    path.write_text(f"{CHAIN}\n", encoding="utf-8")
    return path


def test_why_shown_only_draws_the_shown_atoms(
    chain: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    asked = ("why", str(chain), "d", "--answer-set", "1", "--format", "text")
    full = _text(capsys, *asked)
    shown = _text(capsys, *asked, "--shown-only")
    assert "c :- b." in full
    assert "c :- b." not in shown
    assert "└── a " in shown


def test_explain_shown_only_draws_the_shown_atoms_of_the_evidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    case = tmp_path / "case.lp"
    case.write_text(
        f"% @expect sat\n% @brave {{ e }}\n{CHAIN} e :- not d. #show e/0.\n", encoding="utf-8"
    )
    asked = ["--color", "never", "explain", str(case), "--format", "text"]
    main(asked)
    full = capsys.readouterr().out
    main([*asked, "--shown-only"])
    shown = capsys.readouterr().out
    assert "c :- b." in full
    assert "c :- b." not in shown
    assert "fact, line 3" in shown


@pytest.mark.parametrize(
    "argv",
    [("explain",), ("why", "d", "--answer-set", "1"), ("why", "d")],
    ids=["explain", "why-answer-set", "why-warrant"],
)
@pytest.mark.parametrize(
    ("options", "reason"),
    [
        (("--format", "mermaid"), "`--format mermaid`, which draws every atom"),
        (("--format", "json"), "`--format json`, which includes every atom"),
        (("--json",), "`--format json`, which includes every atom"),
    ],
    ids=["mermaid", "json", "alias"],
)
def test_views_that_include_every_atom_refuse_shown_only(
    chain: Path,
    capsys: pytest.CaptureFixture[str],
    argv: tuple[str, ...],
    options: tuple[str, ...],
    reason: str,
) -> None:
    command, *rest = argv
    assert main(["--color", "never", command, str(chain), *rest, *options, "--shown-only"]) == 2
    seen = capsys.readouterr()
    assert seen.out == ""
    assert f"error: `--shown-only` has no effect with {reason}" in seen.err
    assert "drop `--shown-only`, or write `--format text` or `--format tui`" in seen.err


ORDERS = "docs/examples/orders.lp"
"""A rush order ships through the unshown `labelled` and `rush`; `order` and `shipped` are shown."""

EXPLAIN_ORDERS = [
    "docs/examples/orders.lp — FAIL",
    "  [FAIL] @query no { shipped(o2) } (line 11): no expected, answer is yes",
    "",
    "evidence: @query no { shipped(o2) }",
    " --> docs/examples/orders.lp:11:3",
    "  |",
    "  = counterexample: answer set 1 of 1: { order(o1), order(o2), shipped(o1), shipped(o2) }",
    "  |",
]


def _explain_orders(capsys: pytest.CaptureFixture[str], *flags: str) -> str:
    assert main(["--color", "never", "explain", ORDERS, "--format", "text", *flags]) == 1
    return capsys.readouterr().out


def test_explain_draws_the_unshown_atoms_the_rush_order_ships_through(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _explain_orders(capsys).splitlines() == [
        *EXPLAIN_ORDERS,
        "  shipped(o2) :- labelled(o2), rush(o2).  line 8",
        "  ├── labelled(o2) :- order(o2), rush(o2).  line 6",
        "  │   ├── order(o2)                 fact, line 3",
        "  │   └── rush(o2)                  fact, line 3",
        "  └── rush(o2)                      fact, line 3",
        "  |",
        "  = note: support is sound and of least depth",
        "",
        "0/1 passed, 1 fail",
    ]


def test_explain_shown_only_draws_the_order_in_place_of_the_unshown_atoms(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _explain_orders(capsys, "--shown-only").splitlines() == [
        *EXPLAIN_ORDERS,
        "  shipped(o2) :- labelled(o2), rush(o2).  line 8",
        "  └── order(o2)                     fact, line 3",
        "  |",
        "  = note: support is sound and of least depth",
        "",
        "0/1 passed, 1 fail",
    ]
