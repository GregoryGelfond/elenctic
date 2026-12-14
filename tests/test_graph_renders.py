"""Explanations drawn as Mermaid flowcharts: a node for each, and the arrows between them."""

from pathlib import Path
from typing import Final

import pytest

from elenctic.branches import ALTERNATIVES_SHOWN, Also, More
from elenctic.cli import main
from elenctic.contract import Solver
from elenctic.determination import Consistent, NoAssumptions, Range, Truncation
from elenctic.diagram import diagram
from elenctic.explanation import Counterexample, Explanation
from elenctic.inquiry import why
from elenctic.literals import Literal
from elenctic.mermaid_view import Drawing, escaped, kind, mermaid
from elenctic.program import Program
from elenctic.session import Session, session
from elenctic.verdicts import Ended

DRAWN: Final = Path(__file__).parent / "graphs"
EXAMPLES: Final = Path(__file__).parent.parent / "docs" / "examples"
ROOTS: Final = {"diamond": "p", "alternatives": "r", "cycle": "a", "choice": "p"}
"""Each case, under its name in DRAWN, and the root it explains."""
SHARED_AND_ALSO: Final = "f. a :- f. b :- f. p :- a, b. p :- f."
CYCLE: Final = "a :- b. b :- a."
MANY: Final = "q(1..8). r :- q(X)."


def _explained(text: str, *roots: str) -> Explanation:
    opening = session(Program(text, "t.lp"), Solver.CLINGO)
    assert isinstance(opening, Session)
    found = opening.solve()
    assert isinstance(found, Consistent)
    asked = [Literal(root) for root in roots]
    return opening.explain(asked, Counterexample(found.evidence.first, 1, None))


def _chart(text: str, root: str) -> str:
    return mermaid([Drawing(root, _explained(text, root), "t.lp")])


@pytest.mark.parametrize("name", list(ROOTS))
def test_an_explanation_is_drawn_as_it_was(name: str) -> None:
    explanation = _explained((DRAWN / f"{name}.lp").read_text(), ROOTS[name])
    assert mermaid([Drawing("t", explanation, "t.lp")]) == (DRAWN / f"{name}.mmd").read_text()


def test_a_shared_node_is_one_node_with_an_arrow_from_each_reason() -> None:
    written = (DRAWN / "diamond.mmd").read_text()
    assert written.count('[("f<br/>fact, line 1")]') == 1
    assert written.count(" --> ") == 5


def test_each_node_has_one_box_and_each_alternative_one_more() -> None:
    explanation = _explained(SHARED_AND_ALSO, "p")
    drawn = diagram(explanation)
    assert [type(each) for each in drawn.boxes[len(explanation.nodes) :]] == [Also]
    alternative = [arrow for arrow in drawn.arrows if arrow.alternative]
    assert [arrow.target for arrow in alternative] == [len(explanation.nodes)]


def test_alternatives_past_the_cap_are_one_box_saying_how_many() -> None:
    drawn = diagram(_explained(MANY, "r"))
    assert sum(isinstance(each, Also) for each in drawn.boxes) == ALTERNATIVES_SHOWN
    assert [each.count for each in drawn.boxes if isinstance(each, More)] == [2]


def test_an_alternative_is_a_dotted_arrow_to_a_dashed_node() -> None:
    written = _chart(MANY, "r")
    assert written.count(" -.-> ") == ALTERNATIVES_SHOWN + 1
    assert '{{"and 2 more alternatives"}}' in written
    assert "classDef also stroke-dasharray: 4 3" in written
    assert "classDef more stroke-dasharray: 4 3" in written
    assert "classDef" not in (DRAWN / "diamond.mmd").read_text()


def test_an_absence_that_leads_back_to_itself_closes_the_loop_with_an_arrow() -> None:
    written = _chart(CYCLE, "a")
    assert "n3 --> n0" in written
    assert '(["not a<br/>' in written


def test_labels_hold_quotes_hashes_and_angle_brackets_as_entities() -> None:
    assert escaped('p("a") :- #count{ X : q(X) } > 1.') == (
        "p(#quot;a#quot;) :- #35;count{ X : q(X) } #gt; 1."
    )
    assert escaped("[x]; y <z>\nw") == "[x]; y #lt;z#gt; w"


