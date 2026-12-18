"""Engine-free checks for CSV profiler captures and comparisons (N10)."""
import unittest
from pathlib import Path

from support import TempDir
from uetk import perf

CAPTURE = Path(__file__).parent / "fixtures" / "perf" / "capture.csv"


class ParseCsvTest(unittest.TestCase):
    def test_final_header_describes_columns_added_during_capture(self):
        columns = perf.parse_csv(CAPTURE)
        self.assertEqual(len(columns["FrameTime"]), 156)
        self.assertEqual(len(columns["Scheduler/RHIInterruptThread/SignalStandbyThread"]), 141)
        self.assertEqual(len(columns["FMsgLogf/FMsgLogfCount"]), 136)
        all_frames = perf.parse_csv(CAPTURE, skip_frames=0)["FrameTime"]
        self.assertEqual(len(all_frames), 161)
        self.assertEqual(all_frames[5:], columns["FrameTime"])

    def test_empty_capture(self):
        with TempDir() as root:
            path = root / "empty.csv"
            path.touch()
            self.assertEqual(perf.parse_csv(path), {})

    def test_ignores_metadata_and_bad_cells_without_losing_their_neighbours(self):
        with TempDir() as root:
            path = root / "capture.csv"
            path.write_text("EVENTS,FrameTime,GPUTime\n,12,missing\n,13,9\n[HasHeaderRowAtEnd],1\n",
                            encoding="utf-8")
            self.assertEqual(perf.parse_csv(path, skip_frames=0), {"FrameTime": [12, 13], "GPUTime": [9]})


class SummaryTest(unittest.TestCase):
    def test_headlines_and_heaviest_game_thread_categories(self):
        summary = perf.summarize(CAPTURE, "sample")
        self.assertEqual(summary["label"], "sample")
        self.assertEqual(summary["frames"], 156)
        self.assertEqual(summary["stats"]["FrameTime"],
                         {"median": 12.4637, "p95": 13.1106, "max": 14.008, "min": 11.2938})
        self.assertEqual(summary["stats"]["GameThreadTime"]["median"], 7.5337)
        self.assertEqual(summary["stats"]["GPUTime"]["median"], 11.6225)
        heaviest = summary["game_thread"]
        self.assertEqual(len(heaviest), 12)
        self.assertEqual(list(heaviest.values()), sorted(heaviest.values(), reverse=True))
        self.assertEqual(list(heaviest.items())[:2], [("EventWait", 4.9254), ("UI", 2.6718)])
        self.assertNotIn("warning", summary)
        self.assertNotIn("render_thread", summary["notes"])

    def test_throttle_threshold_and_zero_render_thread(self):
        with TempDir() as root:
            path = root / "capture.csv"
            header = "EVENTS,FrameTime,RenderThreadTime\n" + ",1,1\n" * 5
            path.write_text(header + ",151,0\n,160,0\n,100,0\n", encoding="utf-8")
            slow = perf.summarize(path, "slow")
            self.assertIn("throttled", slow["warning"])
            self.assertIn("RenderThreadTime", slow["notes"]["render_thread"])

            path.write_text(header + ",150,0\n,160,2\n,100,0\n", encoding="utf-8")
            borderline = perf.summarize(path, "borderline")
            self.assertNotIn("warning", borderline)
            self.assertNotIn("render_thread", borderline["notes"])

    def test_compare_shows_changes_only_for_shared_stats_and_handles_zero_baseline(self):
        a = {"label": "before", "stats": {"FrameTime": {"median": 8}, "GPUTime": {"median": 0},
                                          "GameThreadTime": {"median": 5}}}
        b = {"label": "after", "stats": {"FrameTime": {"median": 6}, "GPUTime": {"median": 4},
                                         "RenderThreadTime": {"median": 1}}}
        rows = [line.split() for line in perf.format_compare(a, b).splitlines()]
        self.assertEqual(rows, [
            ["median", "before", "after", "delta", "%"],
            ["FrameTime", "8.00", "6.00", "-2.00", "-25.0%"],
            ["GPUTime", "0.00", "4.00", "+4.00", "+0.0%"],
        ])
