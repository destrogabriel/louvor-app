import logging

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import transaction, IntegrityError
from django.db.models import Value
from django.db.models.functions import Lower
from django.shortcuts import render, redirect, get_object_or_404
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import (
    require_POST,
    require_safe,
    require_http_methods,
)
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from equipe.models import Team, TeamMember
from equipe.permissions import teams_for, can_manage_team
from escalas.team_roles import invitation_roles
from usuarios.models import MemberContact, TeamInvitation

from .invitation_forms import (
    InvitationForm,
    InvitationRegisterForm,
)

logger = logging.getLogger(__name__)

@never_cache
@login_required
@require_http_methods(["GET", "POST", "HEAD"])
def invitation_list(request):

    teams = teams_for(
        request.user,
        leaders_only=True
    )

    if not teams.exists():
        raise PermissionDenied

    form = InvitationForm(
        request.POST if request.method == "POST" else None,
        teams=teams
    )

    if request.method == "POST" and form.is_valid():

        invitation = None

        with transaction.atomic():

            team = get_object_or_404(
                Team.objects.select_for_update(),
                pk=form.cleaned_data["team"].pk,
                pk__in=teams.values("pk")
            )

            email = form.cleaned_data["email"].strip()

            pending = TeamInvitation.objects.filter(
                team=team,
                email__iexact=email,
                accepted_at__isnull=True,
                revoked_at__isnull=True,
                expires_at__gt=timezone.now()
            ).exists()

            if pending:

                form.add_error(
                    "email",
                    "Já existe um convite pendente "
                    "para este e-mail nesta equipe."
                )

            elif not {str(fn.pk) for fn in form.cleaned_data["functions"]}.issubset(
                {pk for pk, _ in invitation_roles([team])[str(team.pk)]}
            ):
                form.add_error("functions", "As funções da equipe mudaram. Revise o convite.")
            else:

                allow_reactivation = TeamMember.objects.filter(
                    team=team, user__email__iexact=email,
                    user__is_active=True, is_active=False,
                    access_level=TeamMember.AccessLevel.MEMBER,
                    user__is_staff=False, user__is_superuser=False,
                ).exists()
                invitation, token = TeamInvitation.issue(
                    team=team,
                    email=email,
                    invited_by=request.user,
                    allow_reactivation=allow_reactivation,
                )
                invitation.functions.set(form.cleaned_data["functions"])

        if invitation is not None:

            link = request.build_absolute_uri(
                reverse(
                    "painel:invitation_accept",
                    kwargs={"token": token}
                )
            )

            body = (
                "Olá!\n\n"
                f"Você foi convidado para integrar a equipe "
                f"{team.name}, da igreja {team.church.name}, no Louvor APP.\n\n"
                f"Acesse o link abaixo:\n\n"
                f"{link}\n\n"
                "Este convite é individual e possui "
                "validade de sete dias.\n\n"
                "Não compartilhe este link.\n\n"
                "Equipe Louvor App"
            )

            try:

                sent = send_mail(
                    "Você foi convidado para o Louvor App!",
                    body,
                    None,
                    [email],
                    fail_silently=False,
                    html_message=render_to_string(
                        "painel/emails/invitation.html",
                        {"invitation": invitation, "link": link, "confirmation": False},
                    ),
                )

                if sent != 1:
                    raise RuntimeError("Falha no envio")

            except Exception:

                # Do not log the message, token, recipient or API credentials.
                logger.warning("Invitation email send failed: id=%s", invitation.pk)
                invitation.revoked_at = timezone.now()

                invitation.save(
                    update_fields=["revoked_at"]
                )

                messages.error(
                    request,
                    "Não foi possível enviar o convite. "
                    "Verifique o serviço de e-mail."
                )

            else:

                messages.success(
                    request,
                    "Convite enviado com sucesso!"
                )

            return redirect("painel:invitation_list")

    show_history = request.GET.get("historico") == "1"

    invitations = TeamInvitation.objects.filter(
        team__in=teams
    ).select_related("team").prefetch_related("functions")

    pending_filters = {
        "accepted_at__isnull": True,
        "revoked_at__isnull": True,
        "expires_at__gt": timezone.now(),
    }

    if show_history:
        invitations = invitations.exclude(**pending_filters)
    else:
        invitations = invitations.filter(**pending_filters)

    return render(request, "painel/invitations.html", {
        "form": form,
        "invitations": invitations,
        "show_history": show_history,
    })


@login_required
@require_POST
def invitation_revoke(request, pk):

    invitation = get_object_or_404(
        TeamInvitation,
        pk=pk,
        team__in=teams_for(
            request.user,
            leaders_only=True
        )
    )

    from .audit import audited_update

    updated = audited_update(TeamInvitation.objects.filter(
        pk=invitation.pk,
        accepted_at__isnull=True,
        revoked_at__isnull=True,
        expires_at__gt=timezone.now()
    ), revoked_at=timezone.now())

    if updated:
        messages.success(
            request,
            "Convite cancelado com sucesso."
        )
    else:
        messages.error(
            request,
            "Este convite não pode ser cancelado."
        )

    return redirect("painel:invitation_list")



def users_by_email(email):

    return get_user_model().objects.alias(
        email_lower=Lower("email")
    ).filter(
        email_lower=Lower(Value(email))
    )


