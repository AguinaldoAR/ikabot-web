from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Account, GameAccount, Node
from apps.diplomacy import sharing
from apps.diplomacy.models import IPSharingSnapshot
from apps.jobs.models import Job
from apps.orgs import scope
from apps.orgs.models import Membership, Organization
from apps.orgs.services import default_organization


class IPSharingTests(TestCase):
    def setUp(self):
        self.org = default_organization()
        self.token = scope.activate(self.org)
        self.node = Node.objects.create(name="sharing", transport="https", agent_version="0.2.0")
        self.key = self.node.new_agent_token
        self.account = Account.objects.create(node=self.node, label="Lobby", email="test@example.com")
        self.a = self.character("Alpha", 1)
        self.b = self.character("Beta", 2)

    def tearDown(self):
        scope.deactivate(self.token)

    def character(self, name, identifier, account=None):
        return GameAccount.objects.create(account=account or self.account, name=name, lobby_account_id=identifier,
                                          server_id="s78-br", server_language="br", server_number=78)

    def snapshot(self, ga, peers=None, **extra):
        return IPSharingSnapshot.objects.create(game_account=ga, peers=peers or [],
            checked_at=timezone.now(), source_node_id=ga.account.node_id, **extra)

    def peer(self, ga, state="active"):
        return {"name": ga.name, "player_id": str(ga.lobby_account_id), "state": state}

    def load(self):
        return list(sharing.accounts())

    def post_agent(self, ga_id, **extra):
        return self.client.post("/api/agent/diplomacy/ip-sharing/", {
            "game_account_id": str(ga_id), "peers": [], "exit_ip": None, **extra,
        }, content_type="application/json", HTTP_X_AGENT_TOKEN=self.key, HTTP_X_AGENT_NODE_ID=str(self.node.pk))

    def test_same_node_is_an_indication_and_never_proof_of_treaty_or_ip(self):
        pair = sharing.pairs(self.load())[0]
        self.assertEqual(pair["state"], "unknown")
        self.assertIn("indício", pair["evidence"])
        self.assertEqual(sharing.effective_ip(self.a), "")

    def test_current_empty_lists_mean_missing_and_stale_lists_mean_unknown(self):
        self.snapshot(self.a)
        old = self.snapshot(self.b)
        self.assertEqual(sharing.pairs(self.load())[0]["state"], "missing")
        old.checked_at = timezone.now()-timedelta(days=2)
        old.save()
        self.assertEqual(sharing.pairs(self.load())[0]["state"], "unknown")

    def test_conflicting_readings_do_not_claim_a_confirmed_pair(self):
        self.snapshot(self.a, [self.peer(self.b)])
        self.snapshot(self.b)
        self.assertEqual(sharing.pairs(self.load())[0]["state"], "conflict")

    def test_active_multiple_peers_and_new_unmarked_pair_are_visible_on_cards(self):
        self.snapshot(self.a, [self.peer(self.b), {"name":"External", "player_id":"90", "state":"active"}])
        self.snapshot(self.b, [self.peer(self.a)])
        self.character("Gamma", 3)
        cards = [{"game_account_id": str(self.a.pk)}]
        sharing.decorate_cards(cards)
        self.assertEqual(cards[0]["ip_sharing_names"], ["Beta", "External"])
        self.assertTrue(cards[0]["ip_sharing_warning"])  # Gamma is a new, unchecked pair.

    def test_agent_can_replace_own_snapshot_with_empty_list_but_not_another_nodes(self):
        self.snapshot(self.a, [self.peer(self.b)], exit_ip="192.0.2.10")
        self.assertEqual(self.post_agent(self.a.pk).status_code, 200)
        snap = IPSharingSnapshot.objects.get(game_account=self.a)
        self.assertEqual(snap.peers, [])
        self.assertIsNone(snap.exit_ip)
        node = Node.objects.create(name="other-node", transport="https")
        account = Account.objects.create(node=node, email="other@example.com", label="Other")
        other = self.character("Other", 4, account)
        self.assertEqual(self.post_agent(other.pk).status_code, 404)
        self.assertFalse(IPSharingSnapshot.objects.filter(game_account=other).exists())

    def test_bad_agent_data_does_not_replace_a_good_reading(self):
        self.snapshot(self.a, [self.peer(self.b)])
        self.assertEqual(self.post_agent(self.a.pk, peers=[{"name":"Beta","player_id":"2","state":"guessed"}]).status_code, 400)
        self.assertEqual(IPSharingSnapshot.objects.get(game_account=self.a).peers, [self.peer(self.b)])

    def test_effective_ip_expires_and_node_change_invalidates_observation(self):
        snap = self.snapshot(self.a, exit_ip="192.0.2.10")
        ga = next(g for g in self.load() if g.pk == self.a.pk)
        self.assertEqual(sharing.effective_ip(ga), "192.0.2.10")
        snap.checked_at = timezone.now()-timedelta(minutes=16)
        snap.save()
        self.assertEqual(sharing.effective_ip(next(g for g in self.load() if g.pk==self.a.pk)), "")
        self.account.node = Node.objects.create(name="moved", transport="https")
        self.account.save()
        self.assertIsNone(sharing.observation(next(g for g in self.load() if g.pk==self.a.pk)))

    def test_queue_checks_current_state_disabled_accounts_and_prevents_duplicates(self):
        self.snapshot(self.a)
        self.snapshot(self.b)
        job = sharing.queue(self.a.pk, "invite", self.b.pk)
        self.assertEqual(job.action_code, 32)
        with self.assertRaises(ValueError):
            sharing.queue(self.b.pk, "invite", self.a.pk)
        self.assertEqual(Job.objects.filter(action_code=32).count(), 1)
        self.a.active = False
        self.a.save()
        with self.assertRaisesRegex(ValueError, "desativado"):
            sharing.queue(self.a.pk, "read")

    def test_legacy_agent_and_unverified_pair_cannot_send(self):
        with self.assertRaises(ValueError):
            sharing.queue(self.a.pk, "invite", self.b.pk)
        self.node.agent_version = "0.1.203"
        self.node.save()
        with self.assertRaisesRegex(ValueError, "0.2.0"):
            sharing.queue(self.a.pk, "read")

    def test_viewer_can_read_but_cannot_queue_and_other_organization_is_private(self):
        user = get_user_model().objects.create_user("viewer", password="x")
        Membership.objects.filter(user=user).update(role="viewer", organization=self.org)
        self.snapshot(self.a, [self.peer(self.b)])
        org = Organization.objects.create(name="Private",slug="private-sharing")
        token = scope.activate(org)
        try:
            node = Node.objects.create(name="private",transport="https")
            account = Account.objects.create(node=node,email="p@example.com",label="Private")
            ga = self.character("PRIVATE-NAME", 8, account)
            self.snapshot(ga)
        finally:
            scope.deactivate(token)
        self.client.force_login(user)
        response = self.client.get("/diplomacy/ip-sharing/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Alpha")
        self.assertNotContains(response, "PRIVATE-NAME")
        partial = self.client.get("/diplomacy/ip-sharing/", HTTP_HX_REQUEST="true", HTTP_HX_BOOSTED="true")
        self.assertContains(partial, "Alpha")
        self.assertNotContains(partial, "<!DOCTYPE html>")
        self.assertNotContains(response, '>Verificar</button>')
        with patch("apps.diplomacy.sharing.queue") as queue:
            response = self.client.post("/diplomacy/ip-sharing/", {"game_account":str(self.a.pk),"mode":"read"})
        self.assertIn(response.status_code, [403,302])
        queue.assert_not_called()

    def test_dynamic_verification_reports_legacy_agent_instead_of_silently_doing_nothing(self):
        user = get_user_model().objects.create_user("sharing-owner", password="x", is_superuser=True)
        self.client.force_login(user)
        self.node.agent_version = "0.1.203"
        self.node.save()
        response = self.client.post("/diplomacy/ip-sharing/", {"game_account":str(self.a.pk),"mode":"read"},
                                   HTTP_HX_REQUEST="true", HTTP_HX_BOOSTED="true", follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-toast="Atualize o agente para 0.2.0')
        self.assertFalse(Job.objects.filter(action_code=32).exists())
