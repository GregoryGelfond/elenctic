# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project follows
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- `ask` takes `--assuming` to answer a query under the same assumptions as `why`.

### Changed
- `explain` and `why` now refuse `--shown-only` with `--format json` or `--json`.

### Fixed
- Queries no longer report hidden literals when the program has only term forms of `#show`.
  In that case `Shown.restricted` is false.
- Explanations of `#sum` and `#sum+` no longer fail when the sum exceeds the signed 32-bit range.

## [1.2.0] - 2026-12-14

### Added
- `test`, `explain`, `why` and `ask` show text that fills the terminal through a pager, as git
  does, when stdin and stdout are terminals: `$PAGER`, else `less`, with `LESS=FRX` unless `LESS` is
  set; `PAGER=cat` or empty writes directly. A note on stderr says that `--format tui` browses long
  output better. `--no-pager` writes it all. Pipes, files, `--json` and the other views are as before.
- `explain` and `why` take `--shown-only`: the text and interactive views draw only the atoms the
  answer set shows, those beneath a hidden atom in its place, blame and correction witnesses alike;
  atoms that do not hold, and aggregates, are drawn. `o` toggles it in the interactive view. A view
  only: the explanation and `--json` are unchanged; `--format mermaid` refuses it.
- `why` and `explain` blame the integrity constraints and choice bounds that leave a program, or a
  scenario, no answer set: a `Contradiction` in place of the `Refutation`, naming each ground
  instance (`Blamed`) of a subset-minimal set, shrunk within the search limits. A choice instance
  states its `Bounds` and its candidates, as `needs 1..1, 0 candidates` or `needs ..1, 2 of 3
  candidates hold`; each instance is explained where it fires, without the others blamed.
  `Session.blame`. `why` still exits 2; `test` does not blame. In the text, `--json` and the interactive view.
- A literal no answer set has, but some would without integrity constraints or choice bounds, is
  `RuledOut` by the instances blamed, each explained where it fires: in `why`'s warrant
  (`ruled_out`), in `why --answer-set K` in place of the explanation, in `--answer-set all`
  in place of the explanations when every answer set read fails it, and as the evidence of a
  failed `@brave` claim, or of an optimal claim no answer set meets, in `explain`. Over the optima, one a
  worse answer set has stays `Outranked`; one the rules alone keep out stays explained. A failed
  `@brave` claim is evidenced by the first literal it lacks that is outranked or ruled out.
  `Session.rule_out`. `why` exits 0. In the text, `--json` and the interactive view.
- A `Contradiction`, and a `RuledOut`, carry a `Correction`: the instances to drop together for an
  answer set, from the fewest constraints, then the fewest instances, whatever the program's own
  objective; `optimal` unless the search was cut first, `None` when it found none. Each is a
  `Blamed`, explained where it fires. In the text, `--json` and the interactive view; the text and the interactive view
  do not repeat what the blame showed: a correction of the instances blamed is one line, and
  another instance explained as blamed keeps its line and points there.
- `Session.expand(explanation, handle)` explains the `not` conditions of a step that holds too:
  `not p` as the absence of `p`, `not not p` as its presence, at the same counterexample and depth.
  `Explanation.expanded` and `why(…, expanded=…)` carry the request, the witnesses of a blamed
  instance included (`Session.blame` and `Session.rule_out` take `expanded`); in the `why`
  interactive view, `x` on a step.
  The interactive view's footer fits the terminal's width, keeping `?`, Esc and `q`.
- `why PATH --answer-set K` with no `QUERY` explains the atoms the answer set shows, as `#show`
  selects them; `--answer-set all` explains in every answer set the search reads, a cut search
  exiting 1. `why(program, None, index=…)`, `Index.EVERY`, `Explanations` and
  `Session.counterexamples`. In the text, `--json`, Mermaid and the interactive view alike.
- `why --over optimal` says when the objective is why the optima lack an atom, or hold the atom
  of a `not`: `why LITERAL --answer-set K` shows an `Outranked` result, as `test` does, in place
  of the explanation, over the K-th optimal answer set, unless another optimum gives the literal
  too; `why QUERY` of one literal, or of `not` and a literal, shows its ranking after its
  witnesses. `why(…, index=k)` takes `Not(literal)`, `Outranked` is a result of it, `Outranked.lacking`
  lists the atoms a ranking wants absent, `Warrant.outranked` holds the ranking of a warrant, and
  `Session.outrank` takes `lacking` and `against`. In the text and the interactive view alike, and in `--json`.
- `Sense`, `Outranked.senses` and `Paid.maximized`: which way each priority optimizes, and
  whether a weak constraint was written as a `#maximize`. In `--json` they are `senses` and
  `maximized`; weights and costs there stay clingo's minimized sums.
- `#min` and `#max` body aggregates are explained as `#count` and `#sum` are, no longer
  `not explained`: their value is the least or greatest weight in clingo's order of terms, `#sup`
  and `#inf` when they count nothing, against their guards, with the elements they count and
  those they could. `Extremum` is that reason, its `value` a term; in `--json` its kind is
  `extremum`, its `value` a string. In the text and the interactive view alike.
