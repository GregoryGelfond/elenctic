"""Why a claim fails in a counterexample: the nodes of an explanation, and the reason for each.

Plain values only: the library builds them, and the text and JSON views show them as they are.
"""

from dataclasses import dataclass
from enum import StrEnum, auto

from elenctic.determination import AnswerSet, Assignment, Cost, Refutation, Truncation
from elenctic.literals import Atoms, Symbol
from elenctic.search import Limit
from elenctic.spans import Span
from elenctic.substitution import Substitution

type Handle = str
"""A node's name, built from what it says: `1/reach(c)`, `1/not access(ann,db)`, and for one rule
instance that could derive an absent atom, `1/not access(ann,db)#r8(ann,db,admin)`."""


@dataclass(frozen=True, slots=True)
class Rule:
    """A statement of the program: its index among the statements, its span and its text."""

    statement: int
    span: Span
    text: str


@dataclass(frozen=True, slots=True)
class Fact:
    """The atom is a fact of the program."""

    rule: Rule


@dataclass(frozen=True, slots=True)
class Derived:
    """An instance of `rule` derives the atom; its positive body atoms are the children.

    `conditions` are the other body literals that hold there, listed and not explained: negative
    literals and comparisons.
    """

    rule: Rule
    substitution: Substitution
    instance: str
    conditions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Chosen:
    """A choice allows the atom, and it is chosen: `chosen` of its elements, between the bounds."""

    rule: Rule
    substitution: Substitution
    instance: str
    lower: int | None
    upper: int | None
    chosen: int


@dataclass(frozen=True, slots=True)
class NotChosen:
    """A choice allows the atom, and it is not chosen: `chosen` of its elements are."""

    rule: Rule
    substitution: Substitution
    instance: str
    lower: int | None
    upper: int | None
    chosen: int


@dataclass(frozen=True, slots=True)
class Disjunct:
    """A disjunctive head whose body holds can have the atom: `held` of its disjuncts hold.

    The atom holds by it, or another disjunct holds in its place; nothing is chosen.
    """

    rule: Rule
    substitution: Substitution
    instance: str
    held: int


@dataclass(frozen=True, slots=True)
class Aggregate:
    """A body aggregate of an instance of `rule` comes to `value`, against its `guard`.

    The children are the elements it counts and, when it does not hold, those it could count.
    """

    rule: Rule
    substitution: Substitution
    instance: str
    atom: str
    value: int
    guard: str


@dataclass(frozen=True, slots=True)
class Extremum:
    """A body `#min` or `#max` of an instance of `rule` comes to a term, against its `guard`.

    Its value is the least or greatest weight of the elements it counts, in clingo's order of
    terms: `#sup` for a `#min` and `#inf` for a `#max` that counts none. The children are as an
    `Aggregate`'s.
    """

    rule: Rule
    substitution: Substitution
    instance: str
    atom: str
    value: Symbol
    guard: str


@dataclass(frozen=True, slots=True)
class TheoryAtom:
    """A theory atom holds or not under the variables of the assignment it names."""

    atom: str
    assignment: Assignment


@dataclass(frozen=True, slots=True)
class Blocked:
    """An instance of `rule` could derive the atom, but `literal` of its body does not hold.

    The one child says why: the first literal in body order that does not hold.
    """

    rule: Rule
    substitution: Substitution
    instance: str
    literal: str


@dataclass(frozen=True, slots=True)
class Unsupported:
    """No rule instance derives the atom: one child for each of the `candidates` that could."""

    candidates: int


@dataclass(frozen=True, slots=True)
class NoRule:
    """No rule instance can derive the atom, however the program is solved.

    One child for each rule whose head matches the atom, none if no rule's does.
    """


@dataclass(frozen=True, slots=True)
class Uninstantiated:
    """A rule's head matches the atom, but no instance of it comes about: `literal` never holds.

    `literal` is the first of its body, in the order written, that no binding gets past; it and the
    rule, as its `instance`, are written under the `substitution` every binding agrees on. The
    children are the atoms it would need there, none of which any rule instance can derive.
    """

    rule: Rule
    substitution: Substitution
    instance: str
    literal: str


