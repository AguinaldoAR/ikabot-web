from datetime import timedelta

from django.conf import settings
from rest_framework import serializers

from .models import PlatformHostSample


class CapacitySampleSerializer(serializers.Serializer):
    memory_bytes = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    cpu_count = serializers.IntegerField(min_value=1, max_value=65536)
    running_containers = serializers.IntegerField(min_value=0, max_value=1000000)


def record_sample(host, payload, now):
    if not isinstance(payload, dict) or str(host.pk) != str(settings.PLATFORM_AGENT_HOST_ID):
        return
    sample = CapacitySampleSerializer(data=payload)
    if not sample.is_valid():
        return
    bucket = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    _, created = PlatformHostSample.objects.get_or_create(
        host=host, recorded_at=bucket, defaults=sample.validated_data,
    )
    if created:
        PlatformHostSample.objects.filter(host=host, recorded_at__lt=bucket - timedelta(days=30)).delete()
