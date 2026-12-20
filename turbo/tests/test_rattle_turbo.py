#!/usr/bin/env python3
# Copyright 2026 Shiboshree Roy
# SPDX-License-Identifier: Apache-2.0
"""Tests for Rattle Turbo Fork Upgrade v4.0.0.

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
            "commit": PINNED, "edition": "Fork Upgrade v4.0.0"}))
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
        self.assertEqual(rt.VERSION, "4.0.0")
        self.assertEqual(rt.EDITION, "Fork Upgrade v4.0.0")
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
        self.assertEqual(lock["edition"], "Fork Upgrade v4.0.0")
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
            self.assertEqual(data["edition"], "Fork Upgrade v4.0.0")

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
            self.assertIn("Fork Upgrade v4.0.0", out)


class TestSelftestQuickstart(unittest.TestCase):
    def test_selftest_ok(self):
        data = rt.selftest()
        self.assertTrue(data["ok"], data)
        self.assertEqual(data["failed"], 0)
        self.assertGreaterEqual(data["passed"], 10)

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
            self.assertIn("Rattle Turbo 4.0.0", html)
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
        self.assertIn("4.0.0", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
