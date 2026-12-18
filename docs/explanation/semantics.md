# Semantics

**Answers are three-valued per answer set.** Over a set of answer sets, a ground query
(a literal, a conjunction, or the library's disjunction, `Any`) is `yes` if true in every one, `no` if false in every
one, and `unknown` otherwise. A literal absent from an answer set is unknown there unless its
contrary is present (Gelfond and Kahl, Definition 2.2.2, with the errata that this rule holds for
every ground query). A query may put `not` before a literal: `not l` is true in an answer set
without `l` and false in one with it, as in a rule body, so it is never unknown there, and `not l`
is `yes` for an `l` nothing derives, though `l` is `unknown`.

**`ask` answers in one of three modes, from the same truths.** `--mode default` is the rule above.
`cautious` is `yes` if the query is true in every answer set and `not entailed` otherwise; `brave`
is `yes` if it is true in some answer set and `none holds` otherwise. So `default` and `cautious`
agree on `yes`, and a `default` `no` is a `brave` `none holds`. `@query` answers by default.
A `brave` `yes` stays true whatever answer sets follow, so a search cut short still gives the `yes`
it found. A query of one literal, or of `not` and one, is answered from the truths some answer set
gives it, each asked of the program apart, so it needs no answer set read past those that show its
answer; any other query's other answers need every answer set.

**Queries range over the full answer sets.** `@query` reads every atom of each answer set, not
only those `#show` selects. `#show` still governs what `@answer-set`, `@count`, `@cautious` and
`@brave` report, and those claims (when they need no full answer set) enumerate under projection onto `#show`. When a query reads a literal (or its contrary) the program can derive and does not `#show`,
the run records a note (a lint) on that claim; the note does not change the verdict or the exit.

**A query with variables has bindings, found by unification.** Its candidates are the instances of
its positive parts that some answer set entertains: each part is unified with the brave
consequences (∪ AS(P), over the full answer sets), and with their contraries by default, and the
parts' unifiers are joined on their shared variables. Each candidate is ground and answered as a
ground query over every answer set, in the mode asked, so a binding is `yes`, `no` or `unknown` by
the rule above. The other instances, infinitely many, are not listed: each has a positive part no
answer set entertains, so none is `yes`, though one can be `no` in every answer set, as
`{ p(a), q(a) }` is where `-p(a)` holds; bindings stated as `no` are among the candidates. A variable
only under `not`, as in `{ p(X), not q(X, Y) }`, has no candidates and is refused, as is an
anonymous variable, `_`, and the library's disjunction with variables. A binding claim
`@query A { p(X), not q(X) } = { … }` holds when the bindings with answer `A` equal the stated set;
no other relation (subset, superset) is offered.

**A search ends in one of three ways.** The answer sets were exhausted, the search was truncated
(by `max-answer-sets`, `max-seconds` or interrupt), or the program has none. Only an exhausted search yields a world
view, and only a world view answers `@query`; a truncated search leaves such claims `undecided`.

**Existential claims** (`@answer-set`, `@brave`) pass when a witness is seen and fail only when the
search was exhausted without one. **Universal claims** (`@cautious`) fail when a counter-example is
seen and pass only when exhausted. `@count n` fails once more than `n` distinct shown sets are
seen.

**A verdict does not depend on enumeration order.** A decided verdict is a function of the set of
answer sets, and counts are of distinct shown sets. Order can change only whether a truncated search
decides.

**Claims sharing assumptions share a search.** A contract of only `@expect` claims stops once
satisfiability is decided (one answer set, or none).

**An objective ranks answer sets; it never removes any.** AS(P) is every answer set of the program,
whatever it says in `#minimize`, `#maximize` or `:~`. Opt(P) is the subset of AS(P) that no other
answer set beats, so Opt(P) ⊆ AS(P). The unqualified claims (`@answer-set`, `@count`, `@assign`,
`@cautious`, `@brave`) and unqualified `@query` read AS(P), with or without an objective in the
program. Only the claims that say `optimal` (including `@query optimal`), and `@cost`, read Opt(P).
A `#maximize` level is negated in `@cost` (clingo's minimized sums); see the reference.
A consequence carries which set it ranges over, so `⋂ Opt(P)` is never read as `⋂ AS(P)`.

**An optimum is proven or it is an incumbent.** A truncated search can have found a good answer set but
not shown it is best. `@cost` and the `optimal` claims are `undecided` then, never `pass`.

**Consequences are atoms.** `@cautious` and `@brave` range over shown atoms; under clingcon an
assignment is never reported as a consequence.

**Programs are not isolated.** An untrusted program can exhaust memory; elenctic limits time and
answer sets, not memory. Non-ASCII outside strings and comments is refused with a diagnostic
before clingo sees it, so a bad character never aborts the process.

**A contract that would be misread is an error, not a verdict.** See the preconditions in the
reference.

**Evidence is a counterexample, explained.** `explain` re-runs a failed claim's search in a session
of its own and picks the answer set it fails in: for `@cautious`, the first without a literal; for
`@brave`, the first, and the literals the solver's brave consequences lack, unless the first of
them that the constraints rule out (over the optima, or that the objective outranks) is the
evidence instead, each weighed on its own; for `@query yes`, the
first where the query is false, else the first where it is unknown, and the reverse for `@query no`.
Its roots are the literals that make it fail there: those absent, or the contrary that holds. A
failed `@expect sat` has its refutation as evidence, with the constraints to blame for it when some are, and a failed `@expect unsat` its first answer
set, with nothing to explain. For `@cautious`, `@brave` and `@expect unsat` the search stops at that
answer set, so its name gives no count: `answer set 1`, not `answer set 1 of 7`. Claims about counts, witnesses, assignments, costs and bindings have no evidence, and
neither has an undecided claim. `test` computes none, so it is as fast as it was.

**`ask` answers as `@query` does; `why` warrants that answer, or explains an answer set it is asked
for.** `ask` keeps the three values: an atom in no answer set and whose contrary is in none is
`unknown`, never `no`. Beside the answer it names, for each value the query takes in one answer set
alone, the first answer set taking it; that answer set depends on enumeration order, the answer does
not. `why` of a query shows that answer by those answer sets, each with the derivation of the query's
truth there, and an answer every answer set must give also by a refutation: no answer set of the program would overturn it, which no order changes.
`why --answer-set K` picks the K-th answer set the search reads, of AS(P) or of Opt(P), and
explains its atom by the two rules below: present, or absent by default negation, whether or not
its contrary holds. Which answer set is K-th depends on enumeration order too.

**Presence is well-founded support of least depth.** An atom that holds gets one ground
rule instance whose body holds, each of whose positive atoms got its own before it, so the support
has no cycle. The depth of a derivation is its longest chain of positive body atoms, a fact's
being 0 (the atoms an aggregate counts are positive body atoms); the instance is one whose
derivation is the shallowest of all, the first written among those as shallow, so every atom's
derivation in the tree is of least depth (`Minimality.SHORTEST`). Its size is not minimized:
another derivation may use fewer instances. If a rule elenctic does not read could support an atom
that holds, the depth is not proved least, and the explanation promises only soundness
(`Minimality.NONE`). The other instances of the atom whose bodies hold, and whose derivations do
not rest on the atom itself, are its alternatives, drawn as lines of their own beneath its reasons, each as the support it
would be and not expanded; an
instance that needs the atom, directly or through a loop, is none. Negative literals and comparisons are listed as the instance's conditions, not
explained. An aggregate is evaluated as clingo evaluates it, over the distinct tuples of the
elements whose condition holds: `#count` counts them, `#sum` and `#sum+` add the integer weights
(`#sum+` the positive), and `#min` and `#max` take the least or greatest first term in clingo's
order of terms (`#inf`, integers, then the other terms, `#sup`), `#sup` and `#inf` when none
holds. If a sum falls outside the signed 32-bit range, a comparison uses the nearer limit.
When the sum binds a variable, the explanation gives the ground value assigned to it.
If one guard binds a variable and the other compares the sum, the explanation gives the
comparison value and names the assignment in the guard text.
holds. `max_depth` bounds absences only;
a support is shown in full.

**Absence is complete over the candidates.** The candidates for an atom are the ground instances of
a positive relaxation of the program, which drops negative literals, theory atoms and constraints
and grounds what is left; every instance whose body could hold in some answer set is one, and an
atom with none has no rule instance that can derive it. For such an atom, each rule whose head
matches it is grounded again, prefix by prefix of its body, with its head matched to the atom and
among the atoms the relaxation holds, and shown with the first literal no binding gets past; the
atoms that literal needs are explained in turn. Each candidate is shown with the first
literal of its body, in the order written, that fails, as a choice not made, or as a disjunct
another disjunct of the same head holds in place of. An absence can lead
back to itself, which is an unfounded loop; each node appears once and is pointed back to. The
explanation goes as many absences deep as `max_depth` allows and is `complete` only if no branch
stopped there.

**An outranked result is three solver calls.** For an optimal claim whose literals some answer set
holds, the evidence compares the optimum with the best answer set under the literals, priority by
priority, and names the weak-constraint instances each pays and the other does not. When no answer
set holds the literals, or the best that does is optimal too, the evidence is the absence of the
literals from the optimum. `why --over optimal` makes the same comparison for an atom, or for the
negation of one that every optimum holds, and the optimum it explains is the one it was asked in.

**Every view renders one representation.** The text, JSON, Mermaid and interactive views show the
same model, and each mark, style, word and order comes from one legend; a view decides only where
things go. So they list an answer set in one order, and a finding and its evidence word a refutation
alike. A difference between two views is a fault in a view, not in what was found.

**A view filter changes what is drawn, not what was found.** `--shown-only` leaves out the atoms
`#show` does not select and draws what lies beneath them in their place, so a tree that runs
through helper predicates reads in the vocabulary the program shows. The explanation and its
JSON are the same with it and without it. An atom that does not hold is drawn whether it is shown
or not, and so are a root and an aggregate. Mermaid refuses the filter, as it draws every atom.

**The interactive view is the preferred reader of a tree.** A run can write several trees, one for
each failed claim or witness, and one tree can run past the screen. The interactive view folds
the steps, shows the rule a step cites beside the tree, and keeps the cursor where it was as
evidence comes in. Text is for pipes, CI logs, and copying a tree into a report. `test` writes
text unless asked.

**A program with no answer set is explained by its constraints.** Blame names the ground
instances of integrity constraints and choice bounds that together leave no answer set, within the
limits the [reference](../reference/reference.md#blame-and-correction) states. The set
is minimal unless the search was cut before it could drop each instance in turn, and the text says
so. A literal that no answer set has, though some would without constraints, is ruled out by
instances found the same way. Each instance is explained where it fires, in an answer set without
the instances blamed. A correction names the instances to drop together for an answer set, from
the fewest constraints, then the fewest instances, whatever the program optimizes.

**The session does not change what it explains.** It adds rules that record the weak-constraint
instances each answer set pays and the truth of each theory atom of a body, under names the program
does not use; they derive no atom of the program and add no answer set.
