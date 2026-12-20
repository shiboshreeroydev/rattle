# Upstream PR strategy — proposing Rattle Turbo to anthropics/rattle

Author: Shiboshree Roy (@shiboshreeroydev, Qodora Software Solution
Service Ltd., Bangladesh). Developed in the fork
https://github.com/shiboshreeroydev/rattle against pinned upstream
commit `3237c1496bb7566637d2bacf51c67d8c984d4e56`.

**Honest framing first:** whether Anthropic merges any of this, or
posts about it, is entirely Anthropic maintainers' decision. No
endorsement is claimed or implied, and no outcome is promised. The
strategy below only maximises the chance of a fair review: small,
additive, tested, honestly-labelled changes that are easy to say yes
to — and easy to split or drop parts from.

## Recommendation: split, don't dump

One giant PR touching everything is hard to review and easy to close.
Propose in this order, each independently mergeable:

### PR 1 — CI + templates (smallest, first)

Title: `Add Turbo CI workflow and PR/issue templates (additive)`

Body sketch: Adds `.github/workflows/turbo-ci.yml` (Python 3.10/3.12,
proves the additive layer in ~1 minute, deliberately does not
bootstrap the compiler), `.github/pull_request_template.md`, and
issue templates. Upstream currently has no `.github/`; this fills a
real gap with zero core changes. Evidence: CI green link, pr-ready
verdict.

### PR 2 — turbo/ tooling

Title: `Add Rattle Turbo: zero-dependency developer-workflow CLI in turbo/`

Body: generate with
`python3 turbo/rattle_turbo.py pr-ready --write-pr-body pr.md`
(summary, additive guarantee, measured test evidence, review guide).
Covers doctor/explain/plan/fingerprint/contracts/catalog/deps/audit/
report/watch + pr-ready/security-scan/sync-status/bench-self.

### PR 3 — Docs

Title: `Document Rattle Turbo (TURBO.md, benchmarks, roadmap)`

Body: TURBO.md honest framing, BENCHMARKS.md measured-only numbers,
ROADMAP/LANGUAGE-ROADMAP with measurable phase criteria,
CONTRIBUTING-TURBO.md additive rule.

### PR 4 — AI-agent layer (optional split)

Title: `Add AI-agent layer: ai-scaffold/ai-contracts/ai-explain/lint-rt + guide`

Body: contract-first tooling so AI agents write Rattle with contracts
by default; template/heuristic, offline, no LLM claims; examples
labelled uncompiled until Phase 2 compiler build. Can ride with PR 2
if maintainers prefer fewer PRs.

## What maintainers will check (prepare for it)

- **Additive-only diff.** pr-ready FAILs on any upstream-path touch;
  paste its verdict in every PR body. Keep core untouched, always.
- **No proof/compiler claims.** Heuristic scans labelled heuristic;
  examples uncompiled until actually compiled; benchmarks measured
  with methodology or not quoted.
- **Licence/credit.** Apache-2.0 throughout, SPDX headers, upstream
  copyright untouched, author credit Shiboshree Roy.
- **Tests + CI.** Full unittest suite on fixtures, no compiler build
  needed to review; CI green before asking for review.
- **Security.** security-scan clean; the two intentional shell
  invocations (user-typed local check/bench commands) are explicitly
  allow-commented and counted, not hidden.
- **Size/naming.** Offer to rename `turbo/` or split further; the
  value is the workflow, not the brand.

## Review checklist (author, before opening each PR)

- [ ] Fork synced with upstream (`sync-status`, then merge upstream).
- [ ] `pr-ready` no FAIL; verdict pasted into PR body.
- [ ] Tests + selftest + security-scan + lint-rt examples all green.
- [ ] CI green on the fork; link included.
- [ ] PR body states honest limits (research preview, uncompiled
      examples, heuristic scans, workflow speed only).
- [ ] No claim of endorsement, merge, or posting by Anthropic.

## CodeQL note

Deliberately not added in v5: the layer is a single stdlib-only
Python package already covered by security-scan + tests, and a
misconfigured CodeQL workflow turning CI red would hurt the proposal
more than it helps. Revisit if maintainers ask for it.
