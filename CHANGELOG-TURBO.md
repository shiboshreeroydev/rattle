# Changelog — Rattle Turbo layer

Changes to the additive Turbo layer only. Upstream Rattle changes are
tracked by the pin in `turbo/upstream.lock.json`, not here.

## Fork Upgrade v4.0.0 — 2026-12-20

First in-fork edition. This repository is now a real GitHub fork
(**shiboshreeroydev/rattle**) of **anthropics/rattle**, pinned to upstream
commit `3237c1496bb7566637d2bacf51c67d8c984d4e56` ("Initial release",
Apache-2.0). The Turbo layer moved from the standalone
[shiboshreeroydev/rattle-turbo](https://github.com/shiboshreeroydev/rattle-turbo)
repo (which bootstraps upstream) into the fork tree as a purely additive
layer: `TURBO.md`, `CHANGELOG-TURBO.md`, `turbo/`, and
`.github/workflows/turbo-ci.yml`. No upstream file is modified; the
verified core (`antt/`, `rattle/`, `x86-model/`, `skills/`) is untouched.

### New in v4.0.0

- `upstream-status` — reads `turbo/upstream.lock.json`, reports the
  pinned upstream commit vs local git HEAD/branch/origin and core-dir
  presence. Offline, git optional, modifies nothing; ancestry claimed
  only when local git objects prove it.
- `selftest` — Turbo-layer smoke test against a temp fixture (10 checks);
  writes nothing to the repo, does not build or run the compiler.
- `quickstart` — build-prerequisites summary + first commands, pointing
  at the exact upstream docs to verify before a long compiler build.
- `doctor` adapted to the fork layout with explicit PASS/WARN/FAIL check
  lines (Python, core dirs, Turbo layer, git, bazel/cargo/gcc, RAM/disk,
  compiler-built).
- In-fork layout throughout: repo root auto-detected as the parent of
  `turbo/` (or nearest ancestor with the core dirs); planner, checks, and
  CI paths updated from `tools/turbo/` to `turbo/`. Also fixed
  `area_of(".github/workflows/turbo-ci.yml")` misclassifying as `other`.
- `python3 -m turbo <command>` entry point and a Windows launcher
  (`turbo/run-turbo-windows.bat`).
- CI (`.github/workflows/turbo-ci.yml`): Turbo tests + doctor +
  selftest + upstream-status smoke on push/PR, Python 3.10 + 3.12.
  Deliberately no `cache: pip` (zero-dependency repo; that broke CI in
  the standalone edition) and no compiler bootstrap.
- Test suite: 35 unittest cases covering the new commands, fork layout,
  planner, fingerprint, audit, bench, contracts, catalog, deps, report,
  watch, and check.

### Carried over from standalone v3.0.0

`plan`, `fingerprint`, `check`, `bench`, `bench-compare`, `audit`,
`contracts`, `catalog`, `deps`, `report`, `watch`, `doctor`, `version` —
same zero-dependency Python 3.10+ implementation, adapted to the fork
layout. Honest framing unchanged: upstream is a research preview, not
security audited; verified core untouched; workflow speed only; no
"faster than any language" claim.
