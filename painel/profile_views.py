"""Private ministry directory; personal skills do not grant team roles."""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Exists, OuterRef, Prefetch, Subquery, Value, CharField
from django.db.models.functions import Concat
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from equipe.models import Team, TeamMember
from equipe.permissions import teams_for
from usuarios.models import MemberProfile, MemberProfilePhoto
from .profile_forms import PersonalProfileForm, personal_skills
from .list_pagination import pagination_context


def directory_teams(actor):
    # Active memberships only; superusers retain the existing global scope.
    return Team.objects.filter(
        is_active=True, church__is_active=True,
        church_id__in=teams_for(actor).order_by().values("church_id"),
    )


def directory_memberships(actor):
    return TeamMember.objects.filter(
        team__in=directory_teams(actor), is_active=True, user__is_active=True,
    )


def directory_users(actor):
    return get_user_model().objects.filter(is_active=True).filter(
        Exists(directory_memberships(actor).filter(user_id=OuterRef("pk")))
    )


def with_public_profile(users, actor):
    return users.only("id", "first_name", "last_name").annotate(
        has_profile_photo=Exists(MemberProfilePhoto.objects.filter(user_id=OuterRef("pk"))),
        public_status=Subquery(MemberProfile.objects.filter(user_id=OuterRef("pk")).values("status")[:1]),
        directory_name=Concat("first_name", Value(" "), "last_name", output_field=CharField()),
    ).prefetch_related(
        Prefetch("team_memberships", queryset=directory_memberships(actor).select_related("team__church").order_by("team__church__name", "team__name", "pk"), to_attr="directory_memberships"),
        Prefetch("ministry_profile__skills", queryset=personal_skills(), to_attr="public_skills"),
    )


def own_profile_context(actor):
    skills = personal_skills().filter(personal_profiles__user=actor)
    return {
        "personal_status": MemberProfile.objects.filter(user=actor).values_list("status", flat=True).first() or "",
        "personal_instruments": skills.filter(category="INSTRUMENT"),
        "personal_voices": skills.filter(category="VOCAL"),
        "profile_has_photo": MemberProfilePhoto.objects.filter(user=actor).exists(),
        "profile_memberships": TeamMember.objects.filter(user=actor, is_active=True, team__is_active=True, team__church__is_active=True).select_related("team__church").order_by("team__church__name", "team__name"),
    }


def selected_pk(raw):
    # Avoid invalid or oversized IDs reaching integer database fields.
    if raw.isascii() and raw.isdecimal() and len(raw) <= 18:
        return int(raw)
    return None


@never_cache
@login_required
@require_safe
def member_directory(request):
    actor = request.user
    users = with_public_profile(directory_users(actor), actor)
    search = request.GET.get("q", "").strip()[:100]
    selected_team = request.GET.get("team", "")
    selected_skill = request.GET.get("skill", "")
    teams = directory_teams(actor).select_related("church").order_by("church__name", "name", "pk")
    skills = personal_skills()
    if search:
        users = users.filter(directory_name__icontains=search)
    if selected_team:
        users = users.filter(Exists(directory_memberships(actor).filter(user_id=OuterRef("pk"), team_id=selected_pk(selected_team))))
    if selected_skill:
        users = users.filter(Exists(MemberProfile.objects.filter(user_id=OuterRef("pk"), skills__in=skills.filter(pk=selected_pk(selected_skill)))))
    page = Paginator(users.order_by("first_name", "last_name", "pk"), 12).get_page(request.GET.get("page"))
    return render(request, "painel/member_directory.html", {
        "people": page.object_list, "search": search, "directory_teams": teams,
        "directory_skills": skills, "selected_team": selected_team, "selected_skill": selected_skill,
        **pagination_context(request, page),
    })


@never_cache
@login_required
@require_safe
def member_public_profile(request, pk):
    person = get_object_or_404(with_public_profile(directory_users(request.user), request.user), pk=pk)
    return render(request, "painel/member_public_profile.html", {"person": person})


@never_cache
@login_required
@require_safe
def member_profile_photo(request, pk):
    photos = MemberProfilePhoto.objects.filter(user__is_active=True)
    if pk != request.user.pk:
        photos = photos.filter(user_id__in=directory_users(request.user).order_by().values("pk"))
    photo = get_object_or_404(photos, user_id=pk)
    response = HttpResponse(bytes(photo.image), content_type="image/jpeg")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cross-Origin-Resource-Policy"] = "same-origin"
    return response


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def personal_profile_edit(request):
    actor = request.user
    has_photo = MemberProfilePhoto.objects.filter(user=actor).exists()
    form = PersonalProfileForm(request.POST if request.method == "POST" else None,
                               request.FILES if request.method == "POST" else None,
                               actor=actor, has_photo=has_photo)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            # Serialize changes to this account, including initial profile creation.
            get_user_model().objects.select_for_update().get(pk=actor.pk, is_active=True)
            profile, _ = MemberProfile.objects.get_or_create(user=actor)
            if "status" in request.POST:
                profile.status = form.cleaned_data["status"]
                profile.save(update_fields=["status"])
            profile.skills.set([*form.cleaned_data["instruments"], *form.cleaned_data["voices"]])
            if form.cleaned_data.get("remove_photo"):
                MemberProfilePhoto.objects.filter(user=actor).delete()
            elif form.cleaned_data.get("photo"):
                MemberProfilePhoto.objects.update_or_create(user=actor, defaults={"image": form.cleaned_data["photo"]})
        messages.success(request, "Seu perfil foi atualizado.")
        return redirect("painel:account")
    return render(request, "painel/personal_profile_edit.html", {"form": form, "profile_has_photo": has_photo})
