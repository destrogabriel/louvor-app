from datetime import datetime, time, timedelta

from django import forms
from django.apps import apps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, FieldDoesNotExist
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .audit import TRACKED
from .list_pagination import pagination_context
from .models import AuditEntry


class AuditFilterForm(forms.Form):
    actor = forms.CharField(label="Responsável (nome ou ID)", required=False, max_length=150,
                            widget=forms.TextInput(attrs={"placeholder": "Buscar responsável"}))
    target_type = forms.ChoiceField(label="Área", required=False,
        choices=[("", "Todas as áreas")] + sorted(((key, value[0]) for key, value in TRACKED.items()), key=lambda pair: pair[1]))
    action = forms.ChoiceField(label="Operação", required=False,
                               choices=[("", "Todas as operações"), *AuditEntry.Action.choices])
    target_id = forms.IntegerField(label="ID do registro", required=False, min_value=1, max_value=2**63-1)
    start = forms.DateField(label="De", required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    end = forms.DateField(label="Até", required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["end"] < data["start"]:
            self.add_error("end", "A data final deve ser igual ou posterior à inicial.")
        return data


def local_midnight(day):
    return timezone.make_aware(datetime.combine(day, time.min), timezone.get_current_timezone())


def field_definition(model, key):
    if model is None:
        return None
    try:
        return model._meta.get_field(key[:-3] if key.endswith("_id") else key)
    except FieldDoesNotExist:
        return None


def field_label(model, key):
    field = field_definition(model, key)
    label = str(field.verbose_name) if field is not None else key.replace("_", " ")
    return label[:1].upper() + label[1:]


def format_value(model, key, value):
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "Sim" if value else "Não"
    if isinstance(value, list):
        return ", ".join(f"#{pk}" for pk in value) or "Nenhum"
    if key.endswith("_id"):
        return f"#{value}"
    field = field_definition(model, key)
    if field is not None and field.choices:
        return str(dict(field.flatchoices).get(value, value))
    if isinstance(value, str) and "T" in value:
        try:
            stamp = datetime.fromisoformat(value)
            if timezone.is_aware(stamp):
                stamp = timezone.localtime(stamp)
            return stamp.strftime("%d/%m/%Y %H:%M:%S")
        except ValueError:
            pass
    return str(value)


LIVE_LABELS = {
    "igrejas.church": "name", "equipe.team": "name", "equipe.ministryfunction": "name",
    "escalas.event": "title", "musicas.song": "title", "notificacoes.announcement": "title",
    "auth.group": "name",
}


def prepare_entries(entries):
    # Current names are only hints; the historical identity is the stored ID.
    # No free-form content is duplicated into the audit database.
    labels = {}
    for target_type, field in LIVE_LABELS.items():
        ids = {row.target_id for row in entries if row.target_type == target_type and row.action != "delete"}
        if ids:
            labels[target_type] = dict(apps.get_model(target_type)._base_manager.filter(pk__in=ids).values_list("pk", field))
    for entry in entries:
        entry.target_label = TRACKED.get(entry.target_type, (entry.target_type,))[0]
        entry.current_name = labels.get(entry.target_type, {}).get(entry.target_id, "") if entry.action != "delete" else ""
        try:
            model = apps.get_model(entry.target_type)
        except LookupError:
            model = None
        entry.display_refs = [(field_label(model, key), format_value(model, key, value))
                              for key, value in entry.references.items()]
        entry.display_changes = [{"label": field_label(model, change["field"]), "redacted": change["redacted"],
                                  "before": format_value(model, change["field"], change.get("before")),
                                  "after": format_value(model, change["field"], change.get("after"))}
                                 for change in entry.changes]
    return entries


@never_cache
@login_required
@require_safe
def audit_history(request):
    # Staff status or leadership alone is deliberately insufficient.
    if not (request.user.is_active and request.user.is_superuser):
        raise PermissionDenied
    form = AuditFilterForm(request.GET)
    rows = AuditEntry.objects.all()
    if form.is_valid():
        data = form.cleaned_data
        if data["actor"]:
            value = data["actor"].strip()
            criterion = Q(actor_name__icontains=value)
            if value.isascii() and value.isdecimal() and len(value) <= 19 and int(value) <= 2**63-1:
                criterion |= Q(actor_id=int(value))
            rows = rows.filter(criterion)
        for key in ("target_type", "action", "target_id"):
            if data[key]:
                rows = rows.filter(**{key: data[key]})
        if data["start"]:
            rows = rows.filter(created_at__gte=local_midnight(data["start"]))
        if data["end"]:
            if data["end"].year < 9999 or data["end"].month < 12 or data["end"].day < 31:
                rows = rows.filter(created_at__lt=local_midnight(data["end"] + timedelta(days=1)))
    else:
        rows = rows.none()
    page = Paginator(rows, 25).get_page(request.GET.get("page"))
    entries = prepare_entries(list(page.object_list))
    return render(request, "painel/audit_history.html", {
        "form": form, "entries": entries, **pagination_context(request, page),
    })
