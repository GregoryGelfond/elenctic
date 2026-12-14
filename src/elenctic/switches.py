"""Switch a program's integrity constraints and choice bounds, so that a core can blame them.

Each instance of an integrity constraint `:- B.`, or of a bounded choice `L { E } U :- B.`, gets a
switch: an atom that holds where the instance rules the answer set out. The constraint gives way to
a rule that derives its switch, and the choice to one without its bounds; assuming every switch
false keeps the answer sets as they were, and a core of those assumptions names the instances to
blame. Constraints over theory atoms, and choices bounded by `!=`, are left as written.

The program's own objective gives way to a correction's: the fewest constraints switched on, at
priority 2, then the fewest instances, at priority 1.
"""

from collections.abc import Sequence
from copy import copy
from dataclasses import dataclass, field
from typing import Final

from clingo.ast import AST, ASTType

from elenctic import tree
from elenctic.clauses import Guard, global_names_in, guard_terms, read_heads, tuple_text
from elenctic.engine import parsed
from elenctic.explanation import Rule
from elenctic.program import Source
from elenctic.relaxation import Reading, rule_of


@dataclass(frozen=True, slots=True)
class Switch:
    """One pool-free piece of a constraint or a bounded choice, and the variables its switch binds.

    `guards` are a choice's bounds, none for a constraint; `piece` is written under a binding to
    give an instance's text.
    """

    rule: Rule
    variables: tuple[str, ...]
    piece: AST
    guards: tuple[Guard, ...] = ()


@dataclass(slots=True)
class Switching:
    """What switching a program's statements makes of them.

    `grounded` stands in for the statements; `bodies` are the rules that derive, where an instance's
    body holds, the atom the explanation of a blame starts from, each located where its constraint
    is, to be read with the statements.
    """

    switches: list[Switch] = field(default_factory=list[Switch])
    grounded: list[AST] = field(default_factory=list[AST])
    bodies: list[AST] = field(default_factory=list[AST])


def _is_constraint(head: AST) -> bool:
    atom = tree.child(head, "atom") if tree.kind(head) is ASTType.Literal else None
    return atom is not None and tree.kind(atom) is ASTType.BooleanConstant


def _theoretical(piece: AST) -> bool:
    return any(
        tree.kind(literal) is ASTType.Literal
        and tree.kind(tree.child(literal, "atom")) is ASTType.TheoryAtom
        for literal in tree.children(piece, "body")
    )


def _switchable(piece: AST) -> tuple[Guard, ...] | None:
    """Read the bounds a piece is switched on: none for a constraint; `None` if it is not."""
    head = tree.child(piece, "head")
    if _is_constraint(head):
        return None if _theoretical(piece) else ()
    heads = read_heads(head)
    guards = () if heads is None else heads[2]
    if not guards or any(guard.written == "!=" for guard in guards):
        return None
    return guards


def switch(statements: Sequence[AST], source: Source, reading: Reading) -> Switching:
    """Switch each constraint and bounded choice of the statements, naming as `reading` does."""
    switching = Switching()
    for index, statement in enumerate(statements):
        if tree.kind(statement) is ASTType.Minimize:
            continue
        pieces = statement.unpool() if tree.kind(statement) is ASTType.Rule else []
        found = [(piece, _switchable(piece)) for piece in pieces]
        if all(guards is None for _, guards in found):
            switching.grounded.append(statement)
            continue
        rule = rule_of(source, index, statement)
        for piece, guards in found:
            if guards is None:
                switching.grounded.append(piece)
            else:
                _switch(switching, reading, Switch(rule, _variables(piece, reading), piece, guards))
    return switching


def _variables(piece: AST, reading: Reading) -> tuple[str, ...]:
    return tuple(global_names_in(piece, reading.fresh))


def _switch(switching: Switching, reading: Reading, switch: Switch) -> None:
    number = len(switching.switches)
    switching.switches.append(switch)
    key = f"{number},{tuple_text(switch.variables)}"
    body = [str(literal) for literal in tree.children(switch.piece, "body")]
    holds = f"{reading.body}({key})"
    written = f"{holds} :- {', '.join(body)}." if body else f"{holds}."
    located = copy(_rule(written))
    located.location = tree.location(switch.piece)
    switching.bodies.append(located)
    switching.grounded.append(located)
    on = f"{reading.switch}({key},_)"
    switching.grounded.append(_rule(f":~ {on}. [1@2,{switch.rule.statement}]"))
    switching.grounded.append(_rule(f":~ {on}. [1@1,{key}]"))
    head = tree.child(switch.piece, "head")
    if not switch.guards:
        switching.grounded.append(_rule(f"{reading.switch}({key},()) :- {holds}."))
        return
    switching.grounded.append(_unbounded(switch.piece))
    elements: list[str] = []
    for index, element in enumerate(tree.children(head, "elements")):
        literal = tree.child(element, "literal")
        counted = _counted(literal, index)
        condition = [str(literal), *map(str, tree.children(element, "condition"))]
        elements.append(f"{counted} : {', '.join(condition)}")
        given = ", ".join([holds, *condition[1:]])
        switching.grounded.append(_rule(f"{reading.candidate}({key},({counted})) :- {given}."))
        taken = ", ".join([holds, *condition])
        switching.grounded.append(_rule(f"{reading.taken}({key},({counted})) :- {taken}."))
    terms = {guard.left: _term(head, guard.left) for guard in switch.guards}
    left = "".join(f"{terms[True]} {g.written} " for g in switch.guards if g.left)
    right = "".join(f" {g.written} {terms[False]}" for g in switch.guards if not g.left)
    count = f"{left}#count {{ {'; '.join(elements)} }}{right}"
    switched_on = f"{reading.switch}({key},{guard_terms(head)})"
    switching.grounded.append(_rule(f"{switched_on} :- {holds}, not {count}."))


_APART: Final = 3
"""What a choice element that is no atom is counted under: no sign of an atom, so each apart."""


def _counted(literal: AST, index: int) -> str:
    """Write the tuple a choice element counts as, as clingo does: its sign and atom.

    An element that is no atom, a comparison, counts apart from every other, as in clingo.
    """
    atom = tree.child(literal, "atom")
    if tree.kind(atom) is ASTType.SymbolicAtom:
        return f"{tree.number(literal, 'sign')},{atom}"
    return f"{_APART},{index}"


def _rule(text: str) -> AST:
    """Read one rule elenctic wrote, to stand in the program's part where its statement stands."""
    return parsed(text)[-1]


def _unbounded(piece: AST) -> AST:
    """Copy a bounded choice without its bounds, changed in place, as `tree.renamed` says why."""
    free, head = copy(piece), copy(tree.child(piece, "head"))
    head.left_guard = None
    head.right_guard = None
    free.head = head
    return free


def _term(head: AST, left: bool) -> str:  # noqa: FBT001
    return str(tree.child(tree.child(head, "left_guard" if left else "right_guard"), "term"))
