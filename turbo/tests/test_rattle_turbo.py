#!/usr/bin/env python3
# Copyright 2026 Shiboshree Roy
# SPDX-License-Identifier: Apache-2.0
"""Tests for Rattle Turbo Fork Upgrade v5.0.0.

Run from the fork root:  python3 -m unittest discover -s turbo/tests -v
Zero dependencies; fixtures are built in temp dirs (no compiler build).
"""

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rattle_turbo as rt  # noqa: E402

PINNED = "3237c1496bb7566637d2bacf51c67d8c984d4e56"


def make_fixture(td, with_lock=True, with_git=False):
    root = Path(td)
    for d in rt.CORE_DIRS:
        (root / d).mkdir(parents=True, exist_ok=True)
    (root / "turbo").mkdir(exist_ok=True)
    (root / "turbo" / "rattle_turbo.py").write_text("# fixture\n")
    if with_lock:
        (root / "turbo" / "upstream.lock.json").write_text(json.dumps({
            "fork": "shiboshreeroydev/rattle", "based_on": "anthropics/rattle",
            "commit": PINNED, "edition": "Fork Upgrade v5.0.0"}))
    (root / "README.md").write_text("# fixture\n")
    if with_git:
        def git(*a):
            subprocess.run(["git", "-C", str(root), *a], check=True,
                           capture_output=True, text=True)
        git("init", "-q")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "Turbo Test")
        git("add", "-A")
        git("commit", "-qm", "fixture")
    return root


