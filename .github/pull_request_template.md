<!-- Rattle Turbo layer PR template. Upstream core changes must come
     from anthropics/rattle; this fork's layer is additive-only. -->

## Summary

What does this PR change, and why?

## Additive-only check

- [ ] No file under `antt/`, `rattle/`, `x86-model/`, or `skills/` is
      added, modified, deleted, or renamed.
- [ ] Upstream root files (`AGENTS.md`, `CLAUDE.md`, `LICENSE`,
      `NOTICE`, `README.md`) are untouched.
- [ ] `python3 turbo/rattle_turbo.py pr-ready` shows no FAIL
      (paste the verdict line).

## Test evidence

- [ ] `python3 -m unittest discover -s turbo/tests -v` — result:
- [ ] `python3 turbo/rattle_turbo.py selftest` — result:
- [ ] `python3 turbo/rattle_turbo.py security-scan` — 0 findings
- [ ] CI (Rattle Turbo CI) is green.

## Honest limits

Anything uncompiled, heuristic, or unmeasured in this PR? State it
plainly. No compiler-speed or proof claims without a built compiler
and measured evidence.