- An atom no rule instance can derive is no longer a bare leaf: under it, each rule whose head
  matches the atom shows the first literal of its body that never holds, under what every way of
  getting there binds alike (`line 4: no instance, 5 > lim never holds`), and the atoms that
  literal needs are explained in turn, as deep as `--max-depth` allows. `Uninstantiated` is
  that reason; in `--json` its kind is `uninstantiated`. A rule whose head grounding cannot
  match is `not explained`. In the text and the interactive view alike.
- An atom that holds by other rule instances too draws each as a line of its own beneath its
  reasons (`also: p :- b.     line 3`), not expanded, up to five and then `and N more
  alternatives`: each is a derivation that does not rest on the atom, directly or through a loop.
  `Node.alternatives` lists them as the reasons they would be (`Support`, unexpanded); in
  `--json` they are `alternatives`, all of them. In the text and the interactive view alike, which draw one tree.
- `--format mermaid` of `explain` and `why` writes the explanations as a Mermaid `flowchart TD`, a
  node for each atom or rule instance however many reasons it serves, an alternative's arrow
  dotted: one explanation is the chart, several (a warrant's witnesses, the failed claims of
  `explain`) are its subgraphs. A result with none to draw is an empty chart, and its text goes to
  stderr; beside a chart, one line on stderr notices each result left out (`not drawn: …`). `test`
  and `ask` refuse it.

### Changed
- An atom that holds rests on its shallowest derivation, no longer on its first written, and the
  explanation says so: `Minimality.SHORTEST`, noted `support is sound and of least depth` (in
  `--json`, `"shortest"`). An explanation where a rule elenctic does not read could support an atom
  stays `Minimality.NONE`, `support is sound, not minimal`.
- A disjunctive head is no longer explained as a choice: a disjunct that holds is a disjunct, not
  chosen, and one that does not is a disjunct another holds in place of, with how many of its
  disjuncts hold. `Disjunct` is that reason, on either side, marked `fa-code_fork`; in `--json` its
  kind is `"disjunct"`, where it was `"chosen"` or `"not_chosen"`. In the text and the interactive view alike.
- An outranked result shows a priority that only `#maximize` writes as it was written: its costs
  and what each weak constraint adds are gains, in the text and the interactive view alike. A priority that
  `#maximize` shares with `#minimize` or `:~` keeps clingo's sums, and says so.

### Fixed
- Weak constraints that share a priority, weight and terms are one payment, as clingo counts
  them: an outranked result lists the first written once, and none that both sides pay.
- A weak constraint of a negative weight, or a `#maximize`, is no longer written `+-3` or `--3`.
- A program's own `#project` no longer decides which answer sets a claim reads: `@count`,
  `@answer-set` and the consequences are taken over the distinct answer sets `#show` gives.
- An output stream whose encoding cannot hold a character, such as ASCII, writes it escaped
  (`\u2014`) rather than ending in an internal error (3) that hid the verdict.
- An explanation with a step it could not explain no longer notes that its support is sound and
  of least depth.
- A literal after a conditional one in a weak constraint's body is no longer read into that
  conditional literal's condition: an outranked result no longer lists a weak constraint that
  neither answer set pays.
- `why PATH QUERY --spans` shows each rule as written beneath its instance when the program has no
  answer set, as it does otherwise: in the text, and beside the chart with `--format mermaid`.

## [1.1.1] - 2026-12-11

### Added
- `--allow-python` on `test`, `explain`, `why` and `ask`, and `allow_python=True` on `check`,
  `solve`, `ground`, `session`, `evidenced`, `why` and `ask`: a program's `#script (python)`
  blocks run, each grounding's in a fresh namespace of its own, so no file sees another's
  functions and a stateful script starts afresh in every grounding. A script that defines `main`
  is refused; a script that raises is placed at the line that raised, a failing function at its
  `@` call.

### Changed
- A program with a `#script (python)` block is refused at the script, naming `--allow-python`,
  rather than with clingo's `python support not available`; it is refused even when
  `clingo.script.enable_python()` was called, unless `allow_python=True`.

## [1.1.0] - 2026-11-26

### Added
- `elenctic explain PATH…`: `test`, then the evidence for each failed claim: the counterexample,
  and a tree in which each step shows its ground rule instance and line, `file:line` for a rule
  from a file other than the case's. `--spans` adds each rule as written with its substitution;
  `--max-depth N|all` bounds how many absences deep it goes (default 3).
- `elenctic why PATH QUERY`: what warrants the answer `ask` gives a query, in its `--mode`, or one
  binding's, `--binding 'X = a'`, under `--assuming L,…`, of all or `--over optimal` (refused,
  as an optimal claim is, for a program with no objective): the `Warrant` below, headed `why:`
  and the instance, each witness with the tree `explain` draws of what the instance's truth there
  rests on, part by part; `--max-depth` and `--spans` as for `explain`. `--answer-set K`: why
  `QUERY`, a ground literal, holds, or not, in the K-th answer set; the block of `explain`, headed
  `why:` and the atom as it was asked, `not` kept. `--mode` and `--binding` with `--answer-set` are
  refused.
