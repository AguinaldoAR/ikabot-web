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
        self.node = Node.objects.create(name="sharing", transport="https", agent_version="0.3.0", agent_last_seen_at=timezone.now())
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
        rows = sharing.pairs(self.load())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["signals"], {"node"})
        self.assertTrue(rows[0]["suggestion"])
        self.assertEqual(rows[0]["state"], "unknown")
        self.assertFalse(rows[0]["network_confirmed"])
        self.assertEqual(sharing.effective_ip(self.a), "")

    def test_shared_ip_proxy_or_agent_requires_the_same_world(self):
        self.node.proxy = "http://proxy.example:8080"
        self.node.save()
        fingerprint = next(iter(sharing.proxy_keys(self.a)))
        self.snapshot(self.a, exit_ip="192.0.2.10", proxy_fingerprint=fingerprint)
        self.snapshot(self.b, exit_ip="192.0.2.10", proxy_fingerprint=fingerprint)
        self.assertEqual(sharing.pairs(self.load())[0]["signals"], {"node", "proxy", "ip"})
        for world in ("s79-br", "s78-en", ""):
            GameAccount.objects.filter(pk=self.b.pk).update(server_id=world)
            self.assertEqual(sharing.pairs(self.load()), [])

    def test_current_empty_lists_mean_missing_and_stale_lists_mean_unknown(self):
        first = self.snapshot(self.a)
        old = self.snapshot(self.b)
        self.assertEqual(sharing.pair_state(*self.load())[0], "missing")
        old.checked_at = timezone.now()-timedelta(days=200)
        old.save()
        self.assertEqual(sharing.pair_state(*self.load())[0], "missing")  # The fresh empty list is evidence.
        first.checked_at = timezone.now()-timedelta(days=200)
        first.save()
        self.assertEqual(sharing.pair_state(*self.load())[0], "unknown")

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
        self.assertFalse(cards[0]["ip_sharing_warning"])  # A shared node alone is not a warning.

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
        with self.assertRaisesRegex(ValueError, "atualizado"):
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
        reloaded = self.client.get("/diplomacy/ip-sharing/?panel=1")
        self.assertContains(reloaded, "<!DOCTYPE html>")
        panel = self.client.get("/diplomacy/ip-sharing/?panel=1", HTTP_HX_REQUEST="true")
        self.assertNotContains(panel, "<!DOCTYPE html>")
        self.assertNotContains(panel, 'class="ip-share-heading"')
        self.assertNotContains(response, '>Verificar</button>')
        with patch("apps.diplomacy.sharing.queue") as queue:
            response = self.client.post("/diplomacy/ip-sharing/", {"game_account":str(self.a.pk),"mode":"read"})
        self.assertIn(response.status_code, [403,302])
        queue.assert_not_called()

    def test_page_component_ships_with_the_layout_not_the_swapped_content(self):
        # N-280: a script inside the content arrives after Alpine starts on menu navigation (hx-boost)
        user = get_user_model().objects.create_user("sharing-layout", password="x", is_superuser=True)
        self.client.force_login(user)
        page = self.client.get("/diplomacy/").content.decode()
        self.assertIn("js/ip-sharing.js", page)
        self.assertIn("css/ip-sharing.css", page)
        boosted = self.client.get("/diplomacy/ip-sharing/", HTTP_HX_REQUEST="true", HTTP_HX_BOOSTED="true")
        self.assertContains(boosted, 'x-data="ipSharingPanel()"')
        self.assertNotContains(boosted, "js/ip-sharing.js")

    def test_dynamic_verification_reports_legacy_agent_instead_of_silently_doing_nothing(self):
        user = get_user_model().objects.create_user("sharing-owner", password="x", is_superuser=True)
        self.client.force_login(user)
        self.node.agent_version = "0.1.203"
        self.node.save()
        response = self.client.post("/diplomacy/ip-sharing/", {"game_account":str(self.a.pk),"mode":"read"},
                                   HTTP_HX_REQUEST="true", HTTP_HX_BOOSTED="true", follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("atualizado", response["HX-Trigger"])
        self.assertContains(response, "Algumas contas ainda não enviam seus acordos")
        self.assertFalse(Job.objects.filter(action_code=32).exists())

    def test_newer_removal_beats_older_active_reading_and_clears_both_badges(self):
        old = self.snapshot(self.a, [self.peer(self.b)])
        old.checked_at = timezone.now()-timedelta(minutes=2)
        old.save()
        self.snapshot(self.b)
        self.assertEqual(sharing.pairs(self.load())[0]["state"], "missing")
        cards = [{"game_account_id":str(ga.pk)} for ga in (self.a,self.b)]
        sharing.decorate_cards(cards)
        self.assertTrue(all(not c["ip_sharing_names"] for c in cards))

    def test_delayed_agent_report_does_not_restore_a_removed_agreement(self):
        self.snapshot(self.a)
        response = self.post_agent(self.a.pk, peers=[self.peer(self.b)], observed_at=(timezone.now()-timedelta(minutes=1)).isoformat())
        self.assertEqual(response.json()["reason"], "older_observation")
        self.assertEqual(IPSharingSnapshot.objects.get(game_account=self.a).peers, [])

    def test_cancel_external_agreement_uses_the_observed_peer_and_blocks_legacy_agent(self):
        self.snapshot(self.a, [{"name":"External", "player_id":"99", "state":"active"}])
        self.node.agent_version = "0.2.1"
        self.node.save()
        with self.assertRaises(ValueError):
            sharing.queue(self.a.pk,"cancel",peer_id="99")
        self.node.agent_version = "0.3.0"
        self.node.save()
        with self.assertRaises(ValueError):
            sharing.queue(self.a.pk,"cancel",peer_id="77")
        job = sharing.queue(self.a.pk,"cancel",peer_id="99")
        self.assertEqual(sharing.job_inputs(job), {"mode":"cancel","target_name":"External","target_player_id":"99"})

    def test_background_sync_is_read_only_bounded_and_respects_offline_and_login_wait(self):
        self.assertEqual(sharing.request_sync(self.load(), None), 2)
        self.assertEqual(sharing.request_sync(self.load(), None), 0)
        self.assertTrue(all(sharing.job_inputs(j)=={"mode":"read"} for j in Job.objects.filter(action_code=32)))
        Job.objects.filter(action_code=32).update(status="finished", created_at=timezone.now()-timedelta(minutes=2))
        self.a.login_blocked_until = timezone.now()+timedelta(minutes=10)
        self.a.save()
        self.snapshot(self.b)
        self.assertEqual(sharing.request_sync(self.load(), None), 0)
        self.node.agent_last_seen_at = timezone.now()-timedelta(hours=1)
        self.node.save()
        self.assertEqual(sharing.request_sync(self.load(), None, force=True), 0)

    def test_semester_review_preserves_confirmed_agreements_without_repeated_game_reads(self):
        checked = timezone.now()-timedelta(days=150)
        GameAccount.objects.update(created_at=checked-timedelta(days=1))
        for ga, other in ((self.a,self.b),(self.b,self.a)):
            snap = self.snapshot(ga,[self.peer(other)])
            IPSharingSnapshot.objects.filter(pk=snap.pk).update(checked_at=checked)
        self.assertEqual(sharing.request_sync(self.load(),None),0)
        self.assertEqual(sharing.pairs(self.load())[0]["state"],"active")
        IPSharingSnapshot.objects.update(checked_at=timezone.now()-timedelta(days=190))
        self.assertEqual(sharing.request_sync(self.load(),None),2)
        self.assertEqual(sharing.request_sync(self.load(),None),0)

    def test_new_character_or_lobby_anticipates_review_only_in_its_world(self):
        self.snapshot(self.a)
        self.snapshot(self.b)
        other_world = self.character("OtherWorld",3)
        GameAccount.objects.filter(pk=other_world.pk).update(server_id="s79-br")
        self.assertEqual(sharing.request_sync(sharing.accounts().filter(server_id="s78-br"),None),0)
        new_lobby = Account.objects.create(node=self.node,label="New",email="new@example.com")
        self.character("NewCharacter",4,new_lobby)
        # A heartbeat is a new scoped request, after discovery has committed.
        scope.deactivate(self.token)
        self.token = scope.activate(self.org)
        self.assertEqual(sharing.sync_from_heartbeat(self.node),4)
        self.assertEqual(sharing.sync_from_heartbeat(self.node),0)

    def test_graveyard_world_is_never_read_paired_or_offered(self):
        # N-281: the game moves inactive accounts to "Asphodel" worlds; login works there but treaties don't exist
        lobby = Account.objects.create(node=self.node, label="Inactive", email="inactive@example.com")
        ghosts = [GameAccount.objects.create(account=lobby, name=name, lobby_account_id=10 + i, server_id="s590-en",
                                             server_language="en", server_number=590) for i, name in enumerate(("Ghost", "Shade"))]
        scope.deactivate(self.token)            # the scope lists the organization's lobbies when it starts
        self.token = scope.activate(self.org)
        names = {"s78-br": "Gigas", "s590-en": "Asphodel 590"}
        with patch("apps.accounts.world_names.world_names", return_value=names):
            self.assertEqual(sharing.request_sync(self.load(), None), 2)
            self.assertFalse(Job.objects.filter(game_account__in=ghosts).exists())
            self.assertEqual(sharing.request_sync(self.load(), None, force=True), 0)
            self.assertTrue(all(row["server_id"] == "s78-br" for row in sharing.pairs(self.load())))
            with self.assertRaisesMessage(ValueError, "cemitério"):
                sharing.queue(ghosts[0].pk, "read")
            user = get_user_model().objects.create_user("graveyard", password="x", is_superuser=True)
            self.client.force_login(user)
            page = self.client.get("/diplomacy/ip-sharing/?panel=1", HTTP_HX_REQUEST="true").content.decode()
        self.assertIn("No cemitério", page)
        self.assertIn("Asphodel 590", page)
        self.assertNotIn("Ghost</strong><span class=\"ip-share-sync-world\">s590-en</span><p>", page)
        # Without the lobby list nothing is guessed: the world is read like any other
        with patch("apps.accounts.world_names.world_names", return_value={}):
            self.assertEqual(sharing.playable(ghosts), ghosts)

    def test_six_calendar_months_handles_month_ends(self):
        from datetime import datetime, timezone as dt_timezone
        checked = datetime(2026,8,31,12,tzinfo=dt_timezone.utc)
        self.assertEqual(sharing.next_review(checked),datetime(2027,2,28,12,tzinfo=dt_timezone.utc))

    def test_failed_review_is_not_retried_on_every_visit_or_heartbeat(self):
        self.snapshot(self.b)
        job = sharing.queue(self.a.pk,"read")
        Job.objects.filter(pk=job.pk).update(status="error",created_at=timezone.now()-timedelta(minutes=2))
        # The new-character trigger precedes this attempt.
        GameAccount.objects.update(created_at=timezone.now()-timedelta(hours=1))
        self.assertEqual(sharing.request_sync(self.load(),None),0)
        self.assertEqual(sharing.request_sync(self.load(),None,force=True),1)

    def test_uncertain_cancel_is_followed_by_a_read_not_by_another_cancel(self):
        snapshot = self.snapshot(self.a, [self.peer(self.b)])
        snapshot.checked_at = timezone.now()-timedelta(minutes=2, seconds=30)
        snapshot.save()
        self.snapshot(self.b, [self.peer(self.a)])
        failed = Job.objects.create(account=self.account, game_account=self.a, node=self.node, action_code=32,
                                   status="error", inputs_json='{"mode":"cancel","target_name":"Beta"}')
        Job.objects.filter(pk=failed.pk).update(created_at=timezone.now()-timedelta(minutes=2))
        self.assertEqual(sharing.request_sync(self.load(), None), 1)
        self.assertEqual(sharing.job_inputs(Job.objects.order_by("-created_at").first()), {"mode":"read"})

    def test_repeated_background_reads_share_one_workflow(self):
        first = sharing.queue(self.a.pk, "read")
        Job.objects.filter(pk=first.pk).update(status="finished")
        second = sharing.queue(self.a.pk, "read")
        self.assertEqual(first.workflow_id, second.workflow_id)
        self.assertNotEqual(first.workflow_run_id, second.workflow_run_id)

    def test_manual_refresh_of_legacy_agent_does_not_claim_data_is_current(self):
        user = get_user_model().objects.create_user("refresh-owner",is_superuser=True)
        self.client.force_login(user)
        self.node.agent_version = "0.1.203"
        self.node.save()
        response = self.client.post("/diplomacy/ip-sharing/", {"mode":"sync","manual":"1","force":"1"},HTTP_HX_REQUEST="true")
        self.assertIn("precisam ser atualizados", response["HX-Trigger"])
        self.assertNotIn("em dia", response["HX-Trigger"])
        self.assertTrue(response.context["sharing_metadata"]["limited"])
        self.assertEqual(response.context["sharing_metadata"]["label"], "Aguardando sincronização")
        self.assertFalse(Job.objects.filter(action_code=32).exists())

    def test_cancel_one_partner_does_not_label_every_agreement_as_being_cancelled(self):
        self.snapshot(self.a, [self.peer(self.b), {"name":"External","player_id":"99","state":"active"}])
        self.snapshot(self.b, [self.peer(self.a)])
        Job.objects.create(account=self.account, game_account=self.a, node=self.node, action_code=32,
                           status="running", inputs_json='{"mode":"cancel","target_name":"Beta"}')
        user = get_user_model().objects.create_user("operation-owner",is_superuser=True)
        rows = sharing.panel_context(user,self.org)["sharing_rows"]
        target = next(r for r in rows if r["b"].name=="Beta")
        other = next(r for r in rows if r["b"].name=="External")
        self.assertTrue(target["operation_current"])
        self.assertTrue(other["busy"])
        self.assertFalse(other["operation_current"])
        self.assertEqual(other["state"], "active")

    def test_disabled_owned_partner_is_not_mislabeled_as_an_external_player(self):
        self.b.active = False
        self.b.save()
        self.snapshot(self.a,[self.peer(self.b)])
        row = sharing.pairs(self.load())[0]
        self.assertEqual(row["b"].name,"Beta")
        self.assertTrue(row["b"].is_own)

    def test_completed_action_refreshes_the_other_side_without_waiting_for_the_normal_interval(self):
        a = self.snapshot(self.a,[self.peer(self.b)])
        b = self.snapshot(self.b,[self.peer(self.a)])
        IPSharingSnapshot.objects.filter(pk__in=[a.pk,b.pk]).update(checked_at=timezone.now()-timedelta(seconds=20))
        action = Job.objects.create(account=self.account, game_account=self.a, node=self.node, action_code=32,
            status="finished", inputs_json='{"mode":"accept","target_name":"Beta"}')
        Job.objects.filter(pk=action.pk).update(finished_at=timezone.now()-timedelta(seconds=5))
        previous_read = Job.objects.create(account=self.account, game_account=self.b, node=self.node, action_code=32,
            status="finished", inputs_json='{"mode":"read"}')
        Job.objects.filter(pk=previous_read.pk).update(created_at=timezone.now()-timedelta(seconds=10))
        self.assertEqual(sharing.request_sync(self.load(),None),1)
        self.assertEqual(Job.objects.filter(status="queued",action_code=32).get().game_account_id,self.b.pk)
        self.assertEqual(sharing.request_sync(self.load(),None),0)
        queued = Job.objects.filter(status="queued",action_code=32).get()
        Job.objects.filter(pk=queued.pk).update(status="error",created_at=timezone.now()-timedelta(seconds=2))
        self.assertEqual(sharing.request_sync(self.load(),None),0)
