from datetime import timedelta
from uuid import uuid4

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import AgentProvisionRequest, DockerHost, PlatformHostSample

from .host_estimate import GIB, estimate


class HostEstimateTests(TestCase):
    @override_settings(PLATFORM_AGENT_MEMORY_MB=256)
    def test_estimate_uses_peak_load_reservations_and_configured_limit(self):
        now = timezone.now()
        host = DockerHost._base_manager.create(name="capacity-test", last_seen_at=now)
        self.assertIn("reason", estimate(host, now, 9))
        for interval in range(80):
            PlatformHostSample._base_manager.create(
                host=host, recorded_at=now - timedelta(minutes=15 * interval),
                cpu_count=4, running_containers=10, memory_bytes=8 * GIB,
                ikahub={"headroom": {
                    "available_memory_bytes": 6 * GIB, "load_15m": 1.5 if interval == 49 else 0.5,
                    "disk_total_bytes": 100 * GIB, "disk_free_bytes": 60 * GIB,
                }},
            )
        AgentProvisionRequest._base_manager.create(docker_host=host, node_ref=uuid4(), action="create", status="queued")
        self.assertEqual(estimate(host, now, 1), {"physical": 2, "limiting": "CPU", "configured": 1})
        self.assertIn("reason", estimate(host, now + timedelta(minutes=40), 9))
