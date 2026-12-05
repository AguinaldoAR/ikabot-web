from django.urls import path

from .views import (DiplomacyActionView, DiplomacyBulkDeleteView, DiplomacyInboxView, IPCrossingAckView, IPHistoryView,
                    IPSharingView)

app_name = "diplomacy"

urlpatterns = [
    path("ip-sharing/", IPSharingView.as_view(), name="ip-sharing"),
    path("ip-sharing/history/", IPHistoryView.as_view(), name="ip-history"),
    path("ip-sharing/history/<uuid:pk>/ack/", IPCrossingAckView.as_view(), name="ip-crossing-ack"),
    path("", DiplomacyInboxView.as_view(), name="inbox"),
    path("messages/", DiplomacyInboxView.as_view(), name="messages-partial"),
    path("messages/delete/", DiplomacyBulkDeleteView.as_view(), name="bulk-delete"),
    path("messages/<uuid:pk>/action/", DiplomacyActionView.as_view(), name="message-action"),
]
