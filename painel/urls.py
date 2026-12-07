from django.urls import path
from django.contrib.auth import views as auth_views
from . import views
from . import agenda_views
from . import member_views
from . import music_views
from . import account_views

app_name = "painel"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),

    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="painel/login.html"
        ),
        name="login"
    ),

    path(
        "logout/",
        auth_views.LogoutView.as_view(),
        name="logout"
    ),

    path(
        "equipes/",
        views.team_list,
        name="team_list"
    ),

    path(
        "equipes/nova/",
        views.team_form,
        name="team_create"
    ),

    path(
        "equipes/<int:pk>/editar/",
        views.team_form,
        name="team_edit"
    ),
    path(
    "agenda/",
    agenda_views.agenda_list,
    name="agenda_list"
),

    path(
        "agenda/novo/",
        agenda_views.event_form,
        name="event_create"
    ),

    path(
        "agenda/<int:pk>/",
        agenda_views.event_detail,
        name="event_detail"
    ),

    path(
        "agenda/<int:pk>/editar/",
        agenda_views.event_form,
        name="event_edit"
    ),

    path(
        "escalas/<int:pk>/remover/",
        agenda_views.assignment_remove,
        name="assignment_remove"
    ),

        path(
        "minhas-escalas/",
        agenda_views.my_assignments,
        name="my_assignments"
    ),

    path(
        "escalas/<int:pk>/responder/",
        agenda_views.assignment_response,
        name="assignment_response"
    ),

    path(
        "integrantes/",
        member_views.member_list,
        name="member_list"
    ),

    path(
        "equipes/<int:team_id>/integrantes/novo/",
        member_views.member_form,
        name="member_create"
    ),

    path(
        "integrantes/<int:pk>/editar/",
        member_views.member_form,
        name="member_edit"
    ),

    path(
        "musicas/",
        music_views.song_list,
        name="song_list"
    ),

    path(
        "equipes/<int:team_id>/musicas/nova/",
        music_views.song_form,
        name="song_create"
    ),

    path(
        "musicas/<int:pk>/editar/",
        music_views.song_form,
        name="song_edit"
    ),

    path(
        "minha-conta/",
        account_views.account,
        name="account"
    ),

    path(
        "minha-conta/senha/",
        account_views.password_change,
        name="password_change"
    ),

]

