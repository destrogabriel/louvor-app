from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from equipe.models import Team, MinistryFunction


class InvitationForm(forms.Form):

    team = forms.ModelChoiceField(
        label="Equipe",
        queryset=Team.objects.none()
    )

    email = forms.EmailField(
        label="E-mail do integrante",
        max_length=254
    )

    functions = forms.ModelMultipleChoiceField(
        label="Funções",
        queryset=MinistryFunction.objects.none(),
        widget=forms.CheckboxSelectMultiple(),
        required=False
    )

    def __init__(self, *args, teams, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["team"].queryset = teams

        self.fields["functions"].queryset = (
            MinistryFunction.objects.filter(
                is_active=True
            ).order_by("name")
        )

class InvitationRegisterForm(UserCreationForm):

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = [
            "first_name",
            "last_name",
            "username",
        ]

    def __init__(self, *args, email, **kwargs):
        super().__init__(*args, **kwargs)

        self.instance.email = email

        self.fields["first_name"].required = True
        self.fields["last_name"].required = True