"""Exercise the public entry points without Qt, network or system changes."""

import io
import os
from pathlib import Path
import runpy
import subprocess
import sys
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

from ailinux_kernel_builder import cli


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "ailinux-kernel-builder.py"
LAUNCHER = ROOT / "build_ailinux_kernel.sh"


class EntrypointTests(unittest.TestCase):
    def setUp(self):
        gui = types.ModuleType("ailinux_kernel_builder.gui")
        gui.run = self.gui = Mock(return_value=7)
        reporter = types.ModuleType("ailinux_kernel_builder.bug_reporter")
        reporter.install = self.reporter = Mock()
        self.enter(patch.dict(sys.modules, {gui.__name__: gui, reporter.__name__: reporter}))
        self.check_deps = self.enter(patch.object(cli, "check_dependencies", return_value=8))
        self.install_deps = self.enter(patch.object(cli, "install_dependencies", return_value=9))
        self.verify = self.enter(patch.object(cli, "verify_archive", return_value=10))
        self.build = self.enter(patch.object(cli, "build_kernel_cli", return_value=11))

    def enter(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def run_entry(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(sys, "argv", [str(ENTRY), *args]),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
            self.assertRaises(SystemExit) as result,
        ):
            runpy.run_path(str(ENTRY), run_name="__main__")
        return result.exception.code, stdout.getvalue(), stderr.getvalue()

    def test_default_and_explicit_gui_keep_app_directory(self):
        for args in ((), ("--gui",)):
            with self.subTest(args=args):
                self.gui.reset_mock()
                self.assertEqual(self.run_entry(*args)[0], 7)
                self.gui.assert_called_once_with(ROOT)
        self.reporter.assert_not_called()

    def test_help_stays_headless_and_side_effect_free(self):
        code, stdout, stderr = self.run_entry("--help")
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("--check-deps", stdout)
        self.assertIn("--build", stdout)
        self.gui.assert_not_called()
        self.reporter.assert_not_called()

    def test_check_dependencies_and_verify_have_explicit_dispatch(self):
        self.assertEqual(self.run_entry("--check-deps")[0], 8)
        self.check_deps.assert_called_once_with()
        self.assertEqual(self.run_entry("--verify", "linux-6.12.1.tar.xz")[0], 10)
        self.verify.assert_called_once_with(Path("linux-6.12.1.tar.xz"), cli.VERIFY_FULL, ROOT)
        self.gui.assert_not_called()
        self.reporter.assert_not_called()

    def test_install_flags_are_explicit_and_never_implicit(self):
        self.assertEqual(self.run_entry("--install-deps")[0], 9)
        self.install_deps.assert_called_once_with()
        for extra in ((), ("--install",)):
            with self.subTest(extra=extra):
                self.build.reset_mock()
                self.assertEqual(self.run_entry("--build", "linux-6.12.1.tar.xz", *extra)[0], 11)
                archive, options, app_dir = self.build.call_args.args
                self.assertEqual((archive, app_dir), (Path("linux-6.12.1.tar.xz"), ROOT))
                self.assertIs(options.install_after_build, bool(extra))
        self.gui.assert_not_called()
        self.reporter.assert_not_called()

    def test_unknown_ambiguous_or_unpaired_args_have_no_side_effects(self):
        for args in (
            ("--unknown",),
            ("--install",),
            ("--check-deps", "--install-deps"),
            ("--gui", "--install-deps"),
            ("--verify", "linux-6.12.1.tar.xz", "--install"),
            ("--jobs", "2"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.run_entry(*args)[0], 2)
        for action in (self.gui, self.reporter, self.check_deps, self.install_deps, self.verify, self.build):
            action.assert_not_called()

    def test_shell_wrapper_forwards_exact_argument_boundaries(self):
        # Replace exec only in the fixture; no real interpreter or build runs.
        run = subprocess.run(
            ["bash", "-c", 'exec() { printf "<%s>\\n" "$@"; }; source /dev/stdin "$@"',
             "wrapper-fixture", "--verify", "archive with spaces.tar.xz"],
            input=LAUNCHER.read_text(encoding="utf-8"), text=True,
            env={"PATH": os.defpath}, capture_output=True, check=True,
        )
        self.assertEqual(run.stdout.splitlines()[2:], ["<--verify>", "<archive with spaces.tar.xz>"])


if __name__ == "__main__":
    unittest.main()
