"""N-293 (issue #2): the cinema reward is collected the way the game does it, and the loop comes back when the game
frees the next one."""
import random
import unittest
from unittest.mock import MagicMock

import sys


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
        sys.modules.clear()          # the other tests see sys.modules exactly as they left it
        sys.modules.update(before)


_cinema_action, _cinema_runner = _import_real("game_client.actions.cinema", "runners.cinema")
CinemaAction = _cinema_action.CinemaAction
CinemaRunner, next_delay, seconds_until = _cinema_runner.CinemaRunner, _cinema_runner.next_delay, _cinema_runner.seconds_until


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class ClaimOrderTests(unittest.TestCase):
    def test_request_bonus_then_the_video_then_watch_video(self):
        calls = []
        client = MagicMock(_server_url="https://s1-br.example/index.php", _action_request="tok")
        client._request.side_effect = lambda method, url, data=None, headers=None: (
            calls.append(("post", data["function"], dict(data))) or _Resp([["updateGlobalData", {"actionRequest": "tok2"}]]))
        waits = []

        result = CinemaAction(client).claim(city_id=7, bonus_id=53, video_id=991, sleep=lambda s: (waits.append(s), calls.append(("sleep", s))))

        self.assertEqual([c[1] if c[0] == "post" else "sleep" for c in calls], ["requestBonus", "sleep", "watchVideo"])
        first, last = calls[0][2], calls[2][2]
        self.assertEqual((first["bonusId"], first["videoId"]), ("53", "991"))
        self.assertEqual(last["videoId"], "991")
        self.assertNotIn("bonusId", last)
        self.assertTrue(70 <= waits[0] <= 95, waits)     # longer than the longest video seen (66 s)
        self.assertEqual(result["waited_seconds"], round(waits[0], 1))


class NextDelayTests(unittest.TestCase):
    def test_next_available_is_a_time_or_seconds_left(self):
        self.assertEqual(seconds_until(1_800_003_600, now=1_800_000_000), 3_600)
        self.assertEqual(seconds_until(5_400, now=1_800_000_000), 5_400)
        self.assertEqual(seconds_until(0), 0)

    def test_comes_back_at_the_first_reward_the_game_frees_plus_some_seconds(self):
        rewards = [{"bonus_id": 51, "available": False, "next_available": 1_800_007_200},
                   {"bonus_id": 53, "available": False, "next_available": 1_800_003_600},
                   {"bonus_id": 54, "available": False, "next_available": 1_800_000_600}]   # not chosen in the job
        delay, reason = next_delay(rewards, {51, 53}, fallback_seconds=6 * 3600, now=1_800_000_000, rng=random.Random(1))
        self.assertTrue(3_600 + 60 <= delay <= 3_600 + 20 * 60, delay)     # + 1 min to 20 min
        self.assertEqual(reason, "horario do jogo")
        self.assertEqual(next_delay(rewards, {51, 53}, fallback_seconds=1, now=1_800_000_000, random_minutes=0)[0], 3_600)

    def test_a_reward_the_game_did_not_give_is_tried_again_soon_and_no_time_uses_the_job_interval(self):
        still = [{"bonus_id": 51, "available": True, "next_available": 0}]
        self.assertTrue(1_800 <= next_delay(still, {51}, fallback_seconds=21_600)[0] <= 1_800 + 180)
        none = [{"bonus_id": 51, "available": False, "next_available": 0}]
        self.assertTrue(21_600 <= next_delay(none, {51}, fallback_seconds=21_600)[0] <= 21_600 + 180)