class TestForkLayout(unittest.TestCase):
    def test_version_and_constants(self):
        self.assertEqual(rt.VERSION, "5.0.0")
        self.assertEqual(rt.EDITION, "Fork Upgrade v5.0.0")
        self.assertEqual(rt.FORK_REPO, "shiboshreeroydev/rattle")
        self.assertEqual(rt.PINNED_COMMIT, PINNED)

    def test_find_root_core_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            self.assertEqual(rt.find_root(root), root.resolve())
            self.assertEqual(rt.find_root(root / "rattle"), root.resolve())

    def test_find_root_explicit_missing_core_honoured(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertEqual(rt.find_root(root), root.resolve())

    def test_core_status(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            self.assertEqual(rt.core_status(root),
                             {"antt": True, "rattle": True, "x86-model": True})
            self.assertFalse(rt.core_status(root / "antt")["rattle"])

    def test_lock_file_in_package(self):
        lock_path = Path(__file__).resolve().parents[1] / "upstream.lock.json"
        lock = json.loads(lock_path.read_text())
        self.assertEqual(lock["edition"], "Fork Upgrade v5.0.0")
        self.assertEqual(lock["fork"], "shiboshreeroydev/rattle")
        self.assertEqual(lock["based_on"], "anthropics/rattle")
        self.assertEqual(lock["commit"], PINNED)
        self.assertIn("IS a GitHub fork", lock["note"])


class TestUpstreamStatus(unittest.TestCase):
    def test_fixture_no_git(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            data = rt.upstream_status(root)
            self.assertEqual(data["pinned_commit"], PINNED)
            self.assertTrue(data["lock_found"])
            self.assertTrue(data["core_complete"])
            self.assertFalse(data["network_used"])
            self.assertIsNone(data["local_head"])

    def test_missing_lock_falls_back_to_pin(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)  # no turbo/ lock under this root
            # load_lock also checks beside the module, which exists in the
            # real package; the pinned value must still be the pin.
            data = rt.upstream_status(root)
            self.assertEqual(data["pinned_commit"], PINNED)
            self.assertFalse(data["core_complete"])

    def test_git_head_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td, with_git=True)
            data = rt.upstream_status(root)
            self.assertIsNotNone(data["local_head"])
            self.assertEqual(len(data["local_head"]), 40)
            self.assertNotEqual(data["local_head"], PINNED)
            self.assertIn("differs", data["relation"])

    def test_cli_json(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = rt.main(["upstream-status", "--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf.getvalue())["fork"],
                             "shiboshreeroydev/rattle")


class TestDoctorFork(unittest.TestCase):
    def test_checks_pass_warn_fail_shape(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            data = rt.doctor(root)
            statuses = {c["name"]: c["status"] for c in data["checks"]}
            self.assertEqual(statuses["core:antt/"], "PASS")
            self.assertEqual(statuses["core:rattle/"], "PASS")
            self.assertEqual(statuses["core:x86-model/"], "PASS")
            self.assertTrue(all(s in ("PASS", "WARN", "FAIL")
                                for s in statuses.values()))
            self.assertEqual(data["edition"], "Fork Upgrade v5.0.0")

    def test_missing_core_is_fail(self):
        with tempfile.TemporaryDirectory() as td:
            data = rt.doctor(Path(td))
            statuses = {c["name"]: c["status"] for c in data["checks"]}
            self.assertEqual(statuses["core:rattle/"], "FAIL")

    def test_cli_doctor_lines(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(
                    rt.main(["doctor", "--root", str(root)]), 0)
            out = buf.getvalue()
            self.assertIn("[PASS] core:rattle/", out)
            self.assertIn("Fork Upgrade v5.0.0", out)


class TestSelftestQuickstart(unittest.TestCase):
    def test_selftest_ok(self):
        data = rt.selftest()
        self.assertTrue(data["ok"], data)
        self.assertEqual(data["failed"], 0)
        self.assertGreaterEqual(data["passed"], 19)

    def test_cli_selftest(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(rt.main(["selftest"]), 0)
        self.assertIn("selftest:", buf.getvalue())

    def test_quickstart_content(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            data = rt.quickstart(root)
            joined = " ".join(data["turbo_commands"])
            self.assertIn("turbo/rattle_turbo.py doctor", joined)
            self.assertIn("upstream-status", joined)
            docs = " ".join(data["verify_in_upstream_docs"])
            self.assertIn("rattle/README.md", docs)
            self.assertTrue(all(data["core_dirs"].values()))

    def test_cli_quickstart_json(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(rt.main(["quickstart", "--json"]), 0)
        self.assertEqual(json.loads(buf.getvalue())["pinned_commit"], PINNED)


class TestPlannerFork(unittest.TestCase):
    def test_area_mapping(self):
        self.assertEqual(rt.area_of("turbo/rattle_turbo.py"), "turbo")
        self.assertEqual(rt.area_of("TURBO.md"), "turbo")
        self.assertEqual(rt.area_of("CHANGELOG-TURBO.md"), "turbo")
        self.assertEqual(rt.area_of(".github/workflows/turbo-ci.yml"), "turbo")
        self.assertEqual(rt.area_of("rattle/compiler/foo.rt"), "rattle")
        self.assertEqual(rt.area_of("antt/src/lib.rs"), "antt")
        self.assertEqual(rt.area_of("x86-model/X86.lean"), "x86-model")
        self.assertEqual(rt.area_of("skills/rattle/SKILL.md"), "skills")
        self.assertEqual(rt.area_of("README.md"), "docs")

    def test_docs_only_no_compiler(self):
        plan = rt.build_plan(["README.md"])
        self.assertFalse(plan["needs_compiler_build"])
        self.assertIn("No compiler build", plan["verdict"])

    def test_turbo_only_fast_path_new_paths(self):
        plan = rt.build_plan(["turbo/rattle_turbo.py"])
        self.assertFalse(plan["needs_compiler_build"])
        cmds = " ".join(plan["steps"][0]["commands"])
        self.assertIn("unittest discover -s turbo/tests", cmds)
        self.assertIn("turbo/rattle_turbo.py doctor", cmds)
        self.assertNotIn("tools/turbo", cmds)

    def test_rattle_narrow_target(self):
        plan = rt.build_plan(["rattle/library/std/src/lib.rt"])
        self.assertTrue(plan["needs_compiler_build"])
        cmds = " ".join(c for s in plan["steps"] for c in s["commands"])
        self.assertIn("bazel test //library/std/...", cmds)

    def test_empty_plan(self):
        self.assertEqual(rt.build_plan([])["changed_files"], [])


class TestFingerprintAuditBench(unittest.TestCase):
    def test_fingerprint_cold_warm(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.txt").write_text("hello\n")
            (root / "sub").mkdir()
            (root / "sub" / "b.txt").write_text("world\n" * 50)
            cold = rt.fingerprint(root, jobs=2)
            self.assertEqual(cold["files"], 2)
            warm = rt.fingerprint(root, jobs=2)
            self.assertEqual(warm["tree_digest"], cold["tree_digest"])
            self.assertGreaterEqual(warm["cache_hits"], 1)

    def test_fingerprint_no_cache(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.txt").write_text("x")
            data = rt.fingerprint(root, use_cache=False)
            self.assertEqual(data["files"], 1)
            self.assertFalse((root / rt.CACHE_NAME).exists())

    def test_audit_temp_tree(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            (root / "rattle" / "x.rt").write_text("// TODO fix\n")
            data = rt.audit(root)
            self.assertGreaterEqual(data["files"], 3)
            self.assertGreaterEqual(
                sum(data["todo_counts"].values()), 1)

    def test_bench_stats_and_compare(self):
        stats = rt.bench_stats([0.1, 0.2, 0.3, 0.4])
        self.assertAlmostEqual(stats["median"], 0.25)
        verdict = rt.compare_bench({"median": 1.0}, {"median": 1.2})
        self.assertIn("REGRESSION", json.dumps(verdict).upper())


class TestContractsCatalogDepsReport(unittest.TestCase):
    def _tree(self, td):
        root = make_fixture(td)
        ex = root / "rattle" / "examples" / "hello"
        ex.mkdir(parents=True)
        (ex / "main.rt").write_text(
            "fn main() requires true ensures true { }\n"
            "fn helper() { }\n")
        (root / "rattle" / "BUILD.bazel").write_text(
            'rattle_library(name = "hello", deps = ["//library/std"])\n')
        return root

    def test_contracts(self):
        with tempfile.TemporaryDirectory() as td:
            data = rt.contracts(self._tree(td))
            self.assertEqual(data["files"], 1)
            self.assertGreaterEqual(data["functions"], 1)

    def test_catalog(self):
        with tempfile.TemporaryDirectory() as td:
            data = rt.catalog(self._tree(td))
            self.assertEqual(data["total_entries"], 1)

    def test_catalog_missing_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(rt.catalog(Path(td))["total_entries"], 0)

    def test_deps_and_dot(self):
        with tempfile.TemporaryDirectory() as td:
            data = rt.deps(self._tree(td))
            self.assertGreaterEqual(data["targets"], 1)
            self.assertIn("digraph", rt.deps_dot(data))

    def test_report_html(self):
        with tempfile.TemporaryDirectory() as td:
            html = rt.build_report(self._tree(td))
            self.assertIn("Rattle Turbo 5.0.0", html)
            self.assertIn("research preview", html)

    def test_watch_once(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._tree(td)
            first = rt.watch_once(root)
            self.assertIn("changed_files", first)

    def test_cli_subcommands_json(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._tree(td)
            for cmd in ("contracts", "catalog", "deps", "audit"):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = rt.main([cmd, "--root", str(root), "--json"])
                self.assertEqual(rc, 0, cmd)
                json.loads(buf.getvalue())


class TestCheckAndVersion(unittest.TestCase):
    def test_check_parallel(self):
        py = f'"{sys.executable}"'
        data = rt.run_checks(
            [("ok", f"{py} -c \"print(1)\""),
             ("bad", f"{py} -c \"raise SystemExit(3)\"")], jobs=2)
        self.assertEqual(data["passed"], 1)
        self.assertEqual(data["failed"], 1)
        self.assertFalse(data["ok"])

    def test_default_checks_point_at_turbo(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            cmds = " ".join(c for _, c in rt.default_checks(root))
            self.assertIn("turbo", cmds)
            self.assertNotIn("tools", cmds.split("turbo")[0][-20:])

    def test_cli_version(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(rt.main(["version"]), 0)
        self.assertIn("5.0.0", buf.getvalue())



def _git(root, *a):
    return subprocess.run(["git", "-C", str(root), *a], check=True,
                          capture_output=True, text=True).stdout.strip()


def make_git_fork(td):
    """Git fixture whose HEAD plays the role of the pinned commit."""
    root = make_fixture(td)
    (root / "LICENSE").write_text("Apache-2.0 fixture\n")
    (root / "NOTICE").write_text("fixture\n")
    (root / "TURBO.md").write_text("# fixture\n")
    (root / "rattle" / "core.rt").write_text(
        "fn core() requires true ensures true { }\n")
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "config", "user.name", "Turbo Test")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "pinned upstream fixture")
    head = _git(root, "rev-parse", "HEAD")
    (root / "turbo" / "upstream.lock.json").write_text(json.dumps({
        "fork": "shiboshreeroydev/rattle", "based_on": "anthropics/rattle",
        "commit": head, "edition": "Fork Upgrade v5.0.0"}))
    (root / "turbo" / "tests").mkdir(exist_ok=True)
    (root / "turbo" / "tests" / "test_fixture.py").write_text("# x\n")
    (root / "turbo" / "__init__.py").write_text('__version__ = "5.0.0"\n')
    return root, head


class TestSecurityScan(unittest.TestCase):
    def test_own_layer_clean(self):
        pkg_root = Path(__file__).resolve().parents[2]
        data = rt.security_scan(pkg_root, scope="turbo")
        self.assertTrue(data["ok"], data["findings"])
        self.assertGreaterEqual(data["allowed_count"], 2)

    def test_detects_secret_and_dangerous(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "turbo").mkdir()
            bad = "pass" + "word = 'hunter2hunter2'\n" + "ev" + "al('1')\n"
            (root / "turbo" / "bad.py").write_text(bad)
            data = rt.security_scan(root)
            self.assertFalse(data["ok"])
            pats = {f["pattern"] for f in data["findings"]}
            self.assertIn("generic-secret-assignment", pats)
            self.assertIn("eval-call", pats)
            self.assertNotIn("hunter2", json.dumps(data))

    def test_allowed_line_counted_not_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "turbo").mkdir()
            line = "x = run(cmd, shell" + "=True)  # " + rt.ALLOW_MARKER + " shell-true -- test\n"
            (root / "turbo" / "ok.py").write_text(line)
            data = rt.security_scan(root)
            self.assertTrue(data["ok"], data)
            self.assertEqual(data["allowed_count"], 1)

    def test_env_file_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "turbo").mkdir()
            (root / "turbo" / ".env").write_text("X=1\n")
            data = rt.security_scan(root)
            self.assertIn("env-file-present",
                          {f["pattern"] for f in data["findings"]})

    def test_cli_exit_codes_and_json(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = rt.main(["security-scan", "--root", str(root), "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])


class TestPrReady(unittest.TestCase):
    def test_classify_additive_pure(self):
        data = rt.classify_additive(
            [("A", "turbo/x.py"), ("A", "TURBO.md"),
             ("M", "turbo/y.py")])
        self.assertTrue(data["additive_only"])
        self.assertEqual(len(data["added_layer_files"]), 2)

    def test_classify_core_violation_pure(self):
        for entry in [("M", "rattle/compiler/a.rt"),
                      ("D", "antt/src/lib.rs"),
                      ("A", "x86-model/New.lean"),
                      ("M", "README.md"), ("?", "skills/new/SKILL.md")]:
            data = rt.classify_additive([entry])
            self.assertFalse(data["additive_only"], entry)

    def test_no_git_is_warn_not_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            data = rt.pr_ready(root)
            check = {c["name"]: c["status"] for c in data["checks"]}
            self.assertEqual(check["additive-only-diff"], "WARN")
            self.assertNotEqual(data["verdict"], "READY")

    def test_git_additive_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_git_fork(td)
            data = rt.pr_ready(root)
            check = {c["name"]: c["status"] for c in data["checks"]}
            self.assertEqual(check["additive-only-diff"], "PASS", data)
            self.assertEqual(check["license-notice"], "PASS")
            self.assertEqual(data["fail"], 0)

    def test_git_core_modification_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_git_fork(td)
            (root / "rattle" / "core.rt").write_text("fn changed() { }\n")
            data = rt.pr_ready(root)
            self.assertEqual(data["verdict"], "NOT-READY")
            check = {c["name"]: c["status"] for c in data["checks"]}
            self.assertEqual(check["additive-only-diff"], "FAIL")

    def test_pr_body_honest_and_credited(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            body = rt.pr_body(root)
            self.assertIn("Shiboshree Roy", body)
            self.assertIn("@shiboshreeroydev", body)
            self.assertIn("Additive guarantee", body)
            self.assertNotIn("endorsed by Anthropic", body.replace(
                "no endorsement is claimed", ""))
            self.assertIn("research preview", body)

    def test_cli_write_pr_body(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            out = Path(td) / "pr.md"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = rt.main(["pr-ready", "--root", str(root),
                              "--write-pr-body", str(out), "--json"])
            self.assertIn(rc, (0, 1))
            json.loads(buf.getvalue())
            self.assertIn("Rattle Turbo", out.read_text())


class TestExplainSyncBench(unittest.TestCase):
    def test_explain_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            (root / "rattle" / "a.rt").write_text(
                "fn a() requires true ensures true { }\n")
            data = rt.explain(root)
            self.assertTrue(data["core_complete"])
            self.assertEqual(data["top_extensions"][".rt"], 1)
            self.assertIn("compiler", data["where_things_live"])

    def test_explain_missing_core_honest(self):
        with tempfile.TemporaryDirectory() as td:
            data = rt.explain(Path(td))
            self.assertFalse(data["core_complete"])
            self.assertIn("missing", data["note"])

    def test_sync_status_no_git(self):
        with tempfile.TemporaryDirectory() as td:
            data = rt.sync_status(Path(td))
            self.assertFalse(data["network_used"])
            self.assertFalse(data["executed_anything"])
            self.assertIn("git fetch upstream",
                          " ".join(data["sync_instructions"]))

    def test_sync_status_git_upstream_remote(self):
        with tempfile.TemporaryDirectory() as td:
            root, head = make_git_fork(td)
            _git(root, "remote", "add", "upstream",
                 "https://github.com/anthropics/rattle.git")
            _git(root, "remote", "add", "origin",
                 "https://github.com/shiboshreeroydev/rattle.git")
            data = rt.sync_status(root)
            self.assertEqual(data["upstream_remote"], "upstream")
            self.assertEqual(data["ahead_of_pin"], 0)
            self.assertEqual(data["local_head"], head)

    def test_bench_self_small(self):
        data = rt.bench_self(files=60, file_bytes=512, rt_files=5)
        self.assertEqual(data["fingerprint_warm"]["cache_hits"], 65)
        self.assertEqual(data["fingerprint_warm"]["cache_hit_rate"], 1.0)
        self.assertEqual(data["contracts"]["functions"], 10)

    def test_fingerprint_changed_file_detected(self):
        import os
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            f = root / "a.txt"
            f.write_text("aaaa")
            cold = rt.fingerprint(root)
            f.write_text("bbbb")  # same size, new content
            st = f.stat()
            os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
            warm = rt.fingerprint(root)
            self.assertNotEqual(cold["tree_digest"], warm["tree_digest"])
            self.assertEqual(warm["hashed"], 1)

    def test_json_outputs_parse(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_fixture(td)
            for cmd in (["doctor"], ["upstream-status"], ["pr-ready"],
                        ["security-scan"], ["explain"], ["sync-status"],
                        ["bench-self", "--files", "20"]):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rt.main(cmd + ["--root", str(root), "--json"]
                            if cmd[0] != "bench-self" else
                            cmd + ["--json"])
                json.loads(buf.getvalue())


class TestAiLayer(unittest.TestCase):
    def _rt_tree(self, td):
        root = make_fixture(td)
        ex = root / "rattle" / "examples" / "hello"
        ex.mkdir(parents=True)
        (ex / "main.rt").write_text(
            "fn main() requires true ensures true { }\n"
            "fn helper() { }\n")
        return root, ex / "main.rt"

    def test_scaffold_deterministic_with_stubs(self):
        a = rt.ai_scaffold("safe_divide", "divide safely",
                           "a: i64, b: i64", "i64")
        b = rt.ai_scaffold("safe_divide", "divide safely",
                           "a: i64, b: i64", "i64")
        self.assertEqual(a["content"], b["content"])
        self.assertIn("fn safe_divide(a: i64, b: i64) -> i64",
                      a["content"])
        self.assertIn("requires true // TODO", a["content"])
        self.assertIn("No LLM was used", a["content"])
        self.assertIn("fn test_safe_divide()", a["content"])

    def test_scaffold_invalid_name(self):
        with self.assertRaises(ValueError):
            rt.ai_scaffold("9bad-name")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(rt.main(["ai-scaffold", "--name", "9bad"]), 2)

    def test_scaffold_out_no_overwrite_without_force(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "x.rt"
            out.write_text("keep me\n")
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                rc = rt.main(["ai-scaffold", "--name", "foo",
                              "--out", str(out)])
            self.assertEqual(rc, 2)
            self.assertEqual(out.read_text(), "keep me\n")
            with contextlib.redirect_stdout(io.StringIO()):
                rc = rt.main(["ai-scaffold", "--name", "foo",
                              "--out", str(out), "--force"])
            self.assertEqual(rc, 0)
            self.assertIn("fn foo()", out.read_text())

    def test_ai_contracts_finds_missing(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = self._rt_tree(td)
            data = rt.ai_contracts(root)
            self.assertEqual(data["missing_count"], 1)
            self.assertEqual(data["suggestions"][0]["function"], "helper")
            self.assertIn("requires true // TODO",
                          data["suggestions"][0]["stub"])

    def test_contracts_suggest_cli(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = self._rt_tree(td)
            out = Path(td) / "suggestions.md"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = rt.main(["contracts", "--root", str(root),
                              "--suggest", "--out", str(out)])
            self.assertEqual(rc, 0)
            self.assertIn("helper", out.read_text())

    def test_ai_explain(self):
        with tempfile.TemporaryDirectory() as td:
            _, main_rt = self._rt_tree(td)
            data = rt.ai_explain(main_rt)
            self.assertEqual(data["function_count"], 2)
            self.assertEqual(data["functions_missing_contracts"],
                             ["helper"])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = rt.main(["ai-explain", str(main_rt), "--json"])
            self.assertEqual(rc, 0)
            json.loads(buf.getvalue())

    def test_ai_explain_missing_file(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(
                rt.main(["ai-explain", "/nonexistent/nope.rt"]), 2)

    def test_lint_clean_and_findings(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "clean.rt").write_text(
                "fn ok() requires true ensures true { }\n")
            self.assertTrue(rt.lint_rt(root)["ok"])
            (root / "bad.rt").write_text(
                "fn bare() { }\n// TODO fix\t \n")
            data = rt.lint_rt(root)
            rules = {f["rule"] for f in data["findings"]}
            self.assertIn("missing-contract", rules)
            self.assertIn("todo-marker", rules)
            self.assertIn("tab-indent", rules)
            self.assertIn("trailing-whitespace", rules)
            self.assertFalse(data["ok"])

    def test_lint_long_function_and_cli_exit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            body = "\n".join("// line" for _ in range(30))
            (root / "long.rt").write_text(
                "fn big() requires true ensures true {\n" + body + "\n}\n")
            data = rt.lint_rt(root, max_fn_lines=10)
            self.assertIn("long-function",
                          {f["rule"] for f in data["findings"]})
            with contextlib.redirect_stdout(io.StringIO()):
                rc = rt.main(["lint-rt", "--root", str(root), "--max-fn-lines", "10"])
            self.assertEqual(rc, 1)

    def test_parse_rt_functions_lines(self):
        fns = rt.parse_rt_functions(
            "// header\nfn a() requires true ensures true { }\n"
            "fn b() { }\n")
        self.assertEqual([f["name"] for f in fns], ["a", "b"])
        self.assertEqual(fns[0]["line"], 2)
        self.assertTrue(fns[0]["has_contract"])
        self.assertFalse(fns[1]["has_contract"])


class TestExamplesAndDocs(unittest.TestCase):
    def test_examples_lint_clean(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        data = rt.lint_rt(examples)
        self.assertTrue(data["ok"], data["findings"])
        self.assertEqual(data["rt_files_scanned"], 3)

    def test_examples_all_contracted(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        data = rt.ai_contracts(examples)
        self.assertEqual(data["missing_count"], 0)

    def test_docs_present_and_honest(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        for name in ("UPSTREAM-PR.md", "BENCHMARKS.md", "ROADMAP.md",
                     "AI-AGENT-GUIDE.md", "LANGUAGE-ROADMAP.md"):
            text = (docs / name).read_text()
            self.assertIn("Shiboshree Roy", text, name)
        bench = (docs / "BENCHMARKS.md").read_text()
        self.assertIn("measured 2026-12-20", bench)
        self.assertIn("no Rattle compiler benchmark", bench)


if __name__ == "__main__":
    unittest.main()
