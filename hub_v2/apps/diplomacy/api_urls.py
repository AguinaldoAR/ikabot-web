from django.urls import path

from .api import DiplomacyMessagesSaveView, IPSharingSaveView

app_name = "agent-diplomacy"

urlpatterns = [
    path("diplomacy/ip-sharing/", IPSharingSaveView.as_view(), name="ip-sharing-save"),
    path("diplomacy/messages/", DiplomacyMessagesSaveView.as_view(), name="diplomacy-messages-save"),
]
