"""N-277: disabled accounts keep their configuration and queued work, but cannot start it."""
from django.db.models import Q


def disabled_reason(account, game_account=None, node=None):
    if not account.active:
        return "conta do lobby desativada"
    if game_account is not None:
        if not game_account.active:
            return "personagem desativado"
        if game_account.blocked:
            return "personagem bloqueado no jogo"
    if not (node or account.node).active:
        return "agente desativado"
    return ""


def enabled_jobs():
    return (Q(account__active=True, node__active=True, account__node__active=True)
            & (Q(game_account__isnull=True) | Q(game_account__active=True, game_account__blocked=False)))


def enabled_game_accounts():
    """N-285: characters that may trade -- the character, its lobby account and its agent all enabled."""
    return Q(active=True, blocked=False, account__active=True, account__node__active=True)
