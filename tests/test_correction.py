"""The fewest constraints, then instances, whose dropping leaves an answer set: a correction."""

import json
from dataclasses import replace

import pytest

from elenctic.determination import (
    Consistent,
    Inconclusive,
    Inconsistent,
    Incumbent,
    NoAssumptions,
    Range,
    Truncation,
)
from elenctic.evidence_view import ruled_out_lines, why_lines
from elenctic.explanation import Bounds, Contradiction, Correction
from elenctic.glyphs import Glyphs
from elenctic.inquiry import why
from elenctic.json_view import encode
from elenctic.literals import Function, Literal
from elenctic.paint import Color
from elenctic.presentation import Style
from elenctic.program import Program
from elenctic.query import Warrant
from elenctic.session import Session
from elenctic.substitution import Substitution
from elenctic.terms import Variable
from elenctic.tui import outline


def contradiction(text: str) -> Contradiction:
    found = why(Program(text, "t.lp"), None, index=1)
    assert isinstance(found, Contradiction), found
    return found


def corrected(text: str) -> Correction:
    found = contradiction(text).correction
    assert found is not None
    return found


def lines_of(correction: Correction) -> list[tuple[int, str]]:
    return sorted(
        (each.rule.span.start.line, str(each.substitution)) for each in correction.constraints
    )


PLAIN_STYLE = Style(Color.OFF, Glyphs.PLAIN)
ONE_OR_TWO = "p(1..4).\n{ fix }.\n:- p(X), not fix.\nq.\nr.\n:- fix, q.\n:- fix, r.\n"

FOUR = [(3, "{X=1}"), (3, "{X=2}"), (3, "{X=3}"), (3, "{X=4}")]


def test_one_constraint_of_four_instances_beats_two_constraints_of_one_each() -> None:
    found = corrected(ONE_OR_TWO)
    assert found.optimal
    assert lines_of(found) == FOUR


def test_a_choice_over_an_interval_is_corrected_only_where_it_exceeds_its_bound() -> None:
    found = contradiction("{ a(1..3) } 1.\na(1).\np.\n:- p.\n")
    assert [each.rule.text for each in found.constraints] == [":- p."]
    assert found.correction is not None
    assert found.correction.optimal
    assert [each.rule.text for each in found.correction.constraints] == [":- p."]


def test_each_value_of_an_interval_in_a_constraint_is_an_instance_of_its_own() -> None:
    found = corrected("p(1..3).\n:- p(1..3).\n")
    texts = sorted(each.instance for each in found.constraints)
    assert texts == ["#false :- p(1).", "#false :- p(2).", "#false :- p(3)."]
    assert lines_of(found) == [(2, "{}"), (2, "{}"), (2, "{}")]


def test_a_literal_after_a_conditional_one_stays_in_the_body_of_its_constraint() -> None:
    found = corrected("q(1..2).\np(1..2).\n:- p(X) : q(X); q(1..2).\n")
    texts = sorted(each.instance for each in found.constraints)
    assert texts == ["#false :- p(X): q(X); q(1).", "#false :- p(X): q(X); q(2)."]


def test_two_instances_beat_the_three_an_interval_grounds_to() -> None:
    text = "p(1..3).\n{ fix }.\n:- p(1..3), not fix.\n:- p(X), X < 3, fix.\n"
    assert lines_of(corrected(text)) == [(4, "{X=1}"), (4, "{X=2}")]


def test_a_rule_whose_head_is_true_is_no_constraint_to_drop() -> None:
    assert [each.rule.text for each in corrected("#true.\na.\n:- a.\n").constraints] == [":- a."]


def test_among_as_many_constraints_the_fewer_instances_win() -> None:
    text = "p(1..3).\nq(1..2).\n{ fix }.\n:- p(X), not fix.\n:- fix, q(Y).\n"
    assert lines_of(corrected(text)) == [(5, "{Y=1}"), (5, "{Y=2}")]


def test_the_pieces_of_a_pooled_constraint_count_as_one_constraint() -> None:
    text = "p(1;2).\n{ fix }.\n:- p(1;2), not fix.\nq.\nr.\n:- fix, q.\n:- fix, r.\n"
    assert [line for line, _ in lines_of(corrected(text))] == [3, 3]


