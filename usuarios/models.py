from django.db import models
from django.contrib.auth.models import AbstractUser, UserManager
from django.db.models.functions import Lower
import secrets
import hashlib

from datetime import timedelta
from django.conf import settings
from django.utils import timezone


class CaseInsensitiveUserManager(UserManager):

    def username_queryset(self, username):
        return self.get_queryset().alias(
            username_lower=Lower("username")
        ).filter(
            username_lower=Lower(models.Value(username))
        )

    def get_by_natural_key(self, username):
        return self.username_queryset(username).get()

    async def aget_by_natural_key(self, username):
        return await self.username_queryset(username).aget()


class User(AbstractUser):

    objects = CaseInsensitiveUserManager()

    verified_email = models.EmailField(
        blank=True,
        default="",
        editable=False
    )

    class Meta(AbstractUser.Meta):

        constraints = [
            models.UniqueConstraint(
                Lower("username"),
                name="unique_username_case_insensitive",
                violation_error_message=(
                    "Este nome de usuário já está em uso."
                )
            ),

            models.UniqueConstraint(
                Lower("email"),
                condition=~models.Q(email=""),
                name="unique_email_case_insensitive",
                violation_error_message=(
                    "Este e-mail já está cadastrado."
                )
            )
        ]

class PasswordResetLimit(models.Model):

    hour = models.PositiveBigIntegerField(
        db_index=True
    )

    scope = models.CharField(max_length=64)

    attempts = models.PositiveSmallIntegerField(
        default=0
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["hour", "scope"],
                name="unique_password_reset_limit"
            )
        ]

class TeamInvitation(models.Model):

    team = models.ForeignKey(
        "equipe.Team",
        on_delete=models.PROTECT,
        related_name="invitations",
        verbose_name="Equipe"
    )

    email = models.EmailField("E-mail")

    functions = models.ManyToManyField(
        "equipe.MinistryFunction",
        blank=True,
        verbose_name="Funções"
    )

    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sent_invitations"
    )

    token_hash = models.CharField(
        max_length=64,
        unique=True,
        editable=False
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    expires_at = models.DateTimeField()

    accepted_at = models.DateTimeField(
        null=True,
        blank=True
    )

    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="accepted_invitations",
        null=True,
        blank=True
    )

    revoked_at = models.DateTimeField(
        null=True,
        blank=True
    )
    allow_reactivation = models.BooleanField(default=False, editable=False)

    share_send_count = models.PositiveSmallIntegerField(
        default=0
    )

    share_last_sent_at = models.DateTimeField(
        null=True,
        blank=True
    )

    class Meta:
        verbose_name = "Convite"
        verbose_name_plural = "Convites"
        ordering = ["-created_at"]

    @staticmethod
    def hash_token(token):
        return hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest()

    @classmethod
    def issue(cls, team, email, invited_by, *, allow_reactivation=False):

        token = secrets.token_urlsafe(32)

        invitation = cls.objects.create(
            team=team,
            email=email.strip(),
            invited_by=invited_by,
            allow_reactivation=allow_reactivation,
            token_hash=cls.hash_token(token),
            expires_at=timezone.now() + timedelta(days=7)
        )

        return invitation, token

    @property
    def status(self):

        if self.accepted_at:
            return "Aceito"

        if self.revoked_at:
            return "Cancelado"

        if self.expires_at <= timezone.now():
            return "Expirado"

        return "Pendente"

    @property
    def is_pending(self):
        return self.status == "Pendente"

    def __str__(self):
        return f"{self.email} - {self.team}"        

class MemberProfile(models.Model):
    """Self-declared skills are informational, never scheduling permissions."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="ministry_profile",
    )
    skills = models.ManyToManyField(
        "equipe.MinistryFunction", blank=True, related_name="personal_profiles",
        verbose_name="Habilidades pessoais",
    )
    status = models.CharField("Status", max_length=150, blank=True, default="")


class MemberProfilePhoto(models.Model):
    """A small sanitized JPEG, served only through an authorized view."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="ministry_photo",
    )
    image = models.BinaryField(editable=False)
    updated_at = models.DateTimeField(auto_now=True)


class MemberContact(models.Model):
    """Private, optional contact information supplied by the account owner."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="private_contact",
    )
    whatsapp_number = models.CharField("WhatsApp", max_length=13)
