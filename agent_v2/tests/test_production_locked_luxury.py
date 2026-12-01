"""N-278: the real research notice has string template data, not a worker slider."""
import unittest
from unittest.mock import MagicMock, patch

from runners.resources import LuxuryResearchRequired, ModifyProductionRunner, ProductionViewError


def slider(current=20):
    return [
        ["updateGlobalData", {"headerData": {"currentResources": {"citizens": 100}}}],
        ["changeView", ["resource", "<div>Serraria</div>"]],
        ["updateTemplateData", {"js_ResourceSlider": {"slider": {"max_value": 100, "ini_value": current}}}],
    ]


# Captured read-only from Industry/Menel, 2026-12-01. No action token or account data.
LOCKED = [
    ["updateGlobalData", {}],
    ["changeView", ["tradegood", '<div>Mina de Cristal. Se pesquisar &quot;Riqueza&quot;, poderemos usá-los para extrair o precioso Cristal!</div>']],
    ["updateTemplateData", ""],
    ["popupData", None],
]


class LockedLuxuryTests(unittest.TestCase):
    def setUp(self):
        self.runner = ModifyProductionRunner(hub=MagicMock(), sessions=MagicMock())
        self.runner.log = MagicMock()
        self.client = MagicMock()

    @patch("services.island_donation.fetch_city_context", return_value={"island_id":"2", "tradegood_type":"3"})
    def test_donation_baseline_can_read_wood_without_unresearched_luxury(self, context):
        from services.island_donation import fetch_worker_baseline
        self.client._request.side_effect = [MagicMock(json=MagicMock(return_value=slider())), MagicMock(json=MagicMock(return_value=LOCKED))]
        baseline = fetch_worker_baseline(self.client, 1)
        self.assertEqual(baseline["resource"]["current_workers"], 20)
        self.assertTrue(baseline["tradegood"]["research_required"])
        self.assertEqual(baseline["tradegood"]["max_workers"], 0)
        self.client._ajax.assert_not_called()

    @patch("services.island_donation.fetch_city_context", return_value={"island_id":"2", "tradegood_type":"3"})
    def test_donation_baseline_does_not_hide_unknown_luxury_response(self, context):
        from services.island_donation import fetch_worker_baseline
        self.client._request.side_effect = [MagicMock(json=MagicMock(return_value=slider())), MagicMock(json=MagicMock(return_value=[["updateTemplateData", "unexpected"]]))]
        with self.assertRaises(ProductionViewError):
            fetch_worker_baseline(self.client, 1)

    def open(self, payload, resource_type="tradegood"):
        self.client._request.return_value.json.return_value = payload
        return self.runner._open_view(self.client, city_id="1", island_id="2", resource_type=resource_type, page_type="3")

    def test_real_locked_research_notice_is_recognized(self):
        with self.assertRaises(LuxuryResearchRequired):
            self.open(LOCKED)

    def test_valid_slider_is_found_by_command_instead_of_position(self):
        payload = slider()
        payload.insert(0, ["popupData", None])
        result = self.open(payload)
        self.assertEqual(result["max_workers"], 100)
        self.assertEqual(result["current_workers"], 20)

    def test_unknown_or_login_response_is_not_mistaken_for_unresearched_luxury(self):
        for payload in ({}, [], [["custom", ["reload", {"link": "https://lobby.example/"}]]], [["updateTemplateData", "changed format"]]):
            with self.subTest(payload=payload), self.assertRaises(ProductionViewError) as caught:
                self.open(payload)
            self.assertNotIsInstance(caught.exception, LuxuryResearchRequired)
        with self.assertRaises(ProductionViewError) as caught:
            self.open(LOCKED, resource_type="resource")
        self.assertNotIsInstance(caught.exception, LuxuryResearchRequired)

    @patch("runners.resources.fetch_city_context", return_value={"island_id": "2", "city_name": "Industry", "tradegood_type": "3"})
    @patch("runners.resources.change_current_city")
    def test_sawmill_is_applied_once_without_sending_luxury_worker_plan(self, change, context):
        responses = [slider(), slider(100), LOCKED]
        self.client._request.side_effect = [MagicMock(json=MagicMock(return_value=p)) for p in responses]
        self.runner._set_workers = MagicMock(return_value={"feedback": [], "errors": []})
        result = self.runner._apply_one_city("job", self.client, "1", sawmill_raw="100", luxury_raw="100", snapshot_city_map={})
        self.assertEqual(result["resource_workers"], 100)
        self.assertTrue(result["luxury_skipped"])
        self.assertEqual(result["luxury_status"], "research_required")
        self.assertIsNone(result["luxury_workers"])
        self.runner._set_workers.assert_called_once()
        self.assertEqual(self.runner._set_workers.call_args.kwargs["resource_type"], "resource")
        self.assertTrue(any("Riqueza" in str(call) for call in self.runner.log.call_args_list))

    @patch("runners.resources.time.sleep")
    def test_unreadable_view_is_not_retried_as_a_rate_limit(self, sleep):
        self.runner.resolve_credentials = MagicMock(return_value={"server": "s1"})
        self.runner.get_snapshot = MagicMock(return_value=None)
        self.runner.get_or_login_game_client = MagicMock(return_value=self.client)
        self.runner.save_game_client = MagicMock()
        self.runner._apply_one_city = MagicMock(side_effect=ProductionViewError("sem slider valido"))
        result = self.runner.execute({"job_id": "j", "account_id": "a", "game_account_id": "g", "inputs": {"cities": ["1"]}})
        self.assertFalse(result.success)
        self.runner._apply_one_city.assert_called_once()
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
