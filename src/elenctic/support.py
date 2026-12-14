"""Why atoms hold or not in an answer set: support for those that hold, blocked rules for the rest.

An atom that holds gets one rule instance whose positive body atoms were supported before it, so the
support is well founded, and of least depth: no derivation of the atom is shallower. Its other
instances whose support does not rest on it are its alternatives. An atom that does not hold gets
every instance that could derive it, each with the first literal of its body, in body order, that
does not hold there.
"""

import heapq
import itertools
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from elenctic.clauses import EXTREMA, Form, Instance, Kind, Part, atom_of, ground_text
from elenctic.determination import Valuation
from elenctic.explanation import (
    Aggregate,
    Blocked,
    Chosen,
    Counterexample,
    Derived,
    Disjunct,
    Explanation,
    Extremum,
    Fact,
    Handle,
    Minimality,
    Node,
    NoRule,
    NotChosen,
    Rule,
    Support,
    TheoryAtom,
    Unexpanded,
    Unexplained,
    Uninstantiated,
    Unsupported,
)
from elenctic.holding import Holding, positive_atom
from elenctic.instances import Instances, order
from elenctic.instantiation import Attempt
from elenctic.literals import Symbol
from elenctic.search import Limit
from elenctic.written import Writer, choice_bounds, negated, values_of

_NOT: Final = "not "


@dataclass(frozen=True, slots=True)
class _Present:
    atom: Symbol


@dataclass(frozen=True, slots=True)
class _Absent:
    atom: Symbol
    depth: int


@dataclass(frozen=True, slots=True)
class _Branch:
    """One instance that could derive an absent atom, under the handle of that absence."""

    parent: Handle
    handle: Handle
    instance: Instance
    depth: int


@dataclass(frozen=True, slots=True)
class _Counted:
    """An aggregate of an instance's body, at `at`, whose absent atoms are one below `depth`."""

    instance: Instance
    at: int
    depth: int


@dataclass(frozen=True, slots=True)
class _Theory:
    instance: Instance
    at: int


@dataclass(frozen=True, slots=True)
class _Attempted:
    """A rule whose head matches an atom no instance can derive, under the handle of its absence."""

    handle: Handle
    atom: Symbol
    attempt: Attempt
    depth: int


type _Task = _Present | _Absent | _Branch | _Counted | _Theory | _Attempted


