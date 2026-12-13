"""`why --answer-set K|all`: the atoms an answer set shows as the roots, in one or in each."""

import json
import re
from pathlib import Path
from typing import Final

import pytest

from elenctic.cli import main
from elenctic.determination import Range, Truncation
from elenctic.explanation import Explanation, Explanations
from elenctic.glyphs import Glyphs
from elenctic.human import source_lines
from elenctic.inquiry import Index, WhyExit, why
from elenctic.legend import SHOWN_ATOMS
from elenctic.literals import Literal
from elenctic.paint import Color, plain
from elenctic.presentation import Style
from elenctic.program import Fault, Program
from elenctic.search import Limits
from elenctic.tui import outline

PLAIN_STYLE = Style(Color.OFF, Glyphs.PLAIN)

SHOWN: Final = "a. b :- a. { c }. d :- c.\n#show b/0. #show d/0.\n"
"""Two answer sets, `{ b }` and `{ b, d }` as shown; `a` and `c` are hidden."""
UNLIMITED: Final = Limits()
OPTIMAL: Final = "{ p; q }. :- not p, not q. #minimize { 1, p : p; 2, q : q }."


def _roots(explanation: Explanation) -> set[str]:
    atoms = {node.handle: node.atom for node in explanation.nodes}
    return {atoms[handle] for handle in explanation.roots}


def _each(text: str, *, over: Range = Range.ALL, limits: Limits = UNLIMITED) -> Explanations:
    found = why(
        Program(text, "t.lp"),
        None,
        index=Index.EVERY,
        over=over,
        limits=limits,
    )
    assert isinstance(found, Explanations)
    return found


def test_the_roots_given_no_literal_are_the_atoms_the_answer_set_shows() -> None:
    found = why(Program(SHOWN, "t.lp"), None, index=2)
    assert isinstance(found, Explanation)
    assert _roots(found) == {"b", "d"}


def test_without_a_show_directive_every_atom_is_a_root() -> None:
    found = why(Program("a. b :- a.", "t.lp"), None, index=1)
    assert isinstance(found, Explanation)
    assert _roots(found) == {"a", "b"}


def test_a_shown_term_that_is_no_atom_of_the_answer_set_is_no_root() -> None:
    found = why(Program("a. #show a/0. #show f(1) : a.", "t.lp"), None, index=1)
    assert isinstance(found, Explanation)
    assert "f(1)" in {str(each) for each in found.counterexample.answer_set.shown}
    assert _roots(found) == {"a"}


def test_an_answer_set_that_shows_nothing_is_explained_with_no_root() -> None:
    found = why(Program("a. #show.", "t.lp"), None, index=1)
    assert isinstance(found, Explanation)
    assert found.roots == ()


def test_every_answer_set_is_explained_in_the_order_the_search_read_them() -> None:
    found = _each(SHOWN)
    assert [each.counterexample.index for each in found.each if isinstance(each, Explanation)] == [
        1,
        2,
    ]
    assert [_roots(each) for each in found.each if isinstance(each, Explanation)] == [
        {"b"},
        {"b", "d"},
    ]
    assert found.cut is None
    assert WhyExit.of(found) is WhyExit.EXPLAINED


def test_a_literal_is_explained_in_every_answer_set_when_one_is_given() -> None:
    found = why(Program(SHOWN, "t.lp"), Literal("d"), index=Index.EVERY)
    assert isinstance(found, Explanations)
    assert [_roots(each) for each in found.each if isinstance(each, Explanation)] == [{"d"}, {"d"}]


def test_a_search_cut_short_says_what_cut_it_and_ends() -> None:
    found = _each(SHOWN, limits=Limits(max_answer_sets=1))
    assert len(found.each) == 1
    assert found.cut is Truncation.MAX_ANSWER_SETS
    assert WhyExit.of(found) is WhyExit.ENDED


def test_every_optimum_is_explained_and_no_worse_answer_set() -> None:
    found = _each(OPTIMAL, over=Range.OPTIMAL)
    assert [_roots(each) for each in found.each if isinstance(each, Explanation)] == [{"p"}]


def test_a_program_with_no_answer_set_is_refuted_for_every_answer_set() -> None:
    found = why(Program("a :- not a.", "t.lp"), None, index=Index.EVERY)
    assert not isinstance(found, Explanations | Fault)
    assert WhyExit.of(found) is WhyExit.FAULT


