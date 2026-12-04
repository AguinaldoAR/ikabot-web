"""N-294: "Ler agora" of the panel's Movimentos tab.

The account's movements are read by the Attack Alert (701) or the Movimentos action (38). Reading now brings the
waiting one forward (the same way as "Executar agora" of a job); with neither, a one-off reading (13) is made. A
reading already queued or running is never doubled.
"""
from __future__ import annotations

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views import View

from apps.accounts.models import GameAccount
from apps.jobs.models import Job, JobLog
from apps.jobs.services.workflows import create_job_with_workflow

from .run_action import RunActionView

ALERT, MOVEMENTS, ONE_OFF = 701, 38, 13
READERS = (ALERT, MOVEMENTS, ONE_OFF)


def read_movements_now(game_account: GameAccount) -> tuple[str, str]:
    """(message, toast type)."""
    busy = Job.objects.filter(game_account=game_account, action_code__in=READERS, status__in=("queued", "running"))
    if busy.exists():
        return "A leitura dos movimentos já está em andamento.", "info"
    node = game_account.account.node
    if not node:
        return "Conta sem nó atribuído.", "error"
    with transaction.atomic():
        waiting = (Job.objects.select_for_update()
                   .filter(game_account=game_account, action_code__in=(ALERT, MOVEMENTS), status="scheduled")
                   .order_by("action_code", "scheduled_for").first())     # the Alert first: it also warns
        if waiting:
            waiting.status = "cancelled"
            waiting.finished_at = timezone.now()
            waiting.exit_code = 97
            waiting.save(update_fields=["status", "finished_at", "exit_code", "updated_at"])
            job = create_job_with_workflow(
                account=waiting.account, game_account=waiting.game_account, node=waiting.node, profile=waiting.profile,
                action_code=waiting.action_code, inputs=waiting.inputs_json, timeout_sec=waiting.timeout_sec,
                source_job=waiting, status="queued", start_new_run=True, trigger_type="manual_run_now",
            )
            JobLog.objects.create(job=waiting, level="info",   # the new job goes out on its own (jobs.signals)
                                  message=f"Ler agora (aba Movimentos): leitura adiantada, novo job {job.pk}")
        else:
            job = create_job_with_workflow(account=game_account.account, game_account=game_account, node=node,
                                           action_code=ONE_OFF, inputs={}, status="queued")
    return "Leitura dos movimentos pedida.", "success"


class MovementsReadNowView(LoginRequiredMixin, View):
    def post(self, request, pk):
        game_account = get_object_or_404(GameAccount.objects.select_related("account__node"), pk=pk)
        message, kind = read_movements_now(game_account)
        return RunActionView._toast(message, kind)
