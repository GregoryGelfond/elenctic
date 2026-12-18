"""Why no instance of a rule derives an atom that the relaxation never holds.

The head of a rule may match such an atom, and yet none of its instances comes about: some literal
of its body, in the order written, never holds under the values that the head and the literals
before it give. Grounding each prefix of the body, with the head matched to the atom, among the
atoms the relaxation holds finds the first literal that no binding gets past.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

from clingo import Control, Symbol
from clingo.ast import AST

from elenctic import tree
from elenctic.clauses import (
    Clause,
    Form,
    Guard,
    Kind,
    Part,
    atom_of,
    global_names_in,
    is_relaxed,
    tuple_text,
)
from elenctic.relaxation import Reading
from elenctic.spans import diagnose
from elenctic.substitution import Substitution
from elenctic.terms import Variable

_EVERY: Final = "\x00"
"""A prefix that no variable's name begins with, so `global_names_in` leaves none out."""

_WORD: Final = re.compile(r"[_']*[a-z][\w']*")


@dataclass(frozen=True, slots=True)
class Attempt:
    """A clause whose head matches an atom, and the first literal of its body that never holds.

    `substitution` binds what every way of getting that far binds alike, and the rule, as its
    `instance`, and `literal` are written under it; `needed` are the ground atoms it needs there,
    none of which the relaxation holds. `literal` is `None` when the clause is not read, or when
    its head cannot be matched to the atom by grounding.
    """

    clause: Clause
    substitution: Substitution
    instance: str
    literal: str | None
    needed: tuple[Symbol, ...]


@dataclass(frozen=True, slots=True)
class Attempts:
    """The atoms a program's relaxation holds, by name, among which its rules are attempted."""

    reading: Reading
    possible: Mapping[str, tuple[Symbol, ...]]

    def of(self, atom: Symbol) -> tuple[Attempt, ...]:
        """Say, for each clause whose head matches `atom`, the first literal that never holds."""
        found = (self._attempt(clause, atom) for clause in self.reading.clauses)
        return tuple(attempt for attempt in found if attempt is not None)

    def _attempt(self, clause: Clause, atom: Symbol) -> Attempt | None:
        head = tree.child(tree.child(clause.head, "atom"), "symbol")
        if _name(head) != atom.name:
            return None
        probe = _Probe(self.reading, head, atom, _sequence(clause))
        facts = [f"{a}." for word in probe.words() for a in self.possible.get(word, ())]
        return probe.attempt(clause, [*self.reading.definitions, *facts])


def attempts(reading: Reading, possible: Iterable[Symbol]) -> Attempts:
    """Index the atoms the relaxation holds by name, to attempt rules among."""
    by_name: dict[str, list[Symbol]] = {}
    for atom in possible:
        by_name.setdefault(atom.name, []).append(atom)
    return Attempts(reading, {name: tuple(found) for name, found in by_name.items()})


def sum_binding(body: tuple[Part, ...], at: int, guard: Guard) -> tuple[str, frozenset[str]] | None:
    """Name the term a sum binds and its variables, if its guard variable would otherwise be unsafe.

    Ordinary literals can bind the variable in either order. Among aggregates assigning
    the same variable, the first binds it and the others compare with that value.
    """
    part = body[at]
    if part.negations or guard.operator != "=":
        return None
    side = tree.child(atom_of(part), "left_guard" if guard.left else "right_guard")
    term = tree.child(side, "term")
    names = set(global_names_in(term, _EVERY))
    return (str(term), frozenset(names)) if names and _binds(body, at, names) else None


def _binds(body: tuple[Part, ...], at: int, names: set[str]) -> bool:
    """Check the guard against the literals that can bind its variables independently."""
    support: list[str] = []
    for index, part in enumerate(body):
        if part.kind is Kind.AGGREGATE and (
            index >= at or names.isdisjoint(global_names_in(part.node, _EVERY))
        ):
            continue
        if is_relaxed(part):
            support.append(str(part.node))
    return _unsafe(names, support)


def _unsafe(names: set[str], support: list[str]) -> bool:
    """Check safety without instantiating rules. Other guards may have left other names unsafe."""
    rule = f"bound({','.join(sorted(names))}) :- {', '.join(support)}."
    messages: list[str] = []
    control = Control(["--warn=none"], logger=lambda _code, message: messages.append(message))
    control.add("check", [], rule)
    try:
        control.ground([])
    except RuntimeError:
        notes = {item.message for item in diagnose("".join(messages))}
        if "unsafe variables in:" not in notes:
            raise
        return any(f"'{name}' is unsafe" in notes for name in names)
    return False


