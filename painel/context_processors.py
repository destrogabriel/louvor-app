from equipe.permissions import teams_for
from notificacoes.views import unread_total


def louvor_shell(request):
    """Branding is unambiguous only for users with one accessible church."""
    if not request.user.is_authenticated or not request.user.is_active:
        return {}
    churches = list(teams_for(request.user).order_by().values_list(
        "church_id", "church__name", "church__branding_logo__updated_at"
    ).distinct()[:2])
    context = {"louvor_unread_count": unread_total(request.user)}
    if len(churches) == 1:
        pk, name, updated_at = churches[0]
        context["louvor_church_name"] = name
        if updated_at is not None:
            context["louvor_church_logo_id"] = pk
    return context
