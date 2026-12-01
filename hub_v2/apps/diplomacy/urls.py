from django.urls import path

from .views import DiplomacyActionView, DiplomacyBulkDeleteView, DiplomacyInboxView, IPSharingView

app_name = "diplomacy"

urlpatterns = [
    path("ip-sharing/", IPSharingView.as_view(), name="ip-sharing"),
    path("", DiplomacyInboxView.as_view(), name="inbox"),
    path("messages/", DiplomacyInboxView.as_view(), name="messages-partial"),
    path("messages/delete/", DiplomacyBulkDeleteView.as_view(), name="bulk-delete"),
    path("messages/<uuid:pk>/action/", DiplomacyActionView.as_view(), name="message-action"),
]
