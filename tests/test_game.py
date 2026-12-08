"""uetk/game.py: finding a packaged game, its command line, and reading its log."""
import os
import time
import unittest

import support  # noqa: F401  (sys.path)
from support import StubProject, TempDir

from uetk import game
from uetk.project import ToolkitError

LOG = """[2026.12.09-01.00.00:000][  0]LogInit: Display: Starting Game.
[2026.12.09-01.00.01:000][  1]LogTemp: Warning: something odd
[2026.12.09-01.00.02:000][  2]LogScript: Error: Accessed None trying to read property Mesh
[2026.12.09-01.00.03:000][  3]LogScript: Error: Accessed None trying to read property Mesh
[2026.12.09-01.00.04:000][  4]LogWorld: Bringing World /Game/Maps/Main.Main up for play (max tick rate 0)
"""


class FindTest(unittest.TestCase):
    def test_find_exe_prefers_the_game_binary(self):
        with TempDir() as tmp:
            project = StubProject(tmp / "Demo")
            project.uproject.parent.mkdir(parents=True)
            win = tmp / "archive" / "Windows"
            (win / "Demo" / "Binaries" / "Win64").mkdir(parents=True)
            (win / "Demo.exe").write_bytes(b"stub")
            (win / "Demo" / "Binaries" / "Win64" / "CrashReportClient.exe").write_bytes(b"x")
            old = win / "Demo" / "Binaries" / "Win64" / "Demo.exe"
            new = win / "Demo" / "Binaries" / "Win64" / "Demo-Win64-Shipping.exe"
            old.write_bytes(b"x")
            new.write_bytes(b"x")
            os.utime(old, (time.time() - 100, time.time() - 100))
            self.assertEqual(game.find_exe(project, tmp / "archive"), new)
            self.assertTrue(game.is_shipping(new))
            self.assertFalse(game.is_shipping(old))
            with self.assertRaisesRegex(ToolkitError, "package it first"):
                game.find_exe(project, tmp / "nothing")


class CmdlineTest(unittest.TestCase):
    def test_arguments(self):
        args = game.cmdline("G.exe", "/Game/Maps/Main", "800x600", ["stat fps", "r.VSync 0"], "D:/l.log", ["-dx11"])
        self.assertEqual(args, ["G.exe", "/Game/Maps/Main", "-windowed", "-ResX=800", "-ResY=600", "-unattended",
                                "-nosplash", "-abslog=D:/l.log", "-ExecCmds=stat fps,r.VSync 0", "-dx11"])
        self.assertNotIn("-ExecCmds=", " ".join(game.cmdline("G.exe")))

    def test_refusals(self):
        with self.assertRaisesRegex(ToolkitError, "commas"):
            game.cmdline("G.exe", execs=["a,b"])
        with self.assertRaisesRegex(ToolkitError, "WIDTHxHEIGHT"):
            game.cmdline("G.exe", res="big")


class AnalyzeTest(unittest.TestCase):
    def test_errors_once_and_warnings_counted(self):
        r = game.analyze(LOG)
        self.assertEqual(r["errors"], ["LogScript: Error: Accessed None trying to read property Mesh"])
        self.assertEqual(r["warnings"], 1)
        self.assertIsNone(r["crash"])

    def test_crash(self):
        r = game.analyze(LOG + "[2026.12.09-01.00.05:000][  5]LogWindows: Error: === Critical error: ===\n"
                         "[2026.12.09-01.00.05:000][  5]LogWindows: Error: [Callstack] 0x01 G.exe!UEngine::Exec() []\n")
        self.assertIn("Critical error", r["crash"])
        self.assertEqual(r["callstack"], ["0x01 G.exe!UEngine::Exec() []"])
        self.assertFalse(any("Callstack" in e for e in r["errors"]))

    def test_failed(self):
        base = {"crash": None, "closed": "closed", "ready_s": 3.0, "exit_code": 0, "timed_out": False,
                "errors": ["LogScript: Error: x"]}
        self.assertEqual(game.failed(base), [])
        self.assertEqual(len(game.failed(base, strict=True)), 1)
        self.assertIn("before it was ready", game.failed(dict(base, closed="exited on its own", ready_s=None,
                                                              exit_code=3))[0])
        self.assertIn("timeout", game.failed(dict(base, ready_s=None, timed_out=True))[0])
        self.assertIn("crashed", game.failed(dict(base, crash="Fatal error"))[0])


class CookSummaryTest(unittest.TestCase):
    def test_condenses_a_cook_log(self):
        from uetk import build
        lines = ["LogInit: Display: Loading", "  LogCook: Warning: Unable to find package /Game/Old",
                 "LogCook: Warning: Unable to find package /Game/Old",
                 "LogSavePackage: Error: Can't save /Game/Broken: it references /Game/Missing",
                 "ERROR: Cook failed.", "AutomationTool exiting with ExitCode=25 (Error_UnknownCookFailure)"]
        s = build.cook_summary(lines)
        self.assertEqual(s["by_category"], {"LogCook": {"Error": 0, "Warning": 2},
                                            "LogSavePackage": {"Error": 1, "Warning": 0}})
        self.assertEqual(s["warnings"], ["LogCook: Unable to find package /Game/Old"])
        self.assertEqual(s["uat_errors"], ["Cook failed."])
        self.assertEqual(s["exit"], (25, "Error_UnknownCookFailure"))
        text = "\n".join(build.format_cook_summary(s))
        self.assertIn("LogSavePackage 1 error(s)", text.splitlines()[0])
        self.assertIn("exit code 25 (Error_UnknownCookFailure)", text)


if __name__ == "__main__":
    unittest.main()
