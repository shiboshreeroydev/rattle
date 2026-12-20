# Benchmarks — measured numbers only

Every number here was measured and is labelled with when, where, and
how. Workflow/tooling speed only: **no Rattle compiler benchmark
exists yet** (no built compiler in these runs), and there is no
"faster than any language" claim anywhere in this project.

## v5.0.0 fixture bench — measured 2026-12-20

Command: `python3 turbo/rattle_turbo.py bench-self`
Fixture generated deterministically in a temp dir: 2,000 files ×
2,048 B + 50 `.rt` files = 2,050 files. Machine: Linux, 4 CPUs,
7.8 GiB RAM, Python 3.12.3. Three runs:

| Run | Fingerprint cold | Fingerprint warm | Cache hits | Warm speedup | Contracts scan (50 .rt, 100 fn) |
|---|---|---|---|---|---|
| 1 | 0.2253 s | 0.0083 s | 2,050 / 2,050 | 27.14x | 0.0972 s |
| 2 | 0.1975 s | 0.0080 s | 2,050 / 2,050 | 24.69x | 0.0966 s |
| 3 | 0.2338 s | 0.0116 s | 2,050 / 2,050 | 20.16x | 0.1044 s |

Median: cold 0.2253 s, warm 0.0083 s. The warm path skips hashing
unchanged files via the path+size+mtime_ns cache (cache hit rate
1.0); a changed file (same size, new content, new mtime) is detected
and rehashed — covered by a unit test, not just claimed.

What this proves: the incremental fingerprint mechanism works and is
fast on a small fixture. What it does not prove: upstream-tree timing
(that needs the full 59k-file checkout) or anything about compiler
speed.

## v3.0.0 upstream-tree fingerprint — measured 2026-12-19

Standalone edition, real upstream tree, 57,836 files: cold serial
62.65 s, cold parallel 24.14 s (2.6x), warm cache 0.39 s (~160x vs
serial). Labelled historical: different machine/run than v5 above,
kept because it is the only full-tree measurement so far. Re-measure
in the fork with `fingerprint` before quoting it as current.

## Cross-language note (standalone edition, 2026-12-19)

Measured on that machine: C (gcc -O3) 0.0494 s was fastest among
available toolchains; Python 0.5303 s; Rust/Go/Rattle were skipped
(no binaries available). Rattle itself has never been benchmarked by
this project. Anyone claiming otherwise is inventing numbers.

Author: Shiboshree Roy (@shiboshreeroydev).
