"""Cineteatro (cinema) actions.

Mapeado por captura real (N-29): view=cinema devolve em updateTemplateData:
  - rewards: [{key, bonusId, available, nextAvailable, bonusText, title}, ...]
    (51=producao +10%/12h, 52=luxo +10%/12h, 53=favor, 54=ambrosia)
  - videoID: id da sessao atual (muda a cada abertura da tela)
A coleta segue o que o jogo faz (issue #2, N-293; o ikabot original faz igual):
  1. ao iniciar o video: action=AdVideoRewardAction function=requestBonus bonusId videoId
  2. espera a duracao do video (30 a 66 s nos videos vistos)
  3. ao terminar: function=watchVideo videoId
So depois disso a recompensa fica available=false e o bonus e ativado.
"""

from __future__ import annotations

import random
import re
import time
from typing import Any, Callable

from ..constants import GAME_AJAX_HEADERS
from ..exceptions import ActionError
from .base_action import BaseAction

# N-293: always longer than the longest video seen (66 s): watchVideo before the end does not count
VIDEO_WAIT_SECONDS = (70.0, 95.0)


def _feedbacks(payload: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in payload if isinstance(payload, list) else []:
        if isinstance(item, list) and len(item) >= 2 and item[0] == "provideFeedback" and isinstance(item[1], list):
            out.extend(entry for entry in item[1] if isinstance(entry, dict))
    return out


class CinemaAction(BaseAction):
    """Le o estado do cineteatro e coleta as recompensas disponiveis."""

    def get_state(self, *, city_id: int, **kwargs: Any) -> dict[str, Any]:
        params = {
            "view": "cinema",
            "cityId": str(city_id),
            "backgroundView": "city",
            "currentCityId": str(city_id),
            "actionRequest": self.client._action_request,
            "ajax": "1",
        }
        resp = self.client._request("POST", self.client._server_url, data=params, headers=GAME_AJAX_HEADERS)
        try:
            payload = resp.json()
        except Exception as exc:
            raise ActionError("Invalid cinema response", action="cinema_state") from exc

        template_data: dict[str, Any] = {}
        for item in payload if isinstance(payload, list) else []:
            if not isinstance(item, list) or len(item) < 2:
                continue
            if item[0] == "updateTemplateData" and isinstance(item[1], dict):
                template_data = item[1]
            elif item[0] == "updateGlobalData" and isinstance(item[1], dict):
                token = str(item[1].get("actionRequest") or "").strip()
                if token:
                    self.client._action_request = token

        rewards = []
        for entry in template_data.get("rewards") or []:
            if not isinstance(entry, dict):
                continue
            rewards.append({
                "key": str(entry.get("key") or ""),
                "bonus_id": int(entry.get("bonusId") or 0),
                "available": bool(entry.get("available")),
                "next_available": int(entry.get("nextAvailable") or 0),
                "title": str(entry.get("title") or ""),
                "bonus_text": re.sub(r"<[^>]+>", "", str(entry.get("bonusText") or "")).strip(),
            })

        return {
            "city_id": int(city_id),
            "video_id": int(template_data.get("videoID") or 0),
            "rewards": rewards,
            "has_template": bool(template_data),
        }

    def _call(self, *, city_id: int, function: str, extra: dict[str, str] | None = None) -> Any:
        params = {
            "view": "noViewChange",
            "action": "AdVideoRewardAction",
            "function": function,
            "cityId": str(city_id),
            "backgroundView": "city",
            "currentCityId": str(city_id),
            "actionRequest": self.client._action_request,
            "ajax": "1",
        }
        params.update(extra or {})
        resp = self.client._request("POST", self.client._server_url, data=params, headers=GAME_AJAX_HEADERS)
        try:
            payload = resp.json()
        except Exception:
            return None
        for item in payload if isinstance(payload, list) else []:
            if isinstance(item, list) and len(item) >= 2 and item[0] == "updateGlobalData" and isinstance(item[1], dict):
                token = str(item[1].get("actionRequest") or "").strip()
                if token:
                    self.client._action_request = token
        return payload

    def claim(self, *, city_id: int, bonus_id: int, video_id: int, wait_seconds: float | None = None,
              sleep: Callable[[float], Any] = time.sleep, **kwargs: Any) -> dict[str, Any]:
        """Collect one reward the way the game does: requestBonus when the video starts, wait for the video,
        watchVideo when it ends (N-293). The video id is the one of this opening of the cinema screen."""
        video = {"videoId": str(int(video_id)), "templateView": "cinema"}
        started = self._call(city_id=city_id, function="requestBonus", extra={"bonusId": str(int(bonus_id)), **video})
        waited = float(wait_seconds) if wait_seconds is not None else random.uniform(*VIDEO_WAIT_SECONDS)
        sleep(waited)
        ended = self._call(city_id=city_id, function="watchVideo", extra=video)
        names = [i[0] for p in (started, ended) if isinstance(p, list) for i in p if isinstance(i, list) and i]
        return {
            "ok": True,
            "feedbacks": _feedbacks(started) + _feedbacks(ended),
            "waited_seconds": round(waited, 1),
            "payload_names": names,
        }
