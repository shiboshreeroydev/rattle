# Rattle Turbo — Fork Upgrade v5.0.0 "Upstream-PR-Ready"

![Rattle Turbo logo](turbo/assets/rattle-turbo-logo.svg)

This repository is a **GitHub fork** of
[anthropics/rattle](https://github.com/anthropics/rattle) —
**shiboshreeroydev/rattle** — pinned to upstream commit
`3237c1496bb7566637d2bacf51c67d8c984d4e56` ("Initial release").
On top of the untouched upstream tree it adds one purely additive layer:
**Rattle Turbo**, a zero-dependency Python 3.10+ developer-workflow CLI in
[`turbo/`](turbo/rattle_turbo.py), plus this file, `CHANGELOG-TURBO.md`,
`CONTRIBUTING-TURBO.md`, and `.github/` (CI + PR/issue templates).
Nothing else is added, and no upstream file is modified. v5 adds an
upstream-PR evidence toolkit (`pr-ready`, `security-scan`,
`sync-status`, `bench-self`) and an AI-agent layer (`ai-scaffold`,
`ai-contracts`, `ai-explain`, `lint-rt`) aimed at making Rattle the
easiest verified language for AI agents to write correctly — ambition
stated as a goal in `turbo/docs/LANGUAGE-ROADMAP.md`, not as an
achieved fact. Whether Anthropic merges any of this is Anthropic
maintainers' decision; no endorsement is claimed.

> The separate standalone edition (not a fork; it bootstraps upstream)
> remains at
> [github.com/shiboshreeroydev/rattle-turbo](https://github.com/shiboshreeroydev/rattle-turbo).
> This fork is the in-tree edition: the Turbo layer lives beside the code
> it helps you work on.

## Honest framing — read this first

- **Upstream Rattle is a research preview and is not security audited.**
  That is Anthropic's framing and it applies unchanged to this fork.
  Treat it as trusted/internal/research software, not as a hardened
  production compiler for untrusted code.
- **The verified core is untouched.** `antt/`, `rattle/`, `x86-model/`,
  `skills/`, `LICENSE`, `NOTICE`, and the upstream `README.md` are exactly
  as upstream published them. Turbo never edits, patches, or regenerates
  verified code — touching it would break the proofs that are the whole
  point of Rattle.
- **Speed claims are workflow-only.** Turbo makes the work *around* the
  compiler faster (incremental planning so a docs-only change needs no
  compiler build, parallel fingerprinting with a cache, parallel checks,
  narrow Bazel targets instead of the full suite). It does **not** make
  the Rattle compiler itself faster, and there is **no
  "faster than any language" claim** — in the standalone edition's
  measured cross-language bench, C (gcc -O3) was fastest among the
  toolchains available to measure, and Rattle itself was not benchmarked
  because no built compiler was available.
- **Turbo does not build the compiler.** Bootstrapping Rattle from source
  is an upstream, hours-long step (see `rattle/README.md`). Turbo's CI
  deliberately does not attempt it; it proves the Turbo layer is correct
  on every push, in about a minute.

## Quick start

Turbo needs only Python 3.10+ (standard library only, zero dependencies)
and runs natively on Windows, Linux, and macOS. From the fork root:

```bash
python3 turbo/rattle_turbo.py quickstart       # prerequisites + first commands
python3 turbo/rattle_turbo.py doctor           # PASS/WARN/FAIL readiness checks
python3 turbo/rattle_turbo.py upstream-status  # pinned commit vs your HEAD (offline)
python3 turbo/rattle_turbo.py explain          # project map for humans + AI agents
python3 turbo/rattle_turbo.py pr-ready         # additive-only PR scorecard
python3 turbo/rattle_turbo.py security-scan    # secrets/dangerous calls (0 = clean)
python3 turbo/rattle_turbo.py selftest         # smoke test, writes nothing to the repo
python3 -m unittest discover -s turbo/tests -v # Turbo test suite
```

Windows: `turbo\run-turbo-windows.bat doctor` (or any command). Note the
Rattle *compiler* targets x86-64 Linux only — build/run it inside WSL2;
only Turbo itself runs natively on Windows.

`python3 -m turbo <command>` also works from the fork root.

## Commands

| Command | What it does |
|---|---|
| `doctor` | Machine + toolchain readiness with explicit PASS/WARN/FAIL lines: Python, core dirs (`antt/`, `rattle/`, `x86-model/`), git, bazel/cargo/gcc, RAM/disk vs upstream guidance, whether `rattle/build/rattle` exists. |
| `upstream-status` | Reads Reads `turbo/upstream.lock.json`; reports the pinned upstream commit vs local git HEAD/branch/origin and core-dir presence. Offline, git optional, modifies nothing. Ancestry is only claimed when local git objects prove it. |
| `selftest` | Smoke-tests the Turbo layer against a temp fixture (plan, fingerprint, contracts, catalog, deps, upstream-status, doctor). Writes nothing to the repo; does not build or run the compiler. |
| `quickstart` | Build prerequisites summary + first Turbo commands, with pointers to the exact upstream docs to verify before a long build. |
| `plan` | Incremental planner: changed files → minimal build/test steps per area. Docs-only or Turbo-only changes need **no compiler build**. `--files a,b` or git diff vs `--base`. |
| `fingerprint` | Parallel blake2b content hash of the tree with a persistent cache; warm runs skip unchanged files. |
| `check` | Run shell checks in parallel with per-check timing and PASS/FAIL. |
| `bench` / `bench-compare` | Time a command N times (min/median/mean/p95/max); compare two bench JSON reports with a regression verdict. |
| `audit` | Repo health: areas, largest files, TODO/FIXME/HACK counts, possible-secret scan (file + line only, never the value). |
| `contracts` | Proof-contract coverage scan of `.rt` files (`requires`/`ensures`/`#[total]`/`unsafe` per area) — plain-text scan, no compiler needed. |
| `catalog` | List `rattle/examples/` + `rattle/tests/programs/` entries with sizes. |
| `deps` | Best-effort Bazel BUILD target/deps graph (regex parse, labelled as such — not a `bazel query`), optional Graphviz DOT export. |
| `report` | Single-file HTML dashboard (doctor/audit/cache/bench/contracts), inline CSS, no external assets. |
| `watch` | Poll for file changes and print the incremental plan (`--once` for CI/tests). |
| `pr-ready` | **New in v5.** Upstream-PR scorecard: diff vs pinned commit must be additive-only (any upstream core touch = FAIL; unprovable offline = WARN, never fake PASS), secret scan, license/tests/CI checks. `--write-pr-body PATH` generates a professional PR description with real local evidence. |
| `security-scan` | **New in v5.** Hardcoded-secret + dangerous-call scan of the layer (`--scope root` for whole tree, bounded). File:line only, never values. Exit 0 clean / 1 findings. Intentional shell use is explicitly allow-commented and counted. |
| `explain` | **New in v5.** Bounded project map: layout, core dirs, file-type counts, where compiler/AnTT/x86-model live, first commands. |
| `sync-status` | **New in v5.** Fork ahead/behind vs pin + upstream remote presence, offline. Prints sync commands; never executes or fetches. |
| `bench-self` | **New in v5.** Measured fixture bench: fingerprint cold/warm (path+size+mtime cache) + contracts scan. See `turbo/docs/BENCHMARKS.md`. |
| `ai-scaffold` | **New in v5 (AI layer).** Deterministic template `.rt` starter with contract stubs + test stub. Offline, no LLM. Never overwrites without `--force`. |
| `ai-contracts` | **New in v5 (AI layer).** Functions missing contracts + fill-in stub blocks (`contracts --suggest` does the same). Heuristic, labelled. |
| `ai-explain` | **New in v5 (AI layer).** Explain one `.rt` file: functions, contracts present/missing, imports. Plain language + `--json`. |
| `lint-rt` | **New in v5 (AI layer).** `.rt` lint: missing contracts, TODO markers, long functions, tabs/trailing whitespace. Exit 0 clean / 1 findings. |
| `version` | Print version. |

Most commands accept `--root <path>` (default: auto-detect — repo root is
the parent of `turbo/`, or the nearest ancestor containing the core dirs)
and `--json` for machine-readable output.

## AI-agent layer (v5)

Contract-first tooling so AI agents (Claude included) and beginners
write Rattle *with* contracts by default: `explain` → `ai-scaffold` →
`ai-contracts` → `lint-rt` → `plan` → `pr-ready`. Full workflow,
prompt templates, and do/don't rules (never weaken contracts, never
claim proof without the compiler) are in
[`turbo/docs/AI-AGENT-GUIDE.md`](turbo/docs/AI-AGENT-GUIDE.md).
Examples in `turbo/examples/` carry full contracts and are honestly
labelled **uncompiled** until the Phase 2 compiler build. Upstream
proposal strategy (split PRs, review checklist) is in
[`turbo/docs/UPSTREAM-PR.md`](turbo/docs/UPSTREAM-PR.md).

## Building the actual compiler

Turbo does not replace the upstream build. Summary of upstream guidance
(verify exact commands in [`README.md`](README.md) and
`rattle/README.md#building-from-source` before starting — do not guess
them): x86-64 Linux (WSL2 on Windows), 16 GiB RAM to use Rattle / 32 GiB
to bootstrap from source, ~10 GB disk to use / ~100 GB for the full test
suite, Bazelisk on PATH as `bazel`, Rust via rustup (plus the
`x86_64-unknown-linux-musl` target for AnTT), gcc/clang, Lean `lake` only
for the x86-model parts. Bootstrapping takes hours (upstream: 4–6 h on
12 cores) — run `doctor` first and check whether `rattle/build/rattle`
already exists before starting one by accident. Also read `AGENTS.md` /
`CLAUDE.md` for upstream contributor/agent rules.

## Keeping the fork in sync

`upstream-status` tells you where you stand relative to the pin in
`turbo/upstream.lock.json`. To update: fetch `anthropics/rattle` in git,
review the upstream diff, merge/rebase, then update the pin in
`turbo/upstream.lock.json` and note it in `CHANGELOG-TURBO.md`. Verified
core changes must come from upstream — never hand-edit them in this fork.

## Credit and license

Rattle, AnTT, and the x86 model are © 2026 Anthropic PBC, from
[anthropics/rattle](https://github.com/anthropics/rattle), licensed under
Apache-2.0 (see `LICENSE` and `NOTICE` in this repo, unchanged from
upstream). The Rattle Turbo layer (`turbo/`, `TURBO.md`,
`CHANGELOG-TURBO.md`, `CONTRIBUTING-TURBO.md`, `.github/`) is
© 2026 Shiboshree Roy, also Apache-2.0. This is an unofficial fork and is
not endorsed by Anthropic.
