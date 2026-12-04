"""N-294 (issue #7): every movement of the military advisor reaches the hub (Movimentos tab), read by the Attack Alert
or, for accounts without it, by the Movimentos action, which comes back when the next movement lands."""
import random
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock


def _import_real(*names):
    """Other runner tests leave stub modules (no spec, no file) in sys.modules; set them
    aside while the real modules are imported, then put them back."""
    stubs = {name: module for name, module in sys.modules.items()
             if name != "__main__" and getattr(module, "__spec__", None) is None and getattr(module, "__file__", None) is None}
    before = dict(sys.modules)
    for name in stubs:
        del sys.modules[name]
    try:
        import importlib
        return [importlib.import_module(name) for name in names]
    finally:
        sys.modules.clear()
        sys.modules.update(before)


_military, _movements, _monitoring = _import_real("game_client.actions.military", "runners.movements", "runners.monitoring")
movement_details_from_json = _military.movement_details_from_json
MovementsRunner, next_reading, alert_reads_account = (
    _movements.MovementsRunner, _movements.next_reading, _movements.alert_reads_account)

RAW = [
    {"event": {"id": "71", "mission": "transport", "missionIconClass": "transport", "missionText": "Transportar (em curso)"},
     "eventTime": 1_800_000_600, "isOwnArmyOrFleet": True, "isHostile": False,
     "resources": [{"cssClass": "resource_icon sulfur", "amount": "8.000"}],
     "fleet": {"amount": 16, "ships": [{"cssClass": "ship_transport", "amount": "16"}]}, "army": {"amount": 0, "units": []},
     "origin": {"name": "Corinto", "avatarName": "Eu", "cityId": 1}, "target": {"name": "Delfos", "avatarName": "Eu", "cityId": 2}},
    {"event": {"id": "72", "mission": "plunder", "missionIconClass": "plunder", "missionText": "Saquear"},
     "eventTime": 1_800_001_200, "isOwnArmyOrFleet": False, "isHostile": True,
     "fleet": {"amount": 40}, "army": {"amount": "1.240"},
     "origin": {"name": "Esparta", "avatarName": "Kratos_BR", "cityId": 9}, "target": {"name": "Atenas", "cityId": 1}},
]


class ParseTests(unittest.TestCase):
    def test_cargo_ships_and_the_totals_of_a_hostile_movement(self):
        own, hostile = movement_details_from_json(RAW)
        self.assertEqual((own["cargo"], own["fleet"], own["is_own"], own["is_hostile"]),
                         ({"sulfur": 8000}, {"transport": 16}, True, False))
        self.assertEqual((hostile["is_hostile"], hostile["army_amount"], hostile["fleet_amount"]), (True, 1240, 40))
        self.assertEqual(hostile["origin"]["avatarName"], "Kratos_BR")
        self.assertEqual(hostile["mission_key"], "plunder")


class NextReadingTests(unittest.TestCase):
    def test_right_after_the_next_arrival_never_sooner_than_3_min(self):
        details = movement_details_from_json(RAW)
        delay, reason = next_reading(details, now=1_800_000_000, rng=random.Random(3))
        self.assertTrue(600 + 30 <= delay <= 600 + 120, delay)
        self.assertEqual(reason, "próxima chegada")
        soon = [{"event_time": 1_800_000_010}]
        self.assertTrue(180 <= next_reading(soon, now=1_800_000_000)[0] <= 300)

    def test_nothing_moving_waits_20_to_40_min(self):
        landed = [{"event_time": 1_799_999_000}]
        self.assertTrue(1_200 <= next_reading(landed, now=1_800_000_000)[0] <= 2_400)
        self.assertTrue(1_200 <= next_reading([], now=1_800_000_000)[0] <= 2_400)


def _snapshot(minutes_ago):
    at = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return {"cities": [{"id": 5}], "base_snapshot": {"attack_alert_state": {"checked_at": at.isoformat(), "interval_minutes": 20}}}


class RunnerTests(unittest.TestCase):
    def runner(self, snapshot):
        runner = MovementsRunner.__new__(MovementsRunner)
        runner.log = MagicMock()
        runner.hub = MagicMock()
        runner.get_snapshot = MagicMock(return_value=snapshot)
        runner.resolve_credentials = MagicMock(return_value={"email": "x"})
        runner.save_game_client = MagicMock()
        client = MagicMock()
        client.fetch_military_advisor.return_value = {"movement_details": movement_details_from_json(RAW), "time_now": 1_800_000_000}
        runner.get_or_login_game_client = MagicMock(return_value=client)
        return runner, client

    def run_job(self, runner):
        return runner.execute({"job_id": "j", "account_id": "a", "game_account_id": "g", "inputs": {}})

    def test_the_alert_reads_the_account_so_the_action_only_waits(self):
        runner, _client = self.runner(_snapshot(5))
        result = self.run_job(runner)
        runner.get_or_login_game_client.assert_not_called()
        self.assertTrue(1_800 <= result.reschedule_seconds <= 3_600)
        self.assertTrue(alert_reads_account(_snapshot(30), datetime.now(timezone.utc).timestamp()))
        self.assertFalse(alert_reads_account(_snapshot(120), datetime.now(timezone.utc).timestamp()))

    def test_reads_saves_every_movement_and_comes_back_after_the_next_arrival(self):
        runner, client = self.runner(_snapshot(240))
        result = self.run_job(runner)
        client.fetch_military_advisor.assert_called_once_with(5)
        saved = runner.hub.update_military_movements.call_args.args[1]
        self.assertEqual((saved["read_by"], len(saved["movement_details"])), ("movements", 2))
        self.assertTrue(630 <= result.reschedule_seconds <= 720, result.reschedule_seconds)

    def test_an_error_tries_again_in_45_to_90_min(self):
        runner, client = self.runner({"cities": [{"id": 5}]})
        client.fetch_military_advisor.side_effect = RuntimeError("tela quebrada")
        result = self.run_job(runner)
        self.assertTrue(result.success)
        self.assertTrue(2_700 <= result.reschedule_seconds <= 5_400)


class AlertTimingTests(unittest.TestCase):
    """Rodrigo: an account with the Attack Alert showed a transport loading and then nothing for 20 min. The Alert
    now also reads right after the next arrival or end of loading."""

    def test_the_alert_saves_every_movement_and_says_when_the_next_one_lands(self):
        runner = _monitoring.AlertAttacksRunner.__new__(_monitoring.AlertAttacksRunner)
        runner.hub, runner.log = MagicMock(), MagicMock()
        wait = runner._save_movements("j", "g", {"time_now": 1_800_000_000, "movements": RAW})
        saved = runner.hub.update_military_movements.call_args.args[1]
        self.assertEqual((saved["read_by"], len(saved["movement_details"])), ("alert", 2))
        self.assertTrue(600 + 30 <= wait <= 600 + 120, wait)                 # the transport lands in 10 min
        self.assertIsNone(runner._save_movements("j", "g", {"time_now": 1_800_000_000, "movements": []}))


if __name__ == "__main__":
    unittest.main()
