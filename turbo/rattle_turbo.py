#!/usr/bin/env python3
# Copyright 2026 Shiboshree Roy
# SPDX-License-Identifier: Apache-2.0
"""Rattle Turbo - Fork Upgrade v5.0.0 "Upstream-PR-Ready" layer.

This is the additive Turbo layer inside the GitHub fork
shiboshreeroydev/rattle of anthropics/rattle. It lives in turbo/ at the
fork root; the repo root is the parent of turbo/. It adds no changes to
the verified upstream core (antt/, rattle/, x86-model/, skills/).

A zero-dependency (Python 3.10+ standard library only) companion CLI for the
Rattle repository (Anthropic's verified Rust-like language + AnTT proof
assistant + formal x86 model, Apache-2.0).

IMPORTANT, BY DESIGN: this tool never modifies the verified compiler, the
AnTT proof assistant, or the x86 model. Touching verified core would break
proofs. Rattle Turbo makes the *workflow around* that core faster and more
advanced instead:

  doctor         Is this machine ready? OS/CPU/RAM/disk + toolchain checks
                 with actionable fix hints, before you burn hours on a build.
  plan           Git-diff incremental planner: changed files -> the minimal
                 build/test commands for exactly those areas. A docs-only
                 change needs no compiler build at all.
  fingerprint    Parallel blake2b content hashing of the whole tree with a
                 persistent cache; warm runs skip unchanged files.
  check          Run many shell checks in parallel with per-check timing.
  bench          Time any command N times (min/median/mean/p95/max).
  bench-compare  Compare two bench reports; regression verdict in %.
  audit          Repo health: areas, largest files, TODO/FIXME/HACK counts,
                 possible-secret scan (file+line only, never the value).
  contracts      Proof-contract coverage of .rt files (requires/ensures/
                 #[total]/unsafe per area) - plain-text scan, no compiler.
  catalog        List upstream examples/ + tests/programs/ with sizes.
  deps           Best-effort Bazel BUILD target/deps graph (+ DOT export).
  report         Single-file HTML dashboard (doctor/audit/cache/bench/
                 contracts), inline CSS, no external assets.
  watch          Poll for file changes, print the incremental plan.
  pr-ready       Upstream-PR scorecard: proves the diff vs the pinned
                 upstream commit is additive-only, secret-scans the layer,
                 checks license/tests/CI; can write a PR description.
  security-scan  Hardcoded-secret + dangerous-call scan (file:line only,
                 never values). Exit 0 = clean, 1 = findings.
  explain        Project map: layout, core dirs, file-type counts,
                 where things live, first commands.
  sync-status    Fork ahead/behind vs pin + upstream remote (offline,
                 prints sync commands, never executes them).
  bench-self     Measured fingerprint cold/warm + contracts scan on a
                 generated fixture. Real numbers, labelled as fixture.
  ai-scaffold    Template-based Rattle .rt starter with contract stubs
                 (offline, deterministic, NO LLM). Never overwrites
                 without --force.
  ai-contracts   List functions missing contracts + stub blocks an AI
                 agent/human can fill (heuristic scan, labelled).
  ai-explain     Explain one .rt file: functions, contracts, imports.
  lint-rt        .rt style/quality lint with file:line findings.
  version        Print version.

Works on Windows and Linux. The Rattle compiler itself targets x86-64 Linux
only (use WSL2 on Windows for the compiler); Rattle Turbo runs natively
everywhere.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

VERSION = "5.0.0"
EDITION = "Fork Upgrade v5.0.0"
FORK_REPO = "shiboshreeroydev/rattle"
UPSTREAM_REPO = "anthropics/rattle"
PINNED_COMMIT = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
CORE_DIRS = ("antt", "rattle", "x86-model")
CACHE_NAME = ".rattle-turbo-cache.json"
SKIP_DIRS = {
    ".git", "__pycache__", ".mypy_cache", ".pytest_cache", "node_modules",
    "bazel-out", "bazel-bin", "bazel-testlogs", ".lake", "target",
}
SKIP_PREFIXES = ("bazel-",)
BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
    ".xz", ".bz2", ".7z", ".exe", ".dll", ".so", ".dylib", ".o", ".a",
    ".rlib", ".rti", ".wasm", ".mp4", ".mp3", ".wav", ".ttf", ".woff",
    ".woff2", ".bin", ".dat", ".pyc",
}


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def is_repo_root(cand: Path) -> bool:
    """Fork root: verified core dirs present, or the additive turbo/ layer."""
    core = sum(1 for d in CORE_DIRS if (cand / d).is_dir())
    return core >= 2 or (cand / "turbo" / "rattle_turbo.py").is_file()


def core_status(root: Path) -> dict:
    return {d: (Path(root) / d).is_dir() for d in CORE_DIRS}


def find_root(start: Path | None = None) -> Path:
    """Repo root = parent of turbo/ in the fork layout.

    With an explicit start, walk up from it. Otherwise walk up from cwd,
    then fall back to the parent of this file's directory (turbo/..),
    which is correct when invoked as `python3 turbo/rattle_turbo.py`
    from anywhere. An explicit --root that exists is honoured as-is even
    if core dirs are missing, so doctor/upstream-status can report that.
    """
    if start is not None:
        cur = Path(start).resolve()
        for cand in [cur, *cur.parents]:
            if is_repo_root(cand):
                return cand
        return cur
    cur = Path.cwd().resolve()
    for cand in [cur, *cur.parents]:
        if is_repo_root(cand):
            return cand
    script_root = Path(__file__).resolve().parent.parent
    if is_repo_root(script_root):
        return script_root
    return cur


def human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0
    return f"{n:.1f} TB"


def iter_files(root: Path):
    """Yield repo-relative posix paths of files under root, skipping junk."""
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIRS and not d.startswith(SKIP_PREFIXES)
        )
        for name in sorted(filenames):
            if name == CACHE_NAME:
                continue
            p = Path(dirpath) / name
            if p.is_symlink():
                continue
            yield p.relative_to(root).as_posix(), p


def run_version(cmd: str) -> str | None:
    exe = shutil.which(cmd)
    if not exe:
        return None
    for args in ([exe, "--version"], [exe, "version"], [exe, "-version"]):
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=10)
            out = (r.stdout or r.stderr).strip().splitlines()
            if out:
                return out[0].strip()[:120]
        except Exception:
            continue
    return "present (version unknown)"


def total_ram_bytes() -> int | None:
    try:
        if hasattr(os, "sysconf") and "SC_PHYS_PAGES" in os.sysconf_names:
            return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except Exception:
        pass
    try:  # Windows
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
            return int(stat.ullTotalPhys)
    except Exception:
        pass
    return None


def emit(data: dict, as_json: bool, text: str) -> None:
    print(json.dumps(data, indent=2) if as_json else text)


# --------------------------------------------------------------------------
# doctor
# --------------------------------------------------------------------------

TOOLS = [
    ("python3", "Python 3.10+ runs Rattle Turbo itself"),
    ("git", "needed to clone/update the repository"),
    ("bazel", "install Bazelisk as `bazel` (https://bazel.build/install/bazelisk); Rattle's build is Bazel-driven"),
    ("bazelisk", "alternative name for the Bazel launcher"),
    ("rustc", "install via rustup (https://rustup.rs); AnTT is built with Cargo/rustc"),
    ("cargo", "install via rustup (https://rustup.rs); builds AnTT"),
    ("rustup", "needed for `rustup target add x86_64-unknown-linux-musl` before bootstrapping"),
    ("clang", "a C compiler is needed by parts of the toolchain"),
    ("gcc", "gcc is required by the Rattle build (see rattle/README.md)"),
    ("lake", "Lean's build tool, needed only for the x86-model (Lean) parts"),
]


def doctor(root: Path) -> dict:
    tools = {}
    for name, hint in TOOLS:
        ver = run_version(name)
        if name == "python3" and ver is None:
            ver = f"Python {platform.python_version()} (this interpreter)"
        tools[name] = {"present": ver is not None, "version": ver, "hint": hint}
    ram = total_ram_bytes()
    disk = shutil.disk_usage(root if root.exists() else Path.cwd())
    compiler = root / "rattle" / "build" / "rattle"
    compiler_exe = compiler.with_suffix(".exe")
    hints: list[str] = []
    if platform.system() == "Windows":
        hints.append("Windows detected: Rattle Turbo runs natively, but the Rattle compiler "
                     "targets x86-64 Linux only - build/run it inside WSL2 (Ubuntu).")
    if not (tools["bazel"]["present"] or tools["bazelisk"]["present"]):
        hints.append("No bazel/bazelisk found: install Bazelisk and put it on PATH as `bazel`.")
    if not tools["cargo"]["present"]:
        hints.append("No cargo found: install rustup, then `rustup target add x86_64-unknown-linux-musl` in antt/.")
    if ram is not None and ram < 16 * 1024**3:
        hints.append(f"RAM is {human_bytes(ram)}: upstream recommends 16 GiB to use Rattle and "
                     "32 GiB to bootstrap the compiler from source.")
    elif ram is not None and ram < 32 * 1024**3:
        hints.append(f"RAM is {human_bytes(ram)}: enough to use a built compiler (16 GiB), "
                     "below the 32 GiB recommended for bootstrapping from source.")
    if disk.free < 10 * 1024**3:
        hints.append(f"Only {human_bytes(disk.free)} disk free: upstream wants ~10 GB to use Rattle, "
                     "~100 GB to run the full test suite.")
    if not (compiler.is_file() or compiler_exe.is_file()):
        hints.append("rattle/build/rattle not found: the compiler is not built yet. Bootstrapping "
                     "takes 4-6 hours on 12 cores (see rattle/README.md#building-from-source) - "
                     "check for it before starting, and do not start it by accident.")
    if sys.version_info < (3, 10):
        hints.append("Python < 3.10: Rattle Turbo needs Python 3.10+.")
    core = core_status(root)
    if not all(core.values()):
        missing = ", ".join(d for d, ok in core.items() if not ok)
        hints.append(f"Verified core dir(s) missing under repo root: {missing}. "
                     "Run inside the full fork checkout (antt/, rattle/, x86-model/).")
    checks = []
    def _check(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})
    _check("python>=3.10", "PASS" if sys.version_info >= (3, 10) else "FAIL",
           f"Python {platform.python_version()}")
    for d in CORE_DIRS:
        _check(f"core:{d}/", "PASS" if core[d] else "FAIL",
               "present" if core[d] else "MISSING under repo root")
    _check("turbo-layer", "PASS" if (root / "turbo" / "rattle_turbo.py").is_file()
           or Path(__file__).name == "rattle_turbo.py" else "WARN",
           "turbo/rattle_turbo.py (additive fork layer)")
    _check("git", "PASS" if tools["git"]["present"] else "WARN",
           tools["git"]["version"] or "not found (optional for turbo; needed to update the fork)")
    for name in ("bazel", "cargo", "gcc"):
        present = tools[name]["present"] or (name == "bazel" and tools["bazelisk"]["present"])
        _check(name, "PASS" if present else "WARN",
               tools[name]["version"] or "not found - needed only to build the compiler, not for turbo commands")
    _check("ram", "PASS" if (ram or 0) >= 32 * 1024**3 else "WARN",
           f"{human_bytes(ram) if ram else 'unknown'} (upstream: 16 GiB use / 32 GiB bootstrap)")
    _check("disk-free", "PASS" if disk.free >= 10 * 1024**3 else "WARN",
           f"{human_bytes(disk.free)} free (upstream: ~10 GB use / ~100 GB full tests)")
    _check("compiler-built", "PASS" if (compiler.is_file() or compiler_exe.is_file()) else "WARN",
           "rattle/build/rattle present" if (compiler.is_file() or compiler_exe.is_file())
           else "not built yet (bootstrap is a separate, hours-long upstream step)")
    return {
        "edition": EDITION, "fork": FORK_REPO, "based_on": UPSTREAM_REPO,
        "core_dirs": core, "checks": checks,
        "tool": "rattle-turbo", "version": VERSION,
        "os": platform.system(), "os_release": platform.release(),
        "machine": platform.machine(), "cpu_count": os.cpu_count(),
        "ram_bytes": ram, "ram_human": human_bytes(ram) if ram else None,
        "disk_free_bytes": disk.free, "disk_free_human": human_bytes(disk.free),
        "python": platform.python_version(),
        "root": str(root),
        "rattle_compiler_built": bool(compiler.is_file() or compiler_exe.is_file()),
        "tools": tools, "hints": hints,
    }


def cmd_doctor(args) -> int:
    data = doctor(find_root(Path(args.root) if args.root else None))
    lines = [
        f"Rattle Turbo {VERSION} ({EDITION}) - doctor",
        f"OS: {data['os']} {data['os_release']} ({data['machine']})   CPUs: {data['cpu_count']}",
        f"RAM: {data['ram_human']}   Disk free: {data['disk_free_human']}   Python: {data['python']}",
        f"Repo root: {data['root']}",
        f"Rattle compiler built (rattle/build/rattle): {'YES' if data['rattle_compiler_built'] else 'no'}",
        "", "Checks (PASS/WARN/FAIL):",
    ]
    for c in data["checks"]:
        lines.append(f"  [{c['status']}] {c['name']:<18} {c['detail']}")
    lines += ["", "Toolchain:"]
    for name, t in data["tools"].items():
        mark = "ok " if t["present"] else "MISS"
        lines.append(f"  [{mark}] {name:<10} {t['version'] or '-'}")
    if data["hints"]:
        lines += ["", "Hints:"]
        lines += [f"  - {h}" for h in data["hints"]]
    emit(data, args.json, "\n".join(lines))
    return 0


# --------------------------------------------------------------------------
# plan (incremental planner)
# --------------------------------------------------------------------------

def area_of(path: str) -> str:
    p = path.replace("\\", "/")
    if p.startswith("./"):
        p = p[2:]
    if p.startswith(("turbo/", "tools/turbo/", ".github/")) or p in (
            "TURBO.md", "CHANGELOG-TURBO.md", "MANIFEST.txt",
            "CONTRIBUTING-TURBO.md", "UPLOAD-MANIFEST.txt",
            "run-turbo-windows.bat", "Makefile.turbo", "turbo.mk",
            "docs/ADVANCED.md", "assets/rattle-turbo-logo.svg"):
        return "turbo"
    if p.startswith("rattle/"):
        sub = p.split("/")[1] if "/" in p[7:] else ""
        if sub == "docs" or p.endswith(".md"):
            return "docs"
        return "rattle"
    if p.startswith("antt/"):
        return "docs" if p.endswith(".md") else "antt"
    if p.startswith("x86-model/"):
        return "docs" if p.endswith(".md") else "x86-model"
    if p.startswith("skills/"):
        return "skills"
    if p.endswith((".md", ".txt")) or p.startswith("docs/") or p in ("LICENSE", "NOTICE"):
        return "docs"
    return "other"


def bazel_target_for(path: str) -> str | None:
    """Infer a narrow Bazel target from a rattle/ path, when possible."""
    p = path.replace("\\", "/")
    if not p.startswith("rattle/"):
        return None
    parts = p[len("rattle/"):].split("/")
    if len(parts) < 2:
        return None
    top = parts[0]
    if top in ("library", "examples", "tests") and len(parts) >= 2:
        return f"//{top}/{parts[1]}/..."
    if top == "compiler":
        return "//compiler:proved //compiler:verdicts"
    if top == "logic":
        return "//logic/..."
    return f"//{top}/..."


def build_plan(files: list[str]) -> dict:
    files = sorted({(lambda q: q[2:] if q.startswith("./") else q)(f.replace("\\", "/")) for f in files if f.strip()})
    by_area: dict[str, list[str]] = {}
    for f in files:
        by_area.setdefault(area_of(f), []).append(f)
    steps: list[dict] = []

    def step(area, commands, note, est):
        steps.append({"area": area, "files": by_area.get(area, []),
                      "commands": commands, "note": note, "estimate": est})

    if "docs" in by_area and len(by_area) == 1:
        step("docs", [], "Docs-only change: NO compiler build, NO proof checking needed. "
                         "This is the planner's biggest speed win - upstream has no such shortcut.",
             "seconds")
    elif "docs" in by_area:
        step("docs", [], "Documentation files changed alongside code: no build step for the docs themselves.", "seconds")
    if "turbo" in by_area:
        step("turbo",
             ["python3 -m unittest discover -s turbo/tests -v",
              "python3 turbo/rattle_turbo.py doctor",
              "python3 turbo/rattle_turbo.py selftest"],
             "Rattle Turbo layer only: pure Python, zero dependencies, verified core untouched.",
             "seconds")
    if "skills" in by_area:
        step("skills", [],
             "Agent skills changed: re-read the matching SKILL.md before writing Rattle/AnTT code "
             "(see AGENTS.md). No compiler build needed for skill text alone.", "seconds")
    if "antt" in by_area:
        step("antt", ["(cd antt && cargo test)"],
             "AnTT (Rust) changed. Note: AnTT bootstraps the Rattle compiler, so a full "
             "re-bootstrap may be needed before compiler results reflect this change.",
             "minutes (cargo), hours if re-bootstrapping")
    if "x86-model" in by_area:
        step("x86-model", ["(cd x86-model && lake build)"],
             "Formal x86 model (Lean/AnTT) changed; see x86-model/README.md#building. "
             "Full model/demo builds are heavy - build the narrow target you touched first.",
             "minutes to hours")
    if "rattle" in by_area:
        targets = sorted({t for t in (bazel_target_for(f) for f in by_area["rattle"]) if t})
        cmds = [f"(cd rattle && bazel test {t})" for t in targets] or \
               ["(cd rattle && bazel test //...)  # narrow this to the crate you touched"]
        cmds.append("# Fast iteration without proofs (no guarantees): rattle build --unproved")
        step("rattle", cmds,
             "Rattle compiler/library/logic changed. Requires rattle/build/rattle to exist "
             "(bootstrap: 4-6 h on 12 cores; rebuild from existing compiler: ~45 min via "
             "./bootstrap.sh build/rattle). Full test suite is ~90+45 min on 12 cores - "
             "the narrow targets above are the fast path.",
             "minutes (narrow target) to hours (full suite)")
    if "other" in by_area:
        step("other", [], "Unclassified files: inspect manually; no automatic build step inferred.", "unknown")
    needs_compiler = any(a in by_area for a in ("rattle", "antt", "x86-model"))
    return {
        "changed_files": files, "areas": {k: len(v) for k, v in sorted(by_area.items())},
        "needs_compiler_build": needs_compiler,
        "verdict": ("No compiler build needed - fast path." if files and not needs_compiler
                    else "Compiler/proof work needed - see narrow targets below." if files
                    else "No changed files detected."),
        "steps": steps,
    }


def git_changed_files(root: Path, base: str) -> list[str]:
    files: set[str] = set()
    cmds = [
        ["git", "-C", str(root), "diff", "--name-only", base],
        ["git", "-C", str(root), "diff", "--name-only", "--cached"],
        ["git", "-C", str(root), "ls-files", "--others", "--exclude-standard"],
    ]
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if r.returncode == 0:
                files.update(l.strip() for l in r.stdout.splitlines() if l.strip())
        except Exception:
            pass
    return sorted(files)


def cmd_plan(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    if args.files:
        files = [f for chunk in args.files for f in chunk.split(",")]
    else:
        files = git_changed_files(root, args.base)
    plan = build_plan(files)
    plan["base"] = None if args.files else args.base
    lines = [f"Rattle Turbo plan ({len(plan['changed_files'])} changed file(s))",
             f"Areas: {plan['areas'] or '{}'}", f"Verdict: {plan['verdict']}", ""]
    for s in plan["steps"]:
        lines.append(f"[{s['area']}] {len(s['files'])} file(s), estimate: {s['estimate']}")
        lines.append(f"  {s['note']}")
        for c in s["commands"]:
            lines.append(f"  $ {c}")
        lines.append("")
    emit(plan, args.json, "\n".join(lines).rstrip())
    return 0


# --------------------------------------------------------------------------
# fingerprint (parallel hashing + cache)
# --------------------------------------------------------------------------

def hash_file(p: Path) -> str:
    h = hashlib.blake2b(digest_size=16)
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def fingerprint(root: Path, jobs: int = 0, use_cache: bool = True) -> dict:
    root = Path(root)
    cache_path = root / CACHE_NAME
    cache: dict = {}
    if use_cache and cache_path.is_file():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8")).get("files", {})
        except Exception:
            cache = {}
    entries = list(iter_files(root))
    jobs = jobs or (os.cpu_count() or 4)
    t0 = time.perf_counter()
    results: dict[str, dict] = {}
    to_hash: list[tuple[str, Path, int, int]] = []
    hits = 0
    total_bytes = 0
    hashed_bytes = 0
    for rel, p in entries:
        try:
            st = p.stat()
        except OSError:
            continue
        total_bytes += st.st_size
        old = cache.get(rel)
        if use_cache and old and old.get("size") == st.st_size and old.get("mtime_ns") == st.st_mtime_ns:
            results[rel] = old
            hits += 1
        else:
            to_hash.append((rel, p, st.st_size, st.st_mtime_ns))
            hashed_bytes += st.st_size

    def work(item):
        rel, p, size, mtime_ns = item
        return rel, {"size": size, "mtime_ns": mtime_ns, "blake2b": hash_file(p)}

    if jobs <= 1:
        for item in to_hash:
            rel, rec = work(item)
            results[rel] = rec
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for fut in as_completed([pool.submit(work, i) for i in to_hash]):
                rel, rec = fut.result()
                results[rel] = rec
    elapsed = time.perf_counter() - t0
    if use_cache:
        try:
            cache_path.write_text(json.dumps(
                {"tool": "rattle-turbo", "version": VERSION, "files": results},
                sort_keys=True), encoding="utf-8")
        except OSError:
            pass
    digest = hashlib.blake2b(digest_size=16)
    for rel in sorted(results):
        digest.update(rel.encode())
        digest.update(bytes.fromhex(results[rel]["blake2b"]))
    return {
        "root": str(root), "files": len(results), "bytes": total_bytes,
        "mb": round(total_bytes / 1e6, 3), "jobs": jobs,
        "cache_hits": hits, "hashed": len(to_hash),
        "hashed_bytes": hashed_bytes,
        "cache_hit_rate": round(hits / len(results), 4) if results else None,
        "cache_key": "path+size+mtime_ns (unchanged files skip hashing)", 
        "seconds": round(elapsed, 4),
        "files_per_second": round(len(results) / elapsed) if elapsed > 0 else None,
        "tree_digest": digest.hexdigest(),
    }


def cmd_fingerprint(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    data = fingerprint(root, jobs=args.jobs, use_cache=not args.no_cache)
    text = (f"Fingerprint: {data['files']} files, {human_bytes(data['bytes'])} "
            f"in {data['seconds']}s (jobs={data['jobs']}, cache hits={data['cache_hits']}, "
            f"hashed={data['hashed']}, {data['files_per_second']} files/s)\n"
            f"Tree digest (blake2b): {data['tree_digest']}")
    emit(data, args.json, text)
    return 0


# --------------------------------------------------------------------------
# check (parallel shell checks)
# --------------------------------------------------------------------------

def default_checks(root: Path) -> list[tuple[str, str]]:
    py = f'"{sys.executable}"'
    turbo = root / "turbo" / "rattle_turbo.py"
    target = turbo if turbo.is_file() else Path(__file__)
    cache = root / CACHE_NAME
    cache_cmd = (f'{py} -c "import json,sys; json.load(open(sys.argv[1]))" "{cache}"'
                 if cache.is_file() else f'{py} -c "print(\'no fingerprint cache yet - ok\')"')
    return [
        ("python-version", f'{py} -c "import sys; assert sys.version_info >= (3, 10), sys.version; print(sys.version.split()[0])"'),
        ("turbo-compiles", f'{py} -m py_compile "{target}"'),
        ("fingerprint-cache-json", cache_cmd),
    ]


def run_checks(checks: list[tuple[str, str]], jobs: int = 0, fail_fast: bool = False,
               cwd: Path | None = None) -> dict:
    jobs = jobs or (os.cpu_count() or 4)
    t0 = time.perf_counter()
    results: list[dict] = []

    def work(item):
        name, cmd = item
        start = time.perf_counter()
        try:
            r = subprocess.run(cmd, shell=True, capture_output=True, text=True,  # turbo-security: allow shell-true -- user-supplied local check command, documented in TURBO.md
                               timeout=3600, cwd=str(cwd) if cwd else None)
            return {"name": name, "command": cmd, "exit_code": r.returncode,
                    "seconds": round(time.perf_counter() - start, 4),
                    "output_tail": (r.stdout + r.stderr).strip().splitlines()[-3:]}
        except Exception as exc:  # timeout etc.
            return {"name": name, "command": cmd, "exit_code": -1,
                    "seconds": round(time.perf_counter() - start, 4),
                    "output_tail": [str(exc)]}

    if fail_fast or jobs <= 1:
        for item in checks:
            res = work(item)
            results.append(res)
            if fail_fast and res["exit_code"] != 0:
                break
    else:
        with ThreadPoolExecutor(max_workers=min(jobs, len(checks) or 1)) as pool:
            futs = {pool.submit(work, c): c[0] for c in checks}
            for fut in as_completed(futs):
                results.append(fut.result())
        order = {name: i for i, (name, _) in enumerate(checks)}
        results.sort(key=lambda r: order.get(r["name"], 99))
    failed = [r for r in results if r["exit_code"] != 0]
    return {"checks": results, "passed": len(results) - len(failed),
            "failed": len(failed), "jobs": jobs,
            "seconds": round(time.perf_counter() - t0, 4),
            "ok": not failed}


def cmd_check(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    checks = [] if args.no_defaults else default_checks(root)
    for i, raw in enumerate(args.cmd or []):
        if "=" in raw and not raw.split("=", 1)[0].strip().endswith((" ",)):
            name, cmd = raw.split("=", 1)
            checks.append((name.strip() or f"custom-{i+1}", cmd.strip()))
        else:
            checks.append((f"custom-{i+1}", raw))
    data = run_checks(checks, jobs=args.jobs, fail_fast=args.fail_fast, cwd=root)
    lines = [f"Rattle Turbo check: {data['passed']} passed, {data['failed']} failed "
             f"in {data['seconds']}s (jobs={data['jobs']})"]
    for r in data["checks"]:
        lines.append(f"  [{'PASS' if r['exit_code'] == 0 else 'FAIL'}] {r['name']} "
                     f"({r['seconds']}s, exit {r['exit_code']})")
        if r["exit_code"] != 0:
            lines += [f"      {l}" for l in r["output_tail"]]
    emit(data, args.json, "\n".join(lines))
    return 0 if data["ok"] else 1


# --------------------------------------------------------------------------
# bench / bench-compare
# --------------------------------------------------------------------------

def bench_stats(times: list[float]) -> dict:
    s = sorted(times)
    def pct(q: float) -> float:
        if len(s) == 1:
            return s[0]
        pos = q * (len(s) - 1)
        lo, hi = math.floor(pos), math.ceil(pos)
        return s[lo] if lo == hi else s[lo] + (s[hi] - s[lo]) * (pos - lo)
    return {"runs": len(s), "min": round(s[0], 6), "median": round(statistics.median(s), 6),
            "mean": round(statistics.fmean(s), 6), "p95": round(pct(0.95), 6),
            "max": round(s[-1], 6), "times": [round(t, 6) for t in times]}


def bench(command: str, runs: int = 5, warmup: int = 1, cwd: Path | None = None) -> dict:
    def once() -> float:
        t0 = time.perf_counter()
        r = subprocess.run(command, shell=True, capture_output=True, text=True,  # turbo-security: allow shell-true -- user-supplied local bench command, documented in TURBO.md
                           cwd=str(cwd) if cwd else None)
        dt = time.perf_counter() - t0
        if r.returncode != 0:
            raise RuntimeError(f"command failed (exit {r.returncode}): "
                               f"{(r.stdout + r.stderr).strip()[-500:]}")
        return dt
    for _ in range(max(0, warmup)):
        once()
    times = [once() for _ in range(max(1, runs))]
    return {"tool": "rattle-turbo", "version": VERSION, "command": command,
            "warmup": warmup, **bench_stats(times)}


def compare_bench(old: dict, new: dict, threshold_pct: float = 5.0) -> dict:
    old_med, new_med = float(old["median"]), float(new["median"])
    change = ((new_med - old_med) / old_med * 100.0) if old_med else 0.0
    if change > threshold_pct:
        verdict = "REGRESSION"
    elif change < -threshold_pct:
        verdict = "IMPROVEMENT"
    else:
        verdict = "NO SIGNIFICANT CHANGE"
    return {"old_median_s": old_med, "new_median_s": new_med,
            "change_pct": round(change, 2), "threshold_pct": threshold_pct,
            "speedup_x": round(old_med / new_med, 3) if new_med else None,
            "verdict": verdict,
            "old_command": old.get("command"), "new_command": new.get("command")}


def cmd_bench(args) -> int:
    command = " ".join(args.command).strip()
    if not command:
        print("bench: give a command after --, e.g. bench --runs 5 -- python3 -c \"pass\"",
              file=sys.stderr)
        return 2
    try:
        data = bench(command, runs=args.runs, warmup=args.warmup,
                     cwd=find_root(Path(args.root) if args.root else None))
    except RuntimeError as exc:
        print(f"bench failed: {exc}", file=sys.stderr)
        return 1
    if args.out:
        Path(args.out).write_text(json.dumps(data, indent=2), encoding="utf-8")
    text = (f"Bench: {command}\n  runs={data['runs']} warmup={data['warmup']}  "
            f"min={data['min']}s median={data['median']}s mean={data['mean']}s "
            f"p95={data['p95']}s max={data['max']}s"
            + (f"\n  saved: {args.out}" if args.out else ""))
    emit(data, args.json, text)
    return 0


def cmd_bench_compare(args) -> int:
    old = json.loads(Path(args.old).read_text(encoding="utf-8"))
    new = json.loads(Path(args.new).read_text(encoding="utf-8"))
    data = compare_bench(old, new, threshold_pct=args.threshold)
    text = (f"Bench compare (median): {data['old_median_s']}s -> {data['new_median_s']}s "
            f"({data['change_pct']:+.2f}%, speedup {data['speedup_x']}x, "
            f"threshold ±{data['threshold_pct']}%)\nVerdict: {data['verdict']}")
    emit(data, args.json, text)
    return 1 if (args.fail_on_regression and data["verdict"] == "REGRESSION") else 0


# --------------------------------------------------------------------------
# audit
# --------------------------------------------------------------------------

SECRET_PATTERNS = [
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("github-pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("private-key", re.compile(r"-----BEGIN (RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("generic-secret-assignment",
     re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*['\"][^'\"]{8,}['\"]")),
    ("bearer-token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{20,}")),
]
TODO_RE = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")


def audit(root: Path, max_scan_bytes: int = 2_000_000) -> dict:
    root = Path(root)
    by_area: dict[str, dict] = {}
    by_ext: dict[str, int] = {}
    largest: list[tuple[int, str]] = []
    todos = {"TODO": 0, "FIXME": 0, "HACK": 0, "XXX": 0}
    secrets: list[dict] = []
    total_files = total_bytes = scanned = 0
    for rel, p in iter_files(root):
        try:
            size = p.stat().st_size
        except OSError:
            continue
        total_files += 1
        total_bytes += size
        area = rel.split("/")[0] if "/" in rel else "(root)"
        slot = by_area.setdefault(area, {"files": 0, "bytes": 0})
        slot["files"] += 1
        slot["bytes"] += size
        ext = p.suffix.lower() or "(none)"
        by_ext[ext] = by_ext.get(ext, 0) + 1
        largest.append((size, rel))
        if size > max_scan_bytes or ext in BINARY_EXTS:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="strict")
        except (OSError, UnicodeDecodeError):
            continue
        scanned += 1
        for m in TODO_RE.finditer(text):
            todos[m.group(1)] += 1
        for lineno, line in enumerate(text.splitlines(), 1):
            for name, pat in SECRET_PATTERNS:
                if pat.search(line):
                    # file + line + pattern name ONLY - never the value.
                    secrets.append({"file": rel, "line": lineno, "pattern": name})
    largest.sort(reverse=True)
    return {
        "root": str(root), "files": total_files, "bytes": total_bytes,
        "mb": round(total_bytes / 1e6, 3), "scanned_text_files": scanned,
        "by_area": dict(sorted(by_area.items())),
        "top_extensions": dict(sorted(by_ext.items(), key=lambda kv: -kv[1])[:15]),
        "largest_files": [{"file": f, "bytes": s, "human": human_bytes(s)}
                           for s, f in largest[:10]],
        "todo_counts": todos, "possible_secrets": secrets,
    }


def cmd_audit(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    data = audit(root)
    lines = [f"Rattle Turbo audit: {data['files']} files, {human_bytes(data['bytes'])} "
             f"({data['scanned_text_files']} text files scanned)", "", "By area:"]
    for area, s in data["by_area"].items():
        lines.append(f"  {area:<14} {s['files']:>7} files  {human_bytes(s['bytes'])}")
    lines += ["", "Largest files:"]
    lines += [f"  {f['human']:>10}  {f['file']}" for f in data["largest_files"]]
    lines += ["", f"TODO/FIXME/HACK/XXX: {data['todo_counts']}",
              f"Possible secrets (file:line only): {len(data['possible_secrets'])}"]
    lines += [f"  {s['file']}:{s['line']} [{s['pattern']}]" for s in data["possible_secrets"][:20]]
    emit(data, args.json, "\n".join(lines))
    return 0



# --------------------------------------------------------------------------
# contracts (proof-contract coverage scan of .rt files, plain text)
# --------------------------------------------------------------------------

_FN_RE = re.compile(r"\bfn\s+[A-Za-z_][A-Za-z0-9_]*")
_CONTRACT_RES = {
    "requires": re.compile(r"\brequires\b"),
    "ensures": re.compile(r"\bensures\b"),
    "total": re.compile(r"#\[total\]"),
    "unsafe": re.compile(r"\bunsafe\b"),
}


def _contract_area(rel: str) -> str:
    parts = rel.split("/")
    if parts[0] in ("rattle", "antt", "x86-model") and len(parts) > 2:
        return "/".join(parts[:2])
    return parts[0] if len(parts) > 1 else "(root)"


def contracts(root: Path) -> dict:
    """Scan .rt files for contract keywords. Heuristic plain-text scan:
    a function counts as 'with contract' when requires/ensures appears in
    the text between its `fn` keyword and the next `fn` (or EOF). This is
    an estimate for coverage tracking, not a proof check."""
    root = Path(root)
    by_area: dict[str, dict] = {}
    per_file: list[dict] = []
    totals = {"files": 0, "functions": 0, "functions_with_contracts": 0,
              "requires": 0, "ensures": 0, "total": 0, "unsafe": 0}
    for rel, path in iter_files(root):
        if not rel.endswith(".rt"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        fn_starts = [m.start() for m in _FN_RE.finditer(text)]
        with_contracts = 0
        for i, start in enumerate(fn_starts):
            end = fn_starts[i + 1] if i + 1 < len(fn_starts) else len(text)
            seg = text[start:end]
            if _CONTRACT_RES["requires"].search(seg) or _CONTRACT_RES["ensures"].search(seg):
                with_contracts += 1
        rec = {"file": rel, "functions": len(fn_starts),
               "functions_with_contracts": with_contracts}
        for key, rx in _CONTRACT_RES.items():
            rec[key] = len(rx.findall(text))
        rec["contracts"] = rec["requires"] + rec["ensures"]
        per_file.append(rec)
        area = _contract_area(rel)
        slot = by_area.setdefault(area, {"files": 0, "functions": 0,
                                         "functions_with_contracts": 0,
                                         "requires": 0, "ensures": 0,
                                         "total": 0, "unsafe": 0})
        slot["files"] += 1
        for key in ("functions", "functions_with_contracts", "requires",
                    "ensures", "total", "unsafe"):
            slot[key] += rec[key]
            totals[key] += rec[key]
        totals["files"] += 1
    for slot in by_area.values():
        slot["contract_coverage"] = round(
            slot["functions_with_contracts"] / slot["functions"], 4) if slot["functions"] else None
    per_file.sort(key=lambda r: (-r["contracts"], r["file"]))
    return {
        "root": str(root), **totals,
        "contract_coverage": round(
            totals["functions_with_contracts"] / totals["functions"], 4) if totals["functions"] else None,
        "by_area": dict(sorted(by_area.items())),
        "largest_by_contracts": per_file[:15],
        "method": "plain-text heuristic scan of .rt files; not a proof check",
    }


def cmd_contracts(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    if getattr(args, "suggest", False):
        return _emit_ai_contracts(root, args)
    data = contracts(root)
    cov = data["contract_coverage"]
    lines = [f"Rattle Turbo contracts: {data['files']} .rt files, "
             f"{data['functions']} functions, "
             f"{data['functions_with_contracts']} with contracts "
             f"({cov:.1%} coverage)" if cov is not None else
             f"Rattle Turbo contracts: {data['files']} .rt files, no functions found",
             f"requires={data['requires']} ensures={data['ensures']} "
             f"#[total]={data['total']} unsafe={data['unsafe']}", "", "By area:"]
    for area, s in data["by_area"].items():
        c = s["contract_coverage"]
        lines.append(f"  {area:<28} {s['files']:>6} files  {s['functions']:>7} fn  "
                     f"coverage {c:.1%}" if c is not None else
                     f"  {area:<28} {s['files']:>6} files  {s['functions']:>7} fn")
    lines += ["", "Largest files by contract count:"]
    lines += [f"  {r['contracts']:>5}  {r['file']}" for r in data["largest_by_contracts"][:10]]
    lines.append(f"({data['method']})")
    emit(data, args.json, "\n".join(lines))
    return 0


# --------------------------------------------------------------------------
# catalog (upstream examples + test programs)
# --------------------------------------------------------------------------

def _dir_stats(path: Path) -> tuple[int, int]:
    files = total = 0
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS
                       and not d.startswith(SKIP_PREFIXES)]
        for name in filenames:
            files += 1
            try:
                total += (Path(dirpath) / name).stat().st_size
            except OSError:
                pass
    return files, total


def catalog(root: Path) -> dict:
    root = Path(root)
    groups = []
    candidates = [
        ("examples", root / "rattle" / "examples"),
        ("examples", root / "examples"),
        ("test-programs", root / "rattle" / "tests" / "programs"),
        ("test-programs", root / "tests" / "programs"),
    ]
    seen: set[Path] = set()
    for category, base in candidates:
        if not base.is_dir() or base.resolve() in seen:
            continue
        seen.add(base.resolve())
        entries = []
        for child in sorted(base.iterdir(), key=lambda c: c.name):
            if child.is_dir():
                files, total = _dir_stats(child)
                entries.append({
                    "name": child.name, "category": category,
                    "path": child.relative_to(root).as_posix(),
                    "files": files, "bytes": total, "human": human_bytes(total),
                    "has_readme": (child / "README.md").is_file(),
                    "has_build": (child / "BUILD.bazel").is_file(),
                })
        groups.append({"category": category,
                       "base": base.relative_to(root).as_posix(),
                       "entries": entries})
    return {"root": str(root), "groups": groups,
            "total_entries": sum(len(g["entries"]) for g in groups)}


def cmd_catalog(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    data = catalog(root)
    lines = [f"Rattle Turbo catalog: {data['total_entries']} entries under {root}"]
    if not data["groups"]:
        lines.append("No examples/ or tests/programs/ directories found here "
                     "(run inside the full fork checkout).")
    for g in data["groups"]:
        lines += ["", f"{g['category']} ({g['base']}/): {len(g['entries'])} entries"]
        for e in g["entries"]:
            lines.append(f"  {e['name']:<28} {e['files']:>5} files  {e['human']:>10}"
                         + ("  README" if e["has_readme"] else "")
                         + ("  BUILD" if e["has_build"] else ""))
    emit(data, args.json, "\n".join(lines))
    return 0


# --------------------------------------------------------------------------
# deps (best-effort Bazel BUILD graph)
# --------------------------------------------------------------------------

_TARGET_RE = re.compile(r'(?m)^\s*([A-Za-z_]\w*)\(\s*(?:#[^\n]*\n\s*)?name\s*=\s*"([^"]+)"')
_LABEL_RE = re.compile(r'"((?:@[\w.\-]+)?//[^"\s]*|:[A-Za-z0-9_\-./]+)"')
_DEPS_BLOCK_RE = re.compile(r"deps\s*=\s*\[(.*?)\]", re.S)


def deps(root: Path) -> dict:
    """Regex best-effort parse of BUILD.bazel/BUILD files. Not a Bazel
    query: macros/generated targets are missed. Labelled as such."""
    root = Path(root)
    targets: list[dict] = []
    label_counts: dict[str, int] = {}
    build_files = 0
    for rel, path in iter_files(root):
        if path.name not in ("BUILD.bazel", "BUILD"):
            continue
        build_files += 1
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        package = rel.rsplit("/", 1)[0] if "/" in rel else ""
        file_labels: list[str] = []
        for block in _DEPS_BLOCK_RE.findall(text):
            file_labels += _LABEL_RE.findall(block)
        for label in file_labels:
            label_counts[label] = label_counts.get(label, 0) + 1
        for rule, name in _TARGET_RE.findall(text):
            targets.append({"target": f"//{package}:{name}" if package else f"//:{name}",
                            "rule": rule, "package": package, "file": rel,
                            "deps_in_file": len(file_labels)})
    most = sorted(label_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
    return {"root": str(root), "build_files": build_files,
            "targets": len(targets),
            "target_list": targets[:200],
            "distinct_dep_labels": len(label_counts),
            "total_dep_references": sum(label_counts.values()),
            "most_depended_upon": [{"label": k, "references": v} for k, v in most],
            "method": "regex best-effort parse; not a bazel query"}


def deps_dot(data: dict) -> str:
    lines = ["digraph rattle_deps {", "  rankdir=LR;"]
    for item in data["most_depended_upon"]:
        label = item["label"].replace('"', "'")
        lines.append(f'  "{label}" [label="{label} ({item["references"]})"];')
    lines.append("}")
    return "\n".join(lines) + "\n"


def cmd_deps(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    data = deps(root)
    if args.dot:
        Path(args.dot).write_text(deps_dot(data), encoding="utf-8")
        data["dot_file"] = args.dot
    lines = [f"Rattle Turbo deps: {data['build_files']} BUILD files, "
             f"{data['targets']} targets, {data['distinct_dep_labels']} distinct "
             f"dep labels, {data['total_dep_references']} references",
             "", "Most depended upon:"]
    lines += [f"  {i['references']:>4}x  {i['label']}" for i in data["most_depended_upon"]]
    if args.dot:
        lines.append(f"DOT graph written: {args.dot}")
    lines.append(f"({data['method']})")
    emit(data, args.json, "\n".join(lines))
    return 0


# --------------------------------------------------------------------------
# report (single-file HTML dashboard)
# --------------------------------------------------------------------------

def build_report(root: Path) -> str:
    import html as _html
    root = Path(root)
    doc = doctor(root)
    aud = audit(root)
    con = contracts(root)
    cache_path = root / CACHE_NAME
    cache_info = "no fingerprint cache yet (run: fingerprint)"
    if cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8")).get("files", {})
            cache_info = f"{len(cached)} files in fingerprint cache ({cache_path.name})"
        except Exception:
            cache_info = "fingerprint cache present but unreadable"
    bench_info = "no bench results found (turbo/bench/results-*.json)"
    bench_files = sorted(p for d in (root / "turbo" / "bench", root / "bench") if d.is_dir() for p in d.glob("results-*.json"))
    if bench_files:
        try:
            bench_info = _html.escape(json.dumps(
                json.loads(bench_files[-1].read_text(encoding="utf-8")), indent=2)[:4000])
            bench_info = f"<pre>{bench_info}</pre>"
        except Exception:
            bench_info = f"bench results present but unreadable: {bench_files[-1].name}"
    esc = _html.escape
    tool_rows = "".join(
        f"<tr><td>{esc(n)}</td><td>{'ok' if t['present'] else 'MISSING'}</td>"
        f"<td>{esc(t['version'] or '-')}</td></tr>"
        for n, t in doc["tools"].items())
    area_rows = "".join(
        f"<tr><td>{esc(a)}</td><td>{s['files']}</td><td>{human_bytes(s['bytes'])}</td></tr>"
        for a, s in aud["by_area"].items())
    cov = con["contract_coverage"]
    cov_text = f"{cov:.1%}" if cov is not None else "n/a"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Rattle Turbo {VERSION} report</title>
<style>body{{font-family:system-ui,sans-serif;margin:2rem;max-width:60rem}}
table{{border-collapse:collapse}}td,th{{border:1px solid #999;padding:.3rem .6rem}}
h1{{font-size:1.4rem}}h2{{font-size:1.1rem;margin-top:1.6rem}}
.warn{{background:#fff3cd;padding:.6rem}}</style></head><body>
<h1>Rattle Turbo {VERSION} — report</h1>
<p>Root: <code>{esc(str(root))}</code></p>
<p class="warn">Upstream Rattle is a research preview, not security audited.
Verified core untouched; this dashboard reports workflow/tooling state only.</p>
<h2>Doctor</h2>
<p>{esc(doc['os'])} ({esc(doc['machine'])}), {doc['cpu_count']} CPUs,
RAM {esc(doc['ram_human'] or '?')}, disk free {esc(doc['disk_free_human'])},
Python {esc(doc['python'])}, compiler built:
{'YES' if doc['rattle_compiler_built'] else 'no'}</p>
<table><tr><th>Tool</th><th>Status</th><th>Version</th></tr>{tool_rows}</table>
<h2>Audit</h2>
<p>{aud['files']} files, {human_bytes(aud['bytes'])},
TODO/FIXME/HACK/XXX: {esc(json.dumps(aud['todo_counts']))},
possible secrets (file:line only): {len(aud['possible_secrets'])}</p>
<table><tr><th>Area</th><th>Files</th><th>Size</th></tr>{area_rows}</table>
<h2>Fingerprint cache</h2><p>{esc(cache_info)}</p>
<h2>Bench results</h2>{bench_info}
<h2>Contracts</h2>
<p>{con['files']} .rt files, {con['functions']} functions,
{con['functions_with_contracts']} with contracts ({cov_text} coverage),
requires={con['requires']}, ensures={con['ensures']},
#[total]={con['total']}, unsafe={con['unsafe']}.
({esc(con['method'])})</p>
</body></html>
"""


