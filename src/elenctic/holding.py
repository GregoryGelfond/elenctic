"""What holds in one answer set: atoms, the literals of an instance's body, its aggregates."""

import operator
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from elenctic.clauses import EXTREMA, Guard, Instance, Kind, Part
from elenctic.instances import Element, Instances
from elenctic.instantiation import sum_binding
from elenctic.literals import Infimum, Number, Supremum, Symbol, integer

_MODULUS: Final = 2**32
_LEAST: Final = -(_MODULUS // 2)
_GREATEST: Final = -_LEAST - 1


class _Comparison(Protocol):
    def __call__[T: (int, Symbol)](self, left: T, right: T, /) -> bool: ...


_COMPARE: Final[Mapping[str, _Comparison]] = {
    "=": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


def positive_atom(part: Part) -> bool:
    """Say whether a literal is an atom without `not`."""
    return part.kind is Kind.ATOM and part.negations == 0


@dataclass(frozen=True, slots=True)
class Value:
    """What an instance's aggregate comes to: the elements it counts, its value, if it holds."""

    counted: tuple[Element, ...]
    missing: tuple[Element, ...]
    value: int | Symbol
    holds: bool
    guard: str


class Holding:
    """What holds among the atoms of one answer set, with the atoms the session records."""

    def __init__(self, instances: Instances, atoms: frozenset[Symbol]) -> None:
        self._instances = instances
        self._atoms = atoms

    def holds(self, atom: Symbol) -> bool:
        """Say whether an atom is in the answer set."""
        return atom in self._atoms

    def part_holds(self, instance: Instance, at: int, part: Part, slot: Symbol) -> bool:
        """Say whether the body literal at `at` of an instance holds."""
        match part.kind:
            case Kind.ATOM:
                found = self.holds(slot)
                return found if part.negations % 2 == 0 else not found
            case Kind.AGGREGATE:
                held = self.value(instance, at, part).holds
                return held if part.negations % 2 == 0 else not held
            case Kind.THEORY:
                held = self._instances.theory_holds(self._atoms, instance, at)
                return held if part.negations % 2 == 0 else not held
            case _:
                return True

    def condition_holds(self, part: Part, slot: Symbol) -> bool:
        """Say whether a literal of a condition holds; a comparison held when it was grounded."""
        if part.kind is not Kind.ATOM:
            return True
        found = self.holds(slot)
        return found if part.negations % 2 == 0 else not found

    def value(self, instance: Instance, at: int, part: Part) -> Value:
        """Count the aggregate at `at` of an instance's body, and compare it with its guards."""
        key = (instance.clause.piece, instance.shared, at)
        elements = self._instances.elements.get(key, ())
        counted = tuple(
            e
            for e in elements
            if all(
                self.condition_holds(c, s)
                for c, s in zip(part.elements[e.index], e.condition, strict=True)
            )
        )
        missing = tuple(e for e in elements if e not in counted)
        bounds = [b for side in instance.body[at].arguments for b in side.arguments]
        total = _aggregate_value(part, counted)
        value, holds, guard = _guarded(instance.clause.body, at, total, bounds)
        return Value(counted, missing, value, holds, guard)

    def counted_atoms(self, instance: Instance, at: int, part: Part) -> list[Symbol]:
        """Name the positive atoms of the conditions of the elements an aggregate counts."""
        found = self.value(instance, at, part)
        return [
            slot
            for element in found.counted
            for condition, slot in zip(part.elements[element.index], element.condition, strict=True)
            if positive_atom(condition)
        ]


def _satisfies(value: int | Symbol, relation: str, bound: Symbol) -> bool:
    """Compare integers directly and other terms in the order of the grounder."""
    compare = _COMPARE[relation]
    if isinstance(value, int):
        number = integer(bound)
        if number is not None:
            return compare(value, number)
        # All integers have the same order relative to a nonnumeric term.
        return compare(Number(0), bound)
    return compare(value, bound)


def _guarded(
    body: tuple[Part, ...], at: int, total: int | Symbol, bounds: Sequence[Symbol]
) -> tuple[int | Symbol, bool, str]:
    """Test each guard against the value it reads. A sum can bind one side and compare the other."""
    part = body[at]
    value, bindings = _sum_values(body, at, total)
    checks: list[bool] = []
    comparisons: list[str] = []
    assignments: list[str] = []
    for guard, bound in zip(part.guards, bounds, strict=True):
        if guard in bindings:
            term, assigned = bindings[guard]
            checks.append(_satisfies(assigned, guard.operator, bound))
            assignments.append(f"assigns {term} = {assigned}")
        else:
            checks.append(_satisfies(value, guard.operator, bound))
            comparisons.append(f"{guard.operator} {bound}")
    return value, all(checks), ", ".join([*comparisons, *assignments])


def _sum_values(
    body: tuple[Part, ...], at: int, total: int | Symbol
) -> tuple[int | Symbol, dict[Guard, tuple[str, int]]]:
    """Keep the comparison value and name any binding that needs a different value."""
    part = body[at]
    if not isinstance(total, int) or part.function == "count" or _LEAST <= total <= _GREATEST:
        return total, {}
    limited = min(_GREATEST, max(_LEAST, total))
    assigned = (total - _LEAST) % _MODULUS + _LEAST
    bindings: dict[Guard, tuple[str, int]] = {}
    bound: set[str] = set()
    for guard in part.guards:
        if (binding := sum_binding(body, at, guard)) is None:
            continue
        term, names = binding
        # A later guard on a variable this sum already bound compares with that value.
        if bound.isdisjoint(names):
            bindings[guard] = (term, assigned)
            bound.update(names)
    if bindings and len(bindings) == len(part.guards):
        return assigned, {}
    return limited, bindings


def _aggregate_value(part: Part, counted: Sequence[Element]) -> int | Symbol:
    """Evaluate an aggregate as clingo does, over the distinct tuples of the elements it counts.

    `#min` and `#max` compare the first term of each tuple in clingo's order of terms, and are
    `#sup` and `#inf` over none; `#sum` and `#sum+` add the integer ones, `#sum+` the positive.
    """
    tuples = {element.terms for element in counted}
    if part.function == "count":
        return len(tuples)
    weights = [t[0] for t in tuples if t]
    if part.function in EXTREMA:
        if part.function == "min":
            return min(weights, default=Supremum)
        return max(weights, default=Infimum)
    numbers = (n for w in weights if (n := integer(w)) is not None)
    return sum(n for n in numbers if part.function == "sum" or n > 0)