def test_a_counted_aggregate_is_written_escaped() -> None:
    text = 'q(1). p :- #count{ X : q(X) } >= 1, "s" != "t".'
    written = _chart(text, "p")
    assert "#35;count" in written
    assert "needs #gt;= 1" in written
    assert "#quot;s#quot; != #quot;t#quot;" in written


def test_no_explanation_is_an_empty_chart() -> None:
    assert mermaid([]) == "flowchart TD\n"


def test_one_explanation_is_the_chart_itself() -> None:
    written = _chart(MANY, "r")
    assert "subgraph" not in written
    assert "    n0[" in written


def test_several_explanations_are_subgraphs_with_nodes_named_apart() -> None:
    first, second = _explained(CYCLE, "a"), _explained(SHARED_AND_ALSO, "p")
    written = mermaid([Drawing('one "a"', first, "t.lp"), Drawing("two", second, "t.lp")])
    assert written.splitlines()[:2] == ["flowchart TD", '    subgraph s1["one #quot;a#quot;"]']
    assert '    subgraph s2["two"]' in written
    assert written.count("    end\n") == 2
    assert "        s1n0(" in written
    assert "        s2n0[" in written
    assert "        s2n0 --> s2n1" in written
    assert "    class s2n0 derived\n    class s2n1 fact\n    class s2n2 also\n" in written
    assert "\n    n0" not in written


def test_a_class_is_declared_once_for_the_nodes_of_every_explanation() -> None:
    first, second = _explained(MANY, "r"), _explained(SHARED_AND_ALSO, "p")
    written = mermaid([Drawing("one", first, "t.lp"), Drawing("two", second, "t.lp")])
    assert written.count("classDef also") == 1
    declared = [
        line for line in written.splitlines() if line.startswith("    class ") and " also" in line
    ]
    assert len(declared) == 1
    assert "s1n2" in declared[0]
    assert "s2n" in declared[0]


def _run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, *arguments: str
) -> tuple[int, str, str]:
    case = tmp_path / "t.lp"
    case.write_text(text)
    code = main([arguments[0], str(case), *arguments[1:], "--format", "mermaid"])
    written = capsys.readouterr()
    return code, written.out, written.err