- `elenctic ask PATH QUERY`: a query, written as `@query` writes it, answered over the answer sets,
  with the first answer set taking each value, or a pattern's bindings. A query, in `ask`, `why`
  and `@query`, may put `not` before a literal (true where the literal is absent), may end with a
  full stop after its closing brace, and refuses `;`; a query that starts with `-`, `ask PATH -p(X)`, is not taken for an
  option, nor one that starts with `--` and names none of the command's options, which take no
  abbreviation. `ask --mode default|cautious|brave`: the Gelfond–Kahl three-valued answer, or `yes` /
  `not entailed` (true in every answer set or not, naming for `not entailed` only answer sets
  where it is not true), or `yes` / `none holds` (true in some or none,
  naming only answer sets where it is true); `Answer` gains `NOT_ENTAILED` and `NONE_HOLDS`.
- A query with variables may be a conjunction, `{ p(X), not q(X) }`, each instance answered over
  every answer set: `answers`, `Answers` of `Bound`, and the JSON `answers` kind, which lists
  every binding. `ask` writes the bindings one a line, `= yes: X = a`, after their counts, and
  ends with `= no more bindings`; `unknown` ones only with `--unknown`. `stream` yields them in that order. A brave search cut
  short keeps the `yes` it found, `Answered.cut` saying what cut it, and exits 1.
- `Session.warrant` gives what shows an answer, or a binding's: `Warrant`, its witnesses (one
  answer set where it is true for `yes`; for `unknown`, one where it is not true and one where it
  is not false, which may be one answer set, noted), named by index, the derivation in each, which
  holds its answer set, and, for an answer every answer set must give, the refutation of the program kept
  to the answer sets that would overturn it. `why` and `ask` each exit with their own outcome,
  `WhyExit` or `AskExit`; `repl` stays reserved.
- `--with FILE`, repeatable, for `test`, `explain`, `why` and `ask`: a library, such as a base
  encoding, loaded with every case as clingo loads the files it is given, before the case's own
  text, the last given first. A
  file the case already loads is not loaded again. The root defaults to the directory that holds
  every path and `--with` file, and is refused when that is the file system's root or holds the
  home directory. A `--with` file that cannot be read, lies outside `--root` or carries a contract
  tag is refused, and no case runs. `Program` takes `libraries`, which `check`, `why` and `ask`
  hold by default to the directory that holds the program's file and them; the library reads no
  home directory, so only the file system's root is too wide. A JSON entry lists them as `libraries`.
- `why` and `ask` take `--root DIR` and `--with` as `test` does, and a refused root or `--with`
  file stops them before they run; a `PATH` that is a directory is a usage error.
- Library: `why(program, query, …)`, a `Warrant`, or given an `index`, an atom's `Explanation`,
  and `ask(program, query, …)`; `Session.answer(query, scenario, over=)`, `answered`, `Answered`
  and `Taken`. `Session.counterexample` gives the refutation when
  there is no answer set. `Why` and `Ask` name what `why` and `ask` come to, and `Internal` a
  failure of elenctic's own; a query part `Not(literal)` is its default negation, answered in an
  `AnswerMode`; `Numbered` is an answer set with its index, `TakenAt` an answer one answer set
  alone gives with the first index to give it, and `Unreached` one a cut search did not reach.
  `evidenced(report, program)` gives each failed finding of a report its evidence.
- JSON: `why` and `ask` write their result under their names, `{"schema": 1, "why": …}`; the schema
  gains them, `answered`, `taken`, `answers`, `bound`, `taken_at`, `numbered`, `warrant` and the
  query part `not`, and a run is written as before. A binding names each answer set by its index;
  `answers` lists each answer set named once.
- Library: `session(program, solver)` and `Session`, a `Grounded` with `counterexample(index,
  scenario, over=)`, `explain(literals, counterexample)`, `outrank(literals, scenario)` and
  `evidence(finding)`; `evidenced(report, program)`; the model: `Explanation`, `Counterexample`,
  `Node`, `Handle`, `Rule`, `Minimality`, the `Reason` kinds (`Fact`, `Derived`, `Chosen`,
  `NotChosen`, `Aggregate`, `TheoryAtom`, `Unsupported`, `Blocked`, `NoRule`, `Unexpanded`,
  `Unexplained`), `Outranked`, `Paid` and `Evidence`.
- `Finding.evidence`, `None` unless `explain` found some. In JSON a finding has an `evidence` key
  only then, so a `test` run is written as before; a `Substitution` is written as a string. The
  schema gains the new kinds and nothing else changes.
- Text roles `aside` (italic) and `reference` (dim), and a Nerd Font glyph for each kind of evidence
  line, shown with `--icons`.
- Five examples of evidence: `absent.lp`, `chain.lp`, `laptop.lp`, `late.lp`, `team.lp`.
- The interactive view, `--format tui`, from the optional `tui` extra (Textual 8): what `explain`,
  `why`, `ask` or `test` found as a tree, each row the text view's line in its roles and glyphs,
  with a pane for the selected step's rule as written, or the first one cited below the selected
  row. `+` asks the library for one absence more, ⏎ on a shared step reaches its first row and on an
  answer set `ask` names shows `why`, `test` finds a claim's evidence when it is opened. `explain`,
  `why` and `ask` open it by default when the extra is installed and stdin and stdout are terminals;
  `test` writes text unless asked. It calls the library off its own thread, so the keys answer while
  a search runs; Esc stops it, Ctrl-C quits. `?` lists the keys that apply, and the view's own parts
  take the text view's roles; the selected row is reversed, so each piece keeps its role's colour.
  On a row of how the objective ranks a claim, the pane quotes the weak constraints paid
  differently. A title too long for its bar is cut short, the tally kept whole. After `+` the
  cursor stays on the step it deepened, and on its row as evidence comes in or `f` and `e` change
  the rows around it.
