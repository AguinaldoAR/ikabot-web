"""Administrative inventory. Configured limits are distinct from host capacity."""
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.accounts import platform_agent
from apps.accounts.models import PlatformHostSample
from apps.proxy import platform as proxies
from apps.proxy.models import ProxyProfile
from apps.settings_app import maintenance

from .models import Invite
from .services import DEFAULT_SLUG


def capacity_overview():
    now = timezone.now()
    inventory = ProxyProfile._base_manager.filter(
        Q(organization__slug=DEFAULT_SLUG) | Q(lent_to__isnull=False)
    )
    free = proxies.platform_free().count()
    agent_count = platform_agent.running_count()
    host = platform_agent.host()
    samples = list(PlatformHostSample._base_manager.filter(host=host).order_by("-recorded_at")[:8]) if host else []
    return {
        "host": host,
        "host_samples": samples,
        "measured_at": now,
        "agent_limit": settings.PLATFORM_AGENT_LIMIT,
        "agent_allocated": agent_count,
        "agent_slots": max(0, settings.PLATFORM_AGENT_LIMIT - agent_count),
        "proxy_total": inventory.count(),
        "proxy_reserved": inventory.filter(account_reservation__isnull=False).count(),
        "proxy_free": free,
        "proxy_packages": max(0, free - proxies.PLATFORM_RESERVE) // proxies.PROXIES_PER_ACCOUNT,
        "proxy_package_size": proxies.PROXIES_PER_ACCOUNT,
        "proxy_reserve": proxies.PLATFORM_RESERVE,
        "beta_invites": Invite.objects.filter(
            role="", used_at__isnull=True, expires_at__gt=now
        ).count(),
        "disk": maintenance.disk(),
        "database": maintenance.database()["size"],
    }
