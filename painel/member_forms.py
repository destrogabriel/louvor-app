from django import forms
from django.contrib.auth import get_user_model

from equipe.models import TeamMember
from escalas.team_roles import team_functions

User = get_user_model()


class MemberForm(forms.ModelForm):

    class Meta:
        model = TeamMember

        fields = [
            "user",
            "functions",
            "access_level",
            "is_active",
        ]

        widgets = {
            "functions": forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, team, actor, **kwargs):
        super().__init__(*args, **kwargs)

        self.instance.team = team

        users = User.objects.filter(is_active=True)

        if self.instance.pk:
            users = User.objects.filter(
                pk=self.instance.user_id
            )

            self.fields["user"].disabled = True

        else:
            if not actor.is_superuser:
                users = users.filter(
                    team_memberships__team__church=team.church,
                    team_memberships__is_active=True,
                    team_memberships__team__is_active=True
                ).distinct()

            users = users.exclude(
                team_memberships__team=team
            )

        self.fields["user"].queryset = users.order_by(
            "username"
        )

        functions = team_functions(team)
        self.fields["functions"].queryset = functions
        # Existing out-of-scope or inactive roles must never be added via POST,
        # nor silently erased when editing the user's status or access.
        self.legacy_ids = []
        if self.instance.pk:
            legacy = list(self.instance.functions.exclude(pk__in=functions))
            self.legacy_ids = [role.pk for role in legacy]
            if legacy:
                self.fields["remove_legacy"] = forms.BooleanField(
                    required=False, label="Remover funções anteriores fora das opções atuais",
                    help_text=", ".join(role.name for role in legacy),
                )

        if not actor.is_superuser:
            self.fields.pop("access_level")

    def clean(self):
        data = super().clean()

        user = data.get("user")

        if user:
            exists = TeamMember.objects.filter(
                team=self.instance.team,
                user=user
            ).exclude(
                pk=self.instance.pk
            ).exists()

            if exists:
                self.add_error(
                    "user",
                    "Este usuário já pertence à equipe."
                )

        if self.legacy_ids and "functions" in data and not data.get("remove_legacy"):
            data["functions"] = [*data["functions"], *self.legacy_ids]
        return data