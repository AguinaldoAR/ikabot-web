"""N-297: tell the hub by which address each game account leaves for the game.

The exit is measured when a game session is opened (a login, not a cached session reused) and whenever a proxy
has no measurement yet in this process; every job that uses the session counts as one use of that address. The
hub keeps the history and finds two owners on the same address.

Uses are sent right away the first time an account shows up on an address, then at most every 10 minutes per
account and address. Nothing here may stop a job: a failed measurement or report is only logged.
"""
from __future__ import annotations

import hashlib
import ipaddress
import logging
import threading
from datetime import datetime, timezone
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

FLUSH_SECONDS = 600
MAX_PENDING = 500


def fingerprint(proxy_url: str) -> str:
    """The proxy's name for the hub (same as the hub computes): its address never travels."""
    if not proxy_url:
        return ""
    try:
        parts = urlsplit(proxy_url if "://" in proxy_url else "http://" + proxy_url)
        return hashlib.sha256(f"{(parts.hostname or '').lower()}:{parts.port or 0}".encode()).hexdigest()
    except ValueError:
        return ""


def _measure(proxy_url: str) -> str:
    from core.heartbeat import _fetch_external_ip

    try:
        return str(ipaddress.ip_address(_fetch_external_ip(proxy_url).strip()))
    except (ValueError, TypeError, AttributeError):
        return ""


class ExitIPTracker:
    def __init__(self, measure=_measure, clock=None):
        self._measure = measure
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()
        self._exits: dict[str, str] = {}               # proxy fingerprint -> address measured
        self._pending: dict[tuple[str, str, str], dict] = {}   # (game account, address, proxy) -> uses not sent yet
        self._sent_at: dict[tuple[str, str, str], datetime] = {}

    def note(self, hub, game_account_id: str | None, proxy_url: str, *, fresh_login: bool) -> None:
        """One job used the account's session through this proxy."""
        if not game_account_id:
            return
        try:
            key_proxy = fingerprint(proxy_url)
            with self._lock:
                known = self._exits.get(key_proxy)
            if fresh_login or not known:
                measured = self._measure(proxy_url)
                if measured:
                    known = measured
                    with self._lock:
                        self._exits[key_proxy] = measured
            if not known:
                return
            now = self._clock()
            key = (str(game_account_id), known, key_proxy)
            with self._lock:
                slot = self._pending.setdefault(key, {"first_seen": now, "last_seen": now, "uses": 0})
                slot["last_seen"] = now
                slot["uses"] += 1
                due = [k for k, v in self._pending.items()
                       if k not in self._sent_at or (now - self._sent_at[k]).total_seconds() >= FLUSH_SECONDS]
                batch = {k: self._pending.pop(k) for k in due}
            if batch:
                self._send(hub, batch, now)
        except Exception:  # noqa: BLE001 - the history must never stop a job
            logger.warning("Exit address not kept for %s", game_account_id, exc_info=True)

    def _send(self, hub, batch: dict, now: datetime) -> None:
        records = [{"game_account_id": ga, "exit_ip": ip, "proxy_fingerprint": proxy,
                    "first_seen": slot["first_seen"].isoformat(), "last_seen": slot["last_seen"].isoformat(),
                    "uses": slot["uses"]} for (ga, ip, proxy), slot in batch.items()]
        try:
            hub.report_exit_ips(records)
        except Exception as exc:  # noqa: BLE001 - keep them for the next report (an older hub, the hub away)
            logger.info("Exit addresses not reported yet: %s", exc)
            with self._lock:
                for key, slot in batch.items():
                    if len(self._pending) >= MAX_PENDING and key not in self._pending:
                        break
                    merged = self._pending.setdefault(key, {"first_seen": slot["first_seen"], "last_seen": slot["last_seen"], "uses": 0})
                    merged["first_seen"] = min(merged["first_seen"], slot["first_seen"])
                    merged["last_seen"] = max(merged["last_seen"], slot["last_seen"])
                    merged["uses"] += slot["uses"]
            return
        with self._lock:
            for key in batch:
                self._sent_at[key] = now


TRACKER = ExitIPTracker()
