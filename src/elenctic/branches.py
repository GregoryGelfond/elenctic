"""The tree an explanation draws: each line of it, of one kind, and the lines beneath it.

Every view draws this tree and none grows its own: what a step shows, what is shown above, the
other supports an atom has, and the supports left out are decided here, once.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final

from elenctic.explanation import Aggregate, Explanation, Extremum, Handle, Node, Support

ALTERNATIVES_SHOWN: Final = 5
"""How many of an atom's alternatives a tree draws; `More` stands for the rest."""


@dataclass(frozen=True, slots=True)
class Step:
    """A line that shows a node of the explanation, by its reason."""

    node: Node


@dataclass(frozen=True, slots=True)
class Again:
    """A line that shows a node a second time: its steps are drawn where it was first."""

    node: Node


@dataclass(frozen=True, slots=True)
class Also:
    """A line that shows another support of an atom that holds, which is not expanded."""

    atom: str
    support: Support


@dataclass(frozen=True, slots=True)
class More:
    """A line that stands for `count` alternatives of an atom that are not drawn."""

    count: int


type Line = Step | Again | Also | More
"""What a line of the tree shows: the one place the kinds of line are told apart."""


@dataclass(eq=False, slots=True)
class Branch:
    """A line and the branches beneath it, in the order they are drawn.

    A `chained` branch has one branch beneath it, which follows it at its own indent: a chain of
    single reasons keeps one indent however long it is. A root is never chained.
    """

    line: Line
    branches: list[Branch] = field(default_factory=list["Branch"])
    chained: bool = False


def alternatives(node: Node) -> list[Also | More]:
    """List the alternatives of a node to draw: up to `ALTERNATIVES_SHOWN`, then how many remain."""
    shown = node.alternatives[:ALTERNATIVES_SHOWN]
    left = len(node.alternatives) - len(shown)
    return [*(Also(node.atom, each) for each in shown), *([More(left)] if left else [])]


type Beneath = Callable[[Node], tuple[Handle, ...]]
"""The nodes a tree draws beneath a node's step, in order."""


def _children(node: Node) -> tuple[Handle, ...]:
    return node.children


def _hidden(explanation: Explanation) -> set[Handle]:
    """Find the nodes `shown_beneath` hides: atoms that hold, unshown, not roots nor aggregates."""
    shown = {str(literal) for literal in explanation.counterexample.answer_set.shown}
    roots = set(explanation.roots)
    return {
        node.handle
        for node in explanation.nodes
        if node.holds
        and node.atom not in shown
        and node.handle not in roots
        and not isinstance(node.reason, Aggregate | Extremum)
    }


def shown_beneath(explanation: Explanation) -> Beneath:
    """Say what is drawn beneath a node when only the atoms the answer set shows are drawn.

    An atom that holds and is not shown is hidden, unless it is a root: what is drawn beneath it
    is drawn in its place, so a chain of support stays connected, and a hidden atom with nothing
    shown beneath it is left out. An atom that does not hold is no atom of the answer set, which
    `#show` says nothing of, so it is drawn; so is an aggregate's value, which is no atom at all.
    Hidden atoms hold, and presence is well founded through atoms, so no hidden atom lies beneath
    itself without an aggregate between, which is drawn.
    """
    nodes = {node.handle: node for node in explanation.nodes}
    hidden = _hidden(explanation)
    lifted: dict[Handle, tuple[Handle, ...]] = {}

    def beneath(node: Node) -> tuple[Handle, ...]:
        drawn = (lifted[each] if each in hidden else (each,) for each in node.children)
        return tuple(dict.fromkeys(handle for each in drawn for handle in each))

    pending = sorted(hidden)
    while pending:
        node = nodes[pending[-1]]
        waiting = [each for each in node.children if each in hidden and each not in lifted]
        if waiting:
            pending += waiting
            continue
        lifted[pending.pop()] = beneath(node)
    return beneath


def grow(explanation: Explanation, *, shown_only: bool = False) -> list[Branch]:
    """Grow the tree of an explanation from its roots, each node's steps drawn once.

    Beneath a step go its reasons, then its alternatives. A node met again is an `Again`, unless it
    has no reasons to draw. With `shown_only`, only the atoms `shown_beneath` keeps are drawn.
    """
    under = shown_beneath(explanation) if shown_only else _children
    nodes = {node.handle: node for node in explanation.nodes}
    drawn: set[str] = set()
    top: list[Branch] = []
    pending: list[tuple[str | Also | More, bool, list[Branch]]] = [
        (root, True, top) for root in reversed(explanation.roots)
    ]
    while pending:
        item, root, into = pending.pop()
        if not isinstance(item, str):
            into.append(Branch(item))
            continue
        node = nodes[item]
        children = under(node)
        if item in drawn and children:
            into.append(Branch(Again(node)))
            continue
        drawn.add(item)
        also = alternatives(node)
        chained = len(children) == 1 and not also and not root
        branch = Branch(Step(node), chained=chained)
        into.append(branch)
        below = [*children, *also]
        pending.extend((each, False, branch.branches) for each in reversed(below))
    return top
