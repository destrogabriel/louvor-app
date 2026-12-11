"""Self-service reminder preferences and privacy-preserving delivery diagnostics."""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max, Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from .models import PushCronState, PushDelivery, PushSubscription, ReminderPreference
from .push_config import push_enabled
from .push_cron import cron_token
from .reminders import preferences_for
from .reminder_forms import ReminderPreferenceForm


def delivery_summary(devices):
    now = timezone.now()
    counts = devices.aggregate(registered=Count("pk"),
        retry_pending=Count("pk", filter=Q(next_attempt_at__isnull=False)))
    delivery = PushDelivery.objects.filter(subscription__in=devices).aggregate(
        last_accepted=Max("delivered_at"),
        recent_keys=Count("pk", filter=Q(delivered_at__gte=now - timedelta(days=7))),
    )
    return {**counts, **delivery}


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def reminder_preferences(request):
    form = ReminderPreferenceForm(request.POST if request.method == "POST" else None,
                                  instance=preferences_for(request.user))
    if request.method == "POST" and form.is_valid():
        # Only four whitelisted booleans; never accept a posted user/role/id.
        ReminderPreference.objects.update_or_create(user=request.user, defaults=form.cleaned_data)
        messages.success(request, "Preferências de lembretes salvas.")
        if request.POST.get("return_to") == "inbox":
            # Only a fixed internal URL and whitelisted tab are accepted.
            read_filter = "lidas" if request.POST.get("filtro") == "lidas" else "nao-lidas"
            return redirect(f"{reverse('painel:notification_list')}?filtro={read_filter}&preferencias=1#configuracoes-notificacoes")
        return redirect("painel:reminder_preferences")

    return render(request, "painel/reminder_preferences.html", {"form": form})


@never_cache
@login_required
@require_safe
def notification_diagnostics(request):
    # Match the global administrator permission used by the audit page.
    # Do not query system-wide diagnostics for unauthorized users.
    if not request.user.is_superuser:
        raise PermissionDenied

    return render(request, "painel/notification_diagnostics.html", {
        "diagnostics": delivery_summary(PushSubscription.objects.filter(user=request.user)),
        "push_configured": push_enabled(),
        "admin_diagnostics": delivery_summary(PushSubscription.objects.all()),
        "cron_configured": bool(cron_token()),
        "cron_state": PushCronState.objects.filter(pk=1).first(),
    })
