# How-to guides

## Limit a search

`elenctic --max-seconds 5 --max-answer-sets 1000 file.lp` stops each search after five seconds or a thousand
answer sets. A claim that needed more than was read is `undecided`, never `pass`.
`all` lifts a limit: `--max-seconds all`, `--max-answer-sets all`. Without `--max-answer-sets` the command line reads at most
100,000 answer sets per search; a claim that needed more is `undecided`, never `pass`. Zero and negative
values are refused. In the library: `Limits(max_seconds=5, max_answer_sets=1000)`; a limit left out is
`Limit.UNBOUNDED`, since a library call states its own limits.

## Run a program with Python scripts

`elenctic test --allow-python file.lp` runs the program's `#script (python)` blocks; `explain`,
`why` and `ask` take the same option, and the library `allow_python=True`. Without it the program
is refused at its first script. Each grounding runs the scripts in a fresh namespace, and
`explain`, `why` and `ask` ground more than once, so keep each function pure. A `main(ctl)` is
refused: elenctic grounds and solves the program itself.

## Check a claim under assumptions

Add `assuming { coffee, not tea }` to any claim. The claim is judged over the answer sets that
contain `coffee` and not `tea`. With none, the verdict is `fail`.

## Read the result as JSON

`elenctic --json file.lp` writes `{"schema": 1, "run": …, "exit_code": n}`. Every object carries a
`kind` naming its library type in snake case (`report`, `entails`, `fault`); the shape is derived from the types, so it cannot drift. The published schema is `docs/reference/output-v1.schema.json`.

## Cancel a search

Pass an `Interrupt` to `check` or `solve` and call `pull()` from any thread. `solve` returns
`Inconclusive` with the truncation `interrupted`; `check` returns a `Report` whose findings are
`undecided` for the same reason.

## Use the kernel without a contract

```python
from elenctic import Limits, Literal, Program, Query, ground, solve, world_view, answer
```

`solve` yields a `Determination`; `world_view` turns an exhausted one into a `WorldView` and a
truncated one into that `Truncation`; `answer` evaluates a `Query` over a world view.

## Check the optimum of a program

Add `@cost { c }` for the optimum's cost and `@count optimal n`, `@answer-set optimal { L }`,
`@cautious optimal { L }` or `@brave optimal { L }` for the optimal answer sets. A `#maximize`
level is negated in a cost. The program must optimize something, or the file is an error. Claims
without `optimal`, and queries, still read every answer set; an objective only ranks them (see
[Semantics](../explanation/semantics.md)).
See [`optimum.lp`](../reference/examples.md).

## Check a program with integer constraints

Install `elenctic[theory]` (or install clingcon in the same environment), write
`% @elenctic solver clingcon`, then `@assign { x=1 }` and `@answer-set { L } where { x=1 }`. Under
clingcon an answer is a shown set with its assignment, so `@count` counts both. See
[`clingcon.lp`](../reference/examples.md).

## Ask what is true in every answer set without enumerating them

`@cautious { L }` and `@brave { L }` are computed by the solver; a contract holding only these
reads no answer set and is decided whatever `--max-answer-sets` says.

## Find out why a claim has no answer set

A claim `assuming { … }` that no answer set satisfies fails with a minimal set of assumptions
that clash: `no answer set satisfies the assumptions (p, q)`. In the library, the `Inconsistent`
result's `refutation` is `These(core)`; `core` is minimal unless `minimal` is false (the search was
truncated while shrinking it).

## Find the constraints that leave no answer set

`elenctic why PATH --answer-set 1` on a program with no answer set names the integrity
constraints and choice bounds that together leave none, and the instances to drop to get one.
`elenctic explain` shows the same under a failed `@expect sat`. For a literal that a failed
`@brave` claim wants, `explain` names the constraints that keep it out. See `blame.lp` and
`ruled-out.lp` in [the examples](../reference/examples.md), and [the
reference](../reference/reference.md#blame-and-correction) for what each line says.

## See why a claim fails

`elenctic explain PATH` checks as `test` does and, for each failed claim, shows the answer set it
fails in and the tree of rule instances behind it, each with its variables filled in. [The
examples](../reference/examples.md) show it, from `absent.lp` to `team.lp`.

`--spans` adds each rule as written beneath its instance, with its place and substitution;
`--max-depth N` lets an absence go deeper than 3; `--json` adds the same evidence to the run `test`
writes. In the library, `evidenced(report, program)` gives each failed finding its `evidence`,
and `session(program).explain(literals, counterexample)` explains any literals in an answer set the
session found.

## Read an explanation in the interactive view

Install the `tui` extra: `pip install 'elenctic[tui]'`. On a terminal, `elenctic explain PATH`,
`elenctic why PATH QUERY` and `elenctic ask PATH QUERY` then open the interactive view, the
preferred way to explore an explanation: it folds steps and witnesses and shows the rule a step
cites beside the tree. `elenctic test PATH --format tui` opens it for a check.

- Open and close a step with → and ←. Press `s` to show or hide the rule beside the tree.
- On a step marked `shown above`, press ⏎ to reach its first row.
- Press `+` to go one absence deeper, and `?` to list the keys that apply.
- On `ask`, press ⏎ on an answer set to see `why`.
- A long search shows `searching`. Press Esc to stop it.

Write `--format text` for text, as on a pipe, in CI or to copy a tree. [The
reference](../reference/reference.md#the-interactive-view) lists every key.

## Draw only the atoms a program shows

Add `--shown-only` to `elenctic explain` or `elenctic why`, or press `o` in the interactive view.
The tree then draws only the atoms `#show` selects, and what lies beneath a hidden atom in its
place. `--format json` is unchanged and `--format mermaid` refuses the flag; [the
reference](../reference/reference.md#command-line) lists what it always draws.
[`orders.lp`](../reference/examples.md) shows the tree of an explanation go from five lines to two.

## Read long output

On a terminal, output that fills the terminal goes through `$PAGER`, else `less`. To browse it,
write `--format tui`. To write it all at once, add `--no-pager` or set `PAGER=cat`. A pipe or a file is never paged.
[The reference](../reference/reference.md#the-pager) has the rest.

## Export an explanation as a Mermaid chart

`elenctic explain PATH --format mermaid > explanation.mmd` writes the explanations as a
`flowchart TD`. `elenctic why PATH QUERY --format mermaid` does the same for a warrant.
`test` and `ask` refuse the format. [The reference](../reference/reference.md#the-mermaid-view)
says what each shape means.

## Ask a query and see why

`elenctic ask PATH QUERY` answers `yes`, `no` or `unknown` and names the answer sets that show
it. `elenctic why PATH QUERY` adds the derivation in each. To explain one literal in one answer
set, add `--answer-set K`. To explain every atom the answer set shows, leave out `QUERY`; with
`--answer-set all` that is done in each answer set. A literal that every answer set read fails is
[ruled out](../reference/reference.md#blame-and-correction) once, in place of the explanations.
[The examples](../reference/examples.md) show
`absent.lp` asked and explained.

## Read the optimum from the library

```python
from elenctic import Limits, Program, ground

grounded = ground(Program("{ a; b }. #minimize { 1,a : a; 2,b : b }."))
found = grounded.optimize(limits=Limits(max_seconds=5))
```

`found.evidence` is an `Optimum` (proven) or an `Incumbent` (best found when the search ended
early); it never claims more than the search showed.