def cmd_report(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    html_text = build_report(root)
    out = Path(args.out) if args.out else root / "rattle-turbo-report.html"
    out.write_text(html_text, encoding="utf-8")
    data = {"root": str(root), "report": str(out), "bytes": len(html_text.encode())}
    emit(data, args.json, f"Report written: {out} ({human_bytes(data['bytes'])}, "
                           "single file, no external assets)")
    return 0


# --------------------------------------------------------------------------
# watch (polling change detector -> incremental plan)
# --------------------------------------------------------------------------

WATCH_NAME = ".rattle-turbo-watch.json"


def watch_snapshot(root: Path) -> dict:
    snap = {}
    for rel, path in iter_files(root):
        if rel in (WATCH_NAME, CACHE_NAME):
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        snap[rel] = [st.st_size, st.st_mtime_ns]
    return snap


def watch_once(root: Path) -> dict:
    root = Path(root)
    state_path = root / WATCH_NAME
    old: dict = {}
    if state_path.is_file():
        try:
            old = json.loads(state_path.read_text(encoding="utf-8")).get("files", {})
        except Exception:
            old = {}
    new = watch_snapshot(root)
    baseline = not old
    changed = [] if baseline else sorted(
        [r for r in new if old.get(r) != new[r]] +
        [r for r in old if r not in new])
    try:
        state_path.write_text(json.dumps(
            {"tool": "rattle-turbo", "version": VERSION, "files": new},
            sort_keys=True), encoding="utf-8")
    except OSError:
        pass
    return {"root": str(root), "baseline": baseline, "files": len(new),
            "changed_files": changed, "plan": build_plan(changed)}


def cmd_watch(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    if args.once:
        data = watch_once(root)
        if data["baseline"]:
            text = (f"Watch baseline recorded: {data['files']} files. "
                    "Run again after edits to see the incremental plan.")
        elif not data["changed_files"]:
            text = f"Watch: no changes ({data['files']} files)."
        else:
            text = (f"Watch: {len(data['changed_files'])} changed file(s)\n"
                    + "\n".join(f"  {f}" for f in data["changed_files"])
                    + f"\nVerdict: {data['plan']['verdict']}")
        emit(data, args.json, text)
        return 0
    print(f"Watching {root} every {args.interval}s (Ctrl+C to stop)...")
    try:
        while True:
            data = watch_once(root)
            if data["changed_files"]:
                print(f"[{time.strftime('%H:%M:%S')}] "
                      f"{len(data['changed_files'])} changed: "
                      + ", ".join(data["changed_files"][:10]))
                print(f"  Verdict: {data['plan']['verdict']}")
                for step in data["plan"]["steps"]:
                    for cmd in step["commands"]:
                        print(f"  $ {cmd}")
            time.sleep(max(0.2, args.interval))
    except KeyboardInterrupt:
        print("Watch stopped.")
    return 0




# --------------------------------------------------------------------------
# upstream-status / selftest / quickstart (Fork Upgrade v4.0.0)
# --------------------------------------------------------------------------

def load_lock(root: Path) -> tuple[dict, Path | None]:
    """Read turbo/upstream.lock.json (fork layout), gracefully if absent."""
    candidates = [Path(root) / "turbo" / "upstream.lock.json",
                  Path(__file__).resolve().parent / "upstream.lock.json",
                  Path(root) / "upstream.lock.json"]
    for cand in candidates:
        try:
            if cand.is_file():
                return json.loads(cand.read_text(encoding="utf-8")), cand
        except Exception:
            return {}, cand
    return {}, None


def _git(root: Path, *argv: str) -> str | None:
    if not shutil.which("git"):
        return None
    try:
        r = subprocess.run(["git", "-C", str(root), *argv],
                           capture_output=True, text=True, timeout=15)
        out = r.stdout.strip()
        return out if r.returncode == 0 and out else None
    except Exception:
        return None


def upstream_status(root: Path) -> dict:
    """Pinned upstream commit vs local HEAD. Offline; git optional.

    Never contacts the network and never modifies anything. Ancestry is
    only claimed when git can prove it from local objects.
    """
    root = Path(root)
    lock, lock_path = load_lock(root)
    pinned = lock.get("commit") or lock.get("pinned_commit") or PINNED_COMMIT
    head = _git(root, "rev-parse", "HEAD")
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    origin = _git(root, "remote", "get-url", "origin")
    core = core_status(root)
    if head is None:
        relation = "unknown (no git, not a git checkout, or no commits yet)"
    elif head == pinned:
        relation = "HEAD is exactly the pinned upstream commit"
    elif _is_ancestor(root, pinned, "HEAD"):
        relation = "pinned commit is an ancestor of HEAD (fork commits on top of upstream)"
    elif _is_ancestor(root, "HEAD", pinned):
        relation = "HEAD is an ancestor of the pinned commit (checkout is behind the pin)"
    else:
        relation = ("HEAD differs from the pinned commit; ancestry not provable "
                    "from local git objects (fetch upstream to compare)")
    return {
        "tool": "rattle-turbo", "version": VERSION, "edition": EDITION,
        "fork": lock.get("fork", FORK_REPO),
        "based_on": lock.get("based_on", UPSTREAM_REPO),
        "pinned_commit": pinned,
        "lock_file": str(lock_path) if lock_path else None,
        "lock_found": lock_path is not None,
        "local_head": head, "branch": branch, "origin": origin,
        "relation": relation, "core_dirs": core,
        "core_complete": all(core.values()),
        "root": str(root), "network_used": False,
    }


def _is_ancestor(root: Path, anc: str, desc: str) -> bool:
    if not shutil.which("git"):
        return False
    try:
        r = subprocess.run(["git", "-C", str(root), "merge-base",
                            "--is-ancestor", anc, desc],
                           capture_output=True, text=True, timeout=15)
        return r.returncode == 0
    except Exception:
        return False


def cmd_upstream_status(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    data = upstream_status(root)
    lines = [
        f"Rattle Turbo {VERSION} ({EDITION}) - upstream-status",
        f"Fork: {data['fork']}   Based on: {data['based_on']}",
        f"Pinned upstream commit: {data['pinned_commit']}",
        f"Lock file: {data['lock_file'] or 'NOT FOUND (using built-in pin)'}",
        f"Local HEAD: {data['local_head'] or 'unknown (git unavailable / not a checkout)'}",
        f"Branch: {data['branch'] or '-'}   Origin: {data['origin'] or '-'}",
        f"Relation: {data['relation']}",
        "Core dirs: " + ", ".join(
            f"{d}/={'present' if ok else 'MISSING'}"
            for d, ok in data["core_dirs"].items()),
        "Offline check only: no network used, nothing modified. "
        "To sync with upstream, fetch anthropics/rattle in git yourself "
        "and review the diff before merging - verified core changes "
        "must come from upstream, not from this layer.",
    ]
    emit(data, args.json, "\n".join(lines))
    return 0


def selftest(root: Path | None = None) -> dict:
    """Smoke-test the turbo layer in a temp fixture. Writes nothing to
    the repo; does not build or run the Rattle compiler."""
    checks: list[dict] = []

    def record(name, fn):
        try:
            detail = fn()
            checks.append({"name": name, "status": "PASS", "detail": str(detail)})
        except Exception as exc:  # report, do not crash the smoke run
            checks.append({"name": name, "status": "FAIL", "detail": repr(exc)})

    with tempfile.TemporaryDirectory(prefix="rattle-turbo-selftest-") as td:
        fx = Path(td)
        for d in CORE_DIRS:
            (fx / d).mkdir()
        (fx / "turbo").mkdir()
        (fx / "turbo" / "upstream.lock.json").write_text(json.dumps(
            {"fork": FORK_REPO, "based_on": UPSTREAM_REPO,
             "commit": PINNED_COMMIT, "edition": EDITION}), encoding="utf-8")
        (fx / "rattle" / "examples" / "hello").mkdir(parents=True)
        (fx / "rattle" / "examples" / "hello" / "main.rt").write_text(
            "fn main() requires true ensures true { }\n", encoding="utf-8")
        (fx / "LICENSE").write_text("Apache-2.0 fixture\n", encoding="utf-8")
        (fx / "NOTICE").write_text("fixture\n", encoding="utf-8")
        (fx / "TURBO.md").write_text("# fixture\n", encoding="utf-8")
        (fx / "turbo" / "tests").mkdir()
        (fx / "turbo" / "tests" / "test_fixture.py").write_text(
            "# fixture\n", encoding="utf-8")
        (fx / "turbo" / "__init__.py").write_text(
            f'__version__ = "{VERSION}"\n', encoding="utf-8")
        (fx / "rattle" / "BUILD.bazel").write_text(
            'rattle_library(name = "hello", deps = ["//library/std"])\n',
            encoding="utf-8")

        record("find-root-fixture",
               lambda: (_ for _ in ()).throw(AssertionError(find_root(fx)))
               if find_root(fx) != fx.resolve() else fx)
        record("plan-docs-fast-path",
               lambda: "no compiler build" if not build_plan(["README.md"])
               ["needs_compiler_build"] else (_ for _ in ()).throw(
                   AssertionError("docs plan needs compiler")))
        record("plan-turbo-fast-path",
               lambda: "turbo" if area_of("turbo/rattle_turbo.py") == "turbo"
               else (_ for _ in ()).throw(AssertionError("area")))
        record("fingerprint-fixture",
               lambda: f"{fingerprint(fx, jobs=2, use_cache=False)['files']} files")
        record("contracts-fixture",
               lambda: f"{contracts(fx)['functions']} fn scanned")
        record("catalog-fixture",
               lambda: f"{catalog(fx)['total_entries']} entries")
        record("deps-fixture",
               lambda: f"{deps(fx)['targets']} targets")
        record("upstream-status-fixture",
               lambda: upstream_status(fx)["relation"])
        record("doctor-shape",
               lambda: f"{len(doctor(fx)['checks'])} checks")
        record("bench-stats",
               lambda: f"median {bench_stats([0.1, 0.2, 0.3])['median']}s")
        record("security-scan-fixture",
               lambda: "clean" if security_scan(fx)["ok"]
               else (_ for _ in ()).throw(AssertionError("scan findings")))
        record("explain-fixture",
               lambda: f"{explain(fx)['total_files']} files mapped")
        record("sync-status-fixture",
               lambda: sync_status(fx)["relation"])
        record("pr-ready-fixture",
               lambda: pr_ready(fx)["verdict"])
        record("ai-scaffold-fixture",
               lambda: "requires" if "requires" in ai_scaffold(
                   "safe_divide", "divide safely")["content"]
               else (_ for _ in ()).throw(AssertionError("scaffold")))
        record("ai-contracts-fixture",
               lambda: f"{ai_contracts(fx)['missing_count']} missing-contract fn")
        record("ai-explain-fixture",
               lambda: f"{ai_explain(fx / 'rattle' / 'examples' / 'hello' / 'main.rt')['function_count']} fn explained")
        record("lint-rt-fixture",
               lambda: f"{lint_rt(fx)['finding_count']} lint findings")
        record("bench-self-fixture",
               lambda: f"warm {bench_self(files=40)['fingerprint_warm']['cache_hits']} cache hits")
    failed = [c for c in checks if c["status"] != "PASS"]
    return {"tool": "rattle-turbo", "version": VERSION, "edition": EDITION,
            "checks": checks, "passed": len(checks) - len(failed),
            "failed": len(failed), "ok": not failed,
            "note": "Turbo-layer smoke only; the Rattle compiler was not built or run."}


def cmd_selftest(args) -> int:
    root = find_root(Path(args.root) if getattr(args, "root", None) else None)
    data = selftest(root)
    lines = [f"Rattle Turbo {VERSION} ({EDITION}) - selftest: "
             f"{data['passed']} passed, {data['failed']} failed"]
    lines += [f"  [{c['status']}] {c['name']:<26} {c['detail']}"
              for c in data["checks"]]
    lines.append(data["note"])
    emit(data, args.json, "\n".join(lines))
    return 0 if data["ok"] else 1


def quickstart(root: Path) -> dict:
    """Prerequisites + first commands. Facts already recorded in this
    layer's doctor/plan hints; exact upstream steps live in README.md."""
    core = core_status(root)
    return {
        "tool": "rattle-turbo", "version": VERSION, "edition": EDITION,
        "fork": FORK_REPO, "based_on": UPSTREAM_REPO,
        "pinned_commit": PINNED_COMMIT, "core_dirs": core,
        "turbo_commands": [
            "python3 turbo/rattle_turbo.py doctor",
            "python3 turbo/rattle_turbo.py upstream-status",
            "python3 turbo/rattle_turbo.py explain",
            "python3 turbo/rattle_turbo.py pr-ready",
            "python3 turbo/rattle_turbo.py security-scan",
            "python3 turbo/rattle_turbo.py selftest",
            "python3 -m unittest discover -s turbo/tests -v",
            "python3 turbo/rattle_turbo.py plan --files README.md",
        ],
        "compiler_prerequisites": [
            "x86-64 Linux for the Rattle compiler (Windows: use WSL2 Ubuntu; turbo itself runs natively on Windows)",
            "RAM: 16 GiB to use Rattle, 32 GiB recommended to bootstrap from source",
            "Disk: ~10 GB to use Rattle, ~100 GB for the full test suite",
            "Bazelisk on PATH as `bazel`; Rust via rustup (+ x86_64-unknown-linux-musl target for AnTT); gcc/clang; Lean `lake` only for x86-model parts",
            "Bootstrapping the compiler from source takes hours (upstream: 4-6 h on 12 cores) - check for rattle/build/rattle before starting",
        ],
        "verify_in_upstream_docs": [
            "README.md (fork root) - upstream overview and pointers",
            "rattle/README.md#building-from-source - exact compiler build steps (do not guess them)",
            "AGENTS.md / CLAUDE.md - upstream agent/contributor rules for this repo",
            "TURBO.md - what this additive layer does and does not do",
        ],
        "note": ("Turbo commands above need only Python 3.10+. Compiler "
                 "prerequisites are summaries - always confirm exact "
                 "commands in the upstream README before a long build."),
    }


def cmd_quickstart(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    data = quickstart(root)
    lines = [f"Rattle Turbo {VERSION} ({EDITION}) - quickstart",
             f"Fork {data['fork']} of {data['based_on']} @ {data['pinned_commit']}",
             "Core dirs: " + ", ".join(
                 f"{d}/={'present' if ok else 'MISSING'}"
                 for d, ok in data["core_dirs"].items()),
             "", "Turbo layer (Python 3.10+ only, zero dependencies):"]
    lines += [f"  $ {c}" for c in data["turbo_commands"]]
    lines += ["", "Compiler prerequisites (summary - verify in README):"]
    lines += [f"  - {p}" for p in data["compiler_prerequisites"]]
    lines += ["", "Read first:"]
    lines += [f"  - {p}" for p in data["verify_in_upstream_docs"]]
    lines += ["", data["note"]]
    emit(data, args.json, "\n".join(lines))
    return 0



# --------------------------------------------------------------------------
# v5.0.0 "Upstream-PR-Ready": security-scan / pr-ready / explain /
# sync-status / bench-self
#
# Design notes (so the self-scan is genuinely clean, not gamed):
# - Dangerous-call patterns are assembled from fragments, so this file
#   does not itself contain the literal trigger text it searches for.
# - The two intentional shell invocations (check/bench run commands the
#   *user* typed, locally) carry an explicit allow comment on the same
#   line; the scanner counts them as "allowed" and reports the count.
#   Nothing else is allowlisted.
# - Secret findings report file:line + pattern name only, never values.
# --------------------------------------------------------------------------

UPSTREAM_ROOT_FILES = {"AGENTS.md", "CLAUDE.md", "LICENSE", "NOTICE",
                       "README.md"}
UPSTREAM_DIRS = ("antt/", "rattle/", "x86-model/", "skills/")
ALLOW_MARKER = "turbo-security: allow"

# Extra secret shapes beyond SECRET_PATTERNS (audit). Fragments are
# concatenated so the definitions do not match themselves.
EXTRA_SECRET_PATTERNS = [
    ("openai-style-key", re.compile(r"\bsk-" + r"[A-Za-z0-9]{20,}\b")),
    ("slack-token", re.compile(r"\bxox" + r"[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("aws-secret-assignment", re.compile(
        r"(?i)aws[_-]?secret[_-]?access[_-]?key\s*[:=]\s*['\"][^'\"]{16,}['\"]")),
    ("jwt", re.compile(r"\beyJ" + r"[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b")),
]
# Dangerous Python calls. Fragment-built; see design notes above.
DANGEROUS_PATTERNS = [
    ("eval-call", re.compile(r"\bev" + r"al\s*\(")),
    ("exec-call", re.compile(r"\bex" + r"ec\s*\(")),
    ("os-system", re.compile(r"\bos\.sys" + r"tem\s*\(")),
    ("shell-true", re.compile(r"shell" + r"\s*=\s*True")),
    ("pickle-loads", re.compile(r"\bpick" + r"le\.loads?\s*\(")),
    ("marshal-loads", re.compile(r"\bmarsh" + r"al\.loads?\s*\(")),
    ("yaml-unsafe-load", re.compile(r"\byaml\.load\s*\((?![^)]*SafeLoader)")),
]
_SCAN_TEXT_EXTS = {".py", ".md", ".txt", ".json", ".yml", ".yaml", ".toml",
                   ".cfg", ".ini", ".sh", ".bat", ".rt", ".rs", ".lean",
                   ".bazel", ".bzl", ""}


def security_scan(root: Path, scope: str = "turbo",
                  max_files: int = 20000,
                  max_file_bytes: int = 2_000_000) -> dict:
    """Scan for hardcoded secrets + dangerous calls. File:line only.

    scope="turbo" scans <root>/turbo (falling back to root if there is no
    turbo/ dir, e.g. scanning the layer package itself); scope="root"
    scans the whole tree, bounded by max_files. Dangerous-call patterns
    apply to .py files; secret patterns to text files. A line carrying
    the allow marker is counted as allowed, not a finding.
    Exit-code semantics (CLI): 0 = clean, 1 = findings present.
    """
    root = Path(root)
    base = root / "turbo" if scope == "turbo" and (root / "turbo").is_dir() else root
    findings: list[dict] = []
    allowed = scanned = seen = 0
    truncated = False
    for rel, path in iter_files(base):
        seen += 1
        if seen > max_files:
            truncated = True
            break
        display = path.relative_to(root).as_posix() if _is_within(path, root) else rel
        if path.name.startswith(".env") and path.name != ".env.example":
            findings.append({"file": display, "line": 0,
                             "pattern": "env-file-present",
                             "category": "secret"})
            continue
        if path.suffix.lower() not in _SCAN_TEXT_EXTS:
            continue
        try:
            if path.stat().st_size > max_file_bytes:
                continue
            text = path.read_text(encoding="utf-8", errors="strict")
        except (OSError, UnicodeDecodeError):
            continue
        scanned += 1
        is_py = path.suffix.lower() == ".py"
        for lineno, line in enumerate(text.splitlines(), 1):
            pats = [(n, p, "secret") for n, p in SECRET_PATTERNS]
            pats += [(n, p, "secret") for n, p in EXTRA_SECRET_PATTERNS]
            if is_py:
                pats += [(n, p, "dangerous-call") for n, p in DANGEROUS_PATTERNS]
            for name, pat, category in pats:
                if pat.search(line):
                    if ALLOW_MARKER in line:
                        allowed += 1
                    else:
                        findings.append({"file": display, "line": lineno,
                                         "pattern": name,
                                         "category": category})
    return {
        "tool": "rattle-turbo", "version": VERSION, "edition": EDITION,
        "root": str(root), "scope": scope, "scan_base": str(base),
        "files_seen": seen, "files_scanned": scanned,
        "truncated": truncated, "max_files": max_files,
        "findings": findings, "finding_count": len(findings),
        "allowed_count": allowed, "ok": not findings,
        "note": ("file:line + pattern name only; secret values are never "
                 "printed. Allowlisted lines carry an explicit "
                 f"'{ALLOW_MARKER}' comment and are counted, not hidden."),
    }


def _is_within(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except Exception:
        return False


def cmd_security_scan(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    data = security_scan(root, scope=args.scope, max_files=args.max_files)
    lines = [f"Rattle Turbo {VERSION} ({EDITION}) - security-scan "
             f"(scope={data['scope']})",
             f"Scanned {data['files_scanned']} text files under "
             f"{data['scan_base']}"
             + (" (TRUNCATED at max-files bound)" if data["truncated"] else ""),
             f"Findings: {data['finding_count']}   "
             f"Explicitly allowed lines: {data['allowed_count']}"]
    lines += [f"  [{f['category']}] {f['file']}:{f['line']} [{f['pattern']}]"
              for f in data["findings"][:50]]
    lines.append("CLEAN - no hardcoded secrets or dangerous calls found."
                 if data["ok"] else
                 "FINDINGS PRESENT - review each file:line above.")
    lines.append(data["note"])
    lines.append("Exit code: 0 = clean, 1 = findings.")
    emit(data, args.json, "\n".join(lines))
    return 0 if data["ok"] else 1


def _git_lines(root: Path, *argv: str) -> list[str] | None:
    if not shutil.which("git"):
        return None
    try:
        r = subprocess.run(["git", "-C", str(root), *argv],
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return None
        return [l for l in r.stdout.splitlines() if l.strip()]
    except Exception:
        return None


def _git_ok(root: Path, *argv: str) -> bool:
    if not shutil.which("git"):
        return False
    try:
        r = subprocess.run(["git", "-C", str(root), *argv],
                           capture_output=True, text=True, timeout=15)
        return r.returncode == 0
    except Exception:
        return False


def is_upstream_path(path: str) -> bool:
    p = path.replace("\\", "/").lstrip("./")
    return p in UPSTREAM_ROOT_FILES or p.startswith(UPSTREAM_DIRS)


def classify_additive(entries: list[tuple[str, str]]) -> dict:
    """Pure classifier for (git-status, path) pairs vs the upstream pin.

    Added files outside upstream paths = the additive layer (OK).
    Anything added/modified/deleted/renamed inside an upstream path =
    a core violation (FAIL). Modifying fork-layer files is normal
    development (info, not a violation).
    """
    added_layer, violations, layer_changes = [], [], []
    for status, path in entries:
        code = status.strip()[:1].upper()
        if code in ("A", "?"):
            (violations if is_upstream_path(path) else added_layer).append(path)
        elif code in ("M", "D", "R", "T", "C"):
            (violations if is_upstream_path(path) else layer_changes).append(path)
    return {"added_layer_files": sorted(set(added_layer)),
            "core_violations": sorted(set(violations)),
            "layer_changes": sorted(set(layer_changes)),
            "additive_only": not violations}


def _diff_entries(root: Path, pinned: str) -> tuple[list[tuple[str, str]] | None, str]:
    """Name-status vs pinned commit + working tree. (None, reason) when
    git or the pinned object is unavailable - caller reports WARN."""
    if not shutil.which("git"):
        return None, "git not found"
    if not _git_ok(root, "rev-parse", "--git-dir"):
        return None, "not a git checkout"
    if not _git_ok(root, "cat-file", "-e", f"{pinned}^{{commit}}"):
        return None, (f"pinned commit {pinned[:12]} not in local git "
                      "objects (fetch upstream to prove the diff)")
    entries: list[tuple[str, str]] = []
    for argv in (("diff", "--name-status", pinned, "HEAD"),
                 ("diff", "--name-status", "HEAD")):
        for line in _git_lines(root, *argv) or []:
            parts = line.split("\t")
            if len(parts) >= 2:
                entries.append((parts[0], parts[-1]))
                if parts[0].startswith("R") and len(parts) >= 3:
                    entries.append(("D", parts[1]))
    for line in _git_lines(root, "ls-files", "--others",
                           "--exclude-standard") or []:
        entries.append(("?", line.strip()))
    return entries, "git diff vs pinned commit + working tree"


def pr_ready(root: Path) -> dict:
    """Upstream-PR readiness scorecard. Offline; modifies nothing.

    Verdict: READY (no FAIL, additive proven), READY-WITH-WARNINGS (no
    FAIL, some checks unprovable offline), NOT-READY (a FAIL exists).
    Whether Anthropic merges anything is Anthropic's decision; this
    only proves the change is additive, clean, and tested locally.
    """
    root = Path(root)
    lock, lock_path = load_lock(root)
    pinned = lock.get("commit") or PINNED_COMMIT
    checks: list[dict] = []

    def check(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})

    entries, how = _diff_entries(root, pinned)
    classified = None
    if entries is None:
        check("additive-only-diff", "WARN",
              f"cannot prove offline: {how}. Not counted as PASS.")
    else:
        classified = classify_additive(entries)
        if classified["core_violations"]:
            check("additive-only-diff", "FAIL",
                  "upstream core paths touched: "
                  + ", ".join(classified["core_violations"][:10]))
        else:
            check("additive-only-diff", "PASS",
                  f"{how}: {len(classified['added_layer_files'])} added "
                  "layer files, 0 upstream core paths touched")
    scan = security_scan(root, scope="turbo")
    check("security-scan", "PASS" if scan["ok"] else "FAIL",
          f"{scan['finding_count']} findings in turbo layer "
          f"({scan['allowed_count']} explicitly allowed lines, "
          f"{scan['files_scanned']} files scanned)")
    has_license = (root / "LICENSE").is_file()
    has_notice = (root / "NOTICE").is_file()
    if has_license and has_notice:
        check("license-notice", "PASS", "LICENSE + NOTICE present at root")
    else:
        check("license-notice", "WARN",
              "LICENSE/NOTICE not both at this root (expected in the "
              "additive-only package dir; present in the full fork)")
    test_files = sorted((root / "turbo" / "tests").glob("test_*.py")) \
        if (root / "turbo" / "tests").is_dir() else []
    check("tests-present", "PASS" if test_files else "FAIL",
          f"{len(test_files)} test file(s) under turbo/tests/"
          if test_files else "no turbo/tests/test_*.py found")
    check("ci-workflow",
          "PASS" if (root / ".github" / "workflows" / "turbo-ci.yml").is_file()
          else "WARN",
          ".github/workflows/turbo-ci.yml"
          if (root / ".github" / "workflows" / "turbo-ci.yml").is_file()
          else "turbo CI workflow not found at this root")
    core = core_status(root)
    check("core-dirs", "PASS" if all(core.values()) else "WARN",
          ", ".join(f"{d}/={'present' if ok else 'MISSING'}"
                    for d, ok in core.items())
          + ("" if all(core.values()) else
             " (additive package dir; run in full fork for PASS)"))
    check("upstream-lock",
          "PASS" if lock_path and pinned == PINNED_COMMIT else "WARN",
          f"pin {pinned[:12]} via {lock_path or 'built-in default'}")
    init_py = root / "turbo" / "__init__.py"
    version_ok = init_py.is_file() and VERSION in init_py.read_text(
        encoding="utf-8", errors="ignore")
    check("version-consistency", "PASS" if version_ok else "WARN",
          f"turbo/__init__.py declares {VERSION}" if version_ok
          else f"could not confirm {VERSION} in turbo/__init__.py")
    check("turbo-docs",
          "PASS" if (root / "TURBO.md").is_file() else "WARN",
          "TURBO.md at root" if (root / "TURBO.md").is_file()
          else "TURBO.md not at this root")
    fails = [c for c in checks if c["status"] == "FAIL"]
    warns = [c for c in checks if c["status"] == "WARN"]
    verdict = ("NOT-READY" if fails else
               "READY-WITH-WARNINGS" if warns else "READY")
    return {
        "tool": "rattle-turbo", "version": VERSION, "edition": EDITION,
        "root": str(root), "fork": FORK_REPO, "based_on": UPSTREAM_REPO,
        "pinned_commit": pinned, "checks": checks,
        "pass": len(checks) - len(fails) - len(warns),
        "warn": len(warns), "fail": len(fails), "verdict": verdict,
        "classified_diff": classified,
        "security": {"finding_count": scan["finding_count"],
                     "allowed_count": scan["allowed_count"]},
        "network_used": False,
        "note": ("Local readiness only. Merging is upstream maintainers' "
                 "decision; no endorsement is claimed or implied."),
    }


def pr_body(root: Path, data: dict | None = None) -> str:
    """Professional upstream PR description with real local evidence."""
    data = data or pr_ready(root)
    st = selftest()
    check_lines = "\n".join(
        f"- [{c['status']}] {c['name']}: {c['detail']}"
        for c in data["checks"])
    return f"""# Rattle Turbo: additive developer-workflow layer (zero-dependency)

## Summary

This PR proposes **Rattle Turbo v{VERSION}**, a purely additive
developer-workflow layer in `turbo/` (plus `TURBO.md`, CI, and GitHub
templates). It does not modify the verified compiler, AnTT, the x86
model, or any existing upstream file.

Author: **Shiboshree Roy** (@shiboshreeroydev, Qodora Software Solution
Service Ltd., Bangladesh), developed in the fork
https://github.com/{FORK_REPO} against pinned upstream commit
`{data['pinned_commit']}`.

## What it adds

- `doctor` / `explain` / `quickstart` — readiness + project map for new
  contributors (PASS/WARN/FAIL, no compiler build attempted).
- `plan` — incremental planner: docs-only/Turbo-only changes need no
  compiler build; core changes get narrow Bazel targets.
- `fingerprint` — parallel blake2b tree hash with a path+size+mtime
  cache; unchanged files skip hashing on warm runs.
- `contracts` / `catalog` / `deps` / `audit` / `report` — plain-text
  coverage, examples, BUILD graph, repo health (no compiler needed).
- AI-agent layer: `ai-scaffold`, `ai-contracts`, `ai-explain`,
  `lint-rt`, examples + `turbo/docs/AI-AGENT-GUIDE.md` — makes Rattle
  easier for AI agents to write *with contracts*, never weaker ones.
- `pr-ready` / `security-scan` / `sync-status` — this PR's own evidence
  tooling: additive-diff proof, secret/dangerous-call scan, fork sync.
- CI (`.github/workflows/turbo-ci.yml`) proving the layer on Python
  3.10 + 3.12 in about a minute, plus PR/issue templates.

## Additive guarantee

`pr-ready` diffs against the pinned upstream commit and FAILs if any
path under `antt/`, `rattle/`, `x86-model/`, `skills/`, or the upstream
root files (`AGENTS.md`, `CLAUDE.md`, `LICENSE`, `NOTICE`, `README.md`)
is added, modified, deleted, or renamed. Local scorecard at generation
time: **{data['verdict']}** ({data['pass']} PASS / {data['warn']} WARN /
{data['fail']} FAIL).

{check_lines}

## Test evidence (measured locally, reproducible)

- `python3 -m unittest discover -s turbo/tests -v` — full Turbo suite
  (author: paste the run summary / CI link here before submitting).
- `python3 turbo/rattle_turbo.py selftest` — {st['passed']} passed,
  {st['failed']} failed at generation time.
- `python3 turbo/rattle_turbo.py security-scan` —
  {data['security']['finding_count']} findings
  ({data['security']['allowed_count']} explicitly allowed, commented
  shell invocations for user-typed local commands).
- `python3 turbo/rattle_turbo.py bench-self` — fixture fingerprint
  cold/warm numbers; see `turbo/docs/BENCHMARKS.md` for methodology.
  Workflow speed only; no compiler-speed claim.

## How to review

1. Confirm the diff is additive-only (Files changed tab, or run
   `pr-ready` locally).
2. Skim `TURBO.md` for honest framing: upstream is a research preview,
   not security audited; verified core untouched.
3. Run the test command above; check CI is green.
4. Suggested split if preferred: (1) CI + templates, (2) `turbo/`
   tooling, (3) docs — see `turbo/docs/UPSTREAM-PR.md`.

## Honest limits

Zero dependencies (Python 3.10+ stdlib). Does not build or speed up
the compiler itself. Heuristic text scans are labelled as such, not
proofs. Happy to split, rename, or drop parts per maintainer preference.
"""


def cmd_pr_ready(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    data = pr_ready(root)
    if args.write_pr_body:
        Path(args.write_pr_body).write_text(pr_body(root, data),
                                            encoding="utf-8")
        data["pr_body_written"] = args.write_pr_body
    lines = [f"Rattle Turbo {VERSION} ({EDITION}) - pr-ready",
             f"Fork {data['fork']} vs pinned {data['based_on']} @ "
             f"{data['pinned_commit'][:12]}",
             f"Verdict: {data['verdict']}  ({data['pass']} PASS / "
             f"{data['warn']} WARN / {data['fail']} FAIL)", ""]
    lines += [f"  [{c['status']}] {c['name']:<22} {c['detail']}"
              for c in data["checks"]]
    if args.write_pr_body:
        lines.append(f"PR body written: {args.write_pr_body}")
    lines.append(data["note"])
    emit(data, args.json, "\n".join(lines))
    return 1 if data["verdict"] == "NOT-READY" else 0


_LAYOUT_NOTES = {
    "antt": "AnTT proof assistant (Rust/Cargo); bootstraps the compiler",
    "rattle": "Rattle compiler + library + examples/tests (Bazel)",
    "x86-model": "formal x86 model (Lean/AnTT)",
    "skills": "upstream agent skills (read matching SKILL.md first)",
    "turbo": "Rattle Turbo additive layer (this tool, Python stdlib)",
    ".github": "CI workflows + PR/issue templates (Turbo additions)",
}


def explain(root: Path, max_files: int = 100000) -> dict:
    """Bounded project map. Honest when core dirs are missing."""
    root = Path(root)
    by_ext: dict[str, int] = {}
    top: dict[str, dict] = {}
    total = total_bytes = 0
    truncated = False
    for rel, path in iter_files(root):
        total += 1
        if total > max_files:
            truncated = True
            break
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        total_bytes += size
        ext = path.suffix.lower() or "(none)"
        by_ext[ext] = by_ext.get(ext, 0) + 1
        head = rel.split("/")[0] if "/" in rel else "(root)"
        slot = top.setdefault(head, {"files": 0, "bytes": 0})
        slot["files"] += 1
        slot["bytes"] += size
    core = core_status(root)
    layout = []
    for name in sorted(top, key=lambda n: -top[n]["files"]):
        layout.append({"path": name, "files": top[name]["files"],
                       "bytes": top[name]["bytes"],
                       "human": human_bytes(top[name]["bytes"]),
                       "note": _LAYOUT_NOTES.get(name, "")})
    return {
        "tool": "rattle-turbo", "version": VERSION, "edition": EDITION,
        "root": str(root), "total_files": total,
        "total_bytes": total_bytes, "human": human_bytes(total_bytes),
        "truncated": truncated, "max_files": max_files,
        "core_dirs": core, "core_complete": all(core.values()),
        "layout": layout,
        "top_extensions": dict(sorted(by_ext.items(),
                                      key=lambda kv: -kv[1])[:15]),
        "where_things_live": {
            "compiler": "rattle/ (build output: rattle/build/rattle)",
            "antt": "antt/ (Cargo; musl target needed to bootstrap)",
            "x86_model": "x86-model/ (Lean lake build)",
            "turbo": "turbo/rattle_turbo.py (this CLI)",
            "docs_first": ["README.md", "AGENTS.md", "TURBO.md",
                           "rattle/README.md#building-from-source"],
        },
        "first_commands": [
            "python3 turbo/rattle_turbo.py doctor",
            "python3 turbo/rattle_turbo.py quickstart",
            "python3 turbo/rattle_turbo.py upstream-status",
            "python3 turbo/rattle_turbo.py plan --files README.md",
            "python3 -m unittest discover -s turbo/tests -v",
        ],
        "note": ("Counts are bounded and skip .git/build outputs. "
                 + ("" if all(core.values()) else
                    "Core dirs missing here: this looks like the "
                    "additive package dir, not the full fork checkout.")),
    }


def cmd_explain(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    data = explain(root, max_files=args.max_files)
    lines = [f"Rattle Turbo {VERSION} ({EDITION}) - explain",
             f"Root: {data['root']}",
             f"Files: {data['total_files']} ({data['human']})"
             + (" [truncated at bound]" if data["truncated"] else ""),
             "Core dirs: " + ", ".join(
                 f"{d}/={'present' if ok else 'MISSING'}"
                 for d, ok in data["core_dirs"].items()),
             "", "Layout (by file count):"]
    lines += [f"  {e['path']:<14} {e['files']:>7} files  {e['human']:>10}"
              + (f"  - {e['note']}" if e["note"] else "")
              for e in data["layout"]]
    lines += ["", "Top extensions: "
              + ", ".join(f"{k}={v}" for k, v in
                          list(data["top_extensions"].items())[:10]),
              "", "Where things live:"]
    lines += [f"  {k}: {v}" for k, v in data["where_things_live"].items()
              if isinstance(v, str)]
    lines += ["", "First commands:"]
    lines += [f"  $ {c}" for c in data["first_commands"]]
    lines.append(data["note"])
    emit(data, args.json, "\n".join(lines))
    return 0


def sync_status(root: Path) -> dict:
    """Fork ahead/behind vs pin + upstream remote. Offline; prints the
    sync commands, never executes them, never fetches."""
    root = Path(root)
    lock, _ = load_lock(root)
    pinned = lock.get("commit") or PINNED_COMMIT
    head = _git(root, "rev-parse", "HEAD")
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    remotes: dict[str, str] = {}
    for line in _git_lines(root, "remote", "-v") or []:
        parts = line.split()
        if len(parts) >= 2 and parts[0] not in remotes:
            remotes[parts[0]] = parts[1]
    upstream_remote = next(
        (name for name, url in remotes.items()
         if name == "upstream" or "anthropics/rattle" in url), None)

    def count(rng: str) -> int | None:
        out = _git(root, "rev-list", "--count", rng)
        return int(out) if out and out.isdigit() else None

    ahead = count(f"{pinned}..HEAD") if head else None
    behind = count(f"HEAD..{pinned}") if head else None
    upstream_ref = (f"{upstream_remote}/main" if upstream_remote else None)
    up_ahead = count(f"{upstream_ref}..HEAD") if upstream_ref and head else None
    up_behind = count(f"HEAD..{upstream_ref}") if upstream_ref and head else None
    if head is None:
        relation = "unknown (no git / not a checkout / no commits)"
    elif ahead is None:
        relation = ("pinned commit not in local objects; fetch upstream "
                    "to compare (commands below)")
    else:
        relation = (f"{ahead} commit(s) ahead of pin, {behind} behind pin")
    instructions = [
        "# Sync this fork with upstream (run yourself; Turbo never fetches):",
        "git remote add upstream https://github.com/anthropics/rattle.git"
        "  # once, if 'upstream' remote is missing",
        "git fetch upstream",
        "git checkout main",
        "git merge upstream/main   # or: git rebase upstream/main",
        "# then update the pin in turbo/upstream.lock.json, note it in",
        "# CHANGELOG-TURBO.md, and run: python3 turbo/rattle_turbo.py pr-ready",
        "git push origin main",
    ]
    return {
        "tool": "rattle-turbo", "version": VERSION, "edition": EDITION,
        "root": str(root), "fork": FORK_REPO, "based_on": UPSTREAM_REPO,
        "pinned_commit": pinned, "local_head": head, "branch": branch,
        "remotes": remotes, "upstream_remote": upstream_remote,
        "ahead_of_pin": ahead, "behind_pin": behind,
        "ahead_of_upstream_main": up_ahead,
        "behind_upstream_main": up_behind,
        "relation": relation, "sync_instructions": instructions,
        "network_used": False, "executed_anything": False,
    }


def cmd_sync_status(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    data = sync_status(root)
    lines = [f"Rattle Turbo {VERSION} ({EDITION}) - sync-status",
             f"Fork {data['fork']}  branch={data['branch'] or '-'}  "
             f"HEAD={(data['local_head'] or 'unknown')[:12]}",
             f"Pinned upstream: {data['pinned_commit'][:12]}  "
             f"Relation: {data['relation']}",
             f"Remotes: {data['remotes'] or 'none'}",
             f"Upstream remote: {data['upstream_remote'] or 'MISSING'}",
             "", "Next steps (printed only, not executed):"]
    lines += [f"  {c}" for c in data["sync_instructions"]]
    emit(data, args.json, "\n".join(lines))
    return 0


def bench_self(files: int = 2000, file_bytes: int = 2048,
               rt_files: int = 50) -> dict:
    """Measured fixture bench: fingerprint cold vs warm + contracts.

    Generates a deterministic temp tree, so numbers are comparable
    run-to-run on the same machine. Fixture numbers only - not a
    compiler benchmark and not an upstream-tree measurement.
    """
    with tempfile.TemporaryDirectory(prefix="rattle-turbo-bench-") as td:
        fx = Path(td)
        for i in range(files):
            d = fx / f"pkg{i % 20:02d}"
            d.mkdir(exist_ok=True)
            seed = f"file-{i:06d}-".encode()
            (d / f"f{i:06d}.txt").write_bytes(
                (seed * (file_bytes // len(seed) + 1))[:file_bytes])
        for i in range(rt_files):
            d = fx / "rattle" / "examples"
            d.mkdir(parents=True, exist_ok=True)
            (d / f"ex{i:03d}.rt").write_text(
                "fn main() requires true ensures true { }\n"
                "fn helper() { }\n", encoding="utf-8")
        cold = fingerprint(fx, jobs=0)
        warm = fingerprint(fx, jobs=0)
        t0 = time.perf_counter()
        con = contracts(fx)
        contracts_s = round(time.perf_counter() - t0, 4)
    speedup = (round(cold["seconds"] / warm["seconds"], 2)
               if warm["seconds"] > 0 else None)
    return {
        "tool": "rattle-turbo", "version": VERSION, "edition": EDITION,
        "fixture": {"files": files, "file_bytes": file_bytes,
                    "rt_files": rt_files,
                    "total_bytes": files * file_bytes},
        "machine": {"os": platform.system(),
                    "cpu_count": os.cpu_count(),
                    "python": platform.python_version()},
        "fingerprint_cold": cold, "fingerprint_warm": warm,
        "warm_speedup_x": speedup,
        "contracts": {"seconds": contracts_s, "files": con["files"],
                      "functions": con["functions"],
                      "coverage": con["contract_coverage"]},
        "note": ("Generated-fixture measurement on this machine. Warm run "
                 "skips hashing unchanged files via path+size+mtime_ns "
                 "cache. Not a Rattle compiler benchmark."),
    }


def cmd_bench_self(args) -> int:
    data = bench_self(files=args.files, file_bytes=args.file_bytes)
    c, w = data["fingerprint_cold"], data["fingerprint_warm"]
    lines = [f"Rattle Turbo {VERSION} ({EDITION}) - bench-self "
             f"(fixture: {data['fixture']['files']} files x "
             f"{data['fixture']['file_bytes']} B + "
             f"{data['fixture']['rt_files']} .rt)",
             f"Machine: {data['machine']['os']}, "
             f"{data['machine']['cpu_count']} CPUs, "
             f"Python {data['machine']['python']}",
             "",
             f"  {'step':<22} {'seconds':>9} {'files':>7} {'cache hits':>11}",
             f"  {'fingerprint cold':<22} {c['seconds']:>9} "
             f"{c['files']:>7} {c['cache_hits']:>11}",
             f"  {'fingerprint warm':<22} {w['seconds']:>9} "
             f"{w['files']:>7} {w['cache_hits']:>11}",
             f"  {'contracts scan':<22} {data['contracts']['seconds']:>9} "
             f"{data['contracts']['files']:>7} {'-':>11}",
             "",
             f"Warm speedup: {data['warm_speedup_x']}x   "
             f"cache hit rate: {w['cache_hit_rate']}",
             data["note"]]
    emit(data, args.json, "\n".join(lines))
    return 0



# --------------------------------------------------------------------------
# AI-agent layer (v5.0.0): ai-scaffold / ai-contracts / ai-explain /
# lint-rt. Template + heuristic based, offline, deterministic.
# NO LLM is involved and none is claimed. The goal is narrow and
# honest: make it easy for an AI agent (or a beginner) to write Rattle
# *with* contracts, and hard to silently write it without them.
# Nothing here proves anything; only the upstream compiler/prover can.
# --------------------------------------------------------------------------

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_FN_LINE_RE = re.compile(r"\bfn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def parse_rt_functions(text: str) -> list[dict]:
    """Heuristic .rt function map: name, 1-based line, contract flags.

    A function segment runs from its `fn` to the next `fn` (or EOF);
    requires/ensures/#[total]/unsafe are searched inside the segment.
    Plain-text heuristic, labelled as such everywhere it is used.
    """
    starts = [(m.start(), m.group(1)) for m in _FN_LINE_RE.finditer(text)]
    out = []
    for i, (pos, name) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        seg = text[pos:end]
        line = text.count("\n", 0, pos) + 1
        end_line = text.count("\n", 0, end) + 1
        out.append({
            "name": name, "line": line, "end_line": end_line,
            "length_lines": max(1, end_line - line),
            "has_requires": bool(_CONTRACT_RES["requires"].search(seg)),
            "has_ensures": bool(_CONTRACT_RES["ensures"].search(seg)),
            "has_total": bool(_CONTRACT_RES["total"].search(seg)),
            "has_unsafe": bool(_CONTRACT_RES["unsafe"].search(seg)),
            "has_contract": bool(_CONTRACT_RES["requires"].search(seg)
                                 or _CONTRACT_RES["ensures"].search(seg)),
        })
    return out


def ai_scaffold(name: str, description: str = "", params: str = "",
                returns: str = "") -> dict:
    """Deterministic .rt starter with contract stubs. Template only."""
    if not _IDENT_RE.match(name or ""):
        raise ValueError(f"invalid function name: {name!r} "
                         "(use letters/digits/underscore, not starting "
                         "with a digit)")
    if params and not re.fullmatch(r"[A-Za-z0-9_,:\s<>\[\]&]+", params):
        raise ValueError("params may contain only identifiers, commas, "
                         "colons, and simple type punctuation")
    if returns and not re.fullmatch(r"[A-Za-z0-9_<>\[\]& ]+", returns):
        raise ValueError("returns may contain only a simple type name")
    desc = (description or f"TODO: describe what {name} must guarantee.").strip()
    sig = f"fn {name}({params})" + (f" -> {returns}" if returns else "")
    content = f"""// {name}.rt - generated by Rattle Turbo ai-scaffold v{VERSION}
// Template-based, offline, deterministic. No LLM was used.
// UNCOMPILED starter: verify syntax/types against upstream examples
// (rattle/examples/) and the compiler before relying on this file.
//
// Purpose: {desc}
//
// Contract discipline (see turbo/docs/AI-AGENT-GUIDE.md):
// - Replace every TODO below with a real, checkable guarantee.
// - Never weaken a contract just to make a proof pass.
// - A contract stub is not a proof; only the compiler/prover proves.

{sig}
    requires true // TODO: precondition - what must hold on entry?
    ensures true // TODO: postcondition - what is guaranteed on exit?
{{
    // TODO: implement {name} so the ensures clause above holds.
}}

// Test stub: turn the contract into concrete cases before coding.
// TODO: add at least one normal case, one boundary case, and one
// case the requires clause must reject.
fn test_{name}()
    requires true // TODO: test precondition
    ensures true // TODO: expected result, stated precisely
{{
    // TODO: call {name} with concrete inputs and check the result.
}}
"""
    return {"tool": "rattle-turbo", "version": VERSION,
            "name": name, "description": desc, "params": params,
            "returns": returns, "content": content,
            "method": "deterministic template; no LLM; uncompiled starter"}


def cmd_ai_scaffold(args) -> int:
    try:
        data = ai_scaffold(args.name, args.description or "",
                           args.params or "", args.returns or "")
    except ValueError as exc:
        print(f"ai-scaffold: {exc}", file=sys.stderr)
        return 2
    if args.out:
        out = Path(args.out)
        if out.exists() and not args.force:
            print(f"ai-scaffold: {out} exists; refusing to overwrite "
                  "without --force", file=sys.stderr)
            return 2
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(data["content"], encoding="utf-8")
        data = {**data, "written": str(out)}
        emit(data, args.json,
             f"Scaffold written: {out} (template starter, uncompiled; "
             "fill every TODO contract before use)")
    else:
        emit(data, args.json, data["content"].rstrip())
    return 0


def ai_contracts(root: Path, max_files: int = 5000) -> dict:
    """Functions missing contracts + fill-in stub blocks (heuristic)."""
    root = Path(root)
    suggestions, scanned, truncated = [], 0, False
    for rel, path in iter_files(root):
        if not rel.endswith(".rt"):
            continue
        scanned += 1
        if scanned > max_files:
            truncated = True
            break
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for fn in parse_rt_functions(text):
            if not fn["has_contract"]:
                suggestions.append({
                    "file": rel, "line": fn["line"],
                    "function": fn["name"],
                    "stub": (f"// {rel}:{fn['line']} fn {fn['name']}\n"
                             "    requires true // TODO: precondition\n"
                             "    ensures true // TODO: postcondition"),
                })
    return {"tool": "rattle-turbo", "version": VERSION,
            "root": str(root), "rt_files_scanned": scanned,
            "truncated": truncated, "max_files": max_files,
            "missing_count": len(suggestions), "suggestions": suggestions,
            "method": ("plain-text heuristic scan; a function counts as "
                       "contracted when requires/ensures appears before "
                       "the next fn. Not a proof check.")}


def render_ai_contracts(data: dict) -> str:
    lines = [f"# Contract suggestions - Rattle Turbo v{VERSION}",
             f"# {data['missing_count']} function(s) missing contracts "
             f"in {data['rt_files_scanned']} .rt file(s).",
             f"# {data['method']}",
             "# Fill each stub with a real guarantee; never weaken a "
             "contract to pass.", ""]
    for s in data["suggestions"]:
        lines += [s["stub"], ""]
    if not data["suggestions"]:
        lines.append("# None - every scanned function has a contract.")
    return "\n".join(lines).rstrip() + "\n"


def _emit_ai_contracts(root: Path, args) -> int:
    data = ai_contracts(root, max_files=getattr(args, "max_files", 5000))
    text = render_ai_contracts(data)
    if getattr(args, "out", None):
        Path(args.out).write_text(text, encoding="utf-8")
        data = {**data, "written": args.out}
        emit(data, args.json,
             f"{data['missing_count']} suggestion(s) written: {args.out}")
    else:
        emit(data, args.json, text.rstrip())
    return 0


def cmd_ai_contracts(args) -> int:
    root = find_root(Path(args.root) if args.root else None)
    return _emit_ai_contracts(root, args)


def ai_explain(path: Path) -> dict:
    """Plain-language structure map of one .rt file (heuristic)."""
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="ignore")
    fns = parse_rt_functions(text)
    imports = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if re.match(r"(import|use|mod)\b", stripped) or "//library/" in line:
            imports.append({"line": lineno, "text": stripped[:160]})
    with_c = sum(1 for f in fns if f["has_contract"])
    return {
        "tool": "rattle-turbo", "version": VERSION, "file": str(path),
        "lines": len(text.splitlines()), "function_count": len(fns),
        "functions": fns, "imports_or_targets": imports,
        "functions_with_contracts": with_c,
        "functions_missing_contracts": [f["name"] for f in fns
                                        if not f["has_contract"]],
        "contract_coverage": round(with_c / len(fns), 4) if fns else None,
        "summary": (f"{len(fns)} function(s), {with_c} with contracts, "
                    f"{len(fns) - with_c} missing; "
                    f"{len(imports)} import/target line(s) detected."),
        "method": "plain-text heuristic; not a compiler parse or proof",
    }


def cmd_ai_explain(args) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(f"ai-explain: file not found: {path}", file=sys.stderr)
        return 2
    data = ai_explain(path)
    lines = [f"Rattle Turbo {VERSION} - ai-explain: {data['file']}",
             data["summary"], ""]
    for f in data["functions"]:
        marks = ",".join(k.replace("has_", "") for k in
                         ("has_requires", "has_ensures", "has_total",
                          "has_unsafe") if f[k]) or "NO CONTRACT"
        lines.append(f"  line {f['line']:<5} fn {f['name']} "
                     f"({f['length_lines']} lines) [{marks}]")
    if data["imports_or_targets"]:
        lines += ["", "Imports/targets detected:"]
        lines += [f"  line {i['line']}: {i['text']}"
                  for i in data["imports_or_targets"]]
    if data["functions_missing_contracts"]:
        lines += ["", "Missing contracts: "
                  + ", ".join(data["functions_missing_contracts"])
                  + "  (run: ai-contracts for fill-in stubs)"]
    lines.append(f"({data['method']})")
    emit(data, args.json, "\n".join(lines))
    return 0


def lint_rt(root: Path, max_files: int = 5000,
            max_fn_lines: int = 80) -> dict:
    """Style/quality lint for .rt files. Exit 0 clean, 1 findings."""
    root = Path(root)
    findings, scanned, truncated = [], 0, False
    targets = [root] if root.is_file() else None
    if targets is not None:
        items = [(root.name, root)]
    else:
        items = [(rel, p) for rel, p in iter_files(root)
                 if rel.endswith(".rt")]
    for rel, path in items:
        scanned += 1
        if scanned > max_files:
            truncated = True
            break
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for fn in parse_rt_functions(text):
            if not fn["has_contract"]:
                findings.append({"file": rel, "line": fn["line"],
                                 "rule": "missing-contract",
                                 "detail": f"fn {fn['name']} has no "
                                           "requires/ensures"})
            if fn["length_lines"] > max_fn_lines:
                findings.append({"file": rel, "line": fn["line"],
                                 "rule": "long-function",
                                 "detail": f"fn {fn['name']} spans "
                                           f"{fn['length_lines']} lines "
                                           f"(limit {max_fn_lines})"})
        for lineno, line in enumerate(text.splitlines(), 1):
            if TODO_RE.search(line):
                findings.append({"file": rel, "line": lineno,
                                 "rule": "todo-marker",
                                 "detail": "TODO/FIXME/HACK/XXX present"})
            if "\t" in line:
                findings.append({"file": rel, "line": lineno,
                                 "rule": "tab-indent",
                                 "detail": "tab character; use spaces"})
            if line != line.rstrip():
                findings.append({"file": rel, "line": lineno,
                                 "rule": "trailing-whitespace",
                                 "detail": "trailing whitespace"})
    findings.sort(key=lambda f: (f["file"], f["line"], f["rule"]))
    return {"tool": "rattle-turbo", "version": VERSION,
            "root": str(root), "rt_files_scanned": scanned,
            "truncated": truncated, "max_fn_lines": max_fn_lines,
            "findings": findings, "finding_count": len(findings),
            "ok": not findings,
            "note": "heuristic lint; exit 0 = clean, 1 = findings"}


def cmd_lint_rt(args) -> int:
    root = Path(args.root) if args.root else find_root(None)
    if args.root and Path(args.root).is_file():
        root = Path(args.root)
    data = lint_rt(root, max_files=args.max_files,
                   max_fn_lines=args.max_fn_lines)
    lines = [f"Rattle Turbo {VERSION} - lint-rt: "
             f"{data['rt_files_scanned']} .rt file(s), "
             f"{data['finding_count']} finding(s)"]
    lines += [f"  {f['file']}:{f['line']} [{f['rule']}] {f['detail']}"
              for f in data["findings"][:100]]
    lines.append("CLEAN" if data["ok"] else "FINDINGS PRESENT")
    lines.append(data["note"])
    emit(data, args.json, "\n".join(lines))
    return 0 if data["ok"] else 1


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="rattle-turbo",
        description="Rattle Turbo - Fork Upgrade v5.0.0 (Upstream-PR-Ready): faster workflow around the "
                    "verified Rattle core (which is left 100% untouched).")
    p.add_argument("--version", action="version", version=f"rattle-turbo {VERSION}")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp):
        sp.add_argument("--root", help="repo root (default: auto-detect from cwd)")
        sp.add_argument("--json", action="store_true", help="machine-readable JSON output")

    sp = sub.add_parser("doctor", help="check machine + toolchain readiness")
    common(sp); sp.set_defaults(func=cmd_doctor)

    sp = sub.add_parser("plan", help="incremental build/test plan from changed files")
    common(sp)
    sp.add_argument("--base", default="HEAD", help="git ref to diff against (default HEAD)")
    sp.add_argument("--files", action="append",
                    help="comma-separated changed files (repeatable); skips git")
    sp.set_defaults(func=cmd_plan)

    sp = sub.add_parser("fingerprint", help="parallel content-hash of the tree, with cache")
    common(sp)
    sp.add_argument("--jobs", type=int, default=0, help="worker threads (0 = CPU count, 1 = serial)")
    sp.add_argument("--no-cache", action="store_true", help="ignore and do not write the cache")
    sp.set_defaults(func=cmd_fingerprint)

    sp = sub.add_parser("check", help="run checks in parallel with per-check timing")
    common(sp)
    sp.add_argument("--jobs", type=int, default=0, help="parallel jobs (0 = CPU count)")
    sp.add_argument("--fail-fast", action="store_true", help="stop at first failure (serial)")
    sp.add_argument("--no-defaults", action="store_true", help="skip built-in checks")
    sp.add_argument("--cmd", action="append",
                    help="custom check, repeatable; optionally name=command")
    sp.set_defaults(func=cmd_check)

    sp = sub.add_parser("bench", help="time a command N times: bench --runs 5 -- <command>")
    common(sp)
    sp.add_argument("--runs", type=int, default=5)
    sp.add_argument("--warmup", type=int, default=1)
    sp.add_argument("--out", help="save JSON report to this path")
    sp.add_argument("command", nargs=argparse.REMAINDER, help="command after --")
    sp.set_defaults(func=cmd_bench)

    sp = sub.add_parser("bench-compare", help="compare two bench JSON reports")
    sp.add_argument("old"); sp.add_argument("new")
    sp.add_argument("--threshold", type=float, default=5.0,
                    help="%% change needed to call it a regression/improvement (default 5)")
    sp.add_argument("--fail-on-regression", action="store_true",
                    help="exit 1 when the verdict is REGRESSION (for CI)")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_bench_compare)

    sp = sub.add_parser("audit", help="repo health: areas, largest files, TODOs, secret scan")
    common(sp); sp.set_defaults(func=cmd_audit)

    sp = sub.add_parser("contracts", help="proof-contract coverage scan of .rt files")
    common(sp)
    sp.add_argument("--suggest", action="store_true",
                    help="emit fill-in contract stubs for functions "
                         "missing contracts (same as ai-contracts)")
    sp.add_argument("--out", help="with --suggest, write suggestions here")
    sp.add_argument("--max-files", type=int, default=5000)
    sp.set_defaults(func=cmd_contracts)

    sp = sub.add_parser("catalog", help="list examples/ + tests/programs/ entries")
    common(sp); sp.set_defaults(func=cmd_catalog)

    sp = sub.add_parser("deps", help="best-effort Bazel BUILD deps graph")
    common(sp)
    sp.add_argument("--dot", help="also write a Graphviz DOT graph to this path")
    sp.set_defaults(func=cmd_deps)

    sp = sub.add_parser("report", help="single-file HTML dashboard")
    common(sp)
    sp.add_argument("--out", help="output HTML path (default <root>/rattle-turbo-report.html)")
    sp.set_defaults(func=cmd_report)

    sp = sub.add_parser("watch", help="poll for changes, print incremental plan")
    common(sp)
    sp.add_argument("--interval", type=float, default=2.0, help="poll seconds (default 2)")
    sp.add_argument("--once", action="store_true", help="single compare vs saved snapshot (CI/tests)")
    sp.set_defaults(func=cmd_watch)

    sp = sub.add_parser("upstream-status",
                        help="pinned upstream commit vs local HEAD (offline)")
    common(sp); sp.set_defaults(func=cmd_upstream_status)

    sp = sub.add_parser("selftest", help="turbo-layer smoke test (temp dir)")
    common(sp); sp.set_defaults(func=cmd_selftest)

    sp = sub.add_parser("quickstart", help="prerequisites + first commands")
    common(sp); sp.set_defaults(func=cmd_quickstart)

    sp = sub.add_parser("pr-ready",
                        help="upstream-PR scorecard: additive diff proof, "
                             "security scan, license/tests/CI checks")
    common(sp)
    sp.add_argument("--write-pr-body", metavar="PATH",
                    help="also write a professional upstream PR "
                         "description to PATH")
    sp.set_defaults(func=cmd_pr_ready)

    sp = sub.add_parser("security-scan",
                        help="hardcoded-secret + dangerous-call scan "
                             "(exit 0 clean, 1 findings)")
    common(sp)
    sp.add_argument("--scope", choices=("turbo", "root"), default="turbo",
                    help="scan turbo/ layer (default) or whole tree")
    sp.add_argument("--max-files", type=int, default=20000,
                    help="bound on files seen (default 20000)")
    sp.set_defaults(func=cmd_security_scan)

    sp = sub.add_parser("explain", help="project map: layout, core dirs, "
                                        "file counts, first commands")
    common(sp)
    sp.add_argument("--max-files", type=int, default=100000,
                    help="bound on files counted (default 100000)")
    sp.set_defaults(func=cmd_explain)

    sp = sub.add_parser("sync-status",
                        help="fork ahead/behind vs pin + upstream remote "
                             "(offline; prints sync commands)")
    common(sp); sp.set_defaults(func=cmd_sync_status)

    sp = sub.add_parser("bench-self",
                        help="measured fixture bench: fingerprint "
                             "cold/warm + contracts scan")
    sp.add_argument("--root", help="accepted for consistency; fixture "
                                   "is generated in a temp dir")
    sp.add_argument("--json", action="store_true",
                    help="machine-readable JSON output")
    sp.add_argument("--files", type=int, default=2000,
                    help="fixture file count (default 2000)")
    sp.add_argument("--file-bytes", type=int, default=2048,
                    help="fixture file size in bytes (default 2048)")
    sp.set_defaults(func=cmd_bench_self)

    sp = sub.add_parser("ai-scaffold",
                        help="template .rt starter with contract stubs "
                             "(offline, deterministic, no LLM)")
    sp.add_argument("--name", required=True, help="function name")
    sp.add_argument("--description", default="",
                    help="plain-language purpose of the function")
    sp.add_argument("--params", default="",
                    help='e.g. "a: i64, b: i64"')
    sp.add_argument("--returns", default="", help="return type, e.g. i64")
    sp.add_argument("--out", help="write to this .rt file (default stdout)")
    sp.add_argument("--force", action="store_true",
                    help="allow overwriting --out if it exists")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_ai_scaffold)

    sp = sub.add_parser("ai-contracts",
                        help="contract stub suggestions for functions "
                             "missing contracts (heuristic)")
    common(sp)
    sp.add_argument("--out", help="write suggestions to this file")
    sp.add_argument("--max-files", type=int, default=5000)
    sp.set_defaults(func=cmd_ai_contracts)

    sp = sub.add_parser("ai-explain",
                        help="explain one .rt file: functions, contracts, "
                             "imports (plain language + --json)")
    sp.add_argument("file", help="path to a .rt file")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_ai_explain)

    sp = sub.add_parser("lint-rt",
                        help="lint .rt files: missing contracts, TODOs, "
                             "long functions, tabs/trailing space "
                             "(exit 0 clean, 1 findings)")
    common(sp)
    sp.add_argument("--max-files", type=int, default=5000)
    sp.add_argument("--max-fn-lines", type=int, default=80)
    sp.set_defaults(func=cmd_lint_rt)

    sp = sub.add_parser("version", help="print version")
    sp.set_defaults(func=lambda a: (print(f"rattle-turbo {VERSION}"), 0)[1])
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if getattr(args, "command", None) and isinstance(args.command, list) \
            and args.command and args.command[0] == "--":
        args.command = args.command[1:]
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
