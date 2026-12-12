"""Runs of known programs, for the tests of the views."""

from elenctic.check import check
from elenctic.program import Fault, Program
from elenctic.report import Entry
from elenctic.search import Limits
from elenctic.verdicts import Report

PASSING = "p.\n% @expect sat\n% @cautious { p }\n"
FAILING = "p.\n% @expect sat\n% @cautious { q }\n"
UNDECIDED_COUNT = "{ p(1..2) }.\n#show p/1.\n% @expect sat\n% @count 4\n"
FAULTY = "p.\n% @count x\n"
PROGRAM_WITH_ESCAPE_CODES = 'p("\x1b[2J\x1b[31mRED\r").\n% @expect sat\n% @cautious { p("x") }\n'


def knapsack(objective: str) -> str:
    """Write a choice of `a` or `b`, an objective, and a claim that `b` is in every optimum."""
    return f"{{ a; b }}.\n:- a, b.\n{objective}\n% @expect sat\n% @cautious optimal {{ b }}\n"


MAXIMIZED = knapsack("#maximize { 3,a : a; 2,b : b }.")
"""The optimum gains 3 by `a`; `b` gains 2."""
MIXED = knapsack("#maximize { 3,a : a }. #minimize { 1,b : b }.")
"""`b` costs 1 at the priority where `a` gains 3."""
NEGATIVE = knapsack(":~ a. [-3@1] :~ b. [-2@1]")
"""Weak constraints of negative weights: `a` saves 3 and `b` saves 2."""
LEVELS = knapsack("#maximize { 3@2,a : a }. #minimize { 1@1,b : b }.")
"""A priority that is maximized above one that is minimized."""
DUPLICATED = knapsack("#minimize { 2,b : b }. #minimize { 2,b : b }. :~ b. [2,b]")
"""One tuple, written three times: `b` costs 2, once."""
BOTH_MIXED = knapsack("#maximize { 3@2,a : a; 3@1,a : a }. #minimize { 1@2,b : b; 1@1,b : b }.")
"""Two priorities, each of which both senses write."""


def entry(text: str, source: str, limits: Limits = Limits()) -> Entry:
    result = check(Program(text, source), limits=limits)
    assert isinstance(result, Report | Fault)
    return Entry(source, result, text)
