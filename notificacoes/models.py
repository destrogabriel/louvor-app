from django.conf import settings
from django.db import models


class AssignmentNoticeRead(models.Model):
    """Read receipt for an upcoming assignment. Its owner is the assignee."""

    assignment = models.OneToOneField(
        "escalas.EventAssignment",
        on_delete=models.CASCADE,
        related_name="notice_read",
        verbose_name="Escalação",
    )
    read_at = models.DateTimeField("Lida em", auto_now_add=True)

    class Meta:
        verbose_name = "Leitura de aviso de escala"
        verbose_name_plural = "Leituras de avisos de escala"

    def __str__(self):
        return f"Escalação {self.assignment_id} - lida"


class EventUpdateNotice(models.Model):
    class Kind(models.TextChoices):
        EVENT = "EVENT", "Programação alterada"
        REPERTOIRE = "REPERTOIRE", "Repertório atualizado"
        DECLINED = "DECLINED", "Escala recusada"
        REMOVED = "REMOVED", "Escala alterada"
        SUBSTITUTION = "SUBSTITUTION", "Substituição de escala"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="event_update_notices",
    )
    event = models.ForeignKey(
        "escalas.Event", on_delete=models.CASCADE,
        related_name="update_notices",
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    message = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["recipient", "read_at", "-created_at"], name="notice_recipient_read_idx")]
        verbose_name = "Aviso de atualização"
        verbose_name_plural = "Avisos de atualização"


class PushSubscription(models.Model):
    """Private device subscription; never display endpoint or keys in the UI."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="louvor_push_subscriptions")
    endpoint_hash = models.CharField(max_length=64, unique=True)
    endpoint = models.URLField(max_length=2048)
    p256dh = models.CharField(max_length=100)
    auth = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)
    next_attempt_at = models.DateTimeField(null=True, blank=True)


class PushDelivery(models.Model):
    subscription = models.ForeignKey(PushSubscription, on_delete=models.CASCADE,
                                     related_name="deliveries")
    notice_key = models.CharField(max_length=128)
    delivered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["subscription", "notice_key"],
                                               name="unique_push_delivery")]


class PushCronState(models.Model):
    """Single scheduler lease and durable round-robin cursor; no personal data."""
    id = models.PositiveSmallIntegerField(primary_key=True, serialize=False)
    lease_until = models.DateTimeField(null=True, blank=True)
    last_device_id = models.PositiveBigIntegerField(default=0)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_run_summary = models.JSONField(default=dict, blank=True)


class Announcement(models.Model):
    """Published bulletin. Content and audience are immutable in the app UI."""
    church = models.ForeignKey("igrejas.Church", on_delete=models.PROTECT,
                               related_name="announcements")
    team = models.ForeignKey("equipe.Team", on_delete=models.PROTECT,
                             related_name="announcements", null=True, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                               related_name="authored_announcements", null=True, blank=True)
    title = models.CharField("Título", max_length=120)
    body = models.TextField("Comunicado", max_length=4000)
    pinned = models.BooleanField("Fixado", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-pinned", "-created_at", "-pk"]
        indexes = [models.Index(fields=["church", "archived_at", "-created_at"],
                                name="announcement_scope_idx")]
        verbose_name = "Comunicado"
        verbose_name_plural = "Comunicados"

    def clean(self):
        from django.core.exceptions import ValidationError
        super().clean()
        if self.team_id and self.church_id and self.team.church_id != self.church_id:
            raise ValidationError({"team": "A equipe deve pertencer à igreja do comunicado."})

    def __str__(self):
        return self.title


class AnnouncementRead(models.Model):
    """One explicit reading confirmation per person, not per membership/device."""
    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE,
                                     related_name="read_receipts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="announcement_reads")
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["announcement", "user"],
                                               name="unique_announcement_read")]
        verbose_name = "Leitura de comunicado"
        verbose_name_plural = "Leituras de comunicados"


class ReminderPreference(models.Model):
    """Account-wide opt-outs for optional reminders; new notices stay enabled."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="reminder_preference")
    upcoming = models.BooleanField(default=True)
    confirmations = models.BooleanField(default=True)
    substitutions = models.BooleanField(default=True)
    pinned_announcements = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Preferência de lembretes"
        verbose_name_plural = "Preferências de lembretes"