- A `Session` keeps the answer sets it reads of each scenario, in its order, so a counterexample
  keeps its number from call to call: clingo enumerates in another order once it has solved, and
  going deeper (`+`) chose another counterexample than `--max-depth` did. A search that must read on
  numbers only the answer sets it had not read, after them.
- `explain`, `why` and `ask` read only the answer sets they need: a `@cautious`, `@brave` or
  `@expect unsat` counterexample and `why --answer-set K` stop at it, and a one-literal `ask` asks
  apart which answers it is given, then stops once each has been given (`consequences.lp`, with
  2^40 answer sets, takes 0.1 s, not 10). An answer set is named `answer set K`, and `of N` only
  when the search read all N; in JSON its `read` is `null`. `ask` answers a huge program it used to
  end on, and an answer a limit kept it from reaching is `true in an answer set past the 100000
  read: search ended: …` (`unreached` in JSON). A rule's instances are ordered by their values'
  text, each spelled once.
- `--format text|json|tui` on `test`, `explain`, `why` and `ask`, and `--short` for one-line
  diagnostics.

### Changed
- A file loaded from outside the root reads `the program loads …`, not `this case loads …`: `ask`
  and `why` load a program, not a case, and their help says so of `--with` and `--root`.
- A syntax error reads ``expected `)` or `;`, found end of input``, not clingo's `syntax error,
  unexpected EOF, expecting ) or ;`; what an argument or tag lacks at its end is the end of input,
  not the `.` appended to read it.
- A `@query` whose parts `;` separates is refused (`query uses a semicolon`, exit 2): write `,`.
  clingo reads `;` in a body as `,`, where a Prolog reader takes it for `or`.
- A `@query` claim is echoed with its parts as written, `{ q, p(1) }`, as `ask` and `why` echo a
  query; it sorted ground parts.
- JSON lists a set of literals or valuations, a scenario's assumptions too, in their own order,
  `p(2)` before `p(10)`, as the text does; it sorted them by their encoding. The schema is
  unchanged.
- A refutation lists its assumptions in the order the claim writes them, `(not b, c)`; it sorted
  them as text. `Assumption` is ordered by literal, then sign.
- A binding claim's detail writes its rows as the claim does: bare for one variable (`{ 2, 10 }`),
  tuples for several (`{ (b,2), (b,10) }`), each in symbol order, so `2` comes before `10`; it wrote
  every row in parentheses, in text order. Claims, details and JSON share that order, and no
  bindings is written `{ }` (it was `{  }`).
- The glyph, role and wording tables move to one module, `legend` (from `glyphs` and `human`), which
  every view reads.
- Four more modules parse, ground or solve with clingo and import it: `clauses`, `relaxation`,
  `instances` and `session`; `support`, `failures`, `holding` and `written`, which explain, do not.
  `classes`, `patterns`, `relation`, `rows` and `terms` no longer do: they meet clingo's terms
  through `literals`, so fourteen modules import clingo (fifteen in 1.0.0). The clingo contract is
  named for that: only the modules that parse, ground or solve with clingo import it; judging and
  reporting never do.
- The legend words the lines the text view drew itself (headings, notes, the costs of an outranked
  result, the weak constraints it pays), so the interactive view reads the same phrases; the text is
  byte for byte the same.
- Each source is split into lines once, by `spans.split_lines`, however many of its lines are read:
  snippets, tags and the reading of a program's rules for evidence. Reading rules is linear in their
  number; it split the whole text for each rule (`ask` over 20,000 facts: 34.6 s, now 9.3 s).

### Deprecated
- `--format full` and `--format short`, read as `--format text` and `--format text --short` with a
  warning on stderr; 2.0 removes them.

### Fixed
- The README's links and image are absolute, so they work on PyPI, where relative ones break.
- A program with an `#external` stopped a one-literal `ask` or `why`, and a claim assuming an
  external, with an internal error (`KeyError`, exit 3): clingo's core names the externals' values
  too, which are the program's, not assumptions. `assuming { e }` of an external `e` that is false
  admits no answer set, as for any atom no answer set holds.
- A closed stdout, as in `elenctic … | head`, ended the command with an internal error
  (`BrokenPipeError`, exit 3); it ends the process by `SIGPIPE`, quietly, as it ends `ls`.
- Reading a list of literals written on one line took time quadratic in its length: each literal's
  place was found by counting from the start of the line. A query of 4,000 literals took 6 s; it
  takes half a second.
