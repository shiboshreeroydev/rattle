# Language Roadmap — toward a top-tier AI-friendly verified language

Ambition, stated honestly as a **goal, not an achieved fact**: make
Rattle the easiest verified language for AI agents and humans to
write correctly, so correct-by-contract code becomes the default.
Rattle today is an upstream research preview, not security audited,
and this fork has not built the compiler yet. Each phase below has
measurable exit criteria; a phase is done when its criteria are
measured, not when it is announced.

Author: Shiboshree Roy (@shiboshreeroydev, Qodora).

## Phase 1 — Tooling + AI layer (this release, v5.0.0)

Additive `turbo/` layer: doctor/explain/plan/fingerprint/contracts/
catalog/deps/audit/report/watch, pr-ready/security-scan/sync-status/
bench-self, and the AI layer (ai-scaffold/ai-contracts/ai-explain/
lint-rt + examples + AI-AGENT-GUIDE).

Exit criteria (measured 2026-12-20): test suite green (see
CHANGELOG-TURBO.md for the count), selftest green, security-scan
0 findings on the layer, pr-ready additive proof working, CI green
on Python 3.10 + 3.12 after push, fixture bench numbers published
in BENCHMARKS.md.

## Phase 2 — Compiler build + real benchmarks (needs big machine)

Bootstrap the compiler on 12-core / 32 GiB x86-64 Linux (cloud or
WSL2), compile `turbo/examples/*.rt`, fix any syntax/contract the
prover rejects (never by weakening contracts), and publish the first
honest Rattle compile/run timings with machine specs.

Exit criteria: `rattle/build/rattle` exists with build log kept;
examples compile or their failures are documented verbatim; at least
one measured compiler benchmark table in BENCHMARKS.md.

## Phase 3 — Stdlib-facing examples + contract coverage

Grow examples toward real programs (parsing, bounded buffers,
state machines), track contract coverage with `contracts` on the
real tree, and drive missing-contract count down with `ai-contracts`
suggestions reviewed by humans.

Exit criteria: 10+ compiled examples; published coverage number for
the fork tree with date/method; lint-rt clean on all examples.

## Phase 4 — Upstream PRs + community

Propose the layer upstream in split PRs (see UPSTREAM-PR.md),
respond to maintainer feedback, split/rename/drop parts as asked.
Merging is Anthropic maintainers' decision; success here is a
reviewable, honest proposal — not a guaranteed merge or post.

Exit criteria: PRs opened with pr-ready evidence attached; feedback
addressed in follow-up commits; whatever merges, merges on merit.

## Non-goals

Forking the verified core, claiming production hardening, claiming
"world's most powerful" anything as fact, or benchmarking against
other languages without built binaries and published methodology.
