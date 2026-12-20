# Roadmap — Rattle Turbo layer

Short version; the phased language ambition lives in
LANGUAGE-ROADMAP.md, the upstream proposal plan in UPSTREAM-PR.md.

## Done

- v4.0.0 (2026-12-20): in-fork additive layer, upstream-status /
  selftest / quickstart, fork-layout doctor, CI green.
- v5.0.0 (2026-12-20): Upstream-PR-Ready — pr-ready, security-scan,
  explain, sync-status, bench-self, JSON outputs, AI-agent layer
  (ai-scaffold / ai-contracts / ai-explain / lint-rt), examples,
  templates, docs. See CHANGELOG-TURBO.md.

## Next (in order)

1. Push v5 to the fork; confirm CI green (Python 3.10 + 3.12).
2. Windows PC test: `turbo\run-turbo-windows.bat doctor` + `pr-ready`.
3. Compiler bootstrap on a 12-core / 32 GiB Linux machine; compile
   `turbo/examples/*.rt`; publish measured numbers.
4. Open split upstream PRs per UPSTREAM-PR.md, starting with CI +
   templates (smallest, easiest to review).
5. Contract-coverage drive on the real tree with `ai-contracts`.

## Rules that do not change

Additive only; zero dependencies; honest PASS/WARN/FAIL; measured
numbers only; never weaken contracts; merging upstream is
maintainers' decision, never promised.

Author: Shiboshree Roy (@shiboshreeroydev).
