# AI-Agent Guide — writing verified Rattle with Rattle Turbo

For Claude and other AI agents (and beginners) working in this fork.
Goal: make Rattle the easiest *verified* language for an AI agent to
write correctly — by making contracts the default, not an afterthought.
Ambition is stated as a goal; nothing here claims it is achieved, and
no tool in this layer proves anything. Only the upstream
compiler/prover proves.

Author: Shiboshree Roy (@shiboshreeroydev, Qodora).

## The workflow (in order)

```bash
python3 turbo/rattle_turbo.py explain            # 1. map the repo first
python3 turbo/rattle_turbo.py ai-explain FILE.rt # 2. understand the file
python3 turbo/rattle_turbo.py ai-scaffold --name my_fn \
    --description "what it must guarantee" \
    --params "a: i64, b: i64" --returns i64 --out my_fn.rt
python3 turbo/rattle_turbo.py ai-contracts       # 3. find missing contracts
python3 turbo/rattle_turbo.py lint-rt            # 4. lint before claiming done
python3 turbo/rattle_turbo.py plan               # 5. minimal build/test steps
python3 turbo/rattle_turbo.py fingerprint        # 6. tree state, cached
python3 turbo/rattle_turbo.py pr-ready           # 7. additive-only proof
```

All AI-layer commands are template/heuristic based, offline, and
deterministic. No LLM is involved inside the tool; the intelligence
is yours, the discipline is the tool's.

## Prompt templates

Scaffold-first prompt (for any coding agent):

> Before writing Rattle code, run `explain` and `ai-explain` on the
> target file. Generate new functions with `ai-scaffold`, then replace
> every TODO contract with a real, checkable guarantee. Run
> `ai-contracts` and `lint-rt`; do not report done while either has
> findings. Never weaken a contract to make a proof pass. State
> plainly what was compiled/proved and what was not.

Contract-review prompt:

> For each function, state its requires/ensures in plain language.
> Flag any contract that is `true` where a stronger, true guarantee
> exists. Flag any precondition a caller cannot realistically prove.

## Do / Don't

Do:
- Read `AGENTS.md` / `CLAUDE.md` and the matching `skills/` SKILL.md
  before writing Rattle/AnTT code (upstream rule).
- Give every function a contract; prefer the strongest true one.
- Add boundary test stubs (normal, boundary, rejected-by-requires).
- Report exact evidence: test counts, lint findings, CI status.
- Keep changes additive; run `pr-ready` before proposing anything.

Don't:
- Never weaken, delete, or `requires true`-wash a contract to pass.
- Never claim "proved", "verified", or "compiled" without running
  the actual compiler/prover and showing its output.
- Never edit `antt/`, `rattle/`, `x86-model/`, `skills/` in this
  fork; core changes come from upstream.
- Never invent syntax, stdlib functions, or benchmark numbers.
  Check `rattle/examples/`; label anything uncompiled as uncompiled.
- Never paste secrets into code; `security-scan` must stay clean.

## What "good" looks like

A finished AI-written change in this repo has: contracts on every
function (`ai-contracts` = 0 missing), `lint-rt` clean, Turbo tests
green, `pr-ready` with no FAIL, and a summary that separates what was
measured from what is still unproven. That is the bar this layer
exists to make easy to hit.
