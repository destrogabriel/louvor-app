"""Keep navigation inside the monthly workspace or draft list without accepting arbitrary URLs."""
from django.urls import reverse
from django.utils import timezone


MODES = ("1", "revisar", "rascunhos")


def month_mode(request):
    mode = request.GET.get("montagem") or request.POST.get("montagem")
    return mode if mode in MODES else ""


def event_detail_url(event, mode="", *, team=None, anchor=""):
    url = reverse("painel:event_detail", args=[event.pk])
    query = []
    if mode in MODES:
        query.append(f"montagem={mode}")
    if team is not None:
        query.append(f"equipe={team}")
    return url + ("?" + "&".join(query) if query else "") + anchor


def month_url(event, mode="1"):
    if mode == "rascunhos":
        return reverse("painel:calendar_view") + "?modo=rascunhos"
    month = timezone.localtime(event.start_at).strftime("%Y-%m")
    return reverse("painel:regular_program") + f"?church={event.team.church_id}&month={month}" + ("&revisar=1" if mode == "revisar" else "")


def managed_calendar_url(event=None, month=None):
    url = reverse("painel:calendar_view")
    if event is not None:
        day = timezone.localtime(event.start_at).date()
        return url + f"?mes={day:%Y-%m}&dia={day:%Y-%m-%d}"
    if month is not None:
        return url + f"?mes={month:%Y-%m}"
    return url
