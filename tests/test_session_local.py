"""This session: rep per faction and guild (log + mission database), the aUEC record kept on this
PC (app.money), and the rule that nothing from the game's telemetry is synced online."""

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import money, stats_digest
from app.gamelog import Event, LogSession
from app.tracker import Mission, SessionTracker, rep_split

T0 = datetime(2026, 12, 26, 18, 0, tzinfo=timezone.utc)

NYX = {"contractor": "Headhunters", "rep_rewards": [
    {"who": "Headhunters", "guild": False, "amount": 150},
    {"who": "Mercenary Guild", "guild": True, "amount": 40}]}


class RepSplit(unittest.TestCase):
    def test_offer_number_wins_for_the_faction_and_the_guild_comes_from_the_database(self):
        self.assertEqual(rep_split(Mission("m", rep=175), NYX),
                         [("Headhunters", False, 175), ("Mercenary Guild", True, 40)])

    def test_without_the_database(self):
        self.assertEqual(rep_split(Mission("m", rep=80), None), [("Unknown faction", False, 80)])
        self.assertEqual(rep_split(Mission("m"), None), [])

    def test_guild_only_reward_still_counts_the_offer(self):
        info = {"contractor": "Foxwell", "rep_rewards": [{"who": "Security Guild", "guild": True, "amount": 25}]}
        self.assertEqual(rep_split(Mission("m", rep=60), info),
                         [("Foxwell", False, 60), ("Security Guild", True, 25)])


class TrackerRep(unittest.TestCase):
    def test_completed_missions_add_up_per_faction(self):
        tr = SessionTracker(contract_fn=lambda m: NYX if m.id == "a" else None)
        for mid, rep in (("a", 175), ("b", 50)):
            tr.add(Event("contract_accepted", T0, {"mission_id": mid, "title": f"Job {mid}", "rep": rep}, "s"))
            tr.add(Event("contract_complete", T0 + timedelta(minutes=5), {"mission_id": mid}, "s"))
        tr.add(Event("contract_accepted", T0, {"mission_id": "c", "title": "Failed", "rep": 999}, "s"))
        tr.add(Event("contract_failed", T0, {"mission_id": "c"}, "s"))
        self.assertEqual(tr.rep_rows(), [("Headhunters", False, 175), ("Unknown faction", False, 50),
                                         ("Mercenary Guild", True, 40)])
        self.assertEqual(tr.rep_earned, 225)

    def test_money_in_and_out(self):
        tr = SessionTracker()
        for balance, delta in ((1000, None), (1500, 500), (1200, -300)):
            tr.add(Event("balance", T0, {"balance": balance, "delta": delta, "source": "feed"}, "s"))
        self.assertEqual((tr.balance_change, tr.money_in, tr.money_out), (200, 500, 300))


class Ledger(unittest.TestCase):
    def test_per_session_and_saved_locally(self):
        path = Path(tempfile.mkdtemp()) / "money.json"
        led = money.Ledger(path)
        led.record("live", "Game-1", T0, 1000, None)
        led.record("LIVE", "Game-1", T0, 1600, 600)
        led.record("LIVE", "Game-1", T0, 1400, -200)
        led.record("LIVE", "Game-1", T0, 1450, None)        # reconnected: the change since the last one
        led.flush()
        e = money.Ledger(path).get("LIVE", "Game-1")
        self.assertEqual((e.start, e.end, e.change, e.money_in, e.money_out), (1000, 1450, 450, 650, 200))

    def test_needs_a_session(self):
        led = money.Ledger(Path(tempfile.mkdtemp()) / "money.json")
        led.record("LIVE", "", T0, 1000, None)
        self.assertEqual(led.sessions(), {})


class NothingFromTelemetryOnline(unittest.TestCase):
    def test_digest_drops_feed_events(self):
        session = LogSession(Path("/x/LIVE/Game.log"), "Game-1", T0)
        log = [Event("location", T0, {"location": "Lorville"}, "Game-1", channel="LIVE")]
        feed = [Event("location", T0, {"location": "Area18", "source": "feed"}, "Game-1", channel="LIVE"),
                Event("balance", T0, {"balance": 5, "delta": None, "source": "feed"}, "Game-1", channel="LIVE"),
                Event("death", T0, {"source": "feed"}, "Game-1", channel="LIVE")]
        with_feed = stats_digest.digest(log + feed, [session])
        self.assertEqual(with_feed, stats_digest.digest(log, [session]))
        self.assertNotIn("balance", str(with_feed))

    def test_sync_reads_neither_telemetry_nor_money(self):
        import app.sync as sync

        source = Path(sync.__file__).read_text()
        self.assertNotIn("import telemetry", source)
        self.assertNotIn("money", source.split('"""', 2)[2])     # outside the docstring


if __name__ == "__main__":
    unittest.main()