@pytest.mark.parametrize(
    "objective",
    [
        ":~ not fix. [1@5]\n",
        "#maximize { 1@3 : fix }.\n",
        "#minimize { 1@4 : not fix }.\n",
        ":~ fix. [-10@2]\n",
        ":~ fix. [-10@1]\n",
    ],
)
def test_the_programs_own_objective_does_not_distort_the_correction(objective: str) -> None:
    assert lines_of(corrected(ONE_OR_TWO + objective)) == FOUR


def test_a_choice_bound_is_corrected_as_a_constraint_is() -> None:
    found = corrected("c(1;2).\n1 { a(X) : c(X) } 1.\n:- a(X).\n:- a(X), c(X).\n")
    (each,) = found.constraints
    assert (each.rule.span.start.line, each.bounds) == (2, Bounds(1, 1, 2, 0))


def test_each_instance_corrected_is_explained_where_it_fires() -> None:
    (each,) = corrected("p.\nq :- p.\n:- q.\n").constraints
    assert each.explanation is not None
    assert each.explanation.counterexample.index == 1
    assert Literal("q") in each.explanation.counterexample.answer_set.atoms
    assert each.instance == "#false :- q."


def test_a_literal_ruled_out_carries_its_correction() -> None:
    found = why(Program("{ a }.\nb.\n:- a, b.\n:- a.\n", "t.lp"), Literal("a"))
    assert isinstance(found, Warrant)
    assert found.ruled_out is not None
    correction = found.ruled_out.correction
    assert correction is not None
    assert sorted(each.rule.span.start.line for each in correction.constraints) == [3, 4]


def test_a_search_cut_before_any_correction_gives_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Session, "optimize", lambda *_a, **_k: Inconclusive(Truncation.MAX_SECONDS))
    found = contradiction("p.\n:- p.\n")
    assert (found.correction, len(found.constraints)) == (None, 1)


def test_a_search_cut_after_some_correction_does_not_claim_it_optimal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    solve = Session.solve

    def incumbent(self: Session, *args: object, **kwargs: object) -> object:
        found = solve(self, *args)  # type: ignore[arg-type]
        assert isinstance(found, Consistent), kwargs
        return Consistent(Incumbent(found.evidence.first), Truncation.MAX_SECONDS)

    monkeypatch.setattr(Session, "optimize", incumbent)
    found = corrected("{ p }.\n:- p.\n:- not p.\n")
    assert not found.optimal


def test_no_correction_is_claimed_when_the_relaxed_program_has_no_answer_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Session, "optimize", lambda *_a, **_k: Inconsistent(NoAssumptions()))
    assert contradiction("p.\n:- p.\n").correction is None


def shown(found: Contradiction) -> str:
    style = Style(Color.OFF, Glyphs.PLAIN)
    return "\n".join(
        why_lines("t.lp", "", found, style, lambda _: None, spans=False, over=Range.ALL)
    )


def test_the_text_words_the_correction_and_its_caveat() -> None:
    found = contradiction("p.\n:- p.\n")
    text = shown(found)
    assert "correction: dropping the constraints blamed together is enough" in text
    cut = Contradiction(
        found.refutation, found.constraints, correction=Correction((), optimal=False)
    )
    text = shown(cut)
    assert "the search was cut, so fewer may be enough" in text
    none = Contradiction(found.refutation, found.constraints, correction=None)
    text = shown(none)
    assert "correction: none found" in text


def test_the_tui_rows_hold_the_correction() -> None:
    rows = outline.contradicted(contradiction("p.\n:- p.\n"), PLAIN_STYLE, 0, own="t.lp")
    words = ["".join(piece.text for piece in row.phrase) for row in rows]
    assert any("correction: dropping the constraints blamed together" in word for word in words)


def test_the_json_encodes_the_correction() -> None:
    found = contradiction("p.\n:- p.\n")
    assert found.correction is not None
    encoded = json.loads(json.dumps(encode(found)))
    assert encoded["correction"]["kind"] == "correction"
    assert encoded["correction"]["optimal"] is True


def test_the_instances_dropped_are_shown_firing_without_the_constraints_dropped() -> None:
    assert "its body holds where it fires, without the constraints dropped:" in shown(
        contradiction(PARTIAL)
    )


RULED_OUT = "{ a }.\nb.\n:- a, b.\n:- a.\n"