def test_the_library_refuses_no_query_and_no_index() -> None:
    with pytest.raises(TypeError, match="an index names one"):
        why(Program("a.", "t.lp"), None)  # type: ignore[call-overload]


def _cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, *arguments: str
) -> tuple[int, str, str]:
    case = tmp_path / "t.lp"
    case.write_text(text)
    code = main(["why", str(case), *arguments])
    written = capsys.readouterr()
    return code, written.out, written.err


def test_the_command_refuses_neither_a_query_nor_an_answer_set(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = _cli(tmp_path, capsys, SHOWN)
    assert (code, out) == (WhyExit.FAULT, "")
    assert "asks of a QUERY, or of an answer set" in err
    assert "--answer-set K|all" in err


@pytest.mark.parametrize("index", ["0", "-1", "some"])
def test_an_index_is_a_positive_integer_or_all(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], index: str
) -> None:
    case = tmp_path / "t.lp"
    case.write_text(SHOWN)
    with pytest.raises(SystemExit) as stopped:
        main(["why", str(case), f"--answer-set={index}"])
    assert stopped.value.code == WhyExit.FAULT
    assert f"{index!r} is not a positive integer or `all`" in capsys.readouterr().err


def test_an_index_past_the_last_answer_set_is_refused_with_how_many_there_are(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = _cli(tmp_path, capsys, SHOWN, "--answer-set", "3")
    assert code == WhyExit.FAULT
    assert "there is no answer set 3: the search read 2" in err


def test_the_text_heads_the_shown_atoms_and_says_when_none_is_shown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = _cli(tmp_path, capsys, "a. #show.", "--answer-set", "1", "--format", "text")
    assert code == WhyExit.EXPLAINED
    assert out.startswith("why: the atoms it shows\n")
    assert "the answer set shows no atom" in out


def test_a_cut_search_says_so_after_what_it_read_and_ends(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ("--answer-set", "all", "--max-answer-sets", "1", "--format", "text")
    code, out, _ = _cli(tmp_path, capsys, SHOWN, *arguments)
    assert code == WhyExit.ENDED
    assert out.index("answer set 1: { b }") < out.index("search ended: answer-set limit reached")


def _views(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    asked = ("--answer-set", "all", "--format")
    return {
        view: _cli(tmp_path, capsys, SHOWN, *asked, view)[1] for view in ("text", "json", "mermaid")
    }


def test_every_view_shows_the_same_answer_sets_and_roots(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    views = _views(tmp_path, capsys)
    expected = ["answer set 1 of 2: { b }", "answer set 2 of 2: { b, d }"]
    assert re.findall(r"= (answer set .*)", views["text"]) == expected
    titles = re.findall(r'subgraph s\d+\["the atoms it shows in (.*)"\]', views["mermaid"])
    assert titles == expected
    document = json.loads(views["json"])
    assert document["exit_code"] == WhyExit.EXPLAINED
    each = document["why"]["each"]
    assert document["why"]["kind"] == "explanations"
    assert [one["counterexample"]["index"] for one in each] == [1, 2]
    assert [one["roots"] for one in each] == [["1/b"], ["2/b", "2/d"]]
    found = _each(SHOWN)
    rows = outline.why(
        "the atoms it shows", found, PLAIN_STYLE, source_lines(None), own="t.lp", over=Range.ALL
    )
    phrases = [plain(row.phrase) for row in rows[0].children]
    assert [each for each in phrases if each.startswith("answer set")] == expected


def test_the_interactive_view_says_what_cut_the_search_after_what_it_read() -> None:
    found = _each(SHOWN, limits=Limits(max_answer_sets=1))
    rows = outline.why(
        SHOWN_ATOMS, found, PLAIN_STYLE, source_lines(None), own="t.lp", over=Range.ALL
    )
    phrases = [plain(row.phrase) for row in rows[0].children]
    assert phrases[0] == "answer set 1: { b }"
    assert phrases[-1] == "= search ended: answer-set limit reached (--max-answer-sets)"


def test_the_mermaid_view_of_an_answer_set_that_shows_nothing_is_empty_with_the_text_beside(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = _cli(
        tmp_path, capsys, "a. #show.", "--answer-set", "all", "--format", "mermaid"
    )
    assert (code, out) == (WhyExit.EXPLAINED, "flowchart TD\n")
    assert "the answer set shows no atom" in err
