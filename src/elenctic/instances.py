"""The rule instances that could derive each atom, read from the grounded relaxation."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache

from clingo import Function, Number, Symbol, SymbolType, Tuple_

from elenctic.clauses import Instance, Kind, Weak, tuple_text
from elenctic.explanation import Sense
from elenctic.instantiation import Attempts, attempts
from elenctic.literals import integer, is_function
from elenctic.relaxation import Reading
from elenctic.traversal import fold


def _arguments(symbol: Symbol) -> list[Symbol]:
    return list(symbol.arguments)


type Tally = tuple[int, int, tuple[Symbol, ...]]
"""What clingo counts a weak-constraint instance by: its priority, weight and terms."""


@dataclass(frozen=True, slots=True)
class Payment:
    """A weak-constraint instance an answer set pays."""

    weak: Weak
    values: tuple[Symbol, ...]
    weight: int
    priority: int
    terms: tuple[Symbol, ...]

    @property
    def tally(self) -> Tally:
        """The tuple clingo counts the instance by: instances that share it are paid once."""
        return self.priority, self.weight, self.terms


@dataclass(frozen=True, slots=True)
class Element:
    """An element an aggregate could count: its index, terms, and what its condition grounds to."""

    index: int
    terms: tuple[Symbol, ...]
    condition: tuple[Symbol, ...]


@dataclass(frozen=True, slots=True)
class Instances:
    """Every instance the relaxation found, by the atom it derives, and the aggregates' elements."""

    reading: Reading
    by_head: Mapping[Symbol, tuple[Instance, ...]]
    elements: Mapping[tuple[int, tuple[Symbol, ...], int], tuple[Element, ...]]
    groups: Mapping[tuple[int, tuple[Symbol, ...]], tuple[Instance, ...]]
    attempts: Attempts
    """Why no instance of a rule derives an atom that has no candidates."""

    def candidates(self, atom: Symbol) -> tuple[Instance, ...]:
        """Return the instances that could derive an atom, in the order their rules are written."""
        return self.by_head.get(atom, ())

    def binding(self) -> list[str]:
        """Write the facts that bind the theory-atom rules to each instance whose body has one."""
        pieces = {
            c.piece for c in self.reading.clauses if any(p.kind is Kind.THEORY for p in c.body)
        }
        bound = {
            (instance.clause.piece, instance.shared)
            for instances in self.by_head.values()
            for instance in instances
            if instance.clause.piece in pieces
        }
        return [
            f"{self.reading.bind}({piece},{tuple_text(str(v) for v in values)})."
            for piece, values in sorted(bound, key=str)
        ]

    def theory_holds(self, atoms: frozenset[Symbol], instance: Instance, at: int) -> bool:
        """Say whether the theory atom at `at` of an instance's body holds among `atoms`."""
        recorded = Function(
            self.reading.theory,
            [Number(instance.clause.piece), Tuple_(list(instance.shared)), Number(at)],
        )
        return recorded in atoms

    def _payment(self, atom: Symbol) -> Payment | None:
        """Read the instance one recorded atom stands for, if it is one with a numeric weight."""
        if not is_function(atom) or atom.name != self.reading.paid:
            return None
        number, values, weight_term, priority_term, terms = _arguments(atom)
        weight, priority = integer(weight_term), integer(priority_term)
        if weight is None or priority is None:
            return None
        weak = self.reading.weak[number.number]
        return Payment(weak, tuple(values.arguments), weight, priority, tuple(terms.arguments))

    def paid(self, atoms: Iterable[Symbol]) -> Mapping[Tally, Payment]:
        """Read the weak-constraint instances an answer set pays, once each, from its atoms.

        Instances with one tally are one payment, as clingo sums them; the first as written stands
        for them.
        """
        found: dict[Tally, Payment] = {}
        for payment in filter(None, map(self._payment, atoms)):
            found[payment.tally] = min(found.get(payment.tally, payment), payment, key=_written)
        return found

    def senses(self, atoms: Iterable[Symbol]) -> Mapping[int, Sense]:
        """Say which way each priority optimizes, from the instances the grounding could pay."""
        written: dict[int, set[bool]] = {}
        for payment in filter(None, map(self._payment, atoms)):
            written.setdefault(payment.priority, set()).add(payment.weak.maximized)
        return {priority: _sense(kinds) for priority, kinds in written.items()}

    def group(self, instance: Instance) -> tuple[Instance, ...]:
        """Return the instances of the same ground choice: one rule, the same values of its own."""
        return self.groups.get((instance.clause.piece, instance.shared), ())


