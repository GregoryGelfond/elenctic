"""Support of least depth, and the other instances an atom that holds by, apart from cycles."""

from typing import Final

import pytest

from elenctic.branches import ALTERNATIVES_SHOWN, Also, More, Step, grow
from elenctic.contract import Solver
from elenctic.determination import Consistent
from elenctic.evidence_view import explanation_lines
from elenctic.explanation import (
    Chosen,
    Counterexample,
    Derived,
    Disjunct,
    Explanation,
    Fact,
    Minimality,
    Rule,
    Support,
)
from elenctic.glyphs import Glyphs
from elenctic.json_view import encode
from elenctic.legend import Mark, depict
from elenctic.literals import Literal
from elenctic.paint import Color, plain
from elenctic.presentation import Style
from elenctic.program import Program
from elenctic.session import Session, session
from elenctic.spans import Position, Span
from elenctic.substitution import Substitution
from elenctic.tui import outline
from elenctic.tui.outline import Drawn
from elenctic.tui.places import handle_of
from elenctic.tui.rows import painted
from test_session import why
from test_tui import flat, follows_the_text_view


def _explained(text: str, roots: list[Literal]) -> Explanation:
    opening = session(Program(text, "t.lp"), Solver.CLINGO)
    assert isinstance(opening, Session)
    found = opening.solve()
    assert isinstance(found, Consistent)
    return opening.explain(roots, Counterexample(found.evidence.first, 1, None))


def _lines(text: str, roots: list[Literal]) -> list[str]:
    style = Style(Color.OFF, Glyphs.PLAIN)
    return explanation_lines(_explained(text, roots), style, spans=False, own="t.lp")


def _instances(text: str, atom: str) -> tuple[str, list[str]]:
    node = why(text, [Literal(atom)])[f"1/{atom}"]
    assert isinstance(node.reason, Derived | Fact)
    shown = node.reason.instance if isinstance(node.reason, Derived) else node.atom
    return shown, [
        r.instance if isinstance(r, Derived) else str(r.rule.text) for r in node.alternatives
    ]


def test_an_atom_rests_on_its_shallowest_derivation_not_its_first_written() -> None:
    shown, others = _instances("a. b :- a. p :- b. p :- a.", "p")
    assert (shown, others) == ("p :- a.", ["p :- b."])


def test_a_derivation_is_as_deep_as_its_deepest_body_atom() -> None:
    shown, others = _instances("a. b :- a. c :- b. p :- a, c. p :- b.", "p")
    assert (shown, others) == ("p :- b.", ["p :- a, c."])


def test_a_fact_is_shallower_than_any_rule_that_derives_its_atom() -> None:
    shown, others = _instances("a. p :- a. p.", "p")
    assert (shown, others) == ("p", ["p :- a."])


def test_an_instance_of_the_same_rule_is_an_alternative() -> None:
    shown, others = _instances("q(1). q(2). r :- q(X).", "r")
    assert (shown, others) == ("r :- q(1).", ["r :- q(2)."])


def test_a_deeper_derivation_apart_from_the_atom_is_an_alternative() -> None:
    shown, others = _instances("a. c :- a. b :- c. p :- a. p :- b.", "p")
    assert (shown, others) == ("p :- a.", ["p :- b."])


def test_an_instance_that_rests_on_its_own_atom_is_no_alternative() -> None:
    assert _instances("a. s :- a. s :- s.", "s") == ("s :- a.", [])


def test_an_instance_that_rests_on_its_atom_through_a_loop_is_no_alternative() -> None:
    assert _instances("a. x :- a. y :- x. x :- y.", "x") == ("x :- a.", [])


def test_a_loop_with_a_way_out_is_an_alternative() -> None:
    shown, others = _instances("a. b. x :- a. y :- x. y :- b. x :- y.", "x")
    assert (shown, others) == ("x :- a.", ["x :- y."])


def test_a_loop_through_the_atom_with_a_deeper_way_out_is_an_alternative() -> None:
    text = "a. x :- a. y :- x. c :- a. e :- c. f :- e. y :- f. x :- y."
    assert _instances(text, "x") == ("x :- a.", ["x :- y."])


def test_an_instance_resting_on_an_atom_no_read_rule_supports_is_no_alternative() -> None:
    found = _explained("q(1). r(1). p :- q(X): r(X). s. s :- p.", [Literal("s")])
    assert found.nodes[0].alternatives == ()


def test_an_atom_with_one_support_has_no_alternatives() -> None:
    assert _instances("a. p :- a.", "p") == ("p :- a.", [])


def test_an_explanation_of_read_rules_is_of_least_depth() -> None:
    assert _explained("a. p :- a.", [Literal("p")]).minimality is Minimality.SHORTEST


def test_an_unread_rule_that_could_support_an_atom_leaves_the_depth_unproved() -> None:
    found = _explained("q(1). r(1). p :- q(X): r(X). s.", [Literal("s")])
    assert found.minimality is Minimality.NONE
    assert found.nodes[0].alternatives == ()


