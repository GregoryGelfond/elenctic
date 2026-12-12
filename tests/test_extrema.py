"""`#min` and `#max` body aggregates, read as clingo evaluates them."""

import clingo
from hypothesis import given, settings
from hypothesis import strategies as st

from elenctic.explanation import Blocked, Derived, Extremum, Node, NoRule
from elenctic.json_view import encode
from elenctic.literals import Literal
from test_session import why

WEIGHTS = ("-2", "0", "3", "a", "b", "f(1)", '"s"', "(1,2)")
"""Weights of each sort clingo orders: integers, constants, functions, strings, tuples."""

BOUNDS = (*WEIGHTS, "#inf", "#sup")
OPERATORS = ("<", "<=", "=", "!=", ">=", ">")


def _extremum(by: dict[str, Node]) -> tuple[Node, Extremum]:
    (found,) = [(n, n.reason) for n in by.values() if isinstance(n.reason, Extremum)]
    return found


def _clingo(text: str) -> list[str]:
    control = clingo.Control(["--warn=none"])
    control.add("base", [], text)
    control.ground([("base", [])])
    models: list[list[str]] = []
    control.solve(on_model=lambda m: models.append([str(s) for s in m.symbols(atoms=True)]))
    (model,) = models
    return model


@settings(max_examples=120, deadline=None)
@given(
    st.sampled_from(["min", "max"]),
    st.sets(st.sampled_from(WEIGHTS)),
    st.sampled_from(OPERATORS),
    st.sampled_from(BOUNDS),
    st.tuples(st.booleans(), st.booleans()),
)
def test_an_extremum_comes_to_clingo_s_value_and_holds_as_clingo_s_guard_says(
    function: str, chosen: set[str], operator: str, bound: str, written: tuple[bool, bool]
) -> None:
    negated, left = written
    unchosen = [w for w in WEIGHTS if w not in chosen]
    aggregate = f"#{function} {{ W: q(W) }}"
    guarded = f"{bound} {operator} {aggregate}" if left else f"{aggregate} {operator} {bound}"
    text = "\n".join(
        [
            f"w({';'.join(WEIGHTS)}).",
            "{ q(W): w(W) }.",
            *(f":- not q({w})." for w in chosen),
            *(f":- q({w})." for w in unchosen),
            f"p :- {'not ' if negated else ''}{guarded}.",
            f"v(V) :- V = {aggregate}.",
        ]
    )
    model = _clingo(text)
    (value,) = [atom[2:-1] for atom in model if atom.startswith("v(")]
    by = why(text, [Literal("p")])
    found = by.get("1/not p", by.get("1/p"))
    if found is not None and found.reason == NoRule():
        assert "p" not in model
        return
    node, extremum = _extremum(by)
    assert str(extremum.value) == value
    assert node.holds is (("p" in model) is not negated)


def test_an_empty_min_is_sup_and_holds_against_any_bound() -> None:
    node, extremum = _extremum(why("p :- #min { X: q(X) } > 5.", [Literal("p")]))
    assert (str(extremum.value), extremum.guard, node.holds) == ("#sup", "> 5", True)


def test_an_empty_max_is_inf_and_fails_against_any_bound() -> None:
    text = "{ q(1) }. :- q(1). p :- #max { X: q(X) } > -9."
    by = why(text, [Literal("p")])
    node, extremum = _extremum(by)
    assert (str(extremum.value), extremum.guard, node.holds) == ("#inf", "> -9", False)
    assert isinstance(by["1/not p#r3"].reason, Blocked)
    assert node.children == ("1/not q(1)",)


def test_a_max_orders_terms_as_clingo_does_not_by_number() -> None:
    by = why('q. p :- #max { a: q; 3: q; "s": q; f(1): q } = f(1).', [Literal("p")])
    _, extremum = _extremum(by)
    assert str(extremum.value) == "f(1)"
    assert isinstance(by["1/p"].reason, Derived)


def test_a_min_compares_only_the_first_term_of_each_tuple() -> None:
    _, extremum = _extremum(why("q. p :- #min { 2,a: q; 2,b: q; 5: q } = 2.", [Literal("p")]))
    assert str(extremum.value) == "2"


def test_a_strict_guard_fails_at_its_bound_where_the_weak_one_holds() -> None:
    strict, _ = _extremum(why("{ q(3) }. :- not q(3). p :- #max { X: q(X) } < 3.", [Literal("p")]))
    weak, _ = _extremum(why("{ q(3) }. :- not q(3). p :- #max { X: q(X) } <= 3.", [Literal("p")]))
    assert (strict.holds, weak.holds) == (False, True)


def test_a_two_sided_guard_names_both_bounds() -> None:
    _, extremum = _extremum(why("q(2). q(7). p :- 1 < #min { X: q(X) } <= 2.", [Literal("p")]))
    assert extremum.guard == "> 1, <= 2"


def test_a_negated_extremum_holds_where_the_aggregate_does_not() -> None:
    by = why("q(a). q(3). p :- not #max { X: q(X) } < 4.", [Literal("p")])
    node, extremum = _extremum(by)
    assert isinstance(by["1/p"].reason, Derived)
    assert (str(extremum.value), node.holds) == ("a", False)
    assert node.handle == "1/not 4 > #max { X: q(X) }"


def test_an_extremum_is_a_kind_of_its_own_in_json_its_value_a_term() -> None:
    _, extremum = _extremum(why("p :- #min { X: q(X) } > 5.", [Literal("p")]))
    encoded = encode(extremum)
    assert isinstance(encoded, dict)
    assert (encoded["kind"], encoded["value"]) == ("extremum", "#sup")
