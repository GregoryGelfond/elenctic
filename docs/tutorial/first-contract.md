# Your first contract

Save this as `drinks.lp`:

```
% @expect sat
% @count 2
% @brave { tea, coffee }
% @cautious { biscuit }
% @query unknown { tea }
{ tea; coffee } = 1.
biscuit.
#show tea/0.
#show coffee/0.
#show biscuit/0.
```

The comment lines are the contract; the rest is an ordinary program.

Check it:

```
elenctic drinks.lp
```

When every claim passes the output is `1/1 passed`. Add `-v` to
see each claim with what was found. Change `@count 2` to `@count 3` and run again: the claim now
fails, and the line says how many distinct answer sets were shown.

Then try the claims about optima and costs in [`examples.md`](../reference/examples.md); each is shown
with the real output of the command that checks it.

Next: see [why a claim fails](first-explanation.md). The [reference](../reference/reference.md) lists every claim.