- An atom the grounding names but no answer set can hold, such as `p(2)` in `q(2). p(X) :- p(X),
  not q(X). q(X) :- q(X), not p(X).`, was taken to be assumable: `assuming { p(2) }` admitted
  answer sets without it, so `@expect sat` passed and `@expect unsat` failed, and `ask` gave
  `unknown` for `no` and, bravely, `yes` for `none holds`. Assuming it now admits no answer set.
- A linked program is held by default to the directory its file resolves to, as on the command
  line; `check` refused it for lying outside its link's directory.
- The root holds every file clingo loads. An `#include` is found as clingo finds it: as written,
  from the working directory, then beside the including file, then under `CLINGOPATH`. The check
  looked only beside the file, so a file clingo found from the working directory, inside the root
  or outside it, went unchecked. `#include <…>` names a built-in program, never a file.
- Comments and strings are read as clingo reads them: block comments nest, a `%` inside one
  comments out the rest of its line, `#!` starts a comment, and a string ends on its line. A
  directive in a nested comment is not followed, one with a comment before its file is, and
  non-ASCII after a `"` that opens no string is refused instead of aborting the process.
- An included file that is not UTF-8 is refused (`cannot read`) instead of aborting the process.
  It, and one refused for non-ASCII outside strings, is named as clingo names it, not resolved.
- A theory atom or objective, and a syntax or grounding error in a program given as text under a
  name, is placed in Unicode columns, as every other span is: after a string with non-ASCII text on
  the same line, its column and caret sat one place right for each extra byte.
- A file clingo loads is named as clingo names it, so its spans are in Unicode columns too: one
  included as `./x.lp` or `sub//x.lp`, through a `CLINGOPATH` directory ending in `/`, or by both
  the program and a library sat in bytes.
- A case, `--with` file or included file that is not a regular file is refused (`cannot read`,
  naming it as clingo does) before it is read: a FIFO hung the run, and a directory or a device
  such as `/dev/null` loaded as an empty file.
- An `#include` inside a tag's braces (`@query`, `assuming { … }`) is refused (`FAULT`, 2) where it
  stands, unread: clingo's reader opened the file it named, so a FIFO hung the run and a file
  outside the root was read. `ask` and `why` refuse it the same way in a query, `--binding` or
  `--assuming`.
- A stdout or stderr closed before the command started (`>&-`, `2>&-`) ended it with a traceback
  or a bare exit 1; it writes nothing there, and the command exits with its own status.
- Two SIGINTs sent while clingo grounds end the process, as a second one does (130), once the
  grounding returns: Python handled them as one, so the search was only cut.
- A directory a walk cannot read, the one named or one under it, is refused (`cannot read`,
  `FAULT`, 2); the walk passed over it, so a run whose cases it held all went unchecked passed.
- A file is read with its line endings as clingo reads them, a line ending at a line feed alone:
  a carriage return alone ended a line, so a diagnostic after one sat on the wrong line and column.
  `Program.read` keeps the text's carriage returns; a snippet leaves off the one of a CRLF ending.
- A case whose file begins with a byte order mark is refused for it (`FAULT`, 2) when a directory
  is walked, as when it is named: the mark hid its first tag, so a walk passed over it, unchecked,
  and a named one with tags on later lines was refused for a missing `@expect`.
- A division by zero, or of the least integer by -1, in a query tag, a query, `--binding`,
  `--assuming` or `Literal.parse` is refused, as arithmetic with no value, as `1/0` already was:
  clingo's term reader trapped on it, ending the process with no message. In a program it is
  clingo's to ground.
- A NUL in a program file is worded as any unexpected character (``unexpected `\x00` ``); clingo's
  message ended at it, `lexer error, unexpected`. A NUL in a tag, or in a program given as text,
  is refused where it stands: clingo was given the text up to it alone.
- `Program.read` of a file that is not a regular file raises `IrregularFileError`, an `OSError`
  now exported, with its `errno` and `filename`; of a directory, one that is also an
  `IsADirectoryError`, as 1.0.0 raised. A FIFO, a socket or a device such as `/dev/null`, which
  1.0.0 read, is refused as the command line refuses it: clingo would wait on it or read nothing.
- The build requires hatchling 1.27 or later, the first to write the `License-Expression` that
  `elenctic --version` reads; an older one built a package whose `--version` failed. The conda
  recipe asks for it too, and tests `elenctic --version`.
- The code of a `#script`, up to its `#end`, is passed over as clingo's lexer passes over it: a
  non-ASCII character there was refused as one in code, a program clingo reads; a `;` or an
  `#include` there is not taken for one in code.
- The `Containerfile` gives its build the `LICENSE` the package metadata names.
- A fault in an argument that begins with a line break is placed on the line it stands on, not
  on the first.
- A lone surrogate in an argument, in a string too, is refused as text UTF-8 cannot encode
  instead of raising; only one Python keeps for a byte of `0x80` to `0xFF` is named as that byte.

## [1.0.0] - 2026-11-06

### Added
- `--root DIR`: one root for every path and `#include` of a run, so a subtree whose cases include
  files from a sibling directory can be tested on its own.
- `Containerfile`: a local multi-stage recipe for the CLI (uv sync from the lockfile with the
  theory extra). Build it yourself; there is no published image and no CI image build.
