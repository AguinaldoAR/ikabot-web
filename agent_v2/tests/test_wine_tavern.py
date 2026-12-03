"""N-289: the tavern window as the game sends it when the tavern is clicked (ajax), seen on Pantera Neg7018."""

import sys
import unittest
from unittest.mock import MagicMock


def _import_real_wine_tavern():
    """Other runner tests leave stub modules (no __file__) for services/game_client in sys.modules; set them aside
    while the real module is imported, then put them back."""
    stubs = {name: module for name, module in sys.modules.items()
             if name.split(".")[0] in ("services", "game_client") and getattr(module, "__file__", None) is None}
    for name in stubs:
        del sys.modules[name]
    try:
        from services import wine_tavern
        return wine_tavern
    finally:
        sys.modules.update(stubs)


_wine_tavern = _import_real_wine_tavern()
open_tavern_page = _wine_tavern.open_tavern_page
parse_tavern_state = _wine_tavern.parse_tavern_state
tavern_unreadable_reason = _wine_tavern.tavern_unreadable_reason

OPTIONS = "".join(
    rf'<option\n                                        value=\"{n}\">{n * 2 + 1} Vinho por hora <\/option>'
    for n in range(1, 31)
)
AJAX_WINDOW = (
    r'[["updateGlobalData",{"actionRequest":"caa42700a1e5e3ca5c6fdbf32865b929","time":1796314661}],'
    r'["changeView",["tavern","<form onsubmit=\"ajaxHandlerCallFromForm(this);return false;\" id=\"wineAssignForm\" '
    r'action=\"index.php\" method=\"POST\"><input type=\"hidden\" name=\"function\" value=\"assignWinePerTick\"\/>'
    r'<select name=\"amount\" id=\"wineAmount\"><option\n                                    value=\"0\" selected>Sem vinho<\/option>'
    + OPTIONS +
    r'<\/select><div id=\"sliderbg_wine\" class=\"sliderbg\" title=\"slider value = 0\"><\/div><\/form>'
    r'<script>slider.setMax(30); slider.setActualValue(30);<\/script>",[]]]]'
)
# What the agent got without ajax=1: the whole city page, the tavern window empty
WHOLE_PAGE = (
    '<html><script>actionRequest: "caa42700a1e5e3ca5c6fdbf32865b929"</script>'
    '<div id="position10" class="position10 building tavern level30"></div>'
    '[["changeView",["tavern","",[]]]]</html>'
)


# The same window after the tavern was set to 30 (seen in the game): still no option marked "selected", the slider
# title still says 0; the level served is only in the background data.
SERVING_30 = AJAX_WINDOW.replace(r'value=\"0\" selected>', r'value=\"0\">').replace(
    '"time":1796314661}]', '"time":1796314661}],["updateBackgroundData",{"producedTradegood":2,"wineSpendings":61,"x":1}]')


class TavernWindowTests(unittest.TestCase):
    def test_the_level_served_comes_from_the_wine_spendings(self):
        state = parse_tavern_state(SERVING_30)
        self.assertEqual((state.current_amount, state.max_amount, state.wine_spendings_per_hour), (30, 30, 61))

    def test_the_ajax_window_is_read_whole(self):
        state = parse_tavern_state(AJAX_WINDOW)
        self.assertEqual((state.current_amount, state.max_amount), (0, 30))
        self.assertEqual(state.action_request, "caa42700a1e5e3ca5c6fdbf32865b929")
        self.assertEqual(state.option_costs[30], 61)
        self.assertEqual(tavern_unreadable_reason(state), "")

    def test_the_whole_page_says_why_it_cannot_be_used(self):
        state = parse_tavern_state(WHOLE_PAGE)
        self.assertEqual(state.max_amount, 0)
        self.assertIn("sem o formulário", tavern_unreadable_reason(state))

    def test_the_tavern_is_asked_like_the_game_asks(self):
        client = MagicMock()
        client._server_url = "https://s78-br.example/index.php"
        client._action_request = "old"
        client.session.get.return_value.text = AJAX_WINDOW

        state = open_tavern_page(client, city_id=98002, position=10)

        params = client.session.get.call_args.kwargs["params"]
        self.assertEqual((params["view"], params["position"], params["ajax"]), ("tavern", 10, "1"))
        self.assertEqual(state.max_amount, 30)
        self.assertEqual(client._action_request, "caa42700a1e5e3ca5c6fdbf32865b929")


if __name__ == "__main__":
    unittest.main()