class RunnerTests(unittest.TestCase):
    def run_job(self, states, inputs=None, claimed=None):
        runner = CinemaRunner.__new__(CinemaRunner)
        runner.log = MagicMock()
        runner.resolve_credentials = MagicMock(return_value={"email": "x"})
        runner.save_game_client = MagicMock()
        runner.sleep = lambda s: None
        client = MagicMock()
        client.get_cinema_state.side_effect = states
        client.claim_cinema_bonus.side_effect = lambda city, bonus, video, **kw: (
            (claimed.add(bonus) if claimed is not None else None) or {"ok": True, "feedbacks": [], "waited_seconds": 75.0})
        runner.get_or_login_game_client = MagicMock(return_value=client)
        job = {"job_id": "j", "account_id": "a", "game_account_id": "g",
               "inputs": {"city": "7", "city_name": "Atenas", "collect_ambrosia": False, **(inputs or {})}}
        return runner, client, runner.execute(job)

    def test_collects_only_the_chosen_rewards_each_with_the_video_of_its_own_opening(self):
        claimed: set[int] = set()
        openings = iter(range(1, 20))

        def cinema(_city):   # every opening brings a new video; a claimed reward comes back in 1 h (favor) / 2 h
            return {"has_template": True, "video_id": next(openings), "rewards": [
                {"bonus_id": 51, "available": 51 not in claimed, "next_available": 7_200 if 51 in claimed else 0, "title": "Produção"},
                {"bonus_id": 53, "available": 53 not in claimed, "next_available": 3_600 if 53 in claimed else 0, "title": "Favor"},
                {"bonus_id": 54, "available": True, "next_available": 0, "title": "Ambrosia"}]}

        _runner, client, result = self.run_job(cinema, claimed=claimed)
        calls = client.claim_cinema_bonus.call_args_list
        self.assertEqual(sorted(c.args[1] for c in calls), [51, 53])     # ambrosia not chosen in the job
        self.assertEqual([c.args[2] for c in calls], [1, 3])            # the second uses the video of its own opening
        self.assertEqual(len(result.data["collected"]), 2)
        self.assertTrue(3_600 + 60 <= result.reschedule_seconds <= 3_600 + 20 * 60, result.reschedule_seconds)
        waits = [c.kwargs["wait_seconds"] for c in calls]
        self.assertTrue(all(70 <= w <= 95 for w in waits), waits)      # default video window

    def test_a_reward_the_game_does_not_give_is_reported_and_tried_again_soon(self):
        always = lambda _city: {"has_template": True, "video_id": 1, "rewards": [
            {"bonus_id": 51, "available": True, "next_available": 0, "title": "Produção"}]}
        _runner, _client, result = self.run_job(always, inputs={"collect_luxury": False, "collect_favor": False})
        self.assertEqual(result.data["refused"], ["Produção"])
        self.assertTrue(1_800 <= result.reschedule_seconds <= 1_800 + 180)

    def test_video_window_and_empty_city_come_from_the_form(self):
        runner_city = []

        def cinema(city):
            runner_city.append(city)
            return {"has_template": True, "video_id": 1, "rewards": [
                {"bonus_id": 51, "available": not runner_city[1:], "next_available": 3_600, "title": "Produção"}]}

        runner = CinemaRunner.__new__(CinemaRunner)
        runner.log = MagicMock()
        runner.resolve_credentials = MagicMock(return_value={"email": "x"})
        runner.save_game_client = MagicMock()
        runner.get_snapshot = MagicMock(return_value={"cities": [{"id": 42, "name": "Primeira"}, {"id": 43}]})
        runner.sleep = lambda s: None
        client = MagicMock()
        client.get_cinema_state.side_effect = cinema
        client.claim_cinema_bonus.return_value = {"ok": True, "feedbacks": [], "waited_seconds": 40}
        runner.get_or_login_game_client = MagicMock(return_value=client)
        runner.execute({"job_id": "j", "account_id": "a", "game_account_id": "g", "inputs": {
            "city": "", "video_min_seconds": 35, "video_max_seconds": 40, "collect_luxury": False,
            "collect_favor": False, "collect_ambrosia": False}})
        self.assertEqual(runner_city[0], 42)                            # vazio = primeira cidade
        self.assertTrue(35 <= client.claim_cinema_bonus.call_args.kwargs["wait_seconds"] <= 40)

    def test_a_city_without_cinema_waits_and_keeps_the_job(self):
        _runner, client, result = self.run_job([{"has_template": False, "rewards": []}])
        client.claim_cinema_bonus.assert_not_called()
        self.assertTrue(result.success)
        self.assertGreaterEqual(result.reschedule_seconds, 1_800)

    def test_a_login_error_tries_again_later(self):
        runner = CinemaRunner.__new__(CinemaRunner)
        runner.log = MagicMock()
        runner.resolve_credentials = MagicMock(return_value={"email": "x"})
        runner.get_or_login_game_client = MagicMock(side_effect=RuntimeError("loginLink falhou: status=400"))
        result = runner.execute({"job_id": "j", "account_id": "a", "game_account_id": "g", "inputs": {"city": "7"}})
        self.assertTrue(result.success)
        self.assertGreaterEqual(result.reschedule_seconds, 1_800)


if __name__ == "__main__":
    unittest.main()
