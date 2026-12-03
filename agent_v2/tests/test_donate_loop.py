"""N-130: the donation loop never tries to give more than the city has (construction keeps its part)."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from requests.exceptions import ReadTimeout

from runners.donate_loop import DonateLoopRunner
import time

from services.donation_automation import (
    cap_donation, free_fast_until, free_wake_delay, is_quantity_refused, plan_with_free_balance,
)


class CapDonationTests(unittest.TestCase):
    def test_the_case_from_the_logs_gives_what_the_city_has(self):
        # planned 9,930 of wood (25% of a day's production), the construction left 4,000 and reserves 1,500
        given, carry = cap_donation(planned=9_930, remaining=2_278_241, stock=4_000, reserved=1_500, cycle_amount=9_930)
        self.assertEqual(given, 2_500)
        self.assertEqual(carry, 7_430)

    def test_never_more_than_the_island_still_needs(self):
        self.assertEqual(cap_donation(planned=9_000, remaining=3_000, stock=50_000, reserved=0, cycle_amount=9_000), (3_000, 0))

    def test_reservations_bigger_than_the_stock_give_nothing(self):
        self.assertEqual(cap_donation(planned=5_000, remaining=10_000, stock=2_000, reserved=3_000, cycle_amount=5_000), (0, 5_000))

    def test_carry_over_never_grows_past_one_cycle(self):
        # 3 cycles of 5,000 with nothing to give: the next one plans at most 5,000 + 5,000
        _given, carry = cap_donation(planned=15_000, remaining=100_000, stock=0, reserved=0, cycle_amount=5_000)
        self.assertEqual(carry, 5_000)

    def test_the_game_refusal_is_recognised(self):
        self.assertTrue(is_quantity_refused("Server errors for action IslandScreen&function=donate: ['Não podes doar uma quantidade dessas. Por favor verifica']"))
        self.assertFalse(is_quantity_refused("Connection reset by peer"))


class CityStockTests(unittest.TestCase):
    def test_every_resource_is_read_from_the_city_page(self):
        html = ('updateGlobalData({"headerData":{"currentResources":JSON.parse(\'{\\"citizens\\":1,\\"population\\":2,'
                '\\"resource\\":4321,\\"2\\":222,\\"1\\":111,\\"4\\":444,\\"3\\":333}\'),'
                'maxResources: JSON.parse(\'{\\"resource\\":100000,\\"1\\":100000}\'), resourceProduction: 0.5,'
                '["updateBackgroundData", {"islandId":"77","name":"Polis","tradegood":"3"}], ["updateTemplateData", {}]')
        runner = DonateLoopRunner.__new__(DonateLoopRunner)
        runner._current_client = SimpleNamespace(_server_url="https://s1.example", _request=MagicMock(return_value=SimpleNamespace(text=html)))
        stock = runner._fetch_city_resources("123")
        self.assertEqual((stock["wood"], stock["wine"], stock["marble"], stock["crystal"], stock["sulfur"]), (4321, 111, 222, 333, 444))

    def test_reservations_come_from_the_hub_and_never_break_the_cycle(self):
        runner = DonateLoopRunner.__new__(DonateLoopRunner)
        runner.log = MagicMock()
        runner.hub = MagicMock()
        runner.hub.get_construction_reservations.return_value = {"reservations": {"123": {"wood": 1500, "glas": 70}}}
        self.assertEqual(runner._reserved_for("j", "ga", "123", "wood"), 1500)
        self.assertEqual(runner._reserved_for("j", "ga", "123", "crystal"), 70)
        runner.hub.get_construction_reservations.side_effect = RuntimeError("hub fora")
        self.assertEqual(runner._reserved_for("j", "ga", "123", "wood"), 0)


class NetworkRetryTests(unittest.TestCase):
    def test_game_client_never_reposts_donation_after_lost_response(self):
        from game_client.client import GameClient
        from game_client.exceptions import GameClientError
        from requests.exceptions import ConnectionError

        for error in (ReadTimeout("Read timed out"), ConnectionError("Connection reset")):
            with self.subTest(error=type(error).__name__):
                client = GameClient.__new__(GameClient)
                client._enforce_delay = MagicMock()
                client.session = MagicMock()
                client.session.request.side_effect = error
                with self.assertRaises(GameClientError):
                    client._request("POST", "https://game.invalid", data={"action": "IslandScreen", "function": "donate"})
                client.session.request.assert_called_once()

    def test_read_requests_keep_their_network_retries(self):
        from game_client.client import GameClient
        client = GameClient.__new__(GameClient)
        client._enforce_delay = MagicMock()
        client.session = MagicMock()
        response = MagicMock(status_code=200)
        client.session.request.side_effect = [ReadTimeout("timeout"), response]
        client.captcha_detector = MagicMock()
        client.captcha_detector.check_response.return_value = False
        with patch("game_client.client.time.sleep"):
            self.assertIs(client._request("GET", "https://game.invalid"), response)
        self.assertEqual(client.session.request.call_count, 2)

    def runner_and_job(self):
        runner = DonateLoopRunner.__new__(DonateLoopRunner)
        runner.log = MagicMock()
        runner.resolve_credentials = MagicMock(return_value={"email": "test"})
        runner.get_or_login_game_client = MagicMock()
        job = {"job_id": "j", "account_id": "a", "inputs": {
            "city_id": "123", "donation_type": "wood", "donation_method": 2,
            "method_value": 25, "carry_over_amount": 12, "random_wait_minutes": 0,
        }}
        return runner, job

    def test_login_timeout_preserves_inputs_and_waits_five_minutes(self):
        runner, job = self.runner_and_job()
        runner.get_or_login_game_client.side_effect = ReadTimeout("Read timed out. (read timeout=30)")
        result = runner.execute(job)
        self.assertFalse(result.success)
        self.assertEqual(result.reschedule_seconds, 300)
        self.assertEqual(result.reschedule_inputs, job["inputs"])
        self.assertTrue(result.data["retryable"])
        self.assertFalse(result.data["donation_outcome_unknown"])

    def test_submission_timeout_does_not_immediately_repeat_donation(self):
        runner, job = self.runner_and_job()
        client = runner.get_or_login_game_client.return_value
        client.donate.side_effect = ReadTimeout("Read timed out")
        runner._compute_donation_amount = MagicMock(return_value=100)
        runner._fetch_city_resources = MagicMock(return_value={"wood": 1000})
        runner._reserved_for = MagicMock(return_value=0)
        with patch("runners.donate_loop.fetch_donation_project_state", return_value={
            "remaining": 10000, "is_upgrading": False, "island_id": "77",
        }), patch("runners.donate_loop.fetch_worker_baseline"), patch("runners.donate_loop.fetch_city_context", return_value={}):
            result = runner.execute(job)
        client.donate.assert_called_once()
        self.assertFalse(result.success)
        self.assertEqual(result.reschedule_seconds, 86400)
        self.assertTrue(result.data["donation_outcome_unknown"])
        self.assertEqual(result.reschedule_inputs["carry_over_amount"], 0)



class FreeBalanceTests(unittest.TestCase):
    """N-283: an account back from the graveyard has a free donation balance; the game spends it first."""

    def test_up_to_the_chosen_level_the_balance_completes_the_level(self):
        # 5,000 from the cycle, the level needs 300,000, 1,000,000 free: all of it from the balance
        self.assertEqual(plan_with_free_balance(planned=5_000, remaining=300_000, stock=0, reserved=0, cycle_amount=5_000,
                                                free=1_000_000, fast=True), (300_000, 0, 300_000))
        # N-288: a last balance smaller than the level is given whole and alone -- the warehouse is left alone
        self.assertEqual(plan_with_free_balance(planned=5_000, remaining=100_000, stock=50_000, reserved=0, cycle_amount=5_000,
                                                free=80_000, fast=True), (80_000, 0, 80_000))

    def test_above_the_level_the_job_rule_goes_on_paid_by_the_balance(self):
        self.assertEqual(plan_with_free_balance(planned=5_000, remaining=300_000, stock=0, reserved=0, cycle_amount=5_000,
                                                free=1_000_000, fast=False), (5_000, 0, 5_000))

    def test_the_warehouse_part_never_touches_the_construction_reservations(self):
        given, _carry, from_free = plan_with_free_balance(planned=9_000, remaining=300_000, stock=4_000, reserved=3_000,
                                                          cycle_amount=9_000, free=2_000, fast=False)
        self.assertEqual((given, from_free), (3_000, 2_000))            # 1,000 from the warehouse = 4,000 - 3,000
        # N-288: reservations bigger than the city's wood never cut the balance
        given, _carry, from_free = plan_with_free_balance(planned=9_000, remaining=300_000, stock=1_000, reserved=5_000,
                                                          cycle_amount=9_000, free=8_000, fast=False)
        self.assertEqual((given, from_free), (8_000, 8_000))

    def test_the_level_is_chosen_per_destination(self):
        inputs = {"free_until_sawmill": "30", "free_until_luxury": ""}
        self.assertEqual((free_fast_until(inputs, "resource"), free_fast_until(inputs, "tradegood")), (30, 0))

    def run_cycle(self, *, donation_type, free, stock, state_after=None, extra=None, remaining=300_000):
        runner = DonateLoopRunner.__new__(DonateLoopRunner)
        runner.log = MagicMock()
        runner.resolve_credentials = MagicMock(return_value={"email": "test"})
        runner.get_or_login_game_client = MagicMock()
        runner.save_game_client = MagicMock()
        runner._compute_donation_amount = MagicMock(return_value=5_000)
        runner._fetch_city_resources = MagicMock(return_value={"wood": stock, "marble": 0, "wine": 0})
        runner._reserved_for = MagicMock(return_value=0)
        runner._schedule_modify_restore = MagicMock(return_value="")
        before = {"remaining": remaining, "is_upgrading": False, "island_id": "77", "free_remaining": free, "level": 10, "next_level": 11}
        after = state_after or {**before, "remaining": 0, "is_upgrading": True, "finish_at_ts": 0, "free_remaining": 0}
        job = {"job_id": "j", "account_id": "a", "game_account_id": None, "inputs": {
            "city_id": "123", "donation_type": donation_type, "donation_method": 2, "method_value": 25, "random_wait_minutes": 0,
            **(extra or {})}}
        with patch("runners.donate_loop.fetch_donation_project_state", side_effect=[before, after]),                 patch("runners.donate_loop.fetch_worker_baseline"),                 patch("runners.donate_loop.fetch_city_context", return_value={"tradegood_type": "2"}):
            result = runner.execute(job)
        return runner, result

    def test_a_city_without_wood_completes_the_level_from_the_balance_up_to_the_chosen_level(self):
        runner, result = self.run_cycle(donation_type="wood", free=1_000_000, stock=0, extra={"free_until_sawmill": 11})
        client = runner.get_or_login_game_client.return_value
        client.donate.assert_called_once_with(island_id="77", donation_type="resource", amount=300_000)
        self.assertEqual(result.data["free_used"], 300_000)

    def test_past_the_chosen_level_only_the_job_rule_is_given(self):
        # the island is going to level 11, the job accelerates only up to 10
        runner, _result = self.run_cycle(donation_type="wood", free=1_000_000, stock=0, extra={"free_until_sawmill": 10})
        runner.get_or_login_game_client.return_value.donate.assert_called_once_with(
            island_id="77", donation_type="resource", amount=5_000)

    def test_the_luxury_mine_is_limited_by_the_wood_of_the_city(self):
        # a marble island: the city has wood and no marble; the mine takes wood
        runner, _result = self.run_cycle(donation_type="tradegood", free=0, stock=20_000)
        runner._reserved_for.assert_called_once_with("j", None, "123", "wood")
        runner.get_or_login_game_client.return_value.donate.assert_called_once_with(
            island_id="77", donation_type="tradegood", amount=5_000)

    def test_with_the_balance_the_next_cycle_is_the_end_of_the_upgrade_plus_up_to_30_minutes(self):
        # N-288: short (1 h) and long (2 days) upgrades alike, whatever the job's interval
        for upgrade in (3_600, 2 * 86_400):
            state = {"is_upgrading": True, "finish_at_ts": int(time.time()) + upgrade}
            delays = {free_wake_delay(86_400, state, True) for _ in range(30)}
            self.assertTrue(all(upgrade + 80 <= d <= upgrade + 90 + 1_800 for d in delays), (upgrade, delays))
        short = {"is_upgrading": True, "finish_at_ts": int(time.time()) + 3_600}
        self.assertEqual(free_wake_delay(86_400, short, False), 86_400)   # without the balance: the job's interval

    def test_last_balance_smaller_than_the_level_is_given_alone_and_the_rule_comes_back(self):
        after = {"remaining": 20_000, "is_upgrading": False, "island_id": "77", "free_remaining": 0, "level": 10, "next_level": 11,
                 "finish_at_ts": 0}
        runner, result = self.run_cycle(donation_type="wood", free=80_000, stock=50_000, state_after=after,
                                        remaining=100_000, extra={"free_until_sawmill": 20})
        runner.get_or_login_game_client.return_value.donate.assert_called_once_with(
            island_id="77", donation_type="resource", amount=80_000)
        self.assertEqual(result.reschedule_seconds, 86_400)

    def test_a_level_completed_by_the_balance_wakes_at_the_end_of_the_upgrade(self):
        after = {"remaining": 0, "is_upgrading": True, "island_id": "77", "free_remaining": 500_000, "level": 10, "next_level": 11,
                 "finish_at_ts": int(time.time()) + 3_600}
        _runner, result = self.run_cycle(donation_type="wood", free=800_000, stock=0, state_after=after,
                                         extra={"free_until_sawmill": 20})
        self.assertTrue(3_600 + 80 <= result.reschedule_seconds <= 3_600 + 90 + 1_800, result.reschedule_seconds)

    def test_a_level_completed_when_the_window_hides_the_balance_still_wakes_at_the_end(self):
        # the game hides the free balance while the level upgrades: the balance left is the one before minus the gift
        after = {"remaining": 0, "is_upgrading": True, "island_id": "77", "free_remaining": 0, "level": 10, "next_level": 0,
                 "finish_at_ts": int(time.time()) + 3_600}
        _runner, result = self.run_cycle(donation_type="wood", free=800_000, stock=0, state_after=after,
                                         extra={"free_until_sawmill": 20})
        self.assertTrue(3_600 + 80 <= result.reschedule_seconds <= 3_600 + 90 + 1_800, result.reschedule_seconds)
        self.assertEqual(result.reschedule_inputs["free_left_seen"], 500_000)
        self.assertEqual(result.data["free_left"], 500_000)

    def run_deferred(self, extra):
        runner = DonateLoopRunner.__new__(DonateLoopRunner)
        runner.log = MagicMock()
        runner.resolve_credentials = MagicMock(return_value={"email": "test"})
        runner.get_or_login_game_client = MagicMock()
        runner._schedule_modify_restore = MagicMock(return_value="")
        upgrading = {"remaining": 0, "is_upgrading": True, "island_id": "77", "free_remaining": 0, "level": 12, "next_level": 0,
                     "finish_at_ts": int(time.time()) + 7_200, "countdown_text": "2h", "seconds_until_finish": 7_200}
        job = {"job_id": "j", "account_id": "a", "game_account_id": None, "inputs": {
            "city_id": "123", "donation_type": "wood", "donation_method": 2, "method_value": 25, "random_wait_minutes": 0,
            "free_until_sawmill": 20, **extra}}
        with patch("runners.donate_loop.fetch_donation_project_state", return_value=upgrading):
            return runner.execute(job)

    def test_an_island_already_upgrading_uses_the_balance_the_job_last_saw(self):
        result = self.run_deferred({"free_left_seen": 4_000_000})
        self.assertTrue(7_200 + 80 <= result.reschedule_seconds <= 7_200 + 90 + 1_800, result.reschedule_seconds)
        self.assertEqual(result.reschedule_inputs["free_left_seen"], 4_000_000)

    def test_an_island_already_upgrading_without_a_seen_balance_keeps_the_job_rule(self):
        # accounts without a free balance (or never seen) are not woken early
        self.assertEqual(self.run_deferred({}).reschedule_seconds, 86_400)
        self.assertEqual(self.run_deferred({"free_left_seen": 0}).reschedule_seconds, 86_400)


if __name__ == "__main__":
    unittest.main()
