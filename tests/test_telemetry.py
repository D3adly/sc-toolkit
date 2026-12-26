"""The 5.0 game telemetry feed: schema found in the exe's bytes, frames → snapshots → the log's
event kinds, and the user.cfg block. Frame dicts follow the PTU 5.0.202 schema (field names as
json_format.MessageToDict(preserving_proto_field_name=True) gives them)."""

import tempfile
import unittest
from pathlib import Path

from app import telemetry


def frame(**over):
    f = {
        "header": {"sequence": "7", "game_time_unix_ms": "1796036400000"},
        "game": {"state": "GAME_STATE_IN_GAME"},
        "actor": {
            "state": {"player_name": "Burundux", "uec_balance": "125000", "crime_stat": 0,
                      "locomotion": "ACTOR_LOCOMOTION_STATE_ON_FOOT",
                      "location": {"hierarchy": [{"id": "stanton", "display_name": "Stanton"},
                                                 {"id": "hur", "display_name": "Hurston"},
                                                 {"id": "lorville", "display_name": "Lorville"}],
                                   "jurisdiction": {"id": "hur", "display_name": "Hurston Dynamics"},
                                   "armistice_zone": True}},
            "vitals": {"health": {"current": 80, "max": 100}},
        },
    }
    for path, value in over.items():
        node = f
        keys = path.split("__")
        for k in keys[:-1]:
            node = node.setdefault(k, {})
        node[keys[-1]] = value
    return f


def snap(**over):
    return telemetry.Snapshot.from_dict(frame(**over))


class Snapshots(unittest.TestCase):
    def test_reads_the_actor(self):
        s = snap()
        self.assertTrue(s.in_game)
        self.assertEqual((s.player, s.balance, s.crimestat), ("Burundux", 125000, 0))
        self.assertEqual(s.location, ["Stanton", "Hurston", "Lorville"])
        self.assertEqual((s.place, s.jurisdiction, s.armistice), ("Lorville", "Hurston Dynamics", True))
        self.assertAlmostEqual(s.vitals["health"], 0.8)
        self.assertEqual(s.time.year, 2026)

    def test_tracked_contract_and_quantum(self):
        s = snap(actor__state__tracked_contract={"revision": 3, "details": {
            "contract_id": "abc", "title": "Bounty", "giver_name": "Eckhart",
            "current_objective": {"text": "Kill target"}, "objectives_completed": 1,
            "objectives_total": 3, "ends_at_unix_ms": "1796040000000"}},
            vehicle={"state": {"name": "Cutlass Black", "class_name": "DRAK_Cutlass_Black",
                               "quantum_travel": {"state": "QUANTUM_TRAVEL_STATE_TRAVELING",
                                                  "destination": {"display_name": "Everus Harbor"},
                                                  "eta_seconds": 42.5}}})
        self.assertEqual(s.contract["objective"], "Kill target")
        self.assertEqual((s.contract["done"], s.contract["total"]), (1, 3))
        self.assertIsNotNone(s.contract["ends_at"])
        self.assertEqual((s.vehicle, s.qt_state, s.qt_destination, s.qt_eta),
                         ("Cutlass Black", "traveling", "Everus Harbor", 42.5))

    def test_perf_only_with_debug_info(self):
        self.assertIsNone(snap().perf)
        s = snap(game__debug={"fps": 58.5, "frame_time_ms": 17.1, "gpu_ms": 12.0,
                              "vram": {"used_mb": 9100, "budget_mb": 16000},
                              "network": {"ping_ms": 31.0}, "server": {"fps": 12.0}, "shard_name": "EU-12"})
        self.assertEqual((s.perf["fps"], s.perf["vram_mb"], s.perf["ping_ms"], s.perf["server_fps"],
                          s.perf["shard"]), (58.5, 9100, 31.0, 12.0, "EU-12"))

    def test_pre_5_0_frame(self):
        """4.10 LIVE serves a smaller schema: no header, no game, no location."""
        s = telemetry.Snapshot.from_dict({"actor": {"state": {"uec_balance": "10"}}})
        self.assertEqual((s.game_state, s.balance, s.location), ("", 10, []))


