from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from equipe.models import TeamMember, MinistryFunction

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

        functions = MinistryFunction.objects.filter(
            is_active=True
        )

        if self.instance.pk:
            functions = MinistryFunction.objects.filter(
                Q(is_active=True) |
                Q(memberships=self.instance)
            ).distinct()

        self.fields["functions"].queryset = functions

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

        return data