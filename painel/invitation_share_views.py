import logging
from datetime import timedelta
from urllib.parse import quote

from django import forms
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac, constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from equipe.permissions import teams_for
from usuarios.models import TeamInvitation
from .invitation_views import pending_invitation


logger = logging.getLogger(__name__)
SHARE_SALT = "louvor.invitation.share.v1"
EMAIL_SALT = "louvor.invitation.email-proof.v1"
SHARE_MAX_AGE = 7 * 24 * 60 * 60
EMAIL_MAX_AGE = 60 * 60
SEND_LIMIT = 3
SEND_INTERVAL = timedelta(minutes=5)


class InvitationEmailForm(forms.Form):
    email = forms.EmailField(label="Seu e-mail", max_length=254)


def _fingerprint(invitation):
    # Bind the signed reference to the original recipient and invitation.
    value = f"{invitation.pk}:{invitation.email}:{invitation.token_hash}"
    return salted_hmac(
        "louvor.invitation.fingerprint.v1", value, algorithm="sha256"
    ).hexdigest()


def _sign(invitation, salt):
    return signing.dumps([invitation.pk, _fingerprint(invitation)], salt=salt)


def _resolve(code, salt, max_age, lock=False):
    if not code or len(code) > 512:
        return None
    try:
        payload = signing.loads(code, salt=salt, max_age=max_age)
    except signing.BadSignature:
        return None
    if (
        not isinstance(payload, list)
        or len(payload) != 2
        or type(payload[0]) is not int
        or not isinstance(payload[1], str)
    ):
        return None
    pk, fingerprint = payload
    token_hash = TeamInvitation.objects.filter(pk=pk).values_list(
        "token_hash", flat=True
    ).first()
    invitation = pending_invitation(token_hash, lock=lock)
    if invitation and constant_time_compare(_fingerprint(invitation), fingerprint):
        return invitation
    return None


def _response(request, **context):
    template = (
        "painel/invitation_share.html"
        if context.get("stage") == "share" or context.get("manager")
        else "painel/invitation_share_public.html"
    )
    response = render(request, template, context)
    # Keep the signed code out of Referer while allowing same-origin POSTs.
    response["Referrer-Policy"] = "strict-origin"
    return response


@never_cache
@login_required
@require_safe
def invitation_share(request, pk):
    invitation = get_object_or_404(
        TeamInvitation,
        pk=pk,
        team__in=teams_for(request.user, leaders_only=True),
    )
    invitation = pending_invitation(invitation.token_hash)
    if not invitation:
        return _response(request, stage="unavailable", manager=True)

    link = request.build_absolute_uri(reverse(
        "painel:invitation_share_request",
        kwargs={"code": _sign(invitation, SHARE_SALT)},
    ))
    message = (
        f"Olá! Você foi convidado para a equipe {invitation.team.name} "
        "no Louvor App.\n\n"
        f"Abra o link e confirme seu e-mail para realizar o cadastro:\n{link}"
    )
    whatsapp_url = "https://wa.me/?text=" + quote(message, safe="")
    return _response(
        request, stage="share", invitation=invitation,
        share_url=link, whatsapp_url=whatsapp_url,
    )


@never_cache
@require_http_methods(["GET", "POST"])
def invitation_share_request(request, code):
    if request.method == "GET":
        if not _resolve(code, SHARE_SALT, SHARE_MAX_AGE):
            return _response(request, stage="unavailable")
        return _response(request, stage="request", form=InvitationEmailForm())

    form = InvitationEmailForm(request.POST)
    if not form.is_valid():
        return _response(request, stage="request", form=form)

    email = form.cleaned_data["email"].strip()
    proof = None
    recipient = None
    invitation_id = None

    # Reserve a send under a row lock before contacting the mail API.
    with transaction.atomic():
        invitation = _resolve(code, SHARE_SALT, SHARE_MAX_AGE, lock=True)
        if invitation and email.casefold() == invitation.email.strip().casefold():
            now = timezone.now()
            last = invitation.share_last_sent_at
            if (
                invitation.share_send_count < SEND_LIMIT
                and (last is None or now - last >= SEND_INTERVAL)
            ):
                invitation.share_send_count += 1
                invitation.share_last_sent_at = now
                invitation.save(update_fields=["share_send_count", "share_last_sent_at"])
                proof = _sign(invitation, EMAIL_SALT)
                recipient = invitation.email
                invitation_id = invitation.pk

    if proof:
        link = request.build_absolute_uri(reverse(
            "painel:invitation_share_confirm", kwargs={"code": proof},
        ))
        try:
            sent = send_mail(
                "Louvor App - Confirme seu convite",
                "Olá!\n\nConfirme seu e-mail e continue o cadastro no Louvor App:\n\n"
                f"{link}\n\nO link de confirmação é válido por uma hora "
                "e depende da validade do convite original.\n\n"
                "Se não solicitou esta mensagem, ignore-a. Não compartilhe este link.\n\n"
                "Equipe Louvor App",
                None,
                [recipient],
                fail_silently=False,
                html_message=render_to_string(
                    "painel/emails/invitation.html",
                    {"invitation": invitation, "link": link, "confirmation": True},
                ),
            )
            if sent != 1:
                logger.warning("Invitation confirmation not accepted: id=%s", invitation_id)
        except Exception:
            # Never include the credential or email body in application logs.
            logger.warning("Invitation confirmation send failed: id=%s", invitation_id)

    # Same response even for a wrong email, expired link or exhausted limit.
    return _response(request, stage="sent")


@never_cache
@require_safe
def invitation_share_confirm(request, code):
    request.session.pop("invitation_hash", None)
    request.session.pop("invitation_completed", None)
    invitation = _resolve(code, EMAIL_SALT, EMAIL_MAX_AGE)
    if not invitation:
        return _response(request, stage="unavailable")
    # Only the proof sent to the registered recipient unlocks registration.
    request.session["invitation_hash"] = invitation.token_hash
    response = redirect("painel:invitation_register")
    response["Referrer-Policy"] = "no-referrer"
    return response
