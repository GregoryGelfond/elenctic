# Your first explanation

You will see why a claim fails, read the explanation in the interactive view, and draw it shorter.
Finish [your first contract](first-contract.md) first. Install the interactive view with
`pip install 'elenctic[tui]'`.

Save this as `orders.lp`:

```
% Orders are packed once paid, labelled once packed, and shipped once packed and labelled.
% The labelling rule was loosened to label rush orders straight away, so the unpaid o2 should not ship.
order(o1;o2). paid(o1). rush(o2).
packed(O) :- order(O), paid(O).
labelled(O) :- packed(O).
labelled(O) :- order(O), rush(O).
shipped(O) :- packed(O), labelled(O).
shipped(O) :- labelled(O), rush(O).
#show order/1. #show shipped/1.
% @expect sat
% @query no { shipped(o2) }
```

The contract says `o2` does not ship. Check it:

```
$ elenctic orders.lp
orders.lp — FAIL
  [FAIL] @query no { shipped(o2) } (line 11): no expected, answer is yes

0/1 passed, 1 fail
```

The claim fails: `o2` ships. Ask why:

```
elenctic explain orders.lp
```

On a terminal, `explain` opens the interactive view. The tree starts at the rule instance that
makes `shipped(o2)` hold. Move with ↑ and ↓, open and close steps with → and ←, press `s` to show
the rule as written beside the tree, and press `q` to quit.

To get the same tree as text, add `--format text`:

```
$ elenctic explain orders.lp --format text
orders.lp — FAIL
  [FAIL] @query no { shipped(o2) } (line 11): no expected, answer is yes

evidence: @query no { shipped(o2) }
 --> orders.lp:11:3
  |
  = counterexample: answer set 1 of 1: { order(o1), order(o2), shipped(o1), shipped(o2) }
  |
  shipped(o2) :- labelled(o2), rush(o2).  line 8
  ├── labelled(o2) :- order(o2), rush(o2).  line 6
  │   ├── order(o2)                 fact, line 3
  │   └── rush(o2)                  fact, line 3
  └── rush(o2)                      fact, line 3
  |
  = note: support is sound and of least depth

0/1 passed, 1 fail
```

Line 8 ships `o2` because it is labelled and rush, though it was never packed.

The program shows only `order` and `shipped`, so `labelled` and `rush` clutter the tree. Add
`--shown-only`, or press `o` in the interactive view ([the
reference](../reference/reference.md#command-line) lists what it always draws):

```
$ elenctic explain orders.lp --format text --shown-only
orders.lp — FAIL
  [FAIL] @query no { shipped(o2) } (line 11): no expected, answer is yes

evidence: @query no { shipped(o2) }
 --> orders.lp:11:3
  |
  = counterexample: answer set 1 of 1: { order(o1), order(o2), shipped(o1), shipped(o2) }
  |
  shipped(o2) :- labelled(o2), rush(o2).  line 8
  └── order(o2)                     fact, line 3
  |
  = note: support is sound and of least depth

0/1 passed, 1 fail
```

The tree went from five lines to two. The explanation did not change: `--shown-only` draws it
differently. See [how to draw only the shown atoms](../how-to/guides.md#draw-only-the-atoms-a-program-shows).

Next: the [reference](../reference/reference.md#the-interactive-view) lists every key.