def test_the_text_view_draws_each_alternative_as_a_line_of_its_own_beneath_the_reasons() -> None:
    lines = _lines("a. b :- a.\np :- b.\np :- a.\np :- c.", [Literal("p")])
    assert lines[2:5] == [
        "  p :- a.                           line 3",
        "  ├── a                             fact, line 1",
        "  └── also: p :- b.                 line 2",
    ]
    assert "  = note: support is sound and of least depth" in lines


def test_the_text_view_draws_two_instances_of_one_rule_as_two_lines() -> None:
    lines = _lines("q(1). q(2).\nr :- q(X).", [Literal("r")])
    assert lines[2:5] == [
        "  r :- q(1).                        line 2",
        "  ├── q(1)                          fact, line 1",
        "  └── also: r :- q(2).              line 2",
    ]


def test_an_alternative_that_is_a_fact_is_drawn_as_the_atom_and_its_line() -> None:
    lines = _lines("{ p }.\np.", [Literal("p")])
    assert lines[2:4] == [
        "  { p }.                            chosen, line 1 (1 chosen)",
        "  └── also: p                       fact, line 2",
    ]


def test_an_alternative_that_is_a_choice_is_drawn_as_the_choice() -> None:
    lines = _lines("p.\n{ p }.", [Literal("p")])
    assert lines[3] == "  └── also: { p }.                  chosen, line 2 (1 chosen)"


def test_an_alternative_that_is_a_disjunction_is_drawn_as_the_disjunct() -> None:
    lines = _lines("p.\np ; q.", [Literal("p")])
    assert lines[3] == "  └── also: p; ….                   disjunct, line 2 (1 holds)"


def test_the_text_view_cites_the_rule_of_an_alternative_as_written_beneath_it() -> None:
    style = Style(Color.OFF, Glyphs.PLAIN)
    explanation = _explained("a.\np :- a.\np :- a, a.", [Literal("p")])
    lines = explanation_lines(explanation, style, spans=True, own="t.lp")
    assert lines[2:8] == [
        "  p :- a.                           line 2",
        "  │   = t.lp:2: p :- a.",
        "  ├── a                             fact, line 1",
        "  │       = t.lp:1: a.",
        "  └── also: p :- a, a.              line 3",
        "          = t.lp:3: p :- a, a.",
    ]


def test_an_atom_with_only_alternatives_to_draw_does_not_chain_them_as_its_reason() -> None:
    lines = _lines("a.\nb :- a.\nc :- b.\nc :- a.", [Literal("c")])
    assert lines[2:5] == [
        "  c :- a.                           line 4",
        "  ├── a                             fact, line 1",
        "  └── also: c :- b.                 line 3",
    ]


def test_a_tree_draws_a_few_alternatives_and_says_how_many_it_leaves_out() -> None:
    found = _explained("q(1..9).\nr :- q(X).", [Literal("r")])
    assert len(found.nodes[0].alternatives) == ALTERNATIVES_SHOWN + 3
    lines = _lines("q(1..9).\nr :- q(X).", [Literal("r")])
    also = [line for line in lines if "also: " in line]
    assert [line.split("also: ")[1].split(" ")[0:3] for line in also] == [
        ["r", ":-", f"q({n})."] for n in range(2, ALTERNATIVES_SHOWN + 2)
    ]
    assert "  └── and 3 more alternatives" in lines


def test_a_tree_leaves_out_one_alternative_only_by_saying_so() -> None:
    lines = _lines("q(1..7).\nr :- q(X).", [Literal("r")])
    assert sum("also: " in line for line in lines) == ALTERNATIVES_SHOWN
    assert "  └── and 1 more alternative" in lines


def test_a_tree_draws_all_the_alternatives_when_there_are_as_few_as_the_cap() -> None:
    lines = _lines("q(1..6).\nr :- q(X).", [Literal("r")])
    assert sum("also: " in line for line in lines) == ALTERNATIVES_SHOWN
    assert not any("more alternative" in line for line in lines)


def test_the_json_view_lists_each_alternative_as_a_reason() -> None:
    found = _explained("q(1..2).\nr :- q(X).", [Literal("r")])
    node = encode(found)
    assert isinstance(node, dict)
    nodes = node["nodes"]
    assert isinstance(nodes, list)
    first = nodes[0]
    assert isinstance(first, dict)
    alternatives = first["alternatives"]
    assert isinstance(alternatives, list)
    assert [(a["kind"], a["instance"]) for a in alternatives if isinstance(a, dict)] == [
        ("derived", "r :- q(2).")
    ]
    assert node["minimality"] == "shortest"