class _Explainer:
    """The explainer of atoms in one answer set, from the instances that could derive them."""

    def __init__(
        self,
        instances: Instances,
        atoms: frozenset[Symbol],
        counterexample: Counterexample,
        max_depth: int | Limit,
        expanded: frozenset[Handle],
    ) -> None:
        self._expanded = expanded
        self._instances = instances
        self._atoms = atoms
        self._counterexample = counterexample
        self._max_depth = max_depth
        self._index = counterexample.index
        self._at = Holding(instances, atoms)
        self._writer = Writer(instances)
        self._bodies, self._unread_support = self._holding()
        self._support = _derived(self._bodies, None)
        self._without: dict[Symbol, Mapping[Symbol, _Derivation]] = {}

    # -- support ------------------------------------------------------------------------------

    def _dependencies(self, instance: Instance) -> list[Symbol] | None:
        """Name the atoms an instance's support rests on, or `None` if its body does not hold."""
        clause = instance.clause
        if not clause.readable:
            return None
        pairs = zip(clause.condition, instance.condition, strict=True)
        if not all(self._at.condition_holds(part, slot) for part, slot in pairs):
            return None
        needed = [
            slot
            for part, slot in zip(clause.condition, instance.condition, strict=True)
            if positive_atom(part)
        ]
        for at, (part, slot) in enumerate(zip(clause.body, instance.body, strict=True)):
            if not self._at.part_holds(instance, at, part, slot):
                return None
            needed.extend(self._resting(instance, at, part, slot))
        return needed

    def _resting(self, instance: Instance, at: int, part: Part, slot: Symbol) -> list[Symbol]:
        """Name the atoms a literal that holds rests on: its atom, or what its aggregate counts."""
        if part.negations:
            return []
        match part.kind:
            case Kind.ATOM:
                return [slot]
            case Kind.AGGREGATE:
                return self._at.counted_atoms(instance, at, part)
            case _:
                return []

    def _holding(self) -> tuple[dict[Symbol, list[tuple[Instance, frozenset[Symbol]]]], bool]:
        """Give each atom that holds its instances whose bodies hold, with the atoms each rests on.

        Also say whether a rule elenctic does not read could support an atom that holds.
        """
        bodies: dict[Symbol, list[tuple[Instance, frozenset[Symbol]]]] = {}
        unread = False
        for head, candidates in self._instances.by_head.items():
            if not self._at.holds(head):
                continue
            unread = unread or any(not i.clause.readable for i in candidates)
            for instance in candidates:
                needed = self._dependencies(instance)
                if needed is not None:
                    bodies.setdefault(head, []).append((instance, frozenset(needed)))
        return bodies, unread

    def _alternatives(self, atom: Symbol) -> list[Instance]:
        """Name an atom's other supporting instances whose derivations do not rest on the atom."""
        shown, depth, _ = self._support[atom]
        return [
            instance
            for instance, needed in self._bodies[atom]
            if instance is not shown
            and all(self._apart(needed_atom, atom, depth) for needed_atom in needed)
        ]

    def _apart(self, needed: Symbol, atom: Symbol, depth: int) -> bool:
        """Say whether a needed atom has a well-founded derivation that does not rest on `atom`.

        Its own support is one, unless it rests on the atom; then only a derivation without the
        atom can tell.
        """
        if needed not in self._support:
            return False
        if not self._rests_on(needed, atom, depth):
            return True
        if atom not in self._without:
            self._without[atom] = _derived(self._bodies, atom)
        return needed in self._without[atom]

    def _rests_on(self, start: Symbol, atom: Symbol, depth: int) -> bool:
        """Say whether the support of `start` rests on `atom`, of `depth`.

        Only atoms as deep as the atom can: within a shallower one, the atom would be shallower
        than its least depth.
        """
        stack = [start]
        seen = {start}
        while stack:
            each = stack.pop()
            if each == atom:
                return True
            below = {n for n in self._support[each][2] if self._support[n][1] >= depth} - seen
            seen |= below
            stack.extend(below)
        return False

    # -- nodes --------------------------------------------------------------------------------

    def explain(self, roots: Sequence[Symbol]) -> Explanation:
        """Explain each root, sharing each node among every reason it serves."""
        nodes: dict[Handle, Node] = {}
        stack: list[_Task] = [
            _Present(atom) if self._at.holds(atom) else _Absent(atom, 0) for atom in reversed(roots)
        ]
        while stack:
            task = stack.pop()
            handle = self._handle(task)
            if handle in nodes:
                continue
            node, below = self._node(task, handle)
            nodes[handle] = node
            stack.extend(reversed(below))
        handles = tuple(
            dict.fromkeys(
                self._handle(_Present(a) if self._at.holds(a) else _Absent(a, 0)) for a in roots
            )
        )
        complete = not any(isinstance(node.reason, Unexpanded) for node in nodes.values())
        return Explanation(
            self._counterexample,
            handles,
            tuple(nodes.values()),
            Minimality.NONE if self._unread_support else Minimality.SHORTEST,
            self._max_depth,
            complete,
            self._expanded.intersection(nodes),
        )

    def _handle(self, task: _Task) -> Handle:
        match task:
            case _Present(atom):
                return f"{self._index}/{atom}"
            case _Absent(atom, _):
                return f"{self._index}/{_NOT}{atom}"
            case _Branch(_, handle, _, _) | _Attempted(handle, _, _, _):
                return handle
            case _Counted(instance, at, _):
                part = instance.clause.body[at]
                text = ground_text(atom_of(part), values_of(instance))
                holds = self._at.value(instance, at, part).holds
                return f"{self._index}/{'' if holds else _NOT}{text}"
            case _Theory(instance, at):
                text = ground_text(atom_of(instance.clause.body[at]), values_of(instance))
                holds = self._instances.theory_holds(self._atoms, instance, at)
                return f"{self._index}/{'' if holds else _NOT}{text}"

    def _node(self, task: _Task, handle: Handle) -> tuple[Node, list[_Task]]:
        match task:
            case _Present(atom):
                return self._present(atom, handle)
            case _Absent(atom, depth):
                return self._absent(atom, depth, handle)
            case _Branch(_, _, instance, depth):
                return self._branch(instance, depth, handle)
            case _Counted(instance, at, depth):
                return self._counted(instance, at, depth, handle)
            case _Theory(instance, at):
                return self._theory(instance, at, handle)
            case _Attempted(_, atom, attempt, depth):
                return self._attempted(atom, attempt, depth, handle)

    def _present(self, atom: Symbol, handle: Handle) -> tuple[Node, list[_Task]]:
        found = self._support.get(atom)
        if found is None:
            return Node(handle, str(atom), holds=True, reason=Unexplained(self._unread(atom))), []
        reason, below = self._supporting(found[0])
        if handle in self._expanded and isinstance(reason, Derived):
            below += _conditioned(found[0])
        alternatives = tuple(self._supporting(i)[0] for i in self._alternatives(atom))
        children = self._handles(below)
        node = Node(handle, str(atom), True, reason, children, alternatives)  # noqa: FBT003
        return node, below

    def _supporting(self, instance: Instance) -> tuple[Support, list[_Task]]:
        """Give the reason an instance supports its atom by, and the tasks that support its body."""
        clause = instance.clause
        if clause.form is Form.FACT:
            return Fact(clause.rule), []
        below: list[_Task] = [
            _Present(slot)
            for part, slot in zip(clause.condition, instance.condition, strict=True)
            if positive_atom(part)
        ]
        conditions: list[str] = []
        for at, (part, slot) in enumerate(zip(clause.body, instance.body, strict=True)):
            step = self._step(instance, at, part, slot)
            if isinstance(step, str):
                conditions.append(step)
            else:
                below.append(step)
        reason = (
            self._unforced(instance, Chosen)
            if clause.form in _UNFORCED
            else Derived(
                clause.rule, instance.substitution, self._writer.text(instance), tuple(conditions)
            )
        )
        return reason, below

    def _step(self, instance: Instance, at: int, part: Part, slot: Symbol) -> _Task | str:
        """Give the task that supports a body literal that holds, or its text if none is needed."""
        match part.kind:
            case Kind.ATOM if part.negations == 0:
                return _Present(slot)
            case Kind.ATOM:
                return negated(part.negations, str(slot))
            case Kind.AGGREGATE:
                return _Counted(instance, at, 0)
            case Kind.THEORY:
                return _Theory(instance, at)
            case _:
                return ground_text(part.node, values_of(instance))

    def _unread(self, atom: Symbol) -> Rule | None:
        unread = [i for i in self._instances.candidates(atom) if not i.clause.readable]
        return unread[0].clause.rule if unread else None

    def _unforced[K: (Chosen, NotChosen)](self, instance: Instance, kind: type[K]) -> K | Disjunct:
        """Say how a choice or a disjunction whose body holds has the atom, or has it not."""
        held = len({i.head for i in self._instances.group(instance) if self._at.holds(i.head)})
        cited = (instance.clause.rule, instance.substitution, self._writer.text(instance))
        if instance.clause.form is Form.DISJUNCTION:
            return Disjunct(*cited, held)
        return kind(*cited, *choice_bounds(instance), held)

    def _absent(self, atom: Symbol, depth: int, handle: Handle) -> tuple[Node, list[_Task]]:
        if not isinstance(self._max_depth, Limit) and depth >= self._max_depth:
            return Node(handle, str(atom), holds=False, reason=Unexpanded(depth)), []
        candidates = self._instances.candidates(atom)
        if not candidates:
            return self._underivable(atom, depth, handle)
        names = _named(handle, [instance.key for instance in candidates])
        below: list[_Task] = [
            _Branch(handle, name, instance, depth)
            for name, instance in zip(names, candidates, strict=True)
        ]
        return (
            Node(
                handle,
                str(atom),
                holds=False,
                reason=Unsupported(len(candidates)),
                children=self._handles(below),
            ),
            below,
        )

    def _underivable(self, atom: Symbol, depth: int, handle: Handle) -> tuple[Node, list[_Task]]:
        """Say no instance can derive an atom, under each rule whose head matches it."""
        found = self._instances.attempts.of(atom)
        names = _named(handle, [f"r{a.clause.rule.statement}" for a in found])
        below: list[_Task] = [
            _Attempted(name, atom, attempt, depth)
            for name, attempt in zip(names, found, strict=True)
        ]
        node = Node(handle, str(atom), holds=False, reason=NoRule(), children=self._handles(below))
        return node, below

    def _attempted(
        self, atom: Symbol, attempt: Attempt, depth: int, handle: Handle
    ) -> tuple[Node, list[_Task]]:
        """Say which literal of a rule never holds, and why each atom it needs cannot."""
        rule = attempt.clause.rule
        if attempt.literal is None:
            return Node(handle, str(atom), holds=False, reason=Unexplained(rule)), []
        below = [self._why_not(needed, depth) for needed in attempt.needed]
        reason = Uninstantiated(rule, attempt.substitution, attempt.instance, attempt.literal)
        return Node(
            handle, str(atom), holds=False, reason=reason, children=self._handles(below)
        ), below

    def _branch(self, instance: Instance, depth: int, handle: Handle) -> tuple[Node, list[_Task]]:
        clause = instance.clause
        atom = str(instance.head)
        if not clause.readable:
            return Node(handle, atom, holds=False, reason=Unexplained(clause.rule)), []
        blocked = self._blocking(instance, depth)
        if blocked is None:
            if clause.form in _UNFORCED:
                return Node(
                    handle, atom, holds=False, reason=self._unforced(instance, NotChosen)
                ), []
            return Node(handle, atom, holds=False, reason=Unexplained(clause.rule)), []
        literal, task = blocked
        reason = Blocked(clause.rule, instance.substitution, self._writer.text(instance), literal)
        return Node(handle, atom, holds=False, reason=reason, children=self._handles([task])), [
            task
        ]

    def _blocking(self, instance: Instance, depth: int) -> tuple[str, _Task] | None:
        """Find the first literal, in the order written, that keeps an instance from holding."""
        clause = instance.clause
        for part, slot in zip(clause.condition, instance.condition, strict=True):
            if not self._at.condition_holds(part, slot):
                return negated(part.negations, str(slot)), self._why_not(slot, depth)
        for at, (part, slot) in enumerate(zip(clause.body, instance.body, strict=True)):
            if self._at.part_holds(instance, at, part, slot):
                continue
            match part.kind:
                case Kind.ATOM:
                    return negated(part.negations, str(slot)), self._why_not(slot, depth)
                case Kind.AGGREGATE:
                    return ground_text(part.node, values_of(instance)), _Counted(
                        instance, at, depth
                    )
                case _:
                    return ground_text(part.node, values_of(instance)), _Theory(instance, at)
        return None

    def _why_not(self, slot: Symbol, depth: int) -> _Task:
        """Say why an atom literal does not hold: its atom is absent, or (under `not`) present."""
        return _Present(slot) if self._at.holds(slot) else _Absent(slot, depth + 1)

    def _counted(
        self, instance: Instance, at: int, depth: int, handle: Handle
    ) -> tuple[Node, list[_Task]]:
        part = instance.clause.body[at]
        found = self._at.value(instance, at, part)
        below: list[_Task] = [
            _Present(slot)
            for element in found.counted
            for condition, slot in zip(part.elements[element.index], element.condition, strict=True)
            if positive_atom(condition)
        ]
        if not found.holds:
            for element in found.missing:
                for condition, slot in zip(
                    part.elements[element.index], element.condition, strict=True
                ):
                    if not self._at.condition_holds(condition, slot):
                        below.append(self._why_not(slot, depth))
                        break
        unique = list(dict.fromkeys(below))
        text = ground_text(atom_of(part), values_of(instance))
        cited = (instance.clause.rule, instance.substitution, self._writer.text(instance), text)
        reason = (
            Extremum(*cited, found.value, found.guard)
            if part.function in EXTREMA
            else Aggregate(*cited, found.value.number, found.guard)
        )
        return Node(
            handle, text, holds=found.holds, reason=reason, children=self._handles(unique)
        ), unique

    def _theory(self, instance: Instance, at: int, handle: Handle) -> tuple[Node, list[_Task]]:
        part = instance.clause.body[at]
        text = ground_text(atom_of(part), values_of(instance))
        holds = self._instances.theory_holds(self._atoms, instance, at)
        named = self._counterexample.answer_set.assignment
        assignment = frozenset(v for v in named if _mentions(text, v))
        return Node(handle, text, holds=holds, reason=TheoryAtom(text, assignment)), []

    def _handles(self, tasks: Iterable[_Task]) -> tuple[Handle, ...]:
        return tuple(dict.fromkeys(self._handle(task) for task in tasks))