@dataclass(frozen=True, slots=True)
class Unexpanded:
    """The explanation stops here, `depth` absences below a root: its `max_depth`."""

    depth: int


@dataclass(frozen=True, slots=True)
class Unexplained:
    """A rule that elenctic does not yet read could derive the atom, so no reason is given.

    `rule` is that rule, or `None` when nothing read accounts for the atom.
    """

    rule: Rule | None


type Reason = (
    Fact
    | Derived
    | Chosen
    | NotChosen
    | Disjunct
    | Aggregate
    | Extremum
    | TheoryAtom
    | Blocked
    | Unsupported
    | NoRule
    | Uninstantiated
    | Unexpanded
    | Unexplained
)


type Support = Fact | Derived | Chosen | Disjunct
"""A reason an atom holds by: the rule instance that supports it."""


@dataclass(frozen=True, slots=True)
class Node:
    """An atom, whether it holds in the counterexample, and why; `children` are handles.

    The `alternatives` of an atom that holds are the other rule instances that support it, each
    by a well-founded derivation that does not rest on the atom itself; they are not expanded.
    """

    handle: Handle
    atom: str
    holds: bool
    reason: Reason
    children: tuple[Handle, ...] = ()
    alternatives: tuple[Support, ...] = ()


class Minimality(StrEnum):
    """What an explanation guarantees about its size."""

    NONE = auto()
    """A sound support: each atom has one reason, and none is shown to be the smallest."""
    SHORTEST = auto()
    """A sound support of least depth: no derivation of an atom that holds is shallower.

    The depth of a derivation is the longest chain of positive body atoms beneath it, a fact's being
    0. Its size is not minimized: another derivation may use fewer rule instances.
    """


@dataclass(frozen=True, slots=True)
class Counterexample:
    """The answer set explained: the `index`-th the search read, of `read` in all.

    It is the one a claim fails in, or the one asked for by its index. `read` is `None` when the
    search did not read them all: it stopped at this one, or was truncated.
    """

    answer_set: AnswerSet
    index: int
    read: int | None


@dataclass(frozen=True, slots=True)
class Explanation:
    """Why the root atoms hold or not in the counterexample, as nodes in first-visit order.

    The conditions of the atoms `expanded` are explained as well, as deep as the rest.

    A node appears once, however many reasons it serves. Presence is well founded, so it has no
    cycle; an absence can lead back to itself, which is an unfounded loop. `complete` says no
    branch stopped at `max_depth`.
    """

    counterexample: Counterexample
    roots: tuple[Handle, ...]
    nodes: tuple[Node, ...]
    minimality: Minimality
    max_depth: int | Limit
    complete: bool
    expanded: frozenset[Handle] = frozenset()
    """The atoms that hold whose conditions are explained too: each literal their rule negates."""

    def __post_init__(self) -> None:
        unexpanded = any(isinstance(node.reason, Unexpanded) for node in self.nodes)
        if self.complete == unexpanded:
            message = "an explanation is complete exactly when no node is unexpanded"
            raise ValueError(message)
        if not self.expanded <= {node.handle for node in self.nodes}:
            message = "an expanded handle names a node of the explanation"
            raise ValueError(message)


class Sense(StrEnum):
    """Which way a level of the objective optimizes: what the statements at its priority say."""

    MINIMIZE = auto()
    """Every statement at the priority is a `#minimize` or a `:~`."""
    MAXIMIZE = auto()
    """Every statement at the priority is a `#maximize`: its cost is the negated sum it gains."""
    MIXED = auto()
    """Both kinds write the priority, so its cost is clingo's minimized sum and no more."""


@dataclass(frozen=True, slots=True)
class Paid:
    """One weak-constraint instance an answer set pays: `weight` at `priority`, from `rule`.

    The `weight` is the one clingo minimizes: a `#maximize` element of weight `w` weighs `-w`, and
    `maximized` says it was written as one.
    """

    rule: Rule
    weight: int
    priority: int
    terms: tuple[Symbol, ...]
    substitution: Substitution
    maximized: bool


