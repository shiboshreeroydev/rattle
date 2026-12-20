# turbo/examples — contract-first Rattle starters

Three small `.rt` examples with full contracts on every function:

- `safe-divide.rt` — precondition rules out division by zero.
- `bounded-counter.rt` — increment only below a limit.
- `ai-verified-hello.rt` — smallest honest contract-carrying starter.

## Honest status: UNCOMPILED

These files were **not compiled or proof-checked** in the v5.0.0 run.
The Rattle compiler targets x86-64 Linux and bootstrapping it needs a
big machine (upstream guidance: 12 cores / 32 GiB RAM, hours). Syntax
and types here are illustrative, based on the contract keywords
(`requires` / `ensures`) used across the upstream tree — verify exact
syntax against `rattle/examples/` in the fork and adjust before use.

They do pass this layer's own checks:

```bash
python3 turbo/rattle_turbo.py lint-rt --root turbo/examples
python3 turbo/rattle_turbo.py ai-explain turbo/examples/safe-divide.rt
```

## How to compile (upstream path)

Build the compiler first, following `rattle/README.md#building-from-source`
in the fork root (do not guess the commands; `doctor` and `quickstart`
summarise prerequisites). Once `rattle/build/rattle` exists, compile
examples with the upstream-documented invocation for `.rt` programs,
and treat any contract the prover rejects as a bug in the example —
never weaken the contract just to make it pass.

Author: Shiboshree Roy (@shiboshreeroydev). Apache-2.0, same as upstream.