def test_the_text_and_tui_show_the_correction_of_a_literal_ruled_out() -> None:
    found = why(Program(RULED_OUT, "t.lp"), Literal("a"))
    assert isinstance(found, Warrant)
    assert found.ruled_out is not None
    style = Style(Color.OFF, Glyphs.PLAIN)
    text = "\n".join(ruled_out_lines(found.ruled_out, style, spans=False, own="t.lp"))
    assert "correction: dropping these together is enough" in text
    assert text.count("without the constraints dropped:") == 1  # the blamed one points above
    rows = outline.ruled(found.ruled_out, PLAIN_STYLE, 0, own="t.lp")
    words = ["".join(piece.text for piece in row.phrase) for row in rows]
    assert any("correction: dropping these" in word for word in words)
    assert sum("t.lp:" in word for word in words) == 3  # one blamed, two dropped


def test_the_tui_says_when_no_correction_was_found() -> None:
    found = replace(contradiction("p.\n:- p.\n"), correction=None)
    rows = outline.contradicted(found, PLAIN_STYLE, 0, own="t.lp")
    assert "".join(piece.text for piece in rows[-1].phrase).endswith(
        "correction: none found; the search was cut first"
    )


PARTIAL = "p(1..3).\n{ fix }.\n:- p(X), not fix.\nq.\nr.\n:- fix, q.\n:- fix, r.\n"


def correction_part(text: str) -> str:
    return text[text.index("correction:") :]


def test_a_correction_of_the_blamed_instances_is_one_line_saying_so() -> None:
    text = shown(contradiction("p.\nq :- p.\n:- q.\n"))
    part = correction_part(text)
    assert "correction: dropping the constraints blamed together is enough" in part
    assert "t.lp:" not in part
    assert "its body holds" not in part


def test_a_cut_correction_of_the_blamed_instances_keeps_its_caveat_on_one_line() -> None:
    found = contradiction("p.\n:- p.\n")
    assert found.correction is not None
    cut = replace(found, correction=replace(found.correction, optimal=False))
    part = correction_part(shown(cut))
    assert "the constraints blamed together is enough; the search was cut" in part
    assert "t.lp:" not in part


def test_a_correction_instance_explained_as_blamed_keeps_its_line_and_not_its_tree() -> None:
    found = contradiction(PARTIAL)
    assert found.correction is not None
    blamed_keys = [(b.rule, b.substitution) for b in found.constraints]
    shared = [c for c in found.correction.constraints if (c.rule, c.substitution) in blamed_keys]
    assert len(shared) == 1
    part = correction_part(shown(found))
    assert part.count("= t.lp:") == 3
    assert part.count("without the constraints dropped:") == 2
    assert part.count("explained above") == 1


def test_each_instance_of_a_pool_is_explained_above_only_if_it_was_explained_as_blamed() -> None:
    found = contradiction("p(1;2).\n:- p(1;2).\n")
    part = correction_part(shown(found))
    assert part.count("= t.lp:") == 2
    assert part.count("without the constraints dropped:") == 1
    assert part.count("explained above") == 1


RULED_PARTIAL = "{ a }.\nb.\n:- a, b.\n:- a.\n"


def test_the_correction_of_a_literal_ruled_out_does_not_repeat_a_tree_explained_above() -> None:
    found = why(Program(RULED_PARTIAL, "t.lp"), Literal("a"))
    assert isinstance(found, Warrant)
    assert found.ruled_out is not None
    style = Style(Color.OFF, Glyphs.PLAIN)
    text = "\n".join(ruled_out_lines(found.ruled_out, style, spans=False, own="t.lp"))
    part = correction_part(text)
    assert part.count("= t.lp:") == 2
    assert part.count("without the constraints dropped:") == 1
    assert part.count("explained above") == 1


def test_a_correction_sharing_nothing_with_the_blame_shows_every_tree() -> None:
    found = contradiction("p.\n:- p.\n")
    (blamed_one,) = found.constraints
    other = replace(blamed_one, substitution=Substitution({Variable("X"): Function("y", [])}))
    apart = replace(found, correction=Correction((other,)))
    part = correction_part(shown(apart))
    assert part.count("= t.lp:") == 1
    assert part.count("without the constraints dropped:") == 1
    assert "explained above" not in part


