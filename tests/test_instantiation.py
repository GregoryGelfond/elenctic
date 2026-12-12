"""An atom no rule instance can derive, explained by each rule whose head matches it."""

from clingo import Function, Number

from elenctic.explanation import Node, NoRule, Unexpanded, Unexplained, Uninstantiated
from elenctic.json_view import encode
from elenctic.legend import Mark, cited, label, mark, words
from elenctic.literals import Literal
from elenctic.paint import Piece
from elenctic.terms import Variable
from test_session import why

PROGRAM = """\
#const lim = 30.
person(ann;clare).
age(ann,40). age(clare,5).
punish(X) :- person(X), age(X,A), A > lim.
sentence(X,prison) :- punish(X), not pardon(X).
sentence(X,fine) :- fined(X,_).
reach(X) :- edge(Y,X), reach(Y).
reach(a).
p :- q.
q :- p.
sq(X*X) :- person(X).
r(X+1) :- n(X), s(X).
n(1..3).
s(X) :- r(X).
{ pick(X) } :- person(X), X != ann, X != clare.
t(X) :- person(Y), age(Y,A), X = clare, A > 100.
"""


def _why(atom: Literal, max_depth: int | None = None) -> dict[str, Node]:
    if max_depth is None:
        return why(PROGRAM, [atom])
    return why(PROGRAM, [atom], max_depth=max_depth)


def _clare(name: str, *more: str) -> Literal:
    return Literal(name, (Function("clare"), *(Function(m) for m in more)))


def _text(node: Node) -> str:
    return "".join(piece.text for piece in (*label(node), Piece("  "), *words(node, "t.lp")))


def test_a_rule_whose_head_matches_is_attempted_down_to_its_first_literal_that_never_holds() -> (
    None
):
    by = _why(_clare("sentence", "prison"))
    root = by["1/not sentence(clare,prison)"]
    assert root.reason == NoRule()
    assert root.children == ("1/not sentence(clare,prison)#r6",)
    attempt = by["1/not sentence(clare,prison)#r6"]
    assert isinstance(attempt.reason, Uninstantiated)
    assert (attempt.reason.instance, attempt.reason.literal) == (
        "sentence(clare,prison) :- punish(clare), not pardon(clare).",
        "punish(clare)",
    )
    assert attempt.children == ("1/not punish(clare)",)
    assert (attempt.atom, attempt.holds) == ("sentence(clare,prison)", False)
    below = by["1/not punish(clare)#r5"].reason
    assert isinstance(below, Uninstantiated)
    assert (below.instance, below.literal) == (
        "punish(clare) :- person(clare), age(clare,5), 5 > lim.",
        "5 > lim",
    )
    assert {k.name: str(v) for k, v in below.substitution.bindings.items()} == {
        "X": "clare",
        "A": "5",
    }


def test_a_rule_whose_head_does_not_match_is_not_attempted() -> None:
    by = _why(_clare("sentence", "jail"))
    assert by["1/not sentence(clare,jail)"] == Node(
        "1/not sentence(clare,jail)", "sentence(clare,jail)", holds=False, reason=NoRule()
    )


def test_a_literal_whose_variables_no_binding_reaches_is_written_with_them() -> None:
    reason = _why(Literal("reach", (Function("c"),)))["1/not reach(c)#r8"].reason
    assert isinstance(reason, Uninstantiated)
    assert reason.literal == "edge(Y,c)"
    anonymous = _why(_clare("sentence", "fine"))["1/not sentence(clare,fine)#r7"]
    assert isinstance(anonymous.reason, Uninstantiated)
    assert anonymous.reason.literal == "fined(clare,_)"
    assert anonymous.children == ()


def test_an_unfounded_loop_of_rules_that_never_fire_comes_back_to_itself() -> None:
    by = _why(Literal("p"))
    assert by["1/not p#r10"].children == ("1/not q",)
    assert by["1/not q#r11"].children == ("1/not p",)
    assert isinstance(by["1/not q"].reason, NoRule)


def test_attempts_go_no_deeper_than_max_depth() -> None:
    by = _why(Literal("r", (Number(3),)), max_depth=2)
    first = by["1/not r(3)#r13"].reason
    assert isinstance(first, Uninstantiated)
    assert (first.instance, first.literal) == ("r(3) :- n(2), s(2).", "s(2)")
    assert isinstance(by["1/not r(2)"].reason, Unexpanded)


def test_a_head_grounding_cannot_match_is_not_explained() -> None:
    by = _why(Literal("sq", (Number(4),)))
    assert isinstance(by["1/not sq(4)#r12"].reason, Unexplained)


def test_a_choice_is_attempted_with_its_braces() -> None:
    reason = _why(_clare("pick"))["1/not pick(clare)#r16"].reason
    assert isinstance(reason, Uninstantiated)
    assert reason.instance == "{ pick(clare) } :- person(clare), clare != ann, clare != clare."
    assert reason.literal == "clare != clare"


def test_an_attempt_is_written_cited_marked_and_encoded() -> None:
    node = _why(_clare("sentence", "prison"))["1/not sentence(clare,prison)#r6"]
    assert _text(node) == (
        "sentence(clare,prison) :- punish(clare), not pardon(clare).  "
        "line 5: no instance, punish(clare) never holds"
    )
    assert mark(node) is Mark.ABSENT
    found = cited(node.reason)
    assert found is not None
    assert found[0].span.start.line == 5
    assert isinstance(node.reason, Uninstantiated)
    assert node.reason.substitution.bindings == {Variable("X"): Function("clare")}
    assert found[1] == str(node.reason.substitution)
    encoded = encode(node.reason)
    assert isinstance(encoded, dict)
    assert encoded["kind"] == "uninstantiated"
    assert encoded["literal"] == "punish(clare)"


def test_a_literal_is_written_under_only_what_every_binding_agrees_on() -> None:
    reason = _why(_clare("t"))["1/not t(clare)#r17"].reason
    assert isinstance(reason, Uninstantiated)
    assert reason.literal == "A > 100"
    assert reason.substitution.bindings == {Variable("X"): Function("clare")}


def test_a_constant_is_defined_when_the_rule_is_attempted() -> None:
    text = "#const lim = 1. n(1..3). hi(X) :- n(X), X > lim, flag(X)."
    reason = why(text, [Literal("hi", (Number(2),))])["1/not hi(2)#r3"].reason
    assert isinstance(reason, Uninstantiated)
    assert reason.literal == "flag(2)"


def test_the_condition_of_a_head_element_is_attempted_after_the_body() -> None:
    text = "go. { pick(X) : cand(X) } :- go."
    reason = why(text, [_clare("pick")])["1/not pick(clare)#r2"].reason
    assert isinstance(reason, Uninstantiated)
    assert reason.literal == "cand(clare)"


def test_a_value_bound_before_the_literal_just_ahead_is_written_in() -> None:
    text = "age(clare,5). person(clare). v(X) :- age(X,A), person(X), A > 100."
    reason = why(text, [_clare("v")])["1/not v(clare)#r3"].reason
    assert isinstance(reason, Uninstantiated)
    assert reason.literal == "5 > 100"


def test_a_rule_elenctic_does_not_read_is_not_explained() -> None:
    text = "n(1). q(X) :- n(X), 1 { r(X) } 2."
    node = why(text, [Literal("q", (Number(5),))])["1/not q(5)#r2"]
    assert isinstance(node.reason, Unexplained)
    assert node.reason.rule is not None
    assert (node.atom, node.holds) == ("q(5)", False)
