"""N-298: the proxies' past from the IP history, and each used proxy stays with its lobby."""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Imports the proxies' past from the IP history and gives each used proxy to its lobby (safe to run again)."

    def handle(self, *args, **options):
        from apps.proxy.models import ProxyPeriod, ProxyProfile
        from apps.proxy.ownership import import_history

        counts = import_history()
        proxies = ProxyProfile._base_manager
        self.stdout.write(
            f"{'Histórico já importado' if counts['skipped'] else 'Períodos importados: ' + str(counts['periods'])} | "
            f"donos definidos agora: {counts['owned']} | períodos: {ProxyPeriod._base_manager.count()} | "
            f"com dono: {proxies.filter(owned_since__isnull=False).count()} | "
            f"livres: {proxies.filter(owned_since__isnull=True, active=True).count()}")
