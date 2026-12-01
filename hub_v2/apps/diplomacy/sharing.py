"""N-265: observed game agreements and network indications are separate facts."""
from collections import defaultdict
from datetime import timedelta
from itertools import combinations
from urllib.parse import urlparse

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import GameAccount
from apps.jobs.models import Job
from apps.jobs.services.eligibility import disabled_reason
from apps.jobs.services.workflows import create_job_with_workflow
from apps.manual_control.services import proxy_fingerprint

FRESHNESS = timedelta(hours=24)
IP_FRESHNESS = timedelta(minutes=15)


def accounts():
    return GameAccount.objects.filter(active=True, blocked=False, account__active=True,
                                      account__node__active=True).select_related(
        "account__node", "ip_sharing_snapshot").prefetch_related("account__proxy_reservations__proxy_profile")


def proxy_keys(ga):
    reservations = [r.proxy_profile for r in ga.account.proxy_reservations.all() if r.proxy_profile.active]
    if reservations:
        return {proxy_fingerprint(p.address, p.port) for p in reservations}
    value = ga.account.node.proxy.strip()
    if not value:
        return set()
    parsed = urlparse(value if "://" in value else "http://" + value)
    try:
        return {proxy_fingerprint(parsed.hostname or "", parsed.port or 0)}
    except ValueError:
        return set()


def observation(ga):
    snap = getattr(ga, "ip_sharing_snapshot", None)
    if snap and snap.source_node_id == ga.account.node_id:
        return snap
    return None


def peer_of(ga, other):
    snap = observation(ga)
    if not snap or snap.checked_at < timezone.now() - FRESHNESS:
        return None
    return next((p for p in snap.peers if p["name"].casefold() == other.name.casefold()), None)


def effective_ip(ga):
    snap = observation(ga)
    if not snap or not snap.exit_ip or snap.checked_at < timezone.now() - IP_FRESHNESS:
        return ""
    keys = proxy_keys(ga)
    if (snap.proxy_fingerprint and snap.proxy_fingerprint in keys) or (not snap.proxy_fingerprint and not keys):
        return str(snap.exit_ip)
    return ""


def pair_state(a, b):
    pa, pb = peer_of(a, b), peer_of(b, a)
    sa, sb = observation(a), observation(b)
    both_fresh = all(s and s.checked_at >= timezone.now() - FRESHNESS for s in (sa, sb))
    if (pa and pa["state"] == "active") or (pb and pb["state"] == "active"):
        if both_fresh and (not pa or not pb or pa["state"] != pb["state"]):
            return "conflict", "Leituras divergentes; verificar novamente", None
        return "active", "Acordo ativo no jogo", None
    if pa and pa["state"] == "incoming":
        return "incoming", f"Convite recebido por {a.name}", a
    if pb and pb["state"] == "incoming":
        return "incoming", f"Convite recebido por {b.name}", b
    if pa or pb:
        return "pending", "Pedido pendente no jogo", None
    if both_fresh:
        return "missing", "Sem acordo no jogo", None
    return "unknown", "Ainda não verificado ou leitura antiga", None


def pairs(game_accounts):
    groups, by_name = defaultdict(list), {}
    values = list(game_accounts)
    for ga in values:
        by_name[(ga.server_id, ga.name.casefold())] = ga
        groups[(ga.server_id, "node", str(ga.account.node_id))].append(ga)
        for key in proxy_keys(ga):
            groups[(ga.server_id, "proxy", key)].append(ga)
        ip = effective_ip(ga)
        if ip:
            groups[(ga.server_id, "ip", ip)].append(ga)
    found = {}
    for (_, kind, _), members in groups.items():
        for a, b in combinations(members, 2):
            key = tuple(sorted((str(a.pk), str(b.pk))))
            entry = found.setdefault(key, {"a": a, "b": b, "signals": set()})
            entry["signals"].add(kind)
    # Existing agreements must remain visible even after a node or proxy change.
    for a in values:
        snap = observation(a)
        for peer in snap.peers if snap else []:
            b = by_name.get((a.server_id, peer["name"].casefold()))
            if b and b.pk != a.pk:
                key = tuple(sorted((str(a.pk), str(b.pk))))
                found.setdefault(key, {"a": a, "b": b, "signals": set()})
    for row in found.values():
        row["state"], row["label"], row["acceptor"] = pair_state(row["a"], row["b"])
        signals = row["signals"]
        row["evidence"] = ("Mesmo IP de saída medido nos últimos 15 min" if "ip" in signals
                           else "Proxy em comum configurado (indício)" if "proxy" in signals
                           else "Mesmo agente (indício; o IP pode ser diferente)" if "node" in signals
                           else "Parceiros observados no jogo")
        row["other"] = row["b"] if row["acceptor"] == row["a"] else row["a"]
    return sorted(found.values(), key=lambda r: (r["a"].server_id, r["a"].name.casefold(), r["b"].name.casefold()))


def queue(ga_id, mode, target_id=None, user=None):
    if mode not in {"read", "invite", "accept"}:
        raise ValueError("Operação inválida.")
    with transaction.atomic():
        # Lock in stable order even for simultaneous clicks on opposite sides of a pair.
        locked = list(GameAccount.objects.select_for_update().filter(pk__in=[p for p in (ga_id, target_id) if p]).order_by("pk"))
        ga = GameAccount.objects.select_for_update().select_related("account__node").get(pk=ga_id)
        reason = disabled_reason(ga.account, ga)
        if reason:
            raise ValueError(reason.capitalize() + ".")
        if tuple(int(n) for n in (ga.account.node.agent_version or "0").split(".")[:3] if n.isdigit()) < (0, 2, 0):
            raise ValueError("Atualize o agente para 0.2.0 antes de verificar a partilha.")
        if Job.objects.filter(game_account=ga, action_code=32, status__in=["queued", "scheduled", "running"]).exists():
            raise ValueError("Já existe uma operação de partilha na fila desta conta.")
        inputs = {"mode": mode}
        if mode != "read":
            other = GameAccount.objects.get(pk=target_id, server_id=ga.server_id)
            if other.pk == ga.pk or other.account.organization_id != ga.account.organization_id:
                raise ValueError("Escolha outro jogador da mesma organização e servidor.")
            if disabled_reason(other.account, other):
                raise ValueError("O outro jogador ou seu agente está desativado.")
            if Job.objects.filter(game_account=other, action_code=32, status__in=["queued", "scheduled", "running"]).exists():
                raise ValueError("Há uma operação em andamento na outra conta. Aguarde a verificação.")
            state, _, acceptor = pair_state(ga, other)
            if (mode == "invite" and state != "missing") or (mode == "accept" and acceptor != ga):
                raise ValueError("O estado mudou. Verifique as duas contas antes de continuar.")
            inputs["target_name"] = other.name
        return create_job_with_workflow(account=ga.account, game_account=ga, node=ga.account.node,
                                        action_code=32, inputs=inputs, status="queued", created_by=user)


def decorate_cards(cards):
    values = list(accounts())
    by_id = {str(ga.pk): ga for ga in values}
    warnings = set()
    for pair in pairs(values):
        if pair["state"] != "active":
            warnings.update((str(pair["a"].pk), str(pair["b"].pk)))
    for card in cards:
        ga = by_id.get(str(card.get("game_account_id")))
        snap = observation(ga) if ga else None
        card["ip_sharing_names"] = [p["name"] for p in snap.peers if p["state"] == "active"] if snap and snap.checked_at >= timezone.now()-FRESHNESS else []
        card["ip_sharing_warning"] = str(card.get("game_account_id")) in warnings
    return cards