@dataclass(frozen=True, slots=True)
class Outranked:
    """What holds in some answer set, but the objective ranks below the optimum.

    The literals hold in it, and the `lacking` ones do not. `assuming` is the best cost with them
    so, `optimum` the cost without; `priority` is the first priority, of `priorities` (highest
    first), at which they differ. `senses` says, for each of
    them, which way its level optimizes; the costs are clingo's minimized sums whatever the sense.
    `optimum_only` and `assuming_only` are the weak-constraint instances each pays and the other
    does not, and `explanation` says why the optimum is not so: why it lacks the literals, and
    holds the `lacking` ones.
    """

    literals: Atoms
    priorities: tuple[int, ...]
    senses: tuple[Sense, ...]
    optimum: Cost
    assuming: Cost
    priority: int
    optimum_only: tuple[Paid, ...]
    assuming_only: tuple[Paid, ...]
    explanation: Explanation
    lacking: Atoms = frozenset()

    def sense_at(self, priority: int) -> Sense:
        """Say which way the level at `priority` optimizes; one the objective lacks is minimized."""
        if priority not in self.priorities:
            return Sense.MINIMIZE
        return self.senses[self.priorities.index(priority)]


@dataclass(frozen=True, slots=True)
class Bounds:
    """The bounds a choice instance's head must meet, and how many of its elements count.

    `lower` and `upper` are the least and most elements it allows, `None` where it sets none, and
    the term as written where it is no number.
    `candidates` are the elements the grounding has for the instance; `held`, in the answer set
    the blame is witnessed in, are those that hold there, the count the bounds judge.
    """

    lower: int | Symbol | None
    upper: int | Symbol | None
    candidates: int
    held: int | None = None


@dataclass(frozen=True, slots=True)
class Blamed:
    """An instance of an integrity constraint, or of a bounded choice, that rules answer sets out.

    It is `rule` under `substitution`, written as its `instance`. A choice has its `bounds`. The
    `explanation` says why its body holds in an answer set of the program without the constraints
    blamed, or dropped, with it, where it fires: `None` when there is none such, or it does not
    fire there.
    """

    rule: Rule
    substitution: Substitution
    instance: str
    bounds: Bounds | None = None
    explanation: Explanation | None = None


@dataclass(frozen=True, slots=True)
class Correction:
    """Constraint and choice-bound instances that, dropped together, leave an answer set.

    No other such set comes from fewer constraints, or from as many with fewer instances, when
    `optimal`; the search was cut before it could show that, otherwise. The program's own objective
    plays no part. Each is explained where it fires, in the answer set dropping them leaves.
    """

    constraints: tuple[Blamed, ...]
    optimal: bool = True


@dataclass(frozen=True, slots=True)
class Contradiction:
    """No answer set exists, as `refutation` says, and these `constraints` together are to blame.

    Without any one of them some answer set exists, when `minimal`; the search was cut before it
    could show that, otherwise. The `correction` is what to drop for one: `None` when none was
    found, the search cut first.
    """

    refutation: Refutation
    constraints: tuple[Blamed, ...]
    minimal: bool = True
    correction: Correction | None = None


@dataclass(frozen=True, slots=True)
class RuledOut:
    """What no answer set has, which these `constraints` together keep out.

    No answer set holds the `literals` and lacks the `lacking` ones, though some would without
    every constraint and choice bound; the instances blamed, together, are enough to keep it so.
    When `minimal`, none of them can be spared; the search was cut before it could show that,
    otherwise. The `correction` is what to drop for one that is so, as a `Contradiction` has it.
    """

    literals: Atoms
    constraints: tuple[Blamed, ...]
    lacking: Atoms = frozenset()
    minimal: bool = True
    correction: Correction | None = None


type Evidence = Explanation | Refutation | Outranked | Contradiction | RuledOut
"""What bears on a failed claim: why it fails in a counterexample, a clash of its assumptions, the
constraints to blame for it or that rule out what it expects, or an objective that outranks it."""


@dataclass(frozen=True, slots=True)
class Explanations:
    """Why the roots hold, or not, in each answer set the search read, in the order it read them.

    `cut` names what stopped the search before it read them all, if anything did.
    """

    each: tuple[Explanation | Outranked, ...]
    cut: Truncation | None = None
