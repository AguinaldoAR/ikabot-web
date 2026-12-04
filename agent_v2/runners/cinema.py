"""Cineteatro em loop (N-293, issue #2) -- action 37.

Abre o cineteatro da cidade escolhida, coleta as recompensas marcadas no job que estiverem disponiveis (em ordem
e pausas sorteadas, cada uma como o jogo faz: requestBonus -> espera do video -> watchVideo) e se reagenda para o
horario que o jogo informa para a proxima sessao, mais alguns segundos sorteados.
"""

from __future__ import annotations

import logging
import random
import time
from typing import Any

from core.runner_registry import register_runner
from runners.base import BaseRunner, RunnerResult

logger = logging.getLogger(__name__)

# bonusId do jogo -> chave do input do job (51 producao, 52 bem de luxo, 53 favor, 54 ambrosia)
REWARD_INPUTS = {51: "collect_resource", 52: "collect_luxury", 53: "collect_favor", 54: "collect_ambrosia"}
DEFAULT_VIDEO_SECONDS = (70, 95)         # sempre mais que o video mais longo visto (66 s)
DEFAULT_PAUSE_SECONDS = (5, 40)          # entre uma recompensa e outra, como uma pessoa
DEFAULT_NEXT_RANDOM_MINUTES = 20         # 1 min ate este valor, somado ao horario que o jogo informa (0 desliga)
NEXT_JITTER_SECONDS = (20, 180)          # nos reagendamentos sem horario do jogo
STILL_AVAILABLE_RETRY_SECONDS = 30 * 60  # o jogo nao concedeu: tenta de novo daqui a pouco
ERROR_RETRY_SECONDS = 30 * 60            # login/rede/tela: tenta de novo, o job nao para


def seconds_until(next_available: int, now: float | None = None) -> int:
    """nextAvailable do jogo: horario (timestamp) ou segundos restantes."""
    value = int(next_available or 0)
    if value <= 0:
        return 0
    if value > 1_000_000_000:
        return max(0, value - int(now if now is not None else time.time()))
    return value


def _int(inputs: dict[str, Any], key: str, default: int, low: int = 0) -> int:
    try:
        return max(low, int(str(inputs.get(key, default)).strip() or default))
    except (TypeError, ValueError):
        return default


def _span(inputs: dict[str, Any], low_key: str, high_key: str, default: tuple[int, int]) -> tuple[int, int]:
    low, high = _int(inputs, low_key, default[0], 1), _int(inputs, high_key, default[1], 1)
    return (min(low, high), max(low, high))


def next_delay(rewards: list[dict[str, Any]], wanted: set[int], *, fallback_seconds: int, now: float | None = None,
               rng: random.Random | None = None, random_minutes: int = DEFAULT_NEXT_RANDOM_MINUTES) -> tuple[int, str]:
    """Quando voltar: a proxima recompensa marcada que o jogo libera, mais 1 min ate ``random_minutes`` sorteados
    (0 = na hora). Uma que continua disponivel (o jogo nao concedeu) volta em 30 min; sem horario do jogo, o
    intervalo do job."""
    rng = rng or random
    jitter = rng.randint(*NEXT_JITTER_SECONDS)
    mine = [r for r in rewards if int(r.get("bonus_id") or 0) in wanted]
    if any(r.get("available") for r in mine):
        return STILL_AVAILABLE_RETRY_SECONDS + jitter, "recompensa ainda disponivel"
    waits = [seconds_until(r.get("next_available") or 0, now) for r in mine]
    waits = [w for w in waits if w > 0]
    if waits:
        extra = rng.randint(60, max(60, int(random_minutes) * 60)) if random_minutes > 0 else 0
        return min(waits) + extra, "horario do jogo"
    return max(60, int(fallback_seconds)) + jitter, "intervalo do job"


def _reward(state: dict[str, Any], bonus_id: int) -> dict[str, Any] | None:
    return next((r for r in state.get("rewards") or [] if int(r.get("bonus_id") or 0) == bonus_id), None)