- Pixi environments `py314` and `py315` for the test suite under those Pythons (`pixi run -e py314 test`).
- JSON Schema for the `--json` document: `docs/reference/output-v1.schema.json`, generated from the
  result types `encode` walks (`elenctic.json_view.schema_document`); regenerate with
  `scripts/write_output_schema.py`. A test fails if the committed file is stale.
- `python -m elenctic` runs the same CLI as the `elenctic` console script (`src/elenctic/__main__.py`).
- Import contracts (import-linter, in `pyproject.toml`): the layering, clingo reached only by the fifteen
  modules that read and run programs, clingcon only by `theory`, and `spans` free of both. They run
  in `pixi run check` and in CI.
- Library: `Program`, `ground`, `solve` with `Limits` and a cancelable `Interrupt`; results as
  `Consistent | Inconsistent | Inconclusive` over `AnswerSets` or `Consequences`.
- Query kernel in the public API: `Literal`, `Pattern`, `Query` (`Literal | Pattern | All | Any`), `Answer`,
  `answer`, `bindings`, over a `WorldView` that only an exhausted search yields.
- A row for every name of `elenctic.__all__` in `docs/reference/reference.md`, checked by a test.
- `mgu(first, second)` and `Unifier`: the most general unifier of two patterns, renamed apart, and
  the pattern both become. Public for answering queries and for the interactive session to come.
- `unify(first, second)`: the same unifier for two patterns that share their variables by name, as a
  `Substitution`. It is what query answering calls; against a ground pattern it agrees with `mgu`.
- Contracts read from comments with source spans: `@expect`, `@count`, `@answer-set`, `@cautious`,
  `@brave`, `@query` with optional `= { bindings }`, and an `assuming { … }` form on any claim.
- `check` with the verdicts `pass`, `fail` and `undecided`.
- Command line with `--json`, `--verbose`, `--max-seconds` and `--max-answer-sets`; exit codes `CLAIMS_HOLD` (0), `CLAIM_UNMET` (1) and
  `FAULT` (2), and `INTERNAL_ERROR` (3) for a failure of elenctic itself, reported as one line on
  stderr. They are the members of `elenctic.report.Exit`, an `IntEnum`, the outcome of `test`; `version` has its
  own, `elenctic.about.VersionExit` (`REPORTED` 0, `INTERNAL_ERROR` 3), so no member is shared.
- Native cautious and brave consequences (`Grounded.consequences`), used by `check` when a search
  holds only such claims.
- Minimal unsatisfiable cores over assumptions: `Refutation` is `These | NotThese | NoAssumptions`.
- Optimization: `Grounded.optimize` returns `Optimum` or `Incumbent`; claims `@answer-set optimal`,
  `@cautious optimal`, `@brave optimal`, `@optimal { L }`, `@count optimal n` and `@cost { … }`.
- `@query optimal …`: the same three-valued query path over Opt(P); unqualified `@query` still reads
  AS(P).
- Preconditions that make a misreadable contract an error: theory atoms, an objective that grounds
  away, a nested `@count optimal`.
- `Report.lints`: notes when a query reads a literal the program can derive and does not `#show`.
- Subcommands: `elenctic test` (the default) and the reserved `repl`, `why`, `ask`, `explain`.
- `elenctic version`, `--version` and `-V`: one text with the version, the license, the holder and the
  versions of clingo and clingcon that are loaded. `--version` and `-V` are options of `elenctic`
  itself: valid before the command and winning over the rest of the line, not taken by a command.
- Every type that a public signature names is exported, so a signature can be read and a value built
  from `elenctic` alone: the readings `Satisfiable`, `Census`, `Witness`, `Entails`, `Asks`, `Binds`
  and their union `Reading`, the query parts `All` and `Any`, `Shown`, `Found` and `Cut`. A test walks
  the signatures of `__all__` and fails on a type left out. `elenctic.Any` is the disjunction of
  queries, not `typing.Any`.
- Examples with real output in `docs/reference/examples.md`, checked by a test.
- Packaging for uv, pixi and conda-forge (`recipe/recipe.yaml`).
- clingcon: `% @elenctic solver clingcon` in a contract, claims `@assign [optimal] { x=1, … }` and
  `@answer-set … where { x=1, … }`, the library types `Solver`, `Assignment`, `Valuation` and
  `AnswerSet.assignment`. An answer under clingcon is a shown set with its assignment, and `@count`
  counts those. Optional: `elenctic[theory]`, or the pixi `theory` environment; a contract that
  declares clingcon without it is an error (`FAULT`, 2).

- `--color auto|always|never` (default `auto`) and `--icons[=WHEN]` (Nerd Font glyphs, off unless asked),
  each decided per stream, and valid before the command as well as after it. `auto` follows
  `NO_COLOR`, `TERM=dumb`, then whether the stream is a terminal, so a redirected stream stays plain; only `--color always` colors it. `CLICOLOR_FORCE`,
  `CLICOLOR` and `FORCE_COLOR` are not read. This governs elenctic's own report and diagnostics;
  the help and usage messages are colored as Python's `argparse` does by default. See the output
  section of the reference.

