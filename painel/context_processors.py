from base64 import b64encode
from functools import lru_cache
from io import BytesIO

from PIL import Image
from django.conf import settings

from igrejas.models import ChurchLogo
from equipe.permissions import teams_for
from notificacoes.views import unread_total


@lru_cache(maxsize=64)
def shell_logo_data(church_id, updated_at):
    # The calling context processor checks current access on every page.
    # The version key makes replacements/removals immediately visible.
    raw = ChurchLogo.objects.filter(church_id=church_id, updated_at=updated_at).values_list("image", flat=True).first()
    if not raw:
        return ""
    try:
        with Image.open(BytesIO(bytes(raw)), formats=["PNG"]) as image:
            image.thumbnail((96, 96), Image.Resampling.LANCZOS)
            buffer = BytesIO()
            image.convert("RGBA").save(buffer, format="PNG", optimize=True)
        return "data:image/png;base64," + b64encode(buffer.getvalue()).decode("ascii")
    except (OSError, ValueError, Image.DecompressionBombError):
        return ""


def louvor_shell(request):
    """Branding is unambiguous only for users with one accessible church."""
    if not request.user.is_authenticated or not request.user.is_active:
        return {}
    churches = list(teams_for(request.user).order_by().values_list(
        "church_id", "church__name", "church__branding_logo__updated_at"
    ).distinct()[:2])
    unread_count = getattr(request, "_louvor_unread_count", None)
    if unread_count is None:
        unread_count = unread_total(request.user)
    can_manage = getattr(request, "_louvor_can_manage", None)
    if can_manage is None:
        can_manage = request.user.is_superuser or teams_for(request.user, leaders_only=True).exists()
    context = {
        "louvor_unread_count": unread_count,
        "louvor_can_manage": can_manage,
        "louvor_has_active_team": bool(churches),
        "louvor_musician_mode_enabled": settings.LOUVOR_MUSICIAN_MODE_ENABLED,
    }
    if context["louvor_can_manage"] and getattr(getattr(request, "resolver_match", None), "url_name", "") in ("agenda_list", "monthly_roster", "calendar_view"):
        from .rotation_views import rotation_churches
        context["louvor_can_rotate"] = request.user.is_superuser or rotation_churches(request.user).exists()
    if len(churches) == 1:
        pk, name, updated_at = churches[0]
        context["louvor_church_name"] = name
        if updated_at is not None:
            context["louvor_church_logo_id"] = pk
            context["louvor_church_logo_data"] = shell_logo_data(pk, updated_at)
    return context
