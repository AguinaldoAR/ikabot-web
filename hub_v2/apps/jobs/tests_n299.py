"""N-299: Plano de Construção — each building may have its own level (the others follow the plan's target) and the
city cards show what the city has right now."""
import json

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.accounts.models import Account, GameAccount, Node
from apps.game.models import AccountSnapshot


class ConstructionPlanLevelsTests(TestCase):
    def setUp(self):
        from apps.orgs.models import Membership
        from apps.orgs.services import default_organization

        user = get_user_model().objects.create_user("rodrigo", password="x", is_staff=True)
        Membership.objects.get_or_create(organization=default_organization(), user=user, defaults={"role": Membership.OWNER})
        self.client.force_login(user)
        node = Node.objects.create(name="agente", transport="https")
        account = Account.objects.create(node=node, label="Conta", email="c@example.com", password_enc="x")
        self.ga = GameAccount.objects.create(account=account, lobby_account_id=1, server_id="s78-br",
                                             server_language="br", server_number=78, name="HAVIT")
        cities = [{"id": 63355, "name": "lll3lll", "tradegood": 2, "wood": 12345, "wine": 800, "marble": 64000,
                   "crystal": 0, "sulfur": 1500, "storage_capacity": 64000,
                   "buildings": [{"building": "warehouse", "level": 10, "position": 3},
                                 {"building": "academy", "level": 5, "position": 4}]}]
        AccountSnapshot.objects.create(account=account, game_account=self.ga, military={}, base_snapshot={}, cities=cities)

    def test_the_form_shows_the_city_resources_and_the_own_level_field(self):
        html = self.client.get("/jobs/new/form/", {"ga": str(self.ga.pk), "action": "1002"}).content.decode()
        data = json.loads(html.split('id="construction-cities-data" type="application/json">')[1].split("</script>")[0])
        resources = {r["key"]: r["amount"] for r in data[0]["resources"]}
        self.assertEqual(resources, {"wood": 12345, "wine": 800, "marble": 64000, "crystal": 0, "sulfur": 1500})
        self.assertEqual(data[0]["storage_capacity"], 64000)
        self.assertIn("recursos lidos", html)
        self.assertIn("setLevel(card, $event.target.value)", html)
        self.assertIn("Prédios sem nível próprio vão para esse nível.", html)

    def test_each_step_keeps_its_own_level(self):
        from apps.jobs.models import Job

        steps = [
            {"city_id": "63355", "building_id": "warehouse", "building_position": "3", "mode": "upgrade", "target_level": 20},
            {"city_id": "63355", "building_id": "academy", "building_position": "4", "mode": "upgrade", "target_level": 12},
        ]
        self.client.post("/jobs/new/submit/", {
            "game_account": str(self.ga.pk), "action_code": "1002", "construction_plan_json": json.dumps(steps),
            "queue_strategy": "fifo", "research_reduction": "14",
        })
        job = Job.objects.get(game_account=self.ga, action_code=1002)
        levels = {s["building_id"]: s["target_level"] for s in json.loads(job.inputs_json)["construction_plan_json"]}
        self.assertEqual(levels, {"warehouse": 20, "academy": 12})