_UNFORCED: Final = frozenset({Form.CHOICE, Form.DISJUNCTION})
"""The forms whose body holding does not force the atom: a choice, and a disjunction."""


def _conditioned(instance: Instance) -> list[_Task]:
    """Give the tasks that explain the literals an instance's body negates.

    `not x` is explained by the absence of `x`, and `not not x` by its presence.
    """
    return [
        _Absent(slot, 0) if part.negations == 1 else _Present(slot)
        for part, slot in zip(instance.clause.body, instance.body, strict=True)
        if part.kind is Kind.ATOM and part.negations > 0
    ]


def _named(handle: Handle, keys: Iterable[str]) -> list[Handle]:
    """Name each branch under a handle by its key, numbering the keys that repeat."""
    seen: dict[str, int] = {}
    names: list[Handle] = []
    for key in keys:
        count = seen.get(key, 0)
        seen[key] = count + 1
        names.append(f"{handle}#{key}" + (f".{count}" if count else ""))
    return names


def _derived(
    bodies: Mapping[Symbol, Sequence[tuple[Instance, frozenset[Symbol]]]], without: Symbol | None
) -> dict[Symbol, _Derivation]:
    """Derive each atom but `without` by its first instance of least depth, as a `_Derivation`.

    Instances leave the queue in order of depth, so the first to derive an atom is of least depth;
    an instance is queued only when every atom it rests on is derived, so the support is well
    founded.
    """
    tie = itertools.count()
    ready, waiting = _queued(bodies, without, tie)
    heapq.heapify(ready)
    derived: dict[Symbol, _Derivation] = {}
    while ready:
        depth, _, _, instance, rests = heapq.heappop(ready)
        if instance.head in derived:
            continue
        derived[instance.head] = (instance, depth, rests)
        for waiter, needed, pending in waiting.pop(instance.head, []):
            if _released(pending):
                deepest = max(derived[atom][1] for atom in needed)
                heapq.heappush(ready, (deepest + 1, order(waiter), next(tie), waiter, needed))
    return derived