def pending_invitation(token_hash, lock=False):

    if not token_hash:
        return None

    invitations = TeamInvitation.objects.filter(
        token_hash=token_hash,
        accepted_at__isnull=True,
        revoked_at__isnull=True,
        expires_at__gt=timezone.now(),
        team__is_active=True,
        team__church__is_active=True
    ).select_related("team", "invited_by")

    if lock:
        invitations = invitations.select_for_update(
            of=("self",)
        )

    invitation = invitations.first()

    if invitation and can_manage_team(
        invitation.invited_by,
        invitation.team
    ):
        return invitation

    return None


def invitation_response(request, context):

    response = render(
        request,
        "painel/invitation_accept.html",
        context
    )

    # Send only the origin, never the invitation URL or token. A no-referrer
    # policy on a form document can produce Origin: null on a native POST.
    response["Referrer-Policy"] = "strict-origin"

    return response


@never_cache
@require_safe
def invitation_accept(request, token):

    request.session.pop("invitation_hash", None)
    request.session.pop("invitation_completed", None)

    if len(token) == 43:

        request.session["invitation_hash"] = (
            TeamInvitation.hash_token(token)
        )

    response = redirect("painel:invitation_register")
    response["Referrer-Policy"] = "no-referrer"

    return response


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def invitation_register(request):

    if request.method == "GET" and request.session.pop(
        "invitation_completed", False
    ):
        return invitation_response(request, {
            "completed": True
        })

    token_hash = request.session.get("invitation_hash")

    invitation = pending_invitation(token_hash)

    if not invitation:
        return invitation_response(request, {
            "valid": False
        })

    existing_users = users_by_email(invitation.email)

    authenticated = request.user.is_authenticated

    matching = authenticated and existing_users.filter(
        pk=request.user.pk,
        is_active=True
    ).exists()

    needs_login = (
        not authenticated and existing_users.exists()
    )

    wrong_account = authenticated and not matching

    form = None
    error = ""

    if not authenticated and not needs_login:

        form = InvitationRegisterForm(
            request.POST if request.method == "POST" else None,
            email=invitation.email
        )

    if request.method == "POST" and (
        matching or (form is not None and form.is_valid())
    ):

        try:

            with transaction.atomic():

                # Serialize acceptance with issuance and membership removal.
                # Recheck the invitation after taking the team lock.
                get_object_or_404(
                    Team.objects.select_for_update(of=("self",)),
                    pk=invitation.team_id,
                )
                locked = pending_invitation(
                    token_hash,
                    lock=True
                )

                if not locked:
                    raise ValidationError(
                        "Convite indisponível."
                    )

                if authenticated:

                    user = users_by_email(
                        locked.email
                    ).select_for_update().filter(
                        pk=request.user.pk,
                        is_active=True
                    ).first()

                    if not user:
                        raise ValidationError(
                            "Conta incompatível com o convite."
                        )

                else:

                    if users_by_email(locked.email).exists():
                        raise ValidationError(
                            "Já existe uma conta para este e-mail."
                        )

                    user = form.save(commit=False)
                    user.email = locked.email
                    user.save()
                    MemberContact.objects.create(
                        user=user, whatsapp_number=form.cleaned_data["whatsapp"],
                    )

                member, created = TeamMember.objects.get_or_create(
                    team=locked.team,
                    user=user,
                    defaults={
                        "access_level":
                            TeamMember.AccessLevel.MEMBER
                    }
                )

                # A fresh, valid invitation may restore an ordinary membership.
                # It must never restore inactive leadership or a disabled account.
                member = TeamMember.objects.select_for_update(of=("self",)).get(pk=member.pk)
                reactivating = not member.is_active
                if reactivating:
                    if (not locked.allow_reactivation
                        or member.access_level != TeamMember.AccessLevel.MEMBER
                        or user.is_staff or user.is_superuser):
                        raise ValidationError(
                            "Vínculo inativo. Solicite um novo convite de reativação à liderança autorizada."
                        )
                    from .member_transfer_views import has_open_assignments
                    if has_open_assignments(member):
                        raise ValidationError(
                            "Existem escalações em aberto. Procure seu líder antes de reativar o vínculo."
                        )
                    member.is_active = True
                    member.removed_at = None
                    member.save(update_fields=["is_active", "removed_at"])
                if created or reactivating:
                    # Revalidate after the delay between sending and accepting.
                    # Never replace the functions of an already active member.
                    allowed = invitation_roles([locked.team])[str(locked.team_id)]
                    member.functions.set(locked.functions.filter(
                        is_active=True, pk__in=[pk for pk, _ in allowed],
                    ))

                user.verified_email = user.email

                user.save(
                    update_fields=["verified_email"]
                )

                locked.accepted_at = timezone.now()
                locked.accepted_by = user

                locked.save(
                    update_fields=[
                        "accepted_at",
                        "accepted_by"
                    ]
                )

        except ValidationError as exc:

            error = " ".join(exc.messages)

        except IntegrityError:

            error = (
                "Não foi possível concluir o cadastro. "
                "Verifique o usuário escolhido ou tente novamente."
            )

        else:

            request.session.pop("invitation_hash", None)
            request.session["invitation_completed"] = True

            return redirect("painel:invitation_register")

    return invitation_response(request, {
        "valid": True,
        "invitation": invitation,
        "form": form,
        "matching": matching,
        "needs_login": needs_login,
        "wrong_account": wrong_account,
        "error": error,
    })
