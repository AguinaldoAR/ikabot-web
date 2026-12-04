"""Movimentos (N-294, issue #7) -- action 38.

Reads the military advisor of the account (every movement: transports, troops, fleets, hostile ones) and keeps it on
the hub, where the panel's Movimentos tab shows it. For accounts without the Attack Alert (701), which already does
this reading on each of its rounds: when the Alert is alive the job only waits, so the account is never read twice.

When to come back:
- a movement on its way: right after the next one lands (its eventTime + 30 to 120 s), never sooner than 3 to 5 min;
- nothing moving: 20 to 40 min;
- an error: 45 to 90 min, the job does not stop.
"""

from __future__ import annotations

import logging
import random
import time
from datetime import datetime
from typing import Any

from core.runner_registry import register_runner
from runners.base import BaseRunner, RunnerResult

logger = logging.getLogger(__name__)

AFTER_ARRIVAL_SECONDS = (30, 120)
MIN_GAP_SECONDS = (180, 300)
IDLE_SECONDS = (20 * 60, 40 * 60)
ERROR_SECONDS = (45 * 60, 90 * 60)
ALERT_WAIT_SECONDS = (30 * 60, 60 * 60)   # the Alert reads the account: look again later, in case it stops


def _int(raw: Any, default: int = 0) -> int:
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return default


def next_event_wait(details: list[dict[str, Any]], now: int, rng: random.Random | None = None) -> int | None:
    """Seconds to read again right after the next movement event (an arrival, or the end of a loading, after which
    the game tells the arrival), never sooner than 3 to 5 min; None when nothing is on its way."""
    rng = rng or random
    arrivals = [_int(item.get("event_time")) - now for item in details or [] if isinstance(item, dict)]
    arrivals = [left for left in arrivals if left > 0]
    if not arrivals:
        return None
    return max(min(arrivals) + rng.randint(*AFTER_ARRIVAL_SECONDS), rng.randint(*MIN_GAP_SECONDS))


def next_reading(details: list[dict[str, Any]], now: int, rng: random.Random | None = None) -> tuple[int, str]:
    """Seconds to the next reading and why."""
    rng = rng or random
    wait = next_event_wait(details, now, rng)
    if wait is None:
        return rng.randint(*IDLE_SECONDS), "nenhum movimento"
    return wait, "próxima chegada"


def alert_reads_account(snapshot: dict[str, Any] | None, now: float) -> bool:
    """True when the Attack Alert read this account lately (it saves every movement on each round)."""
    state = ((snapshot or {}).get("base_snapshot") or {}).get("attack_alert_state") or {}
    checked_at = str(state.get("checked_at") or "").strip()
    if not checked_at:
        return False
    try:
        moment = datetime.fromisoformat(checked_at.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return False
    interval = max(3, _int(state.get("interval_minutes"), 20)) * 60
    return now - moment <= 2 * interval + 10 * 60


@register_runner(38)
class MovementsRunner(BaseRunner):
    """Keeps the account's movements on the hub and comes back when the next one lands."""

    def execute(self, job: dict[str, Any]) -> RunnerResult:
        jid = job["job_id"]
        aid = job["account_id"]
        ga_id = job.get("game_account_id") or ""
        inputs = dict(job.get("inputs") or {})

        snapshot = self.get_snapshot(jid, ga_id) if ga_id else None
        if alert_reads_account(snapshot, time.time()):
            delay = random.randint(*ALERT_WAIT_SECONDS)
            self.log(jid, "info", f"O Alerta de Ataques já lê os movimentos desta conta | proximo_em={delay}s")
            return RunnerResult(success=True, reschedule_seconds=delay, reschedule_inputs=inputs,
                                data={"status": "alert_reads"})

        try:
            creds = self.resolve_credentials(aid, inputs, game_account_id=ga_id)
            if not creds:
                self.log(jid, "error", "Credenciais não encontradas")
                return RunnerResult(success=False, data={"error": "missing_credentials"})
            cities = (snapshot or {}).get("cities") or []
            city_id = _int(inputs.get("city_id")) or _int((cities[0] if cities else {}).get("id"))
            if not city_id:
                delay = random.randint(*ERROR_SECONDS)
                self.log(jid, "warn", f"Sem cidade no snapshot | proximo_em={delay}s")
                return RunnerResult(success=True, reschedule_seconds=delay, reschedule_inputs=inputs,
                                    data={"error": "missing_city"})

            client = self.get_or_login_game_client(jid, aid, ga_id, creds)
            advisor = client.fetch_military_advisor(city_id) or {}
            if ga_id:
                self.save_game_client(ga_id, client)
            details = advisor.get("movement_details") or []
            now = _int(advisor.get("time_now")) or int(time.time())
            self.hub.update_military_movements(ga_id, {
                "captured_at": int(time.time()),
                "time_now": now,
                "read_by": "movements",
                "movement_details": details,
                "has_active_battle": bool(advisor.get("has_active_battle")),
                "port_occupied": bool(advisor.get("port_occupied")),
            })
            delay, reason = next_reading(details, now)
            hostile = sum(1 for item in details if isinstance(item, dict) and item.get("is_hostile"))
            self.log(jid, "info", f"Movimentos: {len(details)} | hostis={hostile} | proximo_em={delay}s ({reason})")
            return RunnerResult(success=True, reschedule_seconds=delay, reschedule_inputs=inputs,
                                data={"movements": len(details), "hostile": hostile, "next_delay_seconds": delay})
        except Exception as exc:
            delay = random.randint(*ERROR_SECONDS)
            if self.is_network_error(exc):
                result = self.network_error_result(jid, exc, reschedule_seconds=delay)
                result.reschedule_inputs = inputs
                return result
            self.log(jid, "error", f"Leitura dos movimentos falhou: {exc} | nova tentativa em {delay}s")
            logger.exception("MovementsRunner failed for job %s", jid)
            return RunnerResult(success=True, reschedule_seconds=delay, reschedule_inputs=inputs, data={"error": str(exc)})
