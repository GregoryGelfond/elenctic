"""The diagram an explanation draws: a box for each node, and one for each alternative shown.

Where the tree draws a node again, the diagram points to its one box: a node shared by many reasons,
or an absence that leads back to itself, is drawn once.
"""

from dataclasses import dataclass

from elenctic.branches import Also, More, Step, alternatives
from elenctic.explanation import Explanation

type Shown = Step | Also | More
"""What a box shows: a node by its reason, an alternative support, or how many are left out."""


@dataclass(frozen=True, slots=True)
class Arrow:
    """An arrow from the box `source` to the box `target`; an `alternative` one is dashed."""

    source: int
    target: int
    alternative: bool


@dataclass(frozen=True, slots=True)
class Diagram:
    """The boxes, the nodes' in first-visit order then the alternatives, and the arrows."""

    boxes: tuple[Shown, ...]
    arrows: tuple[Arrow, ...]


def diagram(explanation: Explanation) -> Diagram:
    """Draw an explanation as boxes and arrows: premises solid, alternatives dashed."""
    at = {node.handle: index for index, node in enumerate(explanation.nodes)}
    boxes: list[Shown] = [Step(node) for node in explanation.nodes]
    arrows: list[Arrow] = []
    for index, node in enumerate(explanation.nodes):
        arrows += [Arrow(index, at[child], alternative=False) for child in node.children]
        for each in alternatives(node):
            arrows.append(Arrow(index, len(boxes), alternative=True))
            boxes.append(each)
    return Diagram(tuple(boxes), tuple(arrows))
