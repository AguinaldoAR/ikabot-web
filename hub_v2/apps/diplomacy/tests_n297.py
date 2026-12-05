"""N-297: the history of the exit addresses and the crossings between owners."""
import os
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Account, GameAccount, Node
from apps.diplomacy import exit_ips
from apps.diplomacy.models import ExitIPCrossing, ExitIPRecord, IPSharingSnapshot
from apps.orgs import scope
from apps.orgs.services import default_organization

IP_A, IP_B = "203.0.113.118", "198.51.100.150"


class ExitIPTests(TestCase):
    def setUp(self):
        self.org = default_organization()
        self.token = scope.activate(self.org)
        self.node = Node.objects.create(name="srv-02", transport="https", agent_version="0.5.3", agent_last_seen_at=timezone.now())
        self.node1 = Node.objects.create(name="srv-01", transport="https", agent_version="0.5.3", agent_last_seen_at=timezone.now())
        self.key = self.node.new_agent_token
        self.rdg = Account.objects.create(node=self.node, label="rdg.playgame", email="rdg@example.com")
        self.rho = Account.objects.create(node=self.node1, label="rho2307", email="rho@example.com")
        self.nexx = self.character("NexX", 1, self.rdg)
        self.scorpio = self.character("ScorpiO", 2, self.rdg)
        self.black = self.character("BlackShadow", 3, self.rho)
        self.now = timezone.now()

    def tearDown(self):
        scope.deactivate(self.token)

    def character(self, name, identifier, account, server="s78-br"):
        return GameAccount.objects.create(account=account, name=name, lobby_account_id=identifier,
                                          server_id=server, server_language="br", server_number=78)

    def post(self, records):
        return self.client.post("/api/agent/exit-ips/", {"records": records}, content_type="application/json",
                                HTTP_X_AGENT_TOKEN=self.key, HTTP_X_AGENT_NODE_ID=str(self.node.pk))

    def test_the_agent_reports_each_use_and_a_long_pause_starts_a_new_stretch(self):
        t0 = self.now - timedelta(hours=20)
        self.post([{"game_account_id": str(self.nexx.pk), "exit_ip": IP_A, "first_seen": t0.isoformat(),
                    "last_seen": (t0 + timedelta(hours=1)).isoformat(), "uses": 5}])
        self.post([{"game_account_id": str(self.nexx.pk), "exit_ip": IP_A, "first_seen": (t0 + timedelta(hours=2)).isoformat(),
                    "last_seen": (t0 + timedelta(hours=3)).isoformat(), "uses": 4}])
        rec = ExitIPRecord.objects.get(game_account=self.nexx)
        self.assertEqual((rec.uses, rec.first_seen, rec.last_seen, rec.origin, rec.node), (9, t0, t0 + timedelta(hours=3), "automation", self.node))
        self.post([{"game_account_id": str(self.nexx.pk), "exit_ip": IP_A, "first_seen": (t0 + timedelta(hours=12)).isoformat(),
                    "last_seen": (t0 + timedelta(hours=12)).isoformat(), "uses": 1}])
        self.assertEqual(ExitIPRecord.objects.filter(game_account=self.nexx).count(), 2)

    def test_the_agent_only_reports_the_accounts_of_its_own_node(self):
        response = self.post([{"game_account_id": str(self.black.pk), "exit_ip": IP_A, "first_seen": self.now.isoformat(),
                               "last_seen": self.now.isoformat(), "uses": 1}])
        self.assertEqual(response.json(), {"saved": 0})
        self.assertFalse(ExitIPRecord.objects.exists())

    @patch("apps.telegram.services.notifications.notify", return_value=True)
    def test_two_owners_on_the_same_address_is_a_crossing_with_when(self, notify):
        t0 = self.now - timedelta(days=3)
        exit_ips.record(self.nexx, "192.0.2.17", origin="manual", first_seen=t0, last_seen=t0 + timedelta(minutes=40), label="P160")
        exit_ips.record(self.scorpio, "192.0.2.17", origin="automation", first_seen=t0)          # the same owner: nothing
        self.assertFalse(ExitIPCrossing.objects.exists())
        exit_ips.record(self.black, "192.0.2.17", origin="manual", first_seen=t0 + timedelta(minutes=3),
                        last_seen=t0 + timedelta(minutes=30), label="P160")
        crossings = list(ExitIPCrossing.objects.all())
        self.assertEqual(len(crossings), 2)                     # NexX x BlackShadow and ScorpiO x BlackShadow
        nexx = next(c for c in crossings if self.nexx in (c.game_account_a, c.game_account_b))
        self.assertTrue(nexx.simultaneous)
        self.assertEqual((nexx.together_from, nexx.together_to), (t0 + timedelta(minutes=3), t0 + timedelta(minutes=30)))
        self.assertEqual(notify.call_count, 2)
        self.assertEqual(notify.call_args.kwargs["event_key"], "ip_crossing")
        self.assertNotIn("192.0.2.17", str(notify.call_args))     # the address goes masked
        self.assertEqual(exit_ips.open_alerts(), 2)

    @patch("apps.telegram.services.notifications.notify", return_value=True)
    def test_other_worlds_or_an_agreement_are_shown_without_alarm(self, notify):
        other_world = self.character("Hegemon", 9, self.rdg, server="s597-en")
        exit_ips.record(other_world, IP_B, origin="automation", first_seen=self.now - timedelta(hours=2))
        exit_ips.record(self.black, IP_B, origin="automation", first_seen=self.now - timedelta(hours=1))
        self.assertEqual(ExitIPCrossing.objects.count(), 1)
        self.assertEqual((exit_ips.open_alerts(), notify.call_count), (0, 0))
        IPSharingSnapshot.objects.create(game_account=self.nexx, checked_at=self.now, source_node_id=self.node.pk,
                                         peers=[{"name": "BlackShadow", "player_id": "3", "state": "active"}])
        exit_ips.record(self.nexx, IP_B, origin="automation", first_seen=self.now - timedelta(minutes=30))
        self.assertEqual((exit_ips.open_alerts(), notify.call_count), (0, 0))        # the game shows their agreement

    def test_another_organization_is_never_crossed(self):
        from apps.orgs.models import Organization

        other_org = Organization.objects.create(name="Outra", slug="outra")
        stranger = Account.objects.create(node=self.node, label="cliente", email="c@example.com", organization=other_org)
        ga = self.character("Estranho", 7, stranger)
        exit_ips.record(self.nexx, IP_A, origin="automation", first_seen=self.now)
        exit_ips.record(ga, IP_A, origin="automation", first_seen=self.now)
        self.assertFalse(ExitIPCrossing._base_manager.exists())

    def test_the_manual_sessions_and_ip_sharing_readings_come_in(self):
        from apps.manual_control.models import ManualControlSession

        start = self.now - timedelta(days=10)
        ManualControlSession.objects.create(game_account=self.nexx, node=self.node, token="t1", exit_ip=IP_A, proxy_label="P232",
                                            activated_at=start, last_request_at=start + timedelta(hours=2),
                                            ended_at=start + timedelta(hours=2), expires_at=start + timedelta(hours=3))
        IPSharingSnapshot.objects.create(game_account=self.black, checked_at=self.now, source_node_id=self.node1.pk, exit_ip=IP_B)
        self.assertEqual(exit_ips.backfill(), {"manual": 1, "ip_sharing": 1})
        manual = ExitIPRecord.objects.get(game_account=self.nexx)
        self.assertEqual((manual.origin, manual.proxy_label, manual.last_seen), ("manual", "P232", start + timedelta(hours=2)))
        self.assertEqual(ExitIPRecord.objects.get(game_account=self.black).origin, "ip_sharing")

    def test_the_page_masks_the_address_and_admin_sees_it_whole(self):
        user = get_user_model().objects.create_user("op", password="x", is_superuser=True, is_staff=True)
        from apps.orgs.models import Membership
        Membership.objects.get_or_create(user=user, organization=self.org)
        self.client.force_login(user)
        exit_ips.record(self.nexx, IP_A, origin="automation", first_seen=self.now - timedelta(hours=3), last_seen=self.now, label="P232")
        exit_ips.record(self.black, IP_A, origin="manual", first_seen=self.now - timedelta(hours=2), last_seen=self.now - timedelta(hours=1), label="P232")
        html = self.client.get("/diplomacy/ip-sharing/history/").content.decode()
        if os.environ.get("N297_PREVIEW"):          # a look at the real page with the real CSS (hub_v2/.tmp_n297/real.html)
            out = Path(__file__).resolve().parents[2] / ".tmp_n297" / "real.html"
            out.write_text(html, encoding="utf-8")
        self.assertIn("NexX e BlackShadow saíram pelo mesmo IP", html.replace("BlackShadow e NexX", "NexX e BlackShadow"))
        self.assertIn("•••.•••.•••.118", html)
        self.assertNotIn(IP_A, html)
        self.assertIn("ao mesmo tempo", html)
        self.assertIn('hx-boost="false"', html)                     # Rodrigo: the switch did not turn on
        self.assertIn('href="/diplomacy/ip-sharing/history/?period=30&amp;server=&amp;lobby=&amp;full=1"', html)
        self.assertIn(IP_A, self.client.get("/diplomacy/ip-sharing/history/?full=1").content.decode())
        sharing_page = self.client.get("/diplomacy/ip-sharing/").content.decode()
        self.assertIn('href="/diplomacy/ip-sharing/history/"', sharing_page)       # the way in, with the open warning
        self.assertIn('Histórico <span class="ip-share-count"', sharing_page)
        crossing = ExitIPCrossing.objects.get()
        self.client.post(f"/diplomacy/ip-sharing/history/{crossing.pk}/ack/")
        crossing.refresh_from_db()
        self.assertIsNotNone(crossing.acknowledged_at)
        self.assertEqual(exit_ips.open_alerts(), 0)
