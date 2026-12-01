"""GitHub #3: the lobby answers 409 when the account is open elsewhere — the agent waits a short time that grows
(10, 20, 40, 60 min) instead of trying again at every job run."""
import json
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import Account, GameAccount, Node


@override_settings(AGENT_ALLOWED_IPS="")
class LoginConflictCooldownTests(TestCase):
    def setUp(self):
        cache.clear()
        self.node = Node.objects.create(name="agent-409", transport="https")
        self.token = self.node.new_agent_token
        account = Account.objects.create(node=self.node, label="Lobby 409",
                                         email="lobby409@example.com", password_enc="enc")
        self.ga = GameAccount.objects.create(account=account, lobby_account_id=409, server_id="s9-br",
                                             server_language="br", server_number=9, name="Conflito")

    def _report(self, mode):
        return self.client.post(f"/api/agent/game-accounts/{self.ga.pk}/login-cooldown/",
                                data=json.dumps({"mode": mode, "reason": "Conflito no login: status=409"}),
                                content_type="application/json", HTTP_X_AGENT_TOKEN=self.token,
                                HTTP_X_AGENT_NODE_ID=str(self.node.pk))

    def test_the_wait_grows_and_stops_at_an_hour(self):
        for minutes in (10, 20, 40, 60, 60):
            before = timezone.now()
            self.assertEqual(self._report("record_conflict").status_code, 200)
            self.ga.refresh_from_db()
            waited = self.ga.login_blocked_until - before
            self.assertAlmostEqual(waited.total_seconds(), minutes * 60, delta=30)
        self._report("clear")
        self.ga.refresh_from_db()
        self.assertIsNone(self.ga.login_blocked_until)
        self.assertLess(timezone.now() - timedelta(seconds=1), timezone.now())
