"""Engine-free checks for UnrealBuildTool output, test discovery and .NET setup (N23)."""
import contextlib
import io
import os
import unittest

from support import StubProject, TempDir
from uetk import build


class SummaryTest(unittest.TestCase):
    def test_errors_warnings_and_linker_codes_appear_once_before_result(self):
        error = "Source.cpp(7): error C2143: missing token"
        warning = "Header.h(3): warning C4100: unused parameter"
        linker = "Demo.obj : LNK2001: unresolved external symbol"
        lines = ["[1/3] Compile", warning, error, warning, linker, "  Result: Failed", error,
                 "Total execution time: 3 seconds", "BUILD FAILED"]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            build._print_summary(lines)
        self.assertEqual(output.getvalue().splitlines(), [
            "  " + warning, "  " + error, "  " + linker,
            "Result: Failed", "Total execution time: 3 seconds", "BUILD FAILED",
        ])

    def test_problem_limit_counts_distinct_lines_and_keeps_final_status(self):
        lines = ["warning A", "warning B", "warning B", "warning C", "BUILD SUCCESSFUL"]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            build._print_summary(lines, max_problems=1)
        self.assertEqual(output.getvalue().splitlines(),
                         ["  warning A", "  ... 2 more (see log)", "BUILD SUCCESSFUL"])


class TestDiscovery(unittest.TestCase):
    def test_unique_sorted_prefixes_from_nested_source_files(self):
        with TempDir() as root:
            project = StubProject(root)
            self.assertEqual(build.discover_test_prefixes(project), [])
            source = root / "Source"
            nested = source / "Demo" / "Private"
            nested.mkdir(parents=True)
            (source / "Demo.cpp").write_text(
                'IMPLEMENT_SIMPLE_AUTOMATION_TEST(FWalk, "Game.Move.Walk", Flags)\n'
                'IMPLEMENT_SIMPLE_AUTOMATION_TEST(FRun, "Game.Move.Run", Flags)\n', encoding="utf-8")
            (nested / "Assets.cpp").write_text(
                'IMPLEMENT_COMPLEX_AUTOMATION_TEST(\n  FAssets, "Assets.Load", Flags)', encoding="utf-8")
            (root / "Outside.cpp").write_text(
                'IMPLEMENT_SIMPLE_AUTOMATION_TEST(FOther, "Other.Test", Flags)', encoding="utf-8")
            self.assertEqual(build.discover_test_prefixes(project), ["Assets", "Game"])


class UbtEnvironmentTest(unittest.TestCase):
    def test_bundle_precedes_existing_path_without_changing_base(self):
        with TempDir() as root:
            project = StubProject(root)
            project.bundled_dotnet_dir = root / "Bundled Dotnet"
            base = {"PATH": "system", "DOTNET_ROOT": "old"}
            result = build.ubt_env(project, base)
            self.assertEqual(result["PATH"], str(project.bundled_dotnet_dir) + os.pathsep + "system")
            self.assertEqual(result["DOTNET_ROOT"], str(project.bundled_dotnet_dir))
            self.assertEqual(result["DOTNET_MULTILEVEL_LOOKUP"], "0")
            self.assertEqual(base, {"PATH": "system", "DOTNET_ROOT": "old"})

    def test_opt_out_and_missing_bundle_keep_environment(self):
        with TempDir() as root:
            project = StubProject(root)
            for bundle, flag in [(root / "dotnet", "1"), (None, "0")]:
                with self.subTest(bundle=bundle, flag=flag):
                    project.bundled_dotnet_dir = bundle
                    base = {"PATH": "system", "UE_USE_SYSTEM_DOTNET": flag}
                    self.assertEqual(build.ubt_env(project, base), base)
