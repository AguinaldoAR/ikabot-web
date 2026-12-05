"""N-297: bring the exit addresses the hub already knew (manual control sessions, IP sharing readings) into the history."""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Imports the known exit addresses into the IP history (safe to run again)."

    def handle(self, *args, **options):
        from apps.diplomacy.exit_ips import backfill
        from apps.diplomacy.models import ExitIPCrossing, ExitIPRecord

        if ExitIPRecord._base_manager.exclude(origin=ExitIPRecord.AUTOMATION).exists():
            self.stdout.write("Histórico já importado; nada a fazer.")
            return
        counts = backfill()
        self.stdout.write(f"Importados: controle manual {counts['manual']}, IP compartilhado {counts['ip_sharing']} | "
                          f"registros {ExitIPRecord._base_manager.count()} | cruzamentos {ExitIPCrossing._base_manager.count()}")
