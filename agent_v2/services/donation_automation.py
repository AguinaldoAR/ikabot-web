"""Shared automation helpers for donation runners."""

from __future__ import annotations

import random
import time
from typing import Any


RETRY_BUFFER_SECONDS = 90


def compute_due_delay(base_delay: int, project_state: dict[str, Any]) -> int:
    """Delay the next cycle until the island can receive donations again."""
    if not project_state.get("is_upgrading"):
        return max(60, int(base_delay))
    finish_at_ts = int(project_state.get("finish_at_ts") or 0)
    if finish_at_ts <= 0:
        return max(60, int(base_delay))
    now_ts = int(time.time())
    if now_ts + int(base_delay) >= finish_at_ts:
        return max(60, int(base_delay))
    return max(60, finish_at_ts - now_ts + RETRY_BUFFER_SECONDS)


def build_modify_production_inputs(
    city_id: str,
    city_name: str,
    baseline: dict[str, Any],
    *,
    restore_mode: str = "preserve",
    custom_sawmill_percent: Any = None,
    custom_luxury_percent: Any = None,
) -> dict[str, Any]:
    mode = str(restore_mode or "preserve").strip().lower()
    if mode == "custom":
        try:
            sawmill_percent = max(0, min(150, int(custom_sawmill_percent)))
        except Exception:
            sawmill_percent = int(baseline["resource"]["percent"])
        try:
            luxury_percent = max(0, min(150, int(custom_luxury_percent)))
        except Exception:
            luxury_percent = int(baseline["tradegood"]["percent"])
    else:
        sawmill_percent = str(baseline["resource"]["percent"])
        luxury_percent = str(baseline["tradegood"]["percent"])
    return {
        "city_id": str(city_id),
        "city_name": city_name,
        "sawmill_percent": sawmill_percent,
        "luxury_percent": luxury_percent,
    }


# N-130: the city's tradegood type (as the game numbers it) -> resource key
NO_STOCK_RETRY_SECONDS = 2 * 3600       # nothing to give now: look again in a while, not every minute


def cap_donation(*, planned: int, remaining: int, stock: int, reserved: int, cycle_amount: int) -> tuple[int, int]:
    """What can really be given now, and what carries to the next cycle.

    Never more than the island still needs, never more than the city has once the construction
    reservations are kept aside. The part not given carries over, but at most one cycle's worth,
    so a long run of busy construction does not pile up into one huge donation later.
    """
    amount = max(0, planned)
    if remaining > 0:
        amount = min(amount, remaining)
    available = max(0, stock - max(0, reserved))
    given = min(amount, available)
    carry = max(0, min(amount - given, max(0, cycle_amount)))
    return given, carry


FREE_WAKE_JITTER_SECONDS = 30 * 60   # N-288: with a free balance the next cycle is the end of the upgrade + up to 30 min


def free_fast_until(inputs: dict[str, Any], donation_type: str) -> int:
    """N-283: up to which level the free donation balance completes each level at once (0 = never, the job's
    own rule only). Set per destination when the job is created."""
    key = "free_until_sawmill" if donation_type == "resource" else "free_until_luxury"
    try:
        return max(0, int(str(inputs.get(key) or "0").strip() or "0"))
    except ValueError:
        return 0


FREE_SEEN_KEY = "free_left_seen"   # N-288: last free balance read, kept in the job for the cycles the game hides it


def free_left(project_state: dict[str, Any], inputs: dict[str, Any] | None = None, *, given_from_free: int = 0,
              before: dict[str, Any] | None = None) -> int | None:
    """N-288: the free balance still left. The island window hides it while the level is upgrading, so then it is
    what was there before this donation minus what it took, or the last one this job read. None = never seen."""
    read = max(0, int(project_state.get("free_remaining") or 0))
    if read > 0 or not project_state.get("is_upgrading"):
        return read
    if before is not None and not before.get("is_upgrading"):
        return max(0, int(before.get("free_remaining") or 0) - max(0, int(given_from_free or 0)))
    seen = (inputs or {}).get(FREE_SEEN_KEY)
    try:
        return max(0, int(seen)) if seen not in (None, "") else None
    except (TypeError, ValueError):
        return None


def free_fast(project_state: dict[str, Any], fast_until: int, free: int | None = None) -> bool:
    """N-283/N-288: the free balance drives this destination -- there is balance left and the level it reaches is
    up to the one chosen in the job. ``free`` overrides the balance read from the window (see free_left)."""
    balance = int(project_state.get("free_remaining") or 0) if free is None else int(free)
    if fast_until <= 0 or balance <= 0:
        return False
    reaching = int(project_state.get("next_level") or 0) or int(project_state.get("level") or 0) + 1
    return reaching <= fast_until


def plan_with_free_balance(*, planned: int, remaining: int, stock: int, reserved: int, cycle_amount: int,
                           free: int, fast: bool) -> tuple[int, int, int]:
    """What to give with a free donation balance (an account back from the graveyard). Returns (given, carry, from_free).

    The game takes a donation from that balance first and only the rest from the warehouse. The construction
    reservations only hold back warehouse wood, never the balance (N-288).

    With ``fast`` (N-288) only the balance is given, up to what the level still needs: the warehouse is left alone,
    and a last balance smaller than the level is given whole -- the next cycle is the job's own rule again. The
    carry of the job's rule is kept for that next normal cycle.
    """
    free = max(0, int(free or 0))
    if fast:
        given = min(free, max(0, remaining)) if remaining > 0 else 0
        carry = max(0, min(planned - cycle_amount, max(0, cycle_amount)))
        return given, carry, given
    warehouse = max(0, stock - max(0, reserved))
    given, carry = cap_donation(planned=planned, remaining=remaining, stock=warehouse + free, reserved=0, cycle_amount=cycle_amount)
    return given, carry, min(given, free)


def free_wake_delay(base_delay: int, project_state: dict[str, Any], fast: bool) -> int:
    """N-288: while the free balance drives the destination, come back right after the upgrade ends (plus a random
    wait of up to 30 min, so the accounts of one island do not wake together), short or long. Otherwise the job's
    interval, or the end of a longer upgrade."""
    finish_at_ts = int(project_state.get("finish_at_ts") or 0)
    if fast and project_state.get("is_upgrading") and finish_at_ts > 0:
        wait = max(0, finish_at_ts - int(time.time())) + RETRY_BUFFER_SECONDS
        return max(60, wait + random.randint(0, FREE_WAKE_JITTER_SECONDS))
    return compute_due_delay(base_delay, project_state)


def is_quantity_refused(message: str) -> bool:
    """The game refused the amount (more than the city has): not a crash, try later."""
    text = (message or "").lower()
    return "não podes doar uma quantidade" in text or "nao podes doar uma quantidade" in text or "cannot donate" in text
