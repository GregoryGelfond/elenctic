"""The Mermaid view of explanations: their diagrams as one `flowchart TD`, a node for each box.

Derived from the diagram of each explanation, worded by the legend, never styled. A node's shape
and class say what its box shows; an alternative's arrow is dotted. A node is drawn once however
many reasons it serves. Several explanations are subgraphs of one chart, their nodes named apart.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from elenctic.branches import Also, Step
from elenctic.determination import Range, Truncation
from elenctic.diagram import Shown, diagram
from elenctic.explanation import Contradiction, Explanation, Explanations, Outranked, RuledOut
from elenctic.legend import Mark, conjoined, counterexample, depict, ended, taken
from elenctic.paint import plain
from elenctic.query import Warrant
from elenctic.report import Run
from elenctic.verdicts import Ended, Report, Verdict
from elenctic.writer import queried

_ESCAPED: Final = {"#": "#35;", '"': "#quot;", "<": "#lt;", ">": "#gt;", "\n": " "}
"""Mermaid's entity codes for the characters a quoted label cannot hold as they are."""
_SHAPES: Final = {Mark.FACT: ('[("', '")]'), Mark.ABSENT: ('(["', '"])'), Mark.MORE: ('{{"', '"}}')}
"""The shape of a node by its mark: a fact a cylinder, an absence a stadium; else a rectangle."""
_DASHED: Final = "stroke-dasharray: 4 3"
"""The style of the box of an alternative, or of those left out: dashed, as their arrows are."""
_DASHED_CLASSES: Final = ("also", "more")


@dataclass(frozen=True, slots=True)
class Drawing:
    """An explanation to draw, under a `title`; `own` names the source its rules are written in."""

    title: str
    explanation: Explanation
    own: str


@dataclass(frozen=True, slots=True)
class Chart:
    """The explanations to draw, and a one-line notice of each result found that is not drawn."""

    drawings: tuple[Drawing, ...]
    undrawn: tuple[str, ...] = ()


NOT_DRAWN: Final = "not drawn"
"""What a notice says of a result the chart leaves to the text view."""


def notice(title: str, what: str) -> str:
    """Word a result the chart leaves out: under what `title` it was found, and what it is."""
    return f"{NOT_DRAWN}: {title}: {what}"


_KINDS: Final = ((Contradiction, "blamed"), (RuledOut, "ruled out"), (Outranked, "outranked"))
"""The kinds of result the chart cannot draw, as the text view heads them."""


def kind(found: object) -> str:
    """Name the kind of a result the chart cannot draw, as the text view heads it."""
    if isinstance(found, Ended):
        return ended(found)
    named = (word for each, word in _KINDS if isinstance(found, each))
    return next(named, "no evidence" if found is None else "refutation")


def _cut(title: str, cut: Truncation | None) -> tuple[str, ...]:
    """Notice the search that was cut short, if it was."""
    return () if cut is None else (notice(title, ended(Ended(cut))),)


def explained(found: object) -> Explanation | None:
    """Find the explanation in what a question or a claim found: its own, or an outranking's."""
    match found:
        case Explanation():
            return found
        case Outranked():
            return found.explanation
        case _:
            return None


def of_answer_set(asked: str, found: object, source: str, over: Range) -> Chart:
    """Name what was drawn of each answer set explained: what was asked, in the answer set.

    An explanation of no root, of an answer set that shows nothing, has nothing to draw. A search
    cut short is noticed.
    """
    each = found.each if isinstance(found, Explanations) else (found,)
    drawn = [one for one in map(explained, each) if one is not None and one.roots]
    return Chart(
        tuple(
            Drawing(f"{asked} in {plain(counterexample(one.counterexample, over))}", one, source)
            for one in drawn
        ),
        _cut(asked, found.cut) if isinstance(found, Explanations) else (),
    )


def of_warrant(warrant: Warrant, source: str) -> Chart:
    """Name the derivations of a warrant's witnesses, each under the answer it takes there.

    The ranking that outranks it, the constraints that rule it out, and each witness past a search
    cut short, are noticed.
    """
    instance = conjoined(warrant.query)
    asked = queried(instance)
    beside = (warrant.outranked, warrant.ruled_out)
    return Chart(
        tuple(
            Drawing(plain(taken(each, instance, warrant)), derivation, source)
            for each, derivation in zip(warrant.taken(), warrant.derivations, strict=True)
        ),
        tuple(notice(asked, kind(one)) for one in beside if one is not None)
        + tuple(notice(asked, ended(Ended(one.cut))) for one in warrant.unreached),
    )


def of_run(run: Run) -> Chart:
    """Name the explanation of each failed claim of a run, under its source and the claim.

    A failed claim whose evidence has no explanation to draw is noticed.
    """
    found: list[Drawing] = []
    undrawn: list[str] = []
    for entry in run.entries:
        if not isinstance(entry.result, Report):
            continue
        for finding in entry.result.findings:
            title = f"{entry.source}: {finding.claim_text}"
            explanation = explained(finding.evidence)
            if explanation is not None:
                found.append(Drawing(title, explanation, finding.claim.span.source))
            elif finding.verdict is Verdict.FAIL:
                undrawn.append(notice(title, kind(finding.evidence)))
    return Chart(tuple(found), tuple(undrawn))


def escaped(text: str) -> str:
    """Write text as a quoted Mermaid label holds it: `#`, quotes and angle brackets as entities."""
    return "".join(_ESCAPED.get(character, character) for character in text)


def _class(shown: Shown, kind: Mark) -> str:
    match shown:
        case Step():
            return kind.value
        case Also():
            return "also"
        case _:
            return "more"


def _nodes(drawing: Drawing, prefix: str, classes: dict[str, list[str]]) -> list[str]:
    """Write a drawing's nodes, then its arrows; each node is named `prefix` and its index."""
    drawn = diagram(drawing.explanation)
    lines: list[str] = []
    for index, shown in enumerate(drawn.boxes):
        kind, head, said = depict(shown, drawing.own)
        label = escaped(plain(head)) + (f"<br/>{escaped(plain(said))}" if said else "")
        opening, closing = _SHAPES.get(kind, ('["', '"]'))
        lines.append(f"{prefix}{index}{opening}{label}{closing}")
        classes.setdefault(_class(shown, kind), []).append(f"{prefix}{index}")
    for arrow in drawn.arrows:
        link = "-.->" if arrow.alternative else "-->"
        lines.append(f"{prefix}{arrow.source} {link} {prefix}{arrow.target}")
    return lines


def mermaid(drawings: Sequence[Drawing]) -> str:
    """Write explanations as one Mermaid flowchart; with none, the chart is empty.

    One explanation is the chart itself; several are each a subgraph, titled, their nodes named
    `s1n0`, `s2n0` and so on. A class is declared once, for every node that has it.
    """
    lines = ["flowchart TD"]
    classes: dict[str, list[str]] = {}
    if len(drawings) == 1:
        lines += [f"    {each}" for each in _nodes(drawings[0], "n", classes)]
    else:
        for number, drawing in enumerate(drawings, 1):
            lines.append(f'    subgraph s{number}["{escaped(drawing.title)}"]')
            lines += [f"        {each}" for each in _nodes(drawing, f"s{number}n", classes)]
            lines.append("    end")
    lines += [f"    class {','.join(nodes)} {name}" for name, nodes in classes.items()]
    lines += [f"    classDef {name} {_DASHED}" for name in _DASHED_CLASSES if name in classes]
    return "\n".join(lines) + "\n"