### Fixed
- Docs: JSON `exit_code` includes 3; guides state `world_view` on a truncation; `@expect`-only searches stop once satisfiability is decided.
- Guides: an interrupted `check` yields undecided findings; `solve` yields `Inconclusive`.
- An `#include` that resolves outside the root is refused before the case is run; the diagnostic names the escaping path and never its contents.
- Non-ASCII outside strings and comments is refused with a located diagnostic before clingo sees
  it (program text, `#include`d files, and tag payloads), so a bad character never aborts the
  process; `--json` still emits a document.
- Binding sets keep tuple structure: `{ (1,2) }` for one variable is one binding, and `{ ((1,2),3) }` for two is accepted; a bare `{ a, 1 }` for arity 2 is refused.
- A named `.lp` with no contract tag is a fault (exit 2), not a silent `0/0 passed`; a UTF-8 BOM is refused with a located diagnostic; a walked library whose `@tag` looks misspelled is a note.
- Search groups that read only shown identities project onto `#show`, so `@count` and `@answer-set` no longer enumerate hidden variation; optimal groups prove the cost first, then enumerate at that bound; witness-only groups stop once every claim is decided.


- Undecided truncated claims carry an `Ended` detail in JSON; `world_view` and `optimal_view` range over full answer sets by default; the hidden-read lint covers a query's contrary; `bindings` takes a single `Pattern`.

- JSON entries carry `verdict` and `solver`, omit program `text`; diagnostic `label`/`children` are optional in the schema; `$id` points at the raw file under `docs/reference/`; the schema ships in the wheel.

- An unexpected failure while checking one source is recorded for that source and the rest of the corpus still runs; the run exits 3.

- Satisfiability-only groups keep no answer-set symbols; signatures come from clingo; atom→literal is looked up on demand.

- A refutation core shows `not L` for an assumption that does not hold.
- A one-element tuple keeps its trailing comma when rendered.
- A query that is empty or uses `not` is refused as such; a variable query's help cites the user's pattern.
- `@count optimal 0` under `@expect sat` names `optimal` in the contradiction.
- Empty braces render as `{ }`; `@count` accepts only ASCII digits.
- At most one `@count` per scenario and range.
- `@expect` alone is admitted over a theory objective.

- A second SIGINT restores the default handler so the process can exit 130.

### Changed
- The include refusal says `outside the root DIR` and has a help line.
- An unknown `@model` is told the tag is spelled `@answer-set`; a walked library or a named file
  whose tags are not tags says so (`@model` is not a tag) with the same help as an unknown tag.
- A missing clingcon's help no longer names a pixi environment.
- Consistency across docs, help and internals: truncation prose; reserved-command helps as imperatives; `--help` says "answer set programs"; `(default: …)` in the reference; "source" for a checked unit; stderr prefix rule; `render_run`, `holds_flag`, `Classes.merge`; CLI writes with `write` only; American-spelling and reading-name notes in the README; mechanical checks in `tests/test_consistency.py`.
- Diagnostics follow the rustc model by default (`--format full`): `error: message`, ` --> path:line:col`, a source snippet with carets and a primary label, then `= note:` / `= help:` lines. `--format short` keeps today's one-line gcc form; `--json` is an alias of `--format json`. Messages are lowercase with no trailing period; fix-it wording stands only on `help`. Clingo's byte columns are converted to Unicode scalar columns so carets land. The JSON schema keeps `SCHEMA = 1` and adds optional `label`, `children`, and `code` on `diagnostic` (no codes in 1.0).
- CI cancels superseded pull-request runs (`concurrency` with `cancel-in-progress` on pull requests only).
- `uv.lock` pins clingo 5.8.3 and clingcon 5.2.2 so Python 3.15 installs from wheels.
- The bindings of a query pattern are its most general unifiers with the cautious consequences of
  the full answer sets: yes where it unifies with one, no where its contrary does. The brave
  consequences give only the unknown instances (entertained, neither yes nor no). A ground literal
  is yes when cautious and no when its contrary is. A conjunction or disjunction is still answered
  over each answer set. The answers are unchanged; how they are found is not.
- Limits are named for what they bound: `--max-seconds` (was `--budget`) and `--max-answer-sets` (was
  `--models`), `Limits.max_seconds` and `Limits.max_answer_sets`, `DEFAULT_MAX_SECONDS` and
  `DEFAULT_MAX_ANSWER_SETS`, and the truncations `MAX_SECONDS` and `MAX_ANSWER_SETS`. `UNLIMITED` is gone: use `Limits()`.
- One answer set is an answer set everywhere: the tag `@answer-set` (was `@model`), the types `AnswerSet` (was
  `Model`) and `AnswerSets` (was `Models`), `Atoms` (was `AnswerSet`), `Optimum.answer_sets`,
  `Incumbent.answer_set`, `Seen.answer_set` and `search.answer_sets()`, and the same keys in the JSON.
  The old names are gone.
- Every enum value in the JSON is snake_case, and each is its member's name in lower case, so the
  truncations are `max_answer_sets`, `max_seconds` and `interrupted`; the command-line flags keep their
  hyphens.
- The `kind` of every JSON object is its type's name in snake case (`report`, `entails`, `answer_set`), derived in
  one place, `json_view.kind_of`.
