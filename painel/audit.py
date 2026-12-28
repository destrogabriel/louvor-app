"""Allowlisted administrative audit. Never serialize request bodies or whole models."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime

from django.apps import apps
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete, pre_save

from .models import AuditEntry

# Fields in the second tuple are compared but their values are NEVER stored.
# Credentials, invitation tokens, phone numbers, push keys, private notes and
# binary images are not copied to the log. No generic model serialization.
TRACKED = {
    "igrejas.church": ("Igreja", ("is_active",), ("name", "description", "address", "city", "phone", "email")),
    "igrejas.churchlogo": ("Logo da igreja", ("church_id", "updated_at"), ()),
    "equipe.team": ("Equipe", ("church_id", "is_active"), ("name", "description")),
    "equipe.ministryfunction": ("Função", ("category", "is_active"), ("name",)),
    "equipe.teammember": ("Vínculo de integrante", ("user_id", "team_id", "access_level", "is_active", "removed_at"), ()),
    "escalas.leaderbasepreference": ("Base do líder", ("rotation_id", "user_id", "team_id"), ()),
    "escalas.weeklyrotation": ("Regras de escala", ("church_id", "worship_team_id", "first_base_id", "second_base_id", "anchor_monday", "soprano_id", "contralto_id", "tenor_id", "minister_id", "guitar_id", "drums_id", "keys_id", "bass_id", "acoustic_id"), ("program_settings",)),
    "escalas.event": ("Evento", ("team_id", "event_type", "start_at", "end_at", "rehearsal_start_at", "is_communion", "regular_key", "status", "is_published"), ("title", "location", "notes")),
    "escalas.eventassignment": ("Escalação", ("event_id", "member_id", "function_id", "status", "replaced_by_id"), ("notes",)),
    "escalas.substitutionrequest": ("Substituição", ("assignment_id", "event_id", "team_id", "requester_id", "function_id", "status", "replacement_id", "reviewed_by_id", "resolved_at"), ()),
    "musicas.song": ("Música", ("team_id", "bpm", "is_active"), ("title", "artist", "original_key", "chord_key", "chord_text", "chord_url", "youtube_url", "notes")),
    "musicas.eventsong": ("Item do repertório", ("event_id", "song_id", "position"), ("execution_key", "notes")),
    "notificacoes.announcement": ("Comunicado", ("church_id", "team_id", "author_id", "pinned", "archived_at"), ("title", "body")),
    "usuarios.teaminvitation": ("Convite", ("team_id", "invited_by_id", "accepted_by_id", "accepted_at", "revoked_at", "expires_at", "allow_reactivation"), ()),
    "usuarios.user": ("Conta de usuário", ("is_active", "is_superuser", "is_staff"), ("username", "first_name", "last_name")),
    "auth.group": ("Grupo de permissões", (), ("name",)),
}
RELATIONS = {
    "equipe.teammember": ("functions",),
    "escalas.event": ("additional_teams", "guest_teams"),
    "usuarios.teaminvitation": ("functions",),
    "usuarios.user": ("groups", "user_permissions"),
    "auth.group": ("permissions",),
}
ACTOR = ContextVar("louvor_audit_actor", default=None)
M2M_SENDERS = {}


@contextmanager
def audit_actor(user):
    actor = None
    if user.is_authenticated and user.is_active and user.pk:
        actor = (user.pk, (user.get_full_name().strip() or user.get_username())[:150])
    token = ACTOR.set(actor)
    try:
        yield
    finally:
        ACTOR.reset(token)


def fields_for(model):
    _, safe, redacted = TRACKED[model._meta.label_lower]
    return (*safe, *redacted)


def snapshot(model, pk, using, *, lock=False):
    if pk is None:
        return None
    qs = model._base_manager.using(using).filter(pk=pk).order_by("pk")
    if lock:
        qs = qs.select_for_update(of=("self",))
    return qs.values(*fields_for(model)).first()


def json_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def write_entry(model, pk, action, before, after, using, *, relation=None):
    actor = ACTOR.get()
    if actor is None:
        return
    label = model._meta.label_lower
    _, safe, redacted = TRACKED[label]
    before = before or {}
    after = after or {}
    changes = []
    if relation:
        field, previous, current = relation
        if previous == current:
            return
        changes.append({"field": field, "before": previous, "after": current, "redacted": False})
    else:
        for field in (*safe, *redacted):
            old, new = before.get(field), after.get(field)
            if action == "update" and old == new:
                continue
            if action != "update" and old is None and new is None:
                continue
            if field in redacted:
                if old or new:
                    changes.append({"field": field, "redacted": True})
            else:
                changes.append({"field": field, "before": json_value(old), "after": json_value(new), "redacted": False})
    if action == "update" and not changes:
        return
    refs = {field: (after or before).get(field) for field in safe
            if field.endswith("_id") and (after or before).get(field) is not None}
    AuditEntry.objects.using(using).create(actor_id=actor[0], actor_name=actor[1],
        action=action, target_type=label, target_id=pk, references=refs, changes=changes)


def before_save(sender, instance, using, raw=False, **kwargs):
    if raw or ACTOR.get() is None:
        return
    # All web writes are transactional. Read the actual persisted values, not
    # merely the instance's possibly stale attributes or a submitted form.
    instance._louvor_audit_before = snapshot(sender, instance.pk, using,
        lock=transaction.get_connection(using).in_atomic_block)


def after_save(sender, instance, using, created, raw=False, **kwargs):
    if raw or ACTOR.get() is None:
        return
    previous = getattr(instance, "_louvor_audit_before", None)
    current = snapshot(sender, instance.pk, using)
    if current is not None and (created or previous is not None):
        write_entry(sender, instance.pk, "create" if created else "update", previous, current, using)


def before_delete(sender, instance, using, **kwargs):
    if ACTOR.get() is not None:
        instance._louvor_audit_deleted = snapshot(sender, instance.pk, using)


def after_delete(sender, instance, using, **kwargs):
    previous = getattr(instance, "_louvor_audit_deleted", None)
    if ACTOR.get() is not None and previous is not None:
        write_entry(sender, instance.pk, "delete", previous, None, using)


def relation_values(sender, source, target, owner_id, using):
    return list(sender._base_manager.using(using).filter(**{source: owner_id})
                .order_by(target).values_list(target, flat=True))


def relation_changed(sender, instance, action, reverse, pk_set, using, **kwargs):
    if ACTOR.get() is None:
        return
    model, field, source, target = M2M_SENDERS[sender]
    key = (sender, reverse)
    if action.startswith("pre_"):
        if reverse:
            owner_ids = (pk_set if pk_set is not None else
                sender._base_manager.using(using).filter(**{target: instance.pk}).values_list(source, flat=True))
        else:
            owner_ids = [instance.pk]
        cache = getattr(instance, "_louvor_audit_relations", {})
        cache[key] = {pk: relation_values(sender, source, target, pk, using) for pk in sorted(set(owner_ids))}
        instance._louvor_audit_relations = cache
    elif action.startswith("post_"):
        cache = getattr(instance, "_louvor_audit_relations", {})
        for pk, old in cache.pop(key, {}).items():
            current = snapshot(model, pk, using)
            if current is not None:
                new = relation_values(sender, source, target, pk, using)
                write_entry(model, pk, "update", current, current, using, relation=(field, old, new))


def connect_audit_signals():
    for label in TRACKED:
        model = apps.get_model(label)
        for signal, receiver in ((pre_save, before_save), (post_save, after_save),
                                 (pre_delete, before_delete), (post_delete, after_delete)):
            signal.connect(receiver, sender=model, weak=False, dispatch_uid=f"louvor.audit.{label}.{receiver.__name__}")
    for label, names in RELATIONS.items():
        model = apps.get_model(label)
        for name in names:
            field = model._meta.get_field(name)
            through = field.remote_field.through
            M2M_SENDERS[through] = (model, name, field.m2m_field_name() + "_id", field.m2m_reverse_field_name() + "_id")
            m2m_changed.connect(relation_changed, sender=through, weak=False,
                                dispatch_uid=f"louvor.audit.{label}.{name}")


@contextmanager
def audit_queryset_changes(queryset):
    """Cover selected bulk operations which bypass save signals, once per final state."""
    if ACTOR.get() is None:
        yield queryset
        return
    model, using = queryset.model, queryset.db
    with transaction.atomic(using=using):
        before = list(queryset.order_by("pk").select_for_update(of=("self",)).values("pk", *fields_for(model)))
        pks = [row["pk"] for row in before]
        locked = model._base_manager.using(using).filter(pk__in=pks)
        yield locked
        after = {row["pk"]: row for row in locked.values("pk", *fields_for(model))}
        for old in before:
            current = after.get(old["pk"])
            if current is not None:
                write_entry(model, old["pk"], "update", old, current, using)


def audited_update(queryset, **values):
    with audit_queryset_changes(queryset) as locked:
        return locked.update(**values)
