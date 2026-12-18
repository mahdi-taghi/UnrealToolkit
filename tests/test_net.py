"""Read multiplayer session files and logs without launching Unreal Engine (N24)."""
import json
import unittest

from support import StubProject, TempDir
from uetk import net


class DefaultMapTest(unittest.TestCase):
    def test_missing_ini_or_section_has_no_default_map(self):
        with TempDir() as root:
            project = StubProject(root)
            self.assertIsNone(net.default_map(project))
            config = root / "Config"
            config.mkdir()
            (config / "DefaultEngine.ini").write_text(
                "[Other]\nGameDefaultMap=/Game/Maps/Other.Other\n", encoding="utf-8")
            self.assertIsNone(net.default_map(project))

    def test_package_path_with_and_without_utf8_bom(self):
        with TempDir() as root:
            project = StubProject(root)
            ini = root / "Config" / "DefaultEngine.ini"
            ini.parent.mkdir()
            for encoding in ("utf-8", "utf-8-sig"):
                with self.subTest(encoding=encoding):
                    ini.write_text("[/Script/EngineSettings.GameMapsSettings]\n"
                                   "GameDefaultMap=/Game/Maps/Main.Main\n", encoding=encoding)
                    self.assertEqual(net.default_map(project), "/Game/Maps/Main")


class SessionTest(unittest.TestCase):
    def test_missing_and_invalid_sessions(self):
        with TempDir() as root:
            project = StubProject(root)
            self.assertIsNone(net.read_session(project))
            folder = project.out_dir / "net"
            folder.mkdir(exist_ok=True)
            (folder / "session.json").write_text('{"instances":', encoding="utf-8")
            self.assertIsNone(net.read_session(project))
            self.assertEqual(net.merged_log(project), [])

    def test_merge_and_filter_interleaved_instance_logs(self):
        with TempDir() as root:
            project = StubProject(root)
            folder = project.out_dir / "net"
            folder.mkdir()
            first = "[2026.11.24-14.49.05:090][  0]LogNet: Connecting"
            second = "[2026.11.24-14.49.05:100][  0]LogNet: Warning: retry"
            last = "[2026.11.24-14.49.05:300][  1]LogNet: Error: timeout"
            server = folder / "server.log"
            client = folder / "client.log"
            server.write_text(second + "\n  retry details\n", encoding="utf-8")
            client.write_text(first + "\n" + last + "\n", encoding="utf-8")
            session = {"instances": {"server": {"log": str(server)}, "client1": {"log": str(client)}}}
            (folder / "session.json").write_text(json.dumps(session), encoding="utf-8")

            expected = ["client1  " + first, "server   " + second, "server     retry details", "client1  " + last]
            self.assertEqual(net.read_session(project), session)
            self.assertEqual(net.merged_log(project), expected)
            self.assertEqual(net.merged_log(project, grep="RETRY"), expected[1:3])
            self.assertEqual(net.merged_log(project, errors=True), [expected[1], expected[3]])
            self.assertEqual(net.merged_log(project, tail=2), expected[-2:])
            self.assertEqual(net.merged_log(project, errors=True, tail=1), expected[-1:])
