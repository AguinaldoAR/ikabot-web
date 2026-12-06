"""N-104: a new city is asked about once, for every routine of the account that keeps a city roster."""
from unittest.mock import patch

from django.test import TestCase

from apps.jobs.models import CityExpansionProposal
from apps.jobs.services.city_expansion import answer_city
from apps.jobs.tests_city_expansion import CityExpansionTests


class OneMessagePerNewCityTests(TestCase):
    setUp = CityExpansionTests.setUp
    job = CityExpansionTests.job
    dispatch = CityExpansionTests.dispatch

    def two_routines_and_a_new_city(self):
        training = self.job()
        distribution = self.job(3, {"cities": ["1", "2"], "loop_enabled": True, "target_stock": 60000})
        self.dispatch(training)
        self.dispatch(distribution)
        self.snapshot.cities["3"] = {"id": "3", "name": "Nova"}
        self.snapshot.save()
        self.dispatch(training)                         # only one of them runs after the city appears
        return training, distribution

    def test_one_message_lists_every_routine(self):
        self.two_routines_and_a_new_city()
        self.assertEqual(CityExpansionProposal.objects.filter(city_id="3").count(), 2)
        self.assertEqual(self.send.call_count, 1)
        text = self.send.call_args.args[1]
        self.assertIn("Rotinas:", text)
        buttons = self.send.call_args.kwargs["reply_markup"]["inline_keyboard"][0]
        self.assertEqual(buttons[0]["text"], "Incluir em todas")
        self.assertTrue(buttons[0]["callback_data"].startswith("city_all:"))

    def test_including_in_all_reaches_both_routines(self):
        training, distribution = self.two_routines_and_a_new_city()
        first = CityExpansionProposal.objects.filter(city_id="3").order_by("created_at").first()
        ok, message = answer_city(str(first.pk), chat_id="123", accept=True, user_id="42")
        self.assertTrue(ok, message)
        self.assertIn("Incluída em", message)
        self.assertEqual(set(CityExpansionProposal.objects.values_list("status", flat=True)), {"accepted"})
        self.assertEqual(self.dispatch(training)["city_ids"], ["1", "2", "3"])
        self.assertEqual(self.dispatch(distribution)["cities"], ["1", "2", "3"])
        self.assertEqual(self.send.call_count, 1)       # the second routine does not ask again

    def test_declining_all_and_wrong_chat(self):
        self.two_routines_and_a_new_city()
        first = CityExpansionProposal.objects.order_by("created_at").first()
        self.assertFalse(answer_city(str(first.pk), chat_id="999", accept=True)[0])
        ok, message = answer_city(str(first.pk), chat_id="123", accept=False)
        self.assertTrue(ok)
        self.assertEqual(set(CityExpansionProposal.objects.values_list("status", flat=True)), {"declined"})

    @patch("apps.telegram.api.webhook.edit_message_text")
    @patch("apps.telegram.api.webhook.answer_callback_query")
    def test_webhook_routes_the_all_button(self, answer, edit):
        from apps.telegram.api.webhook import TelegramWebhookView

        self.two_routines_and_a_new_city()
        first = CityExpansionProposal.objects.order_by("created_at").first()
        TelegramWebhookView()._handle_update({"callback_query": {
            "id": "click", "data": f"city_all:{first.pk}", "from": {"id": 42},
            "message": {"chat": {"id": 123}, "message_id": 10, "text": "Nova cidade"},
        }})
        self.assertEqual(set(CityExpansionProposal.objects.values_list("status", flat=True)), {"accepted"})
        edit.assert_called_once()
