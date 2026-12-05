"""N-274: the Militar and Construções tabs of the game panel cards, and the card's motto."""
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from apps.accounts.models import Account, GameAccount, Node
from apps.game.models import AccountSnapshot
from apps.game.services import card_prefs

CITIES = [
    {"id": 1, "name": "Atenas", "x": 1, "y": 1, "tradegood": 1,
     "buildings": [{"position": 0, "building": "townHall", "level": 20, "is_upgrading": False},
                   {"position": 1, "building": "shrineOfOlympus", "level": 4, "is_upgrading": False}]},
    {"id": 2, "name": "Micenas", "x": 2, "y": 2, "tradegood": 2,
     "buildings": [{"position": 0, "building": "townHall", "level": 12, "is_upgrading": False}]},
]
MILITARY = {
    "troops": {"Hoplita": 150},
    "fleet": {"Trireme": 10},
    "by_city": [
        {"city_id": 1, "troops": {"Hoplita": 100}, "fleet": {"Trireme": 10}},
        {"city_id": 2, "troops": {"Hoplita": 50}, "fleet": {},
         "occupation_forces": [{"player": "Invasor", "total": 300, "units": {"Hoplita": 300}}]},
    ],
}


class GameCardTabsTests(TestCase):
    def setUp(self):
        cache.clear()                      # the panel keeps its context in the cache
        self.user = get_user_model().objects.create_user("rodrigo", password="x", is_staff=True)
        self.client.force_login(self.user)
        node = Node.objects.create(name="agente", transport="https")
        account = Account.objects.create(node=node, label="Conta", email="c@example.com", password_enc="x")
        self.ga = GameAccount.objects.create(account=account, lobby_account_id=1, server_id="s78-br", server_language="br",
                                             server_number=78, name="Jogador")
        AccountSnapshot.objects.create(account=account, game_account=self.ga, military=MILITARY, base_snapshot={}, cities=CITIES)

    def _card(self):
        response = self.client.get("/game/")
        return response, next(c for c in response.context["account_cards"] if str(c["game_account_id"]) == str(self.ga.pk))

    def test_the_military_totals_are_ones_own_forces_only(self):
        _response, card = self._card()
        self.assertEqual(card["troop_display_total"], 150)                  # not 450: the 300 occupiers have their own row
        self.assertEqual({u["name"]: u["total"] for u in card["troop_columns"]}, {"Hoplita": 150})
        self.assertEqual(card["fleet_display_total"], 10)

    def test_the_occupiers_still_have_their_row(self):
        response, _card = self._card()
        html = response.content.decode()
        self.assertIn("Ocupantes: Invasor", html)
        self.assertIn('class="gm-tbl"', html)

    def test_the_buildings_tab_can_be_searched(self):
        response, _card = self._card()
        html = response.content.decode()
        self.assertIn('placeholder="Buscar prédio"', html)
        self.assertIn('data-b="Santuário dos Deuses" data-bid="shrineOfOlympus" data-lv="4"', html)  # name, id and level for the search
        self.assertNotIn("<datalist", html)                               # N-300: our own list, not the browser's
        self.assertIn('x-data="gmBuildFind()"', html)
        self.assertIn("forester: 'madeira", html)                          # "madeira" also finds Floresta and Carpintaria
        self.assertIn("carpentering: 'madeira", html)
        self.assertIn("Nenhum prédio com", html)                          # what shows when nothing matches
        self.assertIn('title="Reorganizar edifícios desta cidade (arrastar e soltar)"', html)

    def test_the_motto_is_kept_trimmed_and_shown(self):
        out = card_prefs.clean_settings({"motto": "  Si vis pacem, para bellum.  "})
        self.assertEqual(out["motto"], "Si vis pacem, para bellum.")
        self.assertEqual(len(card_prefs.clean_settings({"motto": "x" * 200})["motto"]), card_prefs.MOTTO_MAX)
        self.assertEqual(card_prefs.clean_settings({})["motto"], "")
        html = self.client.get("/game/").content.decode()
        self.assertIn('data-gc="motto"', html)
        self.assertIn("Quem domina o mar domina tudo.", html)             # a suggestion offered in the customizer
