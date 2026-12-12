"""Keep navigation inside the monthly workspace without accepting arbitrary URLs."""
from django.urls import reverse
from django.utils import timezone


def month_mode(request):
    mode = request.GET.get("montagem") or request.POST.get("montagem")
    return mode if mode in ("1", "revisar") else ""


def event_detail_url(event, mode="", *, team=None, anchor=""):
    url = reverse("painel:event_detail", args=[event.pk])
    query = []
    if mode in ("1", "revisar"):
        query.append(f"montagem={mode}")
    if team is not None:
        query.append(f"equipe={team}")
    return url + ("?" + "&".join(query) if query else "") + anchor


def month_url(event, mode="1"):
    month = timezone.localtime(event.start_at).strftime("%Y-%m")
    return reverse("painel:regular_program") + f"?church={event.team.church_id}&month={month}" + ("&revisar=1" if mode == "revisar" else "")
