"""N-274: the user's order and look of the account cards on the Painel do Jogo, and their image gallery."""
from __future__ import annotations

import json

from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views import View

from apps.accounts.models import GameAccount
from apps.game.models import CardImage, DashboardCardPref
from apps.game.services import card_prefs


class CardOrderView(LoginRequiredMixin, View):
    """POST ids[]=<game account id>... — the cards in the order they stand on the page."""

    def post(self, request):
        ids = [i for i in request.POST.getlist("ids[]") if i][:500]
        return JsonResponse({"ok": True, "saved": card_prefs.save_order(request.user, ids)})


class CardPrefsView(LoginRequiredMixin, View):
    """POST settings=<json> [image=<id of one of the user's images> | "" for none] [reset=1]."""

    def post(self, request, pk):
        ga = get_object_or_404(GameAccount, pk=pk)
        pref, _created = DashboardCardPref.objects.get_or_create(user=request.user, game_account=ga)
        if request.POST.get("reset") == "1":
            pref.settings, pref.image = {}, None
            pref.save(update_fields=["settings", "image", "updated_at"])
            return JsonResponse({"ok": True, "settings": card_prefs.clean_settings({}), "image_url": "", "image_id": ""})
        try:
            data = json.loads(request.POST.get("settings") or "{}")
        except (TypeError, ValueError):
            return JsonResponse({"ok": False, "error": "Configuração inválida."}, status=400)
        pref.settings = card_prefs.clean_settings(data)
        fields = ["settings", "updated_at"]
        if "image" in request.POST:
            image_id = request.POST.get("image") or ""
            pref.image = CardImage.objects.filter(user=request.user, pk=image_id).first() if image_id else None
            if image_id and pref.image is None:
                return JsonResponse({"ok": False, "error": "Imagem não encontrada."}, status=400)
            fields.append("image")
        pref.save(update_fields=fields)
        return JsonResponse({"ok": True, "settings": pref.settings, "image_url": card_prefs.image_url(pref.image),
                             "image_id": str(pref.image_id or "")})


class CardImageUploadView(LoginRequiredMixin, View):
    """POST image=<file> — a new image in the user's gallery."""

    def post(self, request):
        try:
            image = card_prefs.save_image(request.user, request.FILES.get("image"))
        except ValueError as exc:
            return JsonResponse({"ok": False, "error": str(exc)}, status=400)
        return JsonResponse({"ok": True, "id": str(image.pk), "url": card_prefs.image_url(image)})


class CardImageView(LoginRequiredMixin, View):
    """GET — one of the user's images (only its owner sees it)."""

    def get(self, request, pk):
        image = get_object_or_404(CardImage, pk=pk, user=request.user)
        path = card_prefs.image_file(image)
        if path is None:
            return HttpResponse(status=404)
        response = FileResponse(open(path, "rb"), content_type="image/jpeg")
        response["Cache-Control"] = "private, max-age=31536000, immutable"   # the address changes (?v=) with the image
        response["X-Content-Type-Options"] = "nosniff"
        return response


class CardImageDeleteView(LoginRequiredMixin, View):
    """POST — take an image out of the gallery (the cards that used it go back to no image)."""

    def post(self, request, pk):
        image = get_object_or_404(CardImage, pk=pk, user=request.user)
        card_prefs.delete_image(image)
        return JsonResponse({"ok": True})