class Diff(unittest.TestCase):
    def kinds(self, prev, cur):
        return [(e.kind, {k: v for k, v in e.data.items() if k != "source"}) for e in telemetry.diff(prev, cur)]

    def test_first_frame_states_where_you_are(self):
        kinds = [k for k, _ in self.kinds(None, snap())]
        self.assertEqual(kinds, ["location", "jurisdiction", "balance", "crimestat"])

    def test_nothing_changed(self):
        self.assertEqual(self.kinds(snap(), snap()), [])

    def test_armistice_and_balance_changes(self):
        prev = snap()
        cur = snap(actor__state__uec_balance="128500")
        cur.armistice = False
        self.assertEqual(self.kinds(prev, cur),
                         [("armistice_leave", {}), ("balance", {"balance": 128500, "delta": 3500})])

    def test_ship_and_quantum(self):
        a = snap()
        b = snap(vehicle={"state": {"name": "Cutlass Black", "quantum_travel": {
            "state": "QUANTUM_TRAVEL_STATE_TRAVELING", "destination": {"display_name": "ARC-L1"}}}})
        c = snap(vehicle={"state": {"name": "Cutlass Black", "quantum_travel": {
            "state": "QUANTUM_TRAVEL_STATE_IDLE"}}})
        self.assertEqual(self.kinds(a, b), [("ship_boarded", {"ship": "Cutlass Black", "ship_class": ""}),
                                            ("qt_target", {"target": "ARC-L1"})])
        self.assertEqual(self.kinds(b, c), [("qt_arrived", {"target": "ARC-L1"})])
        self.assertEqual(self.kinds(c, a), [("ship_left", {"ship": "Cutlass Black"})])

    def test_game_events(self):
        s = snap(events={"events": [{"type": "GAME_EVENT_TYPE_ACTOR_DEAD"},
                                    {"type": "GAME_EVENT_TYPE_ACTOR_DOWNED"}]})
        self.assertEqual([k for k, _ in self.kinds(snap(), s)], ["death", "incapacitated"])

    def test_loading_says_nothing_but_events(self):
        s = snap(game__state="GAME_STATE_LOADING")
        self.assertEqual(self.kinds(snap(), s), [])

    def test_feed_events_are_marked(self):
        e = telemetry.diff(None, snap())[0]
        self.assertEqual(e.data["source"], "feed")


class Passphrase(unittest.TestCase):
    def test_what_the_game_accepts(self):
        self.assertTrue(telemetry.valid_passphrase("MySecret123"))
        self.assertTrue(telemetry.valid_passphrase("a b!"))
        for bad in ("", " lead", "trail ", "-dash", "x" * 129, "ąčę"):
            self.assertFalse(telemetry.valid_passphrase(bad), bad)

    def test_generated_ones_are_valid_and_differ(self):
        a, b = telemetry.generate_passphrase(), telemetry.generate_passphrase()
        self.assertTrue(telemetry.valid_passphrase(a))
        self.assertNotEqual(a, b)


class Shard(unittest.TestCase):
    def test_label_from_the_id(self):
        self.assertEqual(telemetry.shard_label("pub_euw1b_13459838_140"), "EU West 1b · instance 140")
        self.assertEqual(telemetry.shard_label("pub_xyz2a_1_7"), "XYZ 2a · instance 7")
        self.assertEqual(telemetry.shard_label("local_shard"), "local_shard")
        self.assertEqual(telemetry.shard_label(""), "")


class Contract(unittest.TestCase):
    def test_details_kept_until_the_revision_changes(self):
        reader = telemetry.TelemetryReader()
        details = {"contract_id": "c1", "title": "Deliver", "objectives_total": 3}
        first = reader._carry_contract(snap(actor__state__tracked_contract={"revision": 4, "details": details}))
        self.assertEqual(first.contract["title"], "Deliver")
        later = reader._carry_contract(snap(actor__state__tracked_contract={"revision": 4}))
        self.assertEqual(later.contract["title"], "Deliver")
        changed = reader._carry_contract(snap(actor__state__tracked_contract={"revision": 5}))
        self.assertIsNone(changed.contract)
        gone = reader._carry_contract(snap())
        self.assertIsNone(gone.contract)
        self.assertIsNone(gone.contract_revision)


class Schema(unittest.TestCase):
    def test_found_inside_other_bytes(self):
        from google.protobuf import descriptor_pb2

        fds = descriptor_pb2.FileDescriptorSet()
        fds.ParseFromString(telemetry._bundled_schema().read_bytes())
        blob = b"\x00junk\x0a\x05hello" + b"".join(
            f.SerializeToString() + b"\x00\xff padding \x00" for f in fds.file) + b"\x0a\x03end"
        found = telemetry.scan_descriptors(blob)
        self.assertEqual(sorted(found), ["sc/game/telemetry/v1/api.proto", "sc/game/telemetry/v1/types.proto"])
        for f in fds.file:
            self.assertEqual(found[f.name], f.SerializeToString())

    def test_bundled_schema_loads(self):
        s = telemetry.load_schema(None)
        self.assertIn("TelemetryStreamResponse", s.messages)
        self.assertIn("uec_balance", s["ActorState"].DESCRIPTOR.fields_by_name)