- A search cut short is worded for people by the text view: `search ended: answer-set limit reached
  (--max-answer-sets)`, `time limit reached (--max-seconds)` or `interrupted`, where the text said
  `max_answer_sets`. A finding's `detail` is text or `Ended` (the `Truncation`, and whether an optimum went
  unproven), which is an object in the JSON; `Detail` and `Ended` are exported. The option names come from
  `determination.option`, which the command line uses too.

- Diagnostics for a source that could not be checked go to stderr, with the reserved-command note
  and the internal-error line; verdicts and the summary stay on stdout. `--json` is all on stdout.
- The terminal text is `elenctic.human`, the JSON is `elenctic.json_view` (`encode`, moved from
  `elenctic.report`, which holds the run's values); escape sequences are written by `elenctic.paint`
  alone.
- `pixi run -e theory check` is the one documented gate; `check.sh` only runs it. `uv.lock` is tracked.
  The CI uv job is a secondary install check (`uv sync --locked`, then the tests).
- `--max-seconds` and `--max-answer-sets` take a positive number or the word `all` (no limit); `--max-answer-sets` defaults to
  100,000 (`DEFAULT_MAX_ANSWER_SETS`), so a search that would read more is `undecided`; `--max-answer-sets all` lifts
  it. The library default stays `Limit.UNBOUNDED`. `0` and negative values are a usage error: `--max-seconds 0` used to mean no limit and `--max-answer-sets 0`
  an immediate cut. `Limits.max_seconds` and `Limits.max_answer_sets` are a number or `Limit.UNBOUNDED`, replacing
  `None`.
- A refutation by assumptions whose core may not be minimal (the search was cut short) now says so.
- `@cost` over `#maximize` is accepted: costs are clingo's minimized sums, so a maximized level is
  negated.
- A query that reads a literal the program can derive and does not `#show` is noted (a lint on the
  report), not refused; the note does not change the exit. The old refusal of such queries, and the
  refusal of a `no`/`unknown` query whose contrary was derivable and unshown, are gone: full
  answer-set evaluation makes both gates redundant for correctness. A later `--strict` may promote
  the notes to faults; that flag is not built yet.
- A theory atom with no `#theory` declaration is reported with elenctic's own message and location
  rather than clingo's.
- The theory-atom error points at the first theory atom, not at line 1.

### Removed
- `Pattern.match`, `Pattern.bindings_in` and the module `elenctic.matching`, a one-sided matcher of a
  pattern against ground symbols. Query answering unifies instead (`unify`, the algorithm of `mgu`);
  there is one mechanism for "does this pattern have this instance".

### Fixed
- Reference: `elenctic version` exits `REPORTED` (0), not `CLAIMS_HOLD`.
- A binding query with an anonymous variable, `@query yes { p(_, X) } = { … }`, is refused where it
  is read (`FAULT`, 2: "an anonymous variable has no binding to state: name it") instead of
  failing inside elenctic (`INTERNAL_ERROR`, 3); `bindings` raises `ValueError` for it. An instance
  of such a pattern is not ground, so it has no answer to give.
- Documented that an objective only ranks answer sets and never removes any: unqualified claims and
  every `@query` read all answer sets, and only `optimal` claims and `@cost` read the optimal ones
  (`docs/explanation/semantics.md`, which the reference and the guides point to). The behavior is unchanged.
- Queries evaluate over the full answer sets, not the shown projection: `-b. #show b/0.` with
  `@query yes { -b }` is yes, and `-p. #show p/0.` with `@query yes { p }` reports no (not unknown).
- An empty `no` binding is no longer a vacuous pass when a contrary holds:
  `-p(1). #show p/1.` with `@query no { p(X) } = { }` fails; the no-set is `{1}`.
- A variable `#show X : q(X).` no longer makes every predicate "shown" for coverage checks, and a
  conditional `#show p : r.` no longer counts as unconditionally showing `p`.
- `Program.read` accepts any path-like (`str | PathLike`).
- A search is about 2.3 times faster: an answer set is read into literals only once it is kept, and each
  clingo symbol is converted once.
- Native `@cautious`/`@brave` under a limit on answer sets are decided from the solver, not the cut search.
- A minimal core is tested on a non-trivial case and under a time limit (`minimal=False`).
- A native `@cautious`/`@brave` claim is judged only from a search that ran to its end; if the search
  was cut by a limit on seconds or answer sets, or by an interrupt, it is undecided, where it was reported as a pass or a
  fail on the partial set.
- A term nested thousands deep in a theory atom, an objective or a `#show` is checked or refused
  instead of raising `RecursionError`.
- Program text in the terminal report is shown with control characters escaped, so a program cannot
  write terminal control sequences; JSON is unchanged.
- A file that is not UTF-8 is a refusal of the request (`FAULT`, 2), not a traceback.
- `pixi run check` prints the number of tests: pytest was given `-q` twice.

[1.2.0]: https://github.com/GregoryGelfond/elenctic/releases/tag/v1.2.0
[1.1.1]: https://github.com/GregoryGelfond/elenctic/releases/tag/v1.1.1
[1.1.0]: https://github.com/GregoryGelfond/elenctic/releases/tag/v1.1.0
[1.0.0]: https://github.com/GregoryGelfond/elenctic/releases/tag/v1.0.0
