"""N-293: the Cineteatro action has its own form in the job flow (no field drawn twice)."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

import json

from apps.accounts.models import Account, GameAccount, Node
from apps.game.models import AccountSnapshot
from apps.jobs.models import Job


class CinemaFormTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(username="cinema-form", email="cinema@example.com", password="secret123")
        node = Node.objects.create(name="node-cinema")
        account = Account.objects.create(node=node, label="Conta Cinema", email="c@example.com", password_enc="x")
        self.ga = GameAccount.objects.create(account=account, lobby_account_id=1, server_id="s1-br", server_language="br",
                                             server_number=1, name="Cine")
        AccountSnapshot.objects.create(account=account, game_account=self.ga, base_snapshot={}, military={},
                                       cities=[{"id": "11", "name": "Alpha", "buildings": []}, {"id": "12", "name": "Beta", "buildings": []}])

    def test_the_form_draws_city_rewards_and_rhythm_once(self):
        self.client.force_login(self.user)
        cities = [{"id": "11", "name": "Alpha", "buildings": []}, {"id": "12", "name": "Beta", "buildings": []}]
        with patch("apps.jobs.views.create._get_cities", return_value=cities):
            response = self.client.get(reverse("jobs:job-form"), {"ga": str(self.ga.pk), "action": "37"})
        html = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn("Recompensas do Cineteatro em loop", html)
        self.assertIn("cinema-cities-data", html)
        for name in ("city", "collect_resource", "collect_luxury", "collect_favor", "collect_ambrosia", "video_min_seconds",
                     "video_max_seconds", "pause_min_seconds", "pause_max_seconds", "next_random_minutes", "fallback_interval_hours"):
            self.assertEqual(html.count(f'name="{name}"'), 1, name)
        self.assertIn('value="70"', html)       # the video starts longer than the longest one seen

    def test_submitting_creates_the_loop_with_the_choices(self):
        self.client.force_login(self.user)
        with patch("apps.jobs.services.dispatch.dispatch_job"):
            self.client.post(reverse("jobs:job-submit"), {
                "game_account": str(self.ga.pk), "action_code": "37", "city": "12",
                "collect_resource": "on", "collect_favor": "on",          # luxury and ambrosia left unchecked
                "video_min_seconds": "70", "video_max_seconds": "95", "pause_min_seconds": "5", "pause_max_seconds": "40",
                "next_random_minutes": "20", "fallback_interval_hours": "6",
            })
        job = Job.objects.get(game_account=self.ga, action_code=37)
        inputs = json.loads(job.inputs_json)
        self.assertEqual((str(inputs["city"]), inputs.get("city_name")), ("12", "Beta"))
        self.assertEqual((inputs["collect_resource"], inputs["collect_luxury"], inputs["collect_favor"], inputs["collect_ambrosia"]),
                         (True, False, True, False))
        self.assertEqual(int(inputs["video_min_seconds"]), 70)