class UserCfg(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.cfg = self.dir / "user.cfg"

    def test_adds_and_removes_our_block_only(self):
        self.cfg.write_text("g_language = english\nr_DisplayInfo = 2\n")
        telemetry.enable_in_user_cfg(self.dir)
        text = self.cfg.read_text()
        self.assertIn("server.game.telemetry.enabled = 1", text)
        self.assertTrue(text.startswith("g_language = english\nr_DisplayInfo = 2\n"))
        self.assertTrue(telemetry.user_cfg_enabled(self.dir))
        telemetry.enable_in_user_cfg(self.dir)                  # twice: still one block
        self.assertEqual(self.cfg.read_text().count(telemetry.CFG_BEGIN), 1)
        telemetry.enable_in_user_cfg(self.dir, on=False)
        self.assertEqual(self.cfg.read_text(), "g_language = english\nr_DisplayInfo = 2\n")
        self.assertFalse(telemetry.user_cfg_enabled(self.dir))

    def test_keeps_the_players_own_setting(self):
        self.cfg.write_text("server.game.telemetry.enabled = 1\n")
        telemetry.enable_in_user_cfg(self.dir)
        text = self.cfg.read_text()
        self.assertEqual(text.count("server.game.telemetry.enabled"), 1)
        self.assertIn("server.game.telemetry.debug.displayinfo = 1", text)
        self.assertIn("grpc.client.server.enabled = 1", text)

    def test_port_from_the_log(self):
        exe = self.dir / "Bin64" / "StarCitizen.exe"
        exe.parent.mkdir()
        (self.dir / "Game.log").write_text("<t> [Notice] <GameTelemetry> Local services server is running on 127.0.0.1:2942 [x]\n")
        self.assertEqual(telemetry.logged_port(exe), 2942)

    def test_passphrase_goes_into_our_block(self):
        telemetry.enable_in_user_cfg(self.dir, passphrase="Abc123xyz")
        self.assertIn("server.game.telemetry.passphrase = Abc123xyz", self.cfg.read_text())
        self.assertEqual(telemetry.own_passphrase([self.dir]), "")    # ours, not the player's
        telemetry.enable_in_user_cfg(self.dir, on=False)
        self.assertNotIn("passphrase", self.cfg.read_text())

    def test_the_players_own_passphrase_wins(self):
        self.cfg.write_text("server.game.telemetry.passphrase = MySecret123\n")
        self.assertEqual(telemetry.own_passphrase([self.dir]), "MySecret123")
        telemetry.enable_in_user_cfg(self.dir, passphrase="Other")
        self.assertEqual(self.cfg.read_text().count("server.game.telemetry.passphrase"), 1)

    def test_port_from_user_cfg(self):
        self.cfg.write_text("grpc.client.server.port = 3100\n")
        self.assertEqual(telemetry.cfg_port(self.dir), 3100)
        self.cfg.write_text("grpc.client.server.port = 80\n")
        self.assertIsNone(telemetry.cfg_port(self.dir))

    def test_no_file_yet(self):
        telemetry.enable_in_user_cfg(self.dir)
        self.assertTrue(telemetry.user_cfg_enabled(self.dir))
        telemetry.enable_in_user_cfg(self.dir, on=False)
        self.assertEqual(self.cfg.read_text(), "")


if __name__ == "__main__":
    unittest.main()


class ReaderEndToEnd(unittest.TestCase):
    """A local gRPC server with the real schema stands in for the game."""

    def test_reads_frames_and_events(self):
        import threading
        from concurrent.futures.thread import ThreadPoolExecutor

        import grpc
        from google.protobuf import json_format
        from PySide6.QtCore import QCoreApplication

        app = QCoreApplication.instance() or QCoreApplication([])
        schema = telemetry.load_schema(None)
        Resp = schema["TelemetryStreamResponse"]
        frames = [json_format.ParseDict(frame(), Resp()),
                  json_format.ParseDict(frame(actor__state__uec_balance="126000"), Resp())]

        def stream(_req, ctx):
            if dict(ctx.invocation_metadata()).get("authorization") != "Bearer right-one":
                ctx.abort(grpc.StatusCode.UNAUTHENTICATED, "wrong passphrase")
            yield from frames

        handler = grpc.method_handlers_generic_handler(telemetry.SERVICE.strip("/"), {
            "TelemetryStream": grpc.unary_stream_rpc_method_handler(
                stream, request_deserializer=schema["TelemetryStreamRequest"].FromString,
                response_serializer=lambda m: m.SerializeToString())})
        server = grpc.server(ThreadPoolExecutor(max_workers=2))
        server.add_generic_rpc_handlers((handler,))
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        self.addCleanup(server.stop, None)

        reader = telemetry.TelemetryReader()
        events, snaps = [], []
        reader.event.connect(events.append)
        reader.snapshot.connect(snaps.append)
        done = threading.Event()
        outcome = []
        self.assertEqual(reader._stream(grpc, schema, port, "wrong"), "rejected")
        threading.Thread(target=lambda: (outcome.append(reader._stream(grpc, schema, port, "right-one")),
                                         done.set()), daemon=True).start()
        self.assertTrue(done.wait(10))
        self.assertEqual(outcome, ["frames"])
        app.processEvents()
        self.assertEqual(len(snaps), 2)
        self.assertEqual(reader.state, "connected")
        self.assertEqual([e.data.get("delta") for e in events if e.kind == "balance"], [None, 1000])