type _Queued = tuple[int, tuple[int, int, tuple[str, ...]], int, Instance, frozenset[Symbol]]
"""An instance in the queue: its depth, its place in the source, a tie-breaker, and what it rests
on."""

type _Derivation = tuple[Instance, int, frozenset[Symbol]]
"""The instance that derives an atom, the depth of its derivation, and the atoms it rests on."""

type _Waiting = dict[Symbol, list[tuple[Instance, frozenset[Symbol], list[int]]]]
"""The instances that wait on each atom, with the atoms each rests on and how many are pending."""


def _queued(
    bodies: Mapping[Symbol, Sequence[tuple[Instance, frozenset[Symbol]]]],
    without: Symbol | None,
    tie: Iterator[int],
) -> tuple[list[_Queued], _Waiting]:
    """Queue the instances that rest on nothing, and set the others waiting on what they rest on."""
    waiting: _Waiting = {}
    ready: list[_Queued] = []
    for head, pairs in bodies.items():
        if head == without:
            continue
        for instance, needed in pairs:
            if not needed:
                ready.append((0, order(instance), next(tie), instance, needed))
            pending = [len(needed)]
            for atom in needed:
                waiting.setdefault(atom, []).append((instance, needed, pending))
    return ready, waiting


def _released(pending: list[int]) -> bool:
    pending[0] -= 1
    return pending[0] == 0


def _mentions(text: str, valuation: Valuation) -> bool:
    name = re.escape(str(valuation.variable))
    return re.search(rf"(?<![\w']){name}(?![\w'(])", text) is not None


def explain(  # noqa: PLR0913
    instances: Instances,
    atoms: frozenset[Symbol],
    counterexample: Counterexample,
    roots: Sequence[Symbol],
    max_depth: int | Limit,
    *,
    expanded: frozenset[Handle] = frozenset(),
) -> Explanation:
    """Explain each root atom in the answer set whose atoms (and recorded atoms) are `atoms`.

    The conditions of each atom `expanded` names are explained too.
    """
    return _Explainer(instances, atoms, counterexample, max_depth, expanded).explain(roots)