def test_the_tui_says_in_one_row_when_the_correction_is_the_blamed_instances() -> None:
    found = contradiction("p.\nq :- p.\n:- q.\n")
    rows = outline.contradicted(found, PLAIN_STYLE, 0, own="t.lp")
    words = ["".join(piece.text for piece in row.phrase) for row in rows]
    assert sum("t.lp:" in word for word in words) == 1  # the blamed one; the correction says so
    assert words[-1].endswith("correction: dropping the constraints blamed together is enough")


def test_the_json_keeps_the_correction_with_its_explanations_when_it_is_the_blame() -> None:
    found = contradiction("p.\nq :- p.\n:- q.\n")
    encoded = json.loads(json.dumps(encode(found)))
    (each,) = encoded["correction"]["constraints"]
    assert each["explanation"] is not None
    assert each["explanation"]["nodes"]


def below(row: outline.Row) -> list[str]:
    return ["".join(piece.text for piece in child.phrase) for child in row.children]


def test_the_tui_points_a_correction_instance_explained_as_blamed_above() -> None:
    rows = outline.contradicted(contradiction(PARTIAL), PLAIN_STYLE, 0, own="t.lp")
    at = next(
        i for i, row in enumerate(rows) if "correction:" in "".join(p.text for p in row.phrase)
    )
    correction = rows[at + 1 :]
    assert len(correction) == 3
    assert sum(any("explained above" in line for line in below(row)) for row in correction) == 1
    assert (
        sum(
            any("without the constraints dropped:" in line for line in below(row))
            for row in correction
        )
        == 2
    )


def test_the_tui_shows_the_correction_of_a_literal_ruled_out_as_the_text_does() -> None:
    found = why(Program(RULED_PARTIAL, "t.lp"), Literal("a"))
    assert isinstance(found, Warrant)
    assert found.ruled_out is not None
    rows = outline.ruled(found.ruled_out, PLAIN_STYLE, 0, own="t.lp")
    at = next(
        i for i, row in enumerate(rows) if "correction:" in "".join(p.text for p in row.phrase)
    )
    correction = rows[at + 1 :]
    assert len(correction) == 2
    assert sum(any("explained above" in line for line in below(row)) for row in correction) == 1


SUBSET = "{ a }.\n{ b }.\n:- a, b.\n:- not a.\n:- not b.\n"


def test_a_correction_that_is_part_of_the_blame_is_listed_not_called_the_blame() -> None:
    found = contradiction(SUBSET)
    assert found.correction is not None
    assert len(found.correction.constraints) < len(found.constraints)
    part = correction_part(shown(found))
    assert "dropping the constraints blamed together" not in part
    assert part.count("= t.lp:") == 1


def test_a_correction_instance_blamed_without_its_body_explained_is_not_pointed_above() -> None:
    found = contradiction(SUBSET)
    assert found.correction is not None
    (each,) = found.correction.constraints
    unexplained = tuple(
        replace(b, explanation=None)
        if (b.rule, b.substitution) == (each.rule, each.substitution)
        else b
        for b in found.constraints
    )
    part = correction_part(shown(replace(found, constraints=unexplained)))
    assert "explained above" not in part
    assert "= t.lp:" in part


def test_a_choice_bound_pointed_above_keeps_its_bounds() -> None:
    found = contradiction("p.\n:- p.\n")
    assert found.correction is not None
    (choice,) = corrected("c(1;2).\n1 { a(X) : c(X) } 1.\n:- a(X).\n:- a(X), c(X).\n").constraints
    assert choice.bounds is not None
    pointed = replace(
        found,
        correction=Correction((choice,)),
        constraints=(
            choice,
            replace(choice, substitution=Substitution({Variable("X"): Function("y", [])})),
        ),
    )
    part = correction_part(shown(pointed))
    assert "explained above" in part
    assert "needs 1..1" in part


def test_the_tui_does_not_point_above_a_correction_instance_blamed_without_explanation() -> None:
    found = contradiction(SUBSET)
    assert found.correction is not None
    (each,) = found.correction.constraints
    unexplained = tuple(
        replace(b, explanation=None)
        if (b.rule, b.substitution) == (each.rule, each.substitution)
        else b
        for b in found.constraints
    )
    rows = outline.contradicted(replace(found, constraints=unexplained), PLAIN_STYLE, 0, own="t.lp")
    lines = ["".join(p.text for p in row.phrase) for row in rows] + [
        line for row in rows for line in below(row)
    ]
    assert not any("explained above" in line for line in lines)