type _Key = tuple[int, tuple[Symbol, ...], int]


def _sense(maximized: set[bool]) -> Sense:
    """Say the sense of a level from whether each statement at its priority is a `#maximize`."""
    if len(maximized) > 1:
        return Sense.MIXED
    return Sense.MAXIMIZE if maximized == {True} else Sense.MINIMIZE


def unmatched(payments: Mapping[Tally, Payment], others: Mapping[Tally, Payment]) -> list[Payment]:
    """List the instances `payments` has that `others` does not pay a tally of, in written order."""
    return sorted((p for tally, p in payments.items() if tally not in others), key=_standing)


def _written(payment: Payment) -> tuple[int, tuple[str, ...]]:
    """Order instances as written: by statement, then by the values of their variables."""
    return payment.weak.rule.statement, tuple(map(spelled, payment.values))


def _standing(payment: Payment) -> tuple[int, int, tuple[str, ...]]:
    """Stand payments highest priority first, then as written."""
    statement, values = _written(payment)
    return -payment.priority, statement, values


def _recorded(reading: Reading, atom: Symbol) -> Instance | tuple[_Key, Element] | None:
    """Read the instance, or the element with its key, that one atom of the relaxation records."""
    if not is_function(atom):
        return None
    if atom.name == reading.rule:
        number, values, head, body, condition, bounds = _arguments(atom)
        return Instance(
            reading.clauses[number.number],
            tuple(values.arguments),
            head,
            tuple(body.arguments),
            tuple(condition.arguments),
            tuple(bounds.arguments),
        )
    if atom.name == reading.element:
        piece, shared, at, index, terms, condition = _arguments(atom)
        key = (piece.number, tuple(shared.arguments), at.number)
        return key, Element(index.number, tuple(terms.arguments), tuple(condition.arguments))
    return None


def instances(reading: Reading, atoms: Iterable[Symbol]) -> Instances:
    """Read the instances out of the atoms of the grounded relaxation."""
    by_head: dict[Symbol, list[Instance]] = {}
    elements: dict[_Key, list[Element]] = {}
    groups: dict[tuple[int, tuple[Symbol, ...]], list[Instance]] = {}
    possible: list[Symbol] = []
    for atom in atoms:
        match _recorded(reading, atom):
            case Instance() as instance:
                by_head.setdefault(instance.head, []).append(instance)
                groups.setdefault((instance.clause.piece, instance.shared), []).append(instance)
            case (key, element):
                elements.setdefault(key, []).append(element)
            case None:
                possible.append(atom)
    return Instances(
        reading,
        {head: tuple(sorted(found, key=order)) for head, found in by_head.items()},
        {key: tuple(sorted(found, key=str)) for key, found in elements.items()},
        {key: tuple(sorted(found, key=order)) for key, found in groups.items()},
        attempts(reading, possible),
    )


def order(instance: Instance) -> tuple[int, int, tuple[str, ...]]:
    """Order instances as their rules are written, then by the values of their variables.

    The values compare as the text of their tuple would: a rule's instances have as many values as
    it has variables, and no symbol's `repr` begins another's.
    """
    return (
        instance.clause.rule.statement,
        instance.clause.number,
        tuple(map(spelled, instance.values)),
    )


@cache
def spelled(symbol: Symbol) -> str:
    """Spell a symbol as `repr` does, once, without recursion: clingo's `repr` recurses in Python.

    clingo keeps every symbol for as long as the process runs, so this keeps no more than it does.
    """
    return fold(symbol, _parts, _spelling)


def _parts(symbol: Symbol) -> Sequence[Symbol]:
    return symbol.arguments if symbol.type is SymbolType.Function else ()


def _spelling(symbol: Symbol, arguments: list[str]) -> str:
    """Spell `symbol` as `repr` does, from the spellings of its arguments."""
    match symbol.type:
        case SymbolType.Infimum:
            return "Infimum"
        case SymbolType.Supremum:
            return "Supremum"
        case SymbolType.Number:
            return f"Number({symbol.number!r})"
        case SymbolType.String:
            return f"String({symbol.string!r})"
        case _:
            return f"Function({symbol.name!r}, [{', '.join(arguments)}], {symbol.positive!r})"