def _name(head: AST) -> str:
    """Name a head atom's predicate; grounding tells a classically negated atom apart."""
    match = _WORD.search(str(head))
    return "" if match is None else match[0]


def _sequence(clause: Clause) -> tuple[Part, ...]:
    """List the literals an instance needs, as the relaxation grounds them; none if unread."""
    if not clause.readable:
        return ()
    return tuple(p for p in (*clause.body, *clause.condition) if is_relaxed(p))


@dataclass(frozen=True, slots=True)
class _Probe:
    """The rules that ground each prefix of a clause's body with its head matched to an atom."""

    reading: Reading
    head: AST
    atom: Symbol
    parts: tuple[Part, ...]

    @property
    def match(self) -> str:
        return f"{self.head} = {self.atom}"

    def bound(self) -> list[tuple[str, ...]]:
        """Name the variables bound after each prefix: by the head, then by each literal."""
        found = [tuple(global_names_in(self.head, _EVERY))]
        for part in self.parts[:-1]:
            found.append(tuple(dict.fromkeys([*found[-1], *global_names_in(part.node, _EVERY)])))
        return found

    def words(self) -> set[str]:
        """Name every word the rules write: the names of the atoms they could need among them."""
        return set(_WORD.findall(" ".join([self.match, *(str(p.node) for p in self.parts)])))

    def rules(self) -> list[str]:
        """Write a rule for each prefix reached, and for the ground atom the next literal needs."""
        prefix = self.reading.prefix
        rules: list[str] = []
        for k, names in enumerate(self.bound()):
            body = ", ".join([self.match, *(str(p.node) for p in self.parts[:k])])
            rules.append(f"{prefix}_reached({k},{tuple_text(names)}) :- {body}.")
            needed = _needed(self.parts[k], names) if k < len(self.parts) else None
            if needed is not None:
                rules.append(f"{prefix}_needed({k},{needed}) :- {body}.")
        return rules

    def attempt(self, clause: Clause, facts: list[str]) -> Attempt | None:
        """Ground the rules among `facts`, and read the first literal no binding gets past."""
        control = Control(["--warn=none"], logger=lambda _code, _message: None)
        try:
            control.add("base", [], "\n".join([*facts, *self.rules()]))
            control.ground([("base", [])])
        except RuntimeError:
            return Attempt(clause, Substitution({}), str(self.atom), None, ())
        reached: dict[int, list[tuple[Symbol, ...]]] = {}
        needed: dict[int, set[Symbol]] = {}
        for each in control.symbolic_atoms.by_signature(f"{self.reading.prefix}_reached", 2):
            k, values = each.symbol.arguments
            reached.setdefault(k.number, []).append(tuple(values.arguments))
        for each in control.symbolic_atoms.by_signature(f"{self.reading.prefix}_needed", 2):
            k, atom = each.symbol.arguments
            needed.setdefault(k.number, set()).add(atom)
        if not reached:
            return None
        last = max(reached)
        return self._read(clause, last, reached[last], tuple(sorted(needed.get(last, ()), key=str)))

    def _read(
        self, clause: Clause, k: int, rows: list[tuple[Symbol, ...]], needed: tuple[Symbol, ...]
    ) -> Attempt:
        """Write the `k`-th literal under what every binding `rows` gives agrees on."""
        names = self.bound()[k]
        common = {n: rows[0][at] for at, n in enumerate(names) if len({r[at] for r in rows}) == 1}
        fresh = self.reading.fresh

        def written(name: str) -> str:
            if name in common:
                return str(common[name])
            return "_" if name.startswith(fresh) else name

        literal = str(tree.renamed(self.parts[k].node, written)) if k < len(self.parts) else None
        head = f"{{ {self.atom} }}" if clause.form is Form.CHOICE else str(self.atom)
        body = ", ".join(str(tree.renamed(part.node, written)) for part in clause.body)
        instance = f"{head} :- {body}." if body else f"{head}."
        shown = {Variable(n): v for n, v in common.items() if not n.startswith(fresh)}
        return Attempt(clause, Substitution(shown), instance, literal, needed)


def _needed(part: Part, names: tuple[str, ...]) -> str | None:
    """Write the atom a positive literal needs, if the prefix before it binds all its variables."""
    if part.kind is not Kind.ATOM or part.negations:
        return None
    atom = tree.child(part.node, "atom")
    if not set(global_names_in(atom, _EVERY)) <= set(names):
        return None
    return str(tree.child(atom, "symbol"))
