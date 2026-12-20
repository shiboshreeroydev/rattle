# Contributing to Rattle Turbo (the additive layer)

Rattle Turbo is the zero-dependency developer-workflow + AI-agent layer
in `turbo/` inside the fork **shiboshreeroydev/rattle** of
[anthropics/rattle](https://github.com/anthropics/rattle), by
Shiboshree Roy (@shiboshreeroydev). Upstream Rattle is a research
preview, not security audited; that framing applies here unchanged.

## The one hard rule: additive only

Never add, modify, delete, or rename anything under `antt/`,
`rattle/`, `x86-model/`, `skills/`, or the upstream root files
(`AGENTS.md`, `CLAUDE.md`, `LICENSE`, `NOTICE`, `README.md`).
Verified core changes must come from upstream. `pr-ready` enforces
this against the pinned commit and FAILs on any violation.

## Ground rules

- Python 3.10+ standard library only. No new dependencies, ever.
- Every command: `--json` where it reports data, honest PASS/WARN/FAIL
  (never a fake PASS when something is unprovable offline), bounded
  scans, file:line findings without secret values.
- Heuristics are labelled heuristics. Nothing claims a proof, a
  compiler build, or a speed number it did not measure.
- AI-layer commands are template/heuristic based and offline. No LLM
  claims. Never weaken a contract to make anything pass.

## Develop and test

```bash
python3 -m unittest discover -s turbo/tests -v   # full suite
python3 turbo/rattle_turbo.py selftest           # smoke, temp fixture
python3 turbo/rattle_turbo.py security-scan      # must stay 0 findings
python3 turbo/rattle_turbo.py pr-ready           # must show no FAIL
python3 turbo/rattle_turbo.py lint-rt --root turbo/examples
```

New commands need: implementation + parser entry + tests (fixture
based, no compiler build) + a row in `TURBO.md` + a CI smoke step if
cheap. Bump the version consistently (code, `turbo/__init__.py`,
`turbo/upstream.lock.json`, docs, Windows bat) and add a
`CHANGELOG-TURBO.md` entry.

## Pull requests

Use the PR template. Paste real test evidence. Small, single-purpose
PRs merge easier than big ones — see `turbo/docs/UPSTREAM-PR.md` for
how this layer itself is proposed upstream in split pieces.
