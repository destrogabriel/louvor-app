from django.urls import path
from django.contrib.auth import views as auth_views
from . import views, audit_views, rotation_views, regular_program_views
from . import guest_teams
from . import agenda_views, event_coordination, event_reuse, report_views, smart_roster_views, monthly_roster_views
from . import member_views
from . import music_views
from . import account_views
from . import profile_views
from . import invitation_views
from . import calendar_views
from . import availability_views
from . import repertoire_views
from . import catalog_views
from . import branding_views
from . import publication_views
from . import pwa_views
from . import member_transfer_views
from . import member_lifecycle_views
from . import event_lifecycle_views
from . import recurring_views, substitution_views, announcement_views
from notificacoes import views as notification_views
from notificacoes import push_views, push_cron, preference_views
from django.conf import settings
from django.urls import reverse_lazy
from . import invitation_share_views

app_name = "painel"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("administracao/auditoria/", audit_views.audit_history, name="audit_history"),
    path("administracao/diagnostico-notificacoes/", preference_views.notification_diagnostics, name="notification_diagnostics"),
    path("mural/", announcement_views.announcement_list, name="announcement_list"),
    path("mural/novo/", announcement_views.announcement_create, name="announcement_create"),
    path("mural/<int:pk>/", announcement_views.announcement_detail, name="announcement_detail"),
    path("mural/<int:pk>/ler/", announcement_views.announcement_read, name="announcement_read"),
    path("mural/<int:pk>/gerenciar/", announcement_views.announcement_manage, name="announcement_manage"),
    path("escalas/<int:pk>/preencher/", substitution_views.fill_vacancy, name="fill_vacancy"),
    path("substituicoes/", substitution_views.substitution_list, name="substitution_list"),
    path("gestao/substituicoes/", substitution_views.substitution_list, {"management": True}, name="substitution_manage"),
    path("escalas/<int:pk>/substituir/", substitution_views.substitution_create, name="substitution_create"),
    path("substituicoes/<int:pk>/analisar/", substitution_views.substitution_review, name="substitution_review"),
    path("substituicoes/<int:pk>/cancelar/", substitution_views.substitution_cancel, name="substitution_cancel"),
    path("administracao/regras-escala/", rotation_views.rotation_settings, name="rotation_settings"),
    path("agenda/programacao-regular/", regular_program_views.regular_program, name="regular_program"),
    path("agenda/padroes-recorrentes/", regular_program_views.recurring_settings, name="recurring_settings"),
    path("administracao/limpar-eventos-teste/", regular_program_views.cleanup_test_events, name="cleanup_test_events"),
    path("agenda/rodizio-mensal/", rotation_views.rotation_month, name="rotation_month"),
    path("agenda/escala-mensal/", monthly_roster_views.monthly_roster, name="monthly_roster"),
    path("agenda/<int:pk>/sugerir/<int:team_id>/", smart_roster_views.smart_roster, name="smart_roster"),
    path("relatorios/", report_views.ministry_reports, name="ministry_reports"),

    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="painel/login.html",
            extra_context={
                "password_reset_enabled":
                    settings.PASSWORD_RESET_ENABLED
            }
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

    path("agenda/<int:pk>/equipe/<int:team_id>/convidada/",
         guest_teams.event_guest_team, name="event_guest_team"),

    path(
        "agenda/<int:pk>/reaproveitar/<str:mode>/",
        event_reuse.event_reuse,
        name="event_reuse"
    ),

    path(
        "agenda/<int:pk>/compartilhar/",
        event_coordination.event_share,
        name="event_share"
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

    path("minha-conta/perfil/", profile_views.personal_profile_edit, name="personal_profile_edit"),
    path("ministerio/integrantes/", profile_views.member_directory, name="member_directory"),
    path("ministerio/integrantes/<int:pk>/", profile_views.member_public_profile, name="member_public_profile"),
    path("ministerio/integrantes/<int:pk>/foto/", profile_views.member_profile_photo, name="member_profile_photo"),

    path(
        "minha-conta/senha/",
        account_views.password_change,
        name="password_change"
    ),

    path(
        "minha-disponibilidade/",
        availability_views.availability_list,
        name="availability_list"
    ),

    path(
        "minha-disponibilidade/<int:pk>/remover/",
        availability_views.availability_remove,
        name="availability_remove"
    ),

    path("agenda/<int:event_pk>/modo-musico/", repertoire_views.musician_mode, name="musician_mode"),
    path("agenda/<int:event_pk>/modo-musico/offline/", repertoire_views.musician_offline, name="musician_offline"),

    path(
        "agenda/<int:event_pk>/repertorio/",
        repertoire_views.repertoire,
        name="repertoire"
    ),

    path(
        "agenda/<int:event_pk>/repertorio/<int:pk>/editar/",
        repertoire_views.repertoire_edit,
        name="repertoire_edit"
    ),

    path(
        "agenda/<int:event_pk>/repertorio/<int:pk>/mover/",
        repertoire_views.repertoire_move,
        name="repertoire_move"
    ),

    path(
        "agenda/<int:event_pk>/repertorio/<int:pk>/remover/",
        repertoire_views.repertoire_remove,
        name="repertoire_remove"
    ),

    path(
        "igrejas/",
        catalog_views.church_list,
        name="church_list"
    ),

    path(
        "igrejas/nova/",
        catalog_views.church_form,
        name="church_create"
    ),

    path(
        "igrejas/<int:pk>/editar/",
        catalog_views.church_form,
        name="church_edit"
    ),

    path(
        "funcoes/",
        catalog_views.function_list,
        name="function_list"
    ),

    path(
        "funcoes/nova/",
        catalog_views.function_form,
        name="function_create"
    ),

    path(
        "funcoes/<int:pk>/editar/",
        catalog_views.function_form,
        name="function_edit"
    ),
    path(
        "agenda/calendario/",
        calendar_views.calendar_view,
        name="calendar_view"
    ),
    path(
        "notificacoes/",
        notification_views.notification_list,
        name="notification_list"
    ),

    path("notificacoes/preferencias/", preference_views.reminder_preferences, name="reminder_preferences"),
    path("notificacoes/push/", push_views.push_device, name="push_device"),
    path("interno/push/disparar/", push_cron.push_cron, name="push_cron"),
    path(
        "notificacoes/<int:pk>/ler/",
        notification_views.notification_read,
        name="notification_read"
    ),
    path(
        "agenda/<int:pk>/publicar/",
        publication_views.event_publish,
        name="event_publish"
    ),
    path(
    "igrejas/<int:pk>/logo/",
        branding_views.church_logo_manage,
        name="church_logo_manage"
    ),

    path(
        "igrejas/<int:pk>/logo/imagem/",
        branding_views.church_logo_image,
        name="church_logo_image"
    ),

    path(
        "notificacoes/alteracoes/<int:pk>/ler/",
        notification_views.update_notice_read,
        name="update_notice_read"
    ),
    path(
        "manifest.webmanifest",
        pwa_views.pwa_manifest,
        name="pwa_manifest"
    ),

    path(
        "service-worker.js",
        pwa_views.pwa_service_worker,
        name="pwa_service_worker"
    ),
    path(
        "integrantes/usuario/<int:pk>/rodizio/<int:rotation_id>/",
        member_transfer_views.set_leader_base,
        name="set_leader_base"
    ),
    path(
        "integrantes/usuario/<int:pk>/gerenciar/",
        member_transfer_views.member_manage,
        name="member_manage"
    ),

    path(
        "integrantes/<int:pk>/excluir/",
        member_lifecycle_views.member_remove,
        name="member_remove"
    ),
    path(
        "integrantes/<int:pk>/transferir/",
        member_transfer_views.member_change_team,
        {"operation": "transfer"},
        name="member_transfer"
    ),

    path(
        "integrantes/<int:pk>/vincular/",
        member_transfer_views.member_change_team,
        {"operation": "link"},
        name="member_link"
    ),
    path(
        "agenda/recorrentes/novo/",
        recurring_views.recurring_event_create,
        name="recurring_event_create"
    ),
    path(
        "agenda/<int:pk>/excluir/",
        event_lifecycle_views.event_remove,
        name="event_remove"
    ),
    path(
        "musicas/<int:pk>/adicionar-repertorio/",
        repertoire_views.repertoire_add_from_library,
        name="repertoire_add_from_library"
    ),
]