PLAIN_STYLE = Style(Color.OFF, Glyphs.PLAIN)
ALTERNATIVES: Final = (
    "a. b :- a.\np :- b.\np :- a.",
    "q(1..3).\nr.\nr :- q(X).",
    "{ c }.\na.\nc :- a.\nd ; e :- a.\nd :- a.",
    "q(1..9).\nr :- q(X).",
    "{ p }.\np.\np ; q.",
)


@pytest.mark.parametrize("text", ALTERNATIVES)
@pytest.mark.parametrize("glyphs", list(Glyphs))
def test_every_row_of_an_explanation_with_alternatives_is_the_text_views_line(
    text: str, glyphs: Glyphs
) -> None:
    roots = [Literal(name) for name in "cdepr"]
    explanation = _explained(text, roots)
    style = Style(Color.OFF, glyphs)
    lines = explanation_lines(explanation, style, spans=False, own="t.lp")
    rows = outline.explained(explanation, style, 0, own="t.lp", over=None)
    assert follows_the_text_view(rows, style, "\n".join(lines))
    painted_rows = [painted(row, style) for row in flat(rows)]
    assert any("also: " in row for row in painted_rows)


def _kinds(text: str, roots: list[Literal]) -> list[str]:
    rows = outline.steps(_explained(text, roots), PLAIN_STYLE, 0, "t.lp")
    return [type(row.about.line).__name__ for row in flat(rows) if isinstance(row.about, Drawn)]


def test_a_tree_is_made_of_steps_alternatives_and_the_count_of_those_left_out() -> None:
    kinds = _kinds("q(1..9).\nr :- q(X).", [Literal("r")])
    assert kinds == ["Step", "Step"] + ["Also"] * ALTERNATIVES_SHOWN + ["More"]


def test_a_node_shown_again_is_a_line_of_its_own_kind() -> None:
    kinds = _kinds("a. b :- a. d :- b. c :- b, d.", [Literal("c")])
    assert kinds == ["Step", "Step", "Step", "Step", "Again"]


def test_the_tree_the_views_draw_is_the_one_the_library_grows() -> None:
    explanation = _explained("q(1..3).\nr :- q(X).", [Literal("r")])
    (root,) = grow(explanation)
    assert isinstance(root.line, Step)
    assert [type(each.line) for each in root.branches] == [Step, Also, Also]
    assert [each.chained for each in root.branches] == [False, False, False]
    assert not root.chained


def test_a_step_with_a_reason_and_an_alternative_draws_both_however_deep_it_is() -> None:
    lines = _lines("a.\nb :- a.\nb :- a, a.\nc :- b.", [Literal("c")])
    assert lines[2:6] == [
        "  c :- b.                           line 4",
        "  └── b :- a.                       line 2",
        "      ├── a                         fact, line 1",
        "      └── also: b :- a, a.          line 3",
    ]


def test_each_kind_of_alternative_has_the_mark_of_its_support_and_a_count_its_own() -> None:
    rule = Rule(1, Span("t.lp", Position(1, 1), Position(1, 2)), "p.")
    none = Substitution({})
    supports: list[tuple[Support, Mark]] = [
        (Fact(rule), Mark.FACT),
        (Derived(rule, none, "p :- q."), Mark.DERIVED),
        (Chosen(rule, none, "{ p }.", None, None, 1), Mark.CHOSEN),
        (Disjunct(rule, none, "p; ….", 1), Mark.DISJUNCT),
    ]
    assert [depict(Also("p", each), "t.lp")[0] for each, _ in supports] == [m for _, m in supports]
    assert depict(More(2), "t.lp")[0] is Mark.MORE
    assert [plain(depict(More(n), "t.lp")[1]) for n in (1, 2)] == [
        "and 1 more alternative",
        "and 2 more alternatives",
    ]


def test_every_row_of_a_tree_belongs_to_the_block_it_was_built_for() -> None:
    found = _explained("q(1..7).\nr :- q(X).", [Literal("r")])
    rows = outline.steps(found, PLAIN_STYLE, 3, "t.lp")
    assert {row.about.block for row in flat(rows) if isinstance(row.about, Drawn)} == {3}


def test_the_view_names_the_step_of_a_row_that_shows_one_again_and_of_no_other() -> None:
    found = _explained("a. b :- a. d :- b. c :- b, d.", [Literal("c")])
    lines = list(flat(outline.steps(found, PLAIN_STYLE, 0, "t.lp")))
    named = [handle_of(row) for row in lines if isinstance(row.about, Drawn)]
    assert named == ["1/c", "1/b", "1/a", "1/d", "1/b"]
    alone = _explained("q(1..7).\nr :- q(X).", [Literal("r")])
    kinds = [
        (type(row.about.line), handle_of(row))
        for row in flat(outline.steps(alone, PLAIN_STYLE, 0, "t.lp"))
        if isinstance(row.about, Drawn)
    ]
    assert [handle for kind, handle in kinds if kind in (Also, More)] == [None] * (
        ALTERNATIVES_SHOWN + 1
    )
