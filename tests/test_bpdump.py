"""Engine-free checks for exported Blueprints, widgets and data assets (N11)."""
import unittest
from pathlib import Path

from support import TempDir
from uetk import bpdump

FIXTURES = Path(__file__).parent / "fixtures" / "bpdump"
RAW = FIXTURES / "raw"


class CondenseTest(unittest.TestCase):
    def test_all_reports_and_index_match_the_export(self):
        # After an intentional output change, regenerate the expected files with
        # python uetk/bpdump.py tests/fixtures/bpdump/raw tests/fixtures/bpdump/txt
        expected = FIXTURES / "txt"
        with TempDir() as output:
            bpdump.condense_dir(RAW, output)
            self.assertEqual({p.name for p in output.iterdir()}, {p.name for p in expected.iterdir()})
            for path in expected.iterdir():
                with self.subTest(report=path.name):
                    self.assertEqual((output / path.name).read_text(encoding="utf-8"),
                                     path.read_text(encoding="utf-8"))

    def test_asset_metadata_and_report_details(self):
        cases = [
            ("BP_BpdumpSample", "Blueprint", "Actor",
             ["[RPC Server Reliable]", "→ goto", "Trigger (BoxComponent) under DefaultSceneRoot"]),
            ("WBP_SelfTest", "WidgetBlueprint", "UserWidget", ["Widget tree", "Title : TextBlock"]),
            ("Input__IMC_SelfTest", "InputMappingContext", "", ["DefaultKeyMappings", "Key=Gamepad_FaceButton_Top"]),
        ]
        for asset, cls, parent, details in cases:
            with self.subTest(asset=asset):
                base = str(RAW / ("SelfTest__" + asset))
                name, kind, superclass, text = bpdump.condense(base + ".t3d", base + ".cdo.t3d")
                self.assertEqual((name, kind, superclass), (asset.split("__")[-1], cls, parent))
                for detail in details:
                    self.assertIn(detail, text)


class ParseTest(unittest.TestCase):
    def test_nested_objects_keep_properties_from_their_second_block(self):
        objects, order = bpdump.parse_t3d(RAW / "SelfTest__BP_BpdumpSample.scs.t3d")
        script, root, trigger = order
        self.assertEqual(script.cls, "SimpleConstructionScript")
        self.assertEqual(len(script.all("AllNodes")), 2)
        self.assertIs(objects[script.path + ".SCS_Node_0"], root)
        self.assertIs(objects[script.path + ".SCS_Node_1"], trigger)
        self.assertEqual(trigger.cls, "SCS_Node")
        self.assertEqual(root.get("InternalVariableName"), '"DefaultSceneRoot"')
        self.assertEqual(trigger.get("InternalVariableName"), '"Trigger"')
        self.assertIn("SCS_Node_1", root.get("ChildNodes(0)"))
        self.assertEqual(trigger.pins, [])

    def test_blueprint_execution_pin_retains_its_connection(self):
        objects, _ = bpdump.parse_t3d(RAW / "SelfTest__BP_BpdumpSample.t3d")
        node = next(obj for path, obj in objects.items() if path.endswith(":ReceiveBeginPlay.K2Node_CallFunction_0"))
        pin = next(pin for pin in node.pins if pin["name"] == "execute")
        self.assertFalse(pin["out"])
        self.assertEqual(pin["cat"], "exec")
        self.assertEqual(pin["links"][0][0], "K2Node_FunctionEntry_0")


class StringHelpersTest(unittest.TestCase):
    def test_fields_split_only_at_top_level(self):
        text = 'Name="A,B=C",Position=(X=2,Y=(3,4)),Count=5,'
        self.assertEqual(bpdump.split_top(text), ['Name="A,B=C"', 'Position=(X=2,Y=(3,4))', 'Count=5'])
        self.assertEqual(bpdump.kv(text), {"Name": '"A,B=C"', "Position": "(X=2,Y=(3,4))", "Count": "5"})
        self.assertEqual(bpdump.kv("Flag, Key = Value"), {"Key": "Value"})
        self.assertEqual(bpdump.split_top(""), [])

    def test_quoted_and_localised_strings(self):
        self.assertEqual(bpdump.unq(r'"Say \"hi\""'), 'Say "hi"')
        self.assertEqual(bpdump.unq('NSLOCTEXT("Menu","Start","Play, now")'), "Play, now")
        self.assertEqual(bpdump.unq('INVTEXT("Trigger")'), "Trigger")

    def test_short_object_names(self):
        self.assertEqual(bpdump.short("Class'/Script/Engine.Actor'"), "Actor")
        self.assertEqual(bpdump.short("/Game/Test.Default__BP_Test_C"), "BP_Test")
        self.assertEqual(bpdump.short("BP_Test_C:Scene.Trigger"), "Trigger")

    def test_rpc_flags(self):
        self.assertEqual(bpdump.rpc_flags(str(0x00200000 | 0x80)), " [RPC Server Reliable]")
        self.assertEqual(bpdump.rpc_flags(0x01000000), " [RPC Client Unreliable]")
        self.assertEqual(bpdump.rpc_flags(0x4000), " [RPC Multicast Unreliable]")
        self.assertEqual(bpdump.rpc_flags(0x80), "")
        self.assertEqual(bpdump.rpc_flags("bad"), "")