if settings.PASSWORD_RESET_ENABLED:

    urlpatterns += [

        path(
            "recuperar-senha/",
            auth_views.PasswordResetView.as_view(
                form_class=account_views.SafePasswordResetForm,
                template_name="painel/password_reset.html",
                email_template_name="painel/password_reset_email.txt",
                html_email_template_name="painel/emails/password_reset.html",
                subject_template_name="painel/password_reset_subject.txt",
                success_url=reverse_lazy(
                    "painel:password_reset_done"
                ),
                extra_context={"stage": "request"}
            ),
            name="password_reset"
        ),

        path(
            "recuperar-senha/enviado/",
            auth_views.PasswordResetDoneView.as_view(
                template_name="painel/password_reset.html",
                extra_context={"stage": "sent"}
            ),
            name="password_reset_done"
        ),

        path(
            "redefinir-senha/<uidb64>/<token>/",
            auth_views.PasswordResetConfirmView.as_view(
                template_name="painel/password_reset.html",
                success_url=reverse_lazy(
                    "painel:password_reset_complete"
                ),
                extra_context={"stage": "confirm"}
            ),
            name="password_reset_confirm"
        ),

        path(
            "redefinir-senha/concluido/",
            auth_views.PasswordResetCompleteView.as_view(
                template_name="painel/password_reset.html",
                extra_context={"stage": "complete"}
            ),
            name="password_reset_complete"
        ),
    ]

if settings.INVITATIONS_ENABLED:
    
    urlpatterns += [

        path(
            "convites/",
            invitation_views.invitation_list,
            name="invitation_list"
        ),

        path(
            "convites/<int:pk>/cancelar/",
            invitation_views.invitation_revoke,
            name="invitation_revoke"
        ),

        path(
            "convites/aceitar/<str:token>/",
            invitation_views.invitation_accept,
            name="invitation_accept"
        ),

        path(
            "convites/cadastro/",
            invitation_views.invitation_register,
            name="invitation_register"
        ),

        path(
            "convites/<int:pk>/compartilhar/",
            invitation_share_views.invitation_share,
            name="invitation_share"
        ),

        path(
            "convites/solicitar/<str:code>/",
            invitation_share_views.invitation_share_request,
            name="invitation_share_request"
        ),

        path(
            "convites/confirmar/<str:code>/",
            invitation_share_views.invitation_share_confirm,
            name="invitation_share_confirm"
        ),

    ]