def test_why_answer_set_writes_the_explanation_as_a_flowchart(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = _run(tmp_path, capsys, SHARED_AND_ALSO, "why", "p", "--answer-set", "1")
    assert code == 0
    assert out == _chart(SHARED_AND_ALSO, "p")


def test_why_answer_set_of_an_outranked_atom_draws_why_the_optimum_lacks_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = "1 { a; b } 1. #minimize { 1 : a; 2 : b }."
    code, out, _ = _run(
        tmp_path, capsys, text, "why", "b", "--answer-set", "1", "--over", "optimal"
    )
    assert code == 0
    assert out.startswith("flowchart TD\n")
    assert '(["not b<br/>' in out


def test_why_answer_set_with_no_answer_set_is_an_empty_chart_and_the_reason_as_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = _run(tmp_path, capsys, "a. :- a.", "why", "a", "--answer-set", "1")
    assert code == 2
    assert out == "flowchart TD\n"
    assert "no answer set" in err


def test_why_warrant_has_a_subgraph_for_each_witness(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = _run(tmp_path, capsys, "1 { a; b } 1.", "why", "{ a }")
    assert code == 0
    assert out.count("    subgraph s") == 2
    assert '    subgraph s1["true in answer set 1: { a }"]' in out
    assert "        s2n0(" in out


def test_why_warrant_of_one_witness_is_one_chart(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = _run(tmp_path, capsys, "a. b :- a.", "why", "{ b }")
    assert code == 0
    assert "subgraph" not in out
    assert out.startswith("flowchart TD\n    n0[")


def test_why_warrant_without_an_answer_set_is_an_empty_chart_and_the_reason_as_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = _run(tmp_path, capsys, "a. :- a.", "why", "{ a }")
    assert code == 2
    assert out == "flowchart TD\n"
    assert "no answer set" in err


def test_explain_has_a_subgraph_for_each_failed_claim(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        ["explain", str(EXAMPLES / "chain.lp"), str(EXAMPLES / "laptop.lp"), "--format", "mermaid"]
    )
    out = capsys.readouterr().out
    assert code == 1
    assert out.count("    subgraph s") == 2
    assert 'chain.lp: @query no { reach(c), reach(d) }"' in out
    assert "s1n0[" in out
    assert "s2n0(" in out


def test_explain_of_one_failed_claim_is_one_chart(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["explain", str(EXAMPLES / "chain.lp"), "--format", "mermaid"])
    out = capsys.readouterr().out
    assert code == 1
    assert "subgraph" not in out
    assert out.startswith("flowchart TD\n    n0[")


def test_explain_draws_the_failed_claims_beside_a_source_it_could_not_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    library = tmp_path / "library.lp"
    library.write_text("a.")
    code = main(["explain", str(library), str(EXAMPLES / "chain.lp"), "--format", "mermaid"])
    written = capsys.readouterr()
    assert code == 2
    assert "subgraph" not in written.out
    assert written.out.startswith("flowchart TD\n    n0[")
    assert "carries no contract tag" in written.err


def test_explain_notices_a_failed_claim_it_cannot_draw_beside_one_it_draws(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ruled, orders = str(EXAMPLES / "ruled-out.lp"), str(EXAMPLES / "orders.lp")
    code = main(["explain", ruled, orders, "--format", "mermaid"])
    written = capsys.readouterr()
    assert code == 1
    assert written.out.startswith("flowchart TD\n    n0[")
    assert written.err == f"not drawn: {ruled}: @brave {{ stay(ann,1) }}: ruled out\n"


def test_why_answer_set_all_notices_a_search_cut_short_beside_what_it_draws(
    capsys: pytest.CaptureFixture[str],
) -> None:
    team = str(EXAMPLES / "team.lp")
    main(["why", team, "--answer-set", "all", "--max-answer-sets", "1", "--format", "mermaid"])
    written = capsys.readouterr()
    assert written.out.startswith("flowchart TD\n")
    cut = "search ended: answer-set limit reached (--max-answer-sets)"
    assert written.err == f"not drawn: the atoms it shows: {cut}\n"


def test_why_warrant_notices_what_rules_out_the_query_beside_its_witnesses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = _run(tmp_path, capsys, "{ a }.\nb.\n:- a, b.\n", "why", "{ a }")
    assert code == 0
    assert out.startswith("flowchart TD\n")
    assert err == "not drawn: { a }: ruled out\n"


def test_a_result_left_undrawn_is_named_as_the_text_view_heads_it() -> None:
    optimum = Program("1 { a; b } 1.\n#minimize { 1 : a; 2 : b }.\n")
    found = [
        why(Program("a.\n:- a.\n"), None, index=1),
        why(Program("{ a }.\n:- a.\n"), Literal("a"), index=1),
        why(optimum, Literal("b"), index=1, over=Range.OPTIMAL),
        NoAssumptions(),
        Ended(Truncation.MAX_SECONDS),
        None,
    ]
    assert [kind(each) for each in found] == [
        "blamed",
        "ruled out",
        "outranked",
        "refutation",
        "search ended: time limit reached (--max-seconds)",
        "no evidence",
    ]


def test_explain_with_no_failed_claim_is_an_empty_chart_and_the_summary_as_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = _run(tmp_path, capsys, "% @expect sat\na.", "explain")
    assert code == 0
    assert out == "flowchart TD\n"
    assert "1/1 passed" in err


@pytest.mark.parametrize("command", ["test", "ask"])
def test_a_command_with_no_explanation_refuses_to_draw_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    arguments = [command, "a"] if command == "ask" else [command]
    code, out, err = _run(tmp_path, capsys, "% @expect sat\na.", *arguments)
    assert code == 2
    assert out == ""
    assert f"draws explanations, and `{command}` gives none" in err


def test_json_and_mermaid_are_two_views(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    case = tmp_path / "t.lp"
    case.write_text("a.")
    code = main(["why", str(case), "a", "--answer-set", "1", "--format", "mermaid", "--json"])
    assert code == 2
    assert "ask for two views" in capsys.readouterr().err
