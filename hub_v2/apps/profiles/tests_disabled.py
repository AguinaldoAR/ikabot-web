"""N-277: presets and previously queued work respect disabled lobby/character state."""
import json
from unittest.mock import patch

from django.test import TestCase

from apps.accounts.models import Account, GameAccount, Node
from apps.jobs.models import Job
from apps.jobs.services.dispatch import dispatch_job
from apps.profiles.models import Preset, PresetAction, PresetGameAccount
from apps.profiles.services import execute_preset


class DisabledPresetTests(TestCase):
    def setUp(self):
        self.node = Node.objects.create(name="n277", transport=Node.TRANSPORT_HTTPS)
        self.key = self.node.new_agent_token
        self.account = Account.objects.create(node=self.node, label="Lobby", email="test@example.com")
        self.enabled = self.character("Ativa", 1)
        self.disabled = self.character("Desativada", 2)
        self.preset = Preset.objects.create(name="N277")
        for ga in (self.enabled, self.disabled):
            PresetGameAccount.objects.create(preset=self.preset, game_account=ga)
        PresetAction.objects.create(preset=self.preset, order=1, action_code=100)
        self.disabled.active = False
        self.disabled.save(update_fields=["active"])

    def character(self, name, lobby_id):
        return GameAccount.objects.create(account=self.account, name=name, lobby_account_id=lobby_id,
                                          server_id="s78-br", server_number=78, server_language="br")

    def post(self, path, data):
        return self.client.post(path, data, content_type="application/json",
                                HTTP_X_AGENT_TOKEN=self.key, HTTP_X_AGENT_NODE_ID=str(self.node.pk))

    def claim(self):
        return self.post("/api/agent/jobs/claim/", {"node_id": str(self.node.pk), "slots": 10})

    def test_mixed_preset_runs_only_enabled_character_and_preserves_membership(self):
        count, warnings = execute_preset(self.preset)
        self.assertEqual(count, 1)
        self.assertEqual(list(Job.objects.values_list("game_account_id", flat=True)), [self.enabled.pk])
        self.assertEqual(len(warnings), 1)
        self.assertIn("Desativada", warnings[0])
        self.assertIn("personagem desativado", warnings[0])
        self.assertEqual(self.preset.preset_accounts.count(), 2)

    def test_disabled_lobby_skips_every_action_including_special_planners(self):
        self.account.active = False
        self.account.save(update_fields=["active"])
        PresetAction.objects.create(preset=self.preset, order=2, action_code=35,
                                   inputs_json=json.dumps({"target_mode": "island_faith"}))
        PresetAction.objects.create(preset=self.preset, order=3, action_code=1005)
        PresetAction.objects.create(preset=self.preset, order=4, action_code=1203)
        with patch("apps.profiles.services._spawn_training") as training, patch("apps.game.services.temples.balance_jobs") as faith:
            count, warnings = execute_preset(self.preset)
        self.assertEqual(count, 0)
        self.assertEqual(len(warnings), 2)  # one explanation per character, not per action
        self.assertFalse(Job.objects.exists())
        training.assert_not_called()
        faith.assert_not_called()

    def test_blocked_character_and_disabled_node_are_skipped(self):
        self.enabled.blocked = True
        self.enabled.save(update_fields=["blocked"])
        count, warnings = execute_preset(self.preset)
        self.assertEqual(count, 0)
        self.assertTrue(any("bloqueado no jogo" in warning for warning in warnings))
        self.enabled.blocked = False
        self.enabled.save(update_fields=["blocked"])
        self.node.active = False
        self.node.save(update_fields=["active"])
        self.assertEqual(execute_preset(self.preset)[0], 0)

    def test_old_jobs_are_not_claimed_while_disabled_and_remain_available_after_reactivation(self):
        old = Job.objects.create(account=self.account, node=self.node, game_account=self.disabled, action_code=100)
        active = Job.objects.create(account=self.account, node=self.node, game_account=self.enabled, action_code=100)
        response = self.claim()
        self.assertEqual(response.status_code, 200)
        self.assertEqual([j["job_id"] for j in response.json()["jobs"]], [str(active.pk)])
        old.refresh_from_db()
        self.assertEqual(old.status, "queued")
        self.assertIsNone(old.lease_expires_at)
        self.disabled.active = True
        self.disabled.save(update_fields=["active"])
        self.assertEqual([j["job_id"] for j in self.claim().json()["jobs"]], [str(old.pk)])

    def test_lobby_without_character_and_disabled_lobby_jobs_are_not_claimed(self):
        Job.objects.create(account=self.account, node=self.node, action_code=101)
        Job.objects.create(account=self.account, node=self.node, game_account=self.enabled, action_code=100)
        self.account.active = False
        self.account.save(update_fields=["active"])
        self.assertEqual(self.claim().json()["jobs"], [])

    def test_disable_after_claim_prevents_start_of_already_delivered_payload(self):
        job = Job.objects.create(account=self.account, node=self.node, game_account=self.enabled, action_code=100)
        self.assertEqual(len(self.claim().json()["jobs"]), 1)
        GameAccount.objects.filter(pk=self.enabled.pk).update(active=False)
        response = self.post(f"/api/agent/jobs/{job.pk}/status/", {"status": "running"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["reason"], "account_disabled")
        job.refresh_from_db()
        self.assertEqual(job.status, "queued")
        self.assertIsNone(job.started_at)

    def test_broker_dispatch_checks_fresh_flags_even_if_job_object_is_stale(self):
        self.node.transport = Node.TRANSPORT_REDIS
        self.node.save(update_fields=["transport"])
        job = Job.objects.create(account=self.account, node=self.node, game_account=self.enabled, action_code=100)
        Account.objects.filter(pk=self.account.pk).update(active=False)
        with patch("apps.jobs.services.dispatch.celery_app.send_task") as send:
            dispatch_job(job)
        send.assert_not_called()

    def test_an_action_already_running_can_still_report_its_final_result(self):
        job = Job.objects.create(account=self.account, node=self.node, game_account=self.enabled, action_code=100, status="running")
        Account.objects.filter(pk=self.account.pk).update(active=False)
        response = self.post(f"/api/agent/jobs/{job.pk}/status/", {"status": "finished", "exit_code": 0})
        self.assertEqual(response.status_code, 200)
        job.refresh_from_db()
        self.assertEqual(job.status, "finished")