@register_runner(37)
class CinemaRunner(BaseRunner):
    """Coleta as recompensas do Cineteatro e volta quando o jogo libera a proxima."""

    sleep = staticmethod(time.sleep)

    def execute(self, job: dict[str, Any]) -> RunnerResult:
        jid = job["job_id"]
        aid = job["account_id"]
        ga_id = job.get("game_account_id")
        inputs = dict(job.get("inputs") or {})

        city_id = int(inputs.get("city") or inputs.get("city_id") or 0)
        city_name = str(inputs.get("city_name") or city_id or "")
        wanted = {bonus for bonus, key in REWARD_INPUTS.items() if bool(inputs.get(key, True))}
        if not wanted:
            self.log(jid, "error", "Nenhuma recompensa marcada no job")
            return RunnerResult(success=False, data={"error": "no_reward_selected"})
        fallback_seconds = _int(inputs, "fallback_interval_hours", 6, 1) * 3600
        video_span = _span(inputs, "video_min_seconds", "video_max_seconds", DEFAULT_VIDEO_SECONDS)
        pause_span = _span(inputs, "pause_min_seconds", "pause_max_seconds", DEFAULT_PAUSE_SECONDS)
        random_minutes = _int(inputs, "next_random_minutes", DEFAULT_NEXT_RANDOM_MINUTES)

        try:
            creds = self.resolve_credentials(aid, inputs, game_account_id=ga_id)
            if not creds:
                self.log(jid, "error", "Credenciais nao encontradas")
                return RunnerResult(success=False, data={"error": "missing_credentials"})
            client = self.get_or_login_game_client(jid, aid, ga_id, creds)
            if not city_id:   # vazio = primeira cidade da conta
                cities = (self.get_snapshot(jid, ga_id) or {}).get("cities") or [] if ga_id else []
                first = cities[0] if cities else {}
                city_id, city_name = int(first.get("id") or 0), str(first.get("name") or first.get("id") or "")
                if not city_id:
                    self.log(jid, "error", "Nenhuma cidade para abrir o cineteatro")
                    return RunnerResult(success=False, data={"error": "missing_city"})

            state = client.get_cinema_state(city_id)
            if not state.get("has_template"):
                delay = ERROR_RETRY_SECONDS + random.randint(*NEXT_JITTER_SECONDS)
                self.log(jid, "warn", f"{city_name}: a tela do cineteatro nao abriu (cidade sem cineteatro?) | proximo_em={delay}s")
                if ga_id:
                    self.save_game_client(ga_id, client)
                return RunnerResult(success=True, reschedule_seconds=delay, reschedule_inputs=inputs,
                                    data={"city_id": city_id, "error": "cinema_not_open"})

            pending = [r for r in state.get("rewards") or [] if int(r.get("bonus_id") or 0) in wanted and r.get("available")]
            random.shuffle(pending)
            collected: list[str] = []
            refused: list[str] = []
            for index, reward in enumerate(pending):
                bonus_id = int(reward["bonus_id"])
                if index:
                    self.sleep(random.uniform(*pause_span))
                    state = client.get_cinema_state(city_id)     # cada abertura da tela traz um video novo
                    current = _reward(state, bonus_id)
                    if not current or not current.get("available"):
                        continue
                label = reward.get("title") or reward.get("key") or str(bonus_id)
                result = client.claim_cinema_bonus(city_id, bonus_id, int(state.get("video_id") or 0),
                                                   wait_seconds=random.uniform(*video_span), sleep=self.sleep)
                state = client.get_cinema_state(city_id)
                after = _reward(state, bonus_id) or {}
                if after.get("available"):
                    refused.append(label)
                    messages = "; ".join(str(f.get("text") or "") for f in result.get("feedbacks") or [] if f.get("text"))
                    self.log(jid, "warn", f"{city_name}: {label} nao foi concedida pelo jogo{f' ({messages})' if messages else ''}")
                else:
                    collected.append(label)
                    self.log(jid, "info", f"{city_name}: {label} coletada (video de {result.get('waited_seconds')}s)")

            delay, reason = next_delay(state.get("rewards") or [], wanted, fallback_seconds=fallback_seconds,
                                       random_minutes=random_minutes)
            if ga_id:
                self.save_game_client(ga_id, client)
            self.log(
                jid, "info",
                f"Cineteatro {city_name}: coletadas={len(collected)} | recusadas={len(refused)} "
                f"| proximo_em={delay}s ({reason})",
            )
            return RunnerResult(
                success=True,
                reschedule_seconds=delay,
                reschedule_inputs=inputs,
                data={"city_id": city_id, "collected": collected, "refused": refused, "next_delay_seconds": delay},
            )
        except Exception as exc:
            if self.is_network_error(exc):
                result = self.network_error_result(jid, exc, reschedule_seconds=ERROR_RETRY_SECONDS)
                result.reschedule_inputs = inputs
                return result
            delay = ERROR_RETRY_SECONDS + random.randint(*NEXT_JITTER_SECONDS)
            self.log(jid, "error", f"Cineteatro falhou: {exc} | nova tentativa em {delay}s")
            logger.exception("CinemaRunner failed for job %s", jid)
            return RunnerResult(success=True, reschedule_seconds=delay, reschedule_inputs=inputs, data={"error": str(exc)})
