from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from equipe.models import Team, MinistryFunction
from escalas.team_roles import invitation_roles
from usuarios.whatsapp import normalize_whatsapp_number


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
        label="Funções (opcional)", queryset=MinistryFunction.objects.none(),
        required=False, widget=forms.CheckboxSelectMultiple(),
        error_messages={"invalid_choice": "Escolha apenas funções da equipe selecionada."},
    )

    def __init__(self, *args, teams, **kwargs):
        super().__init__(*args, **kwargs)

        teams = teams.select_related("church__weekly_rotation")
        self.fields["team"].queryset = teams
        self.roles_by_team = invitation_roles(teams)
        selected = str(self["team"].value() or "")
        ids = [pk for pk, _ in self.roles_by_team.get(selected, ())]
        self.fields["functions"].queryset = MinistryFunction.objects.filter(pk__in=ids, is_active=True)


class InvitationRegisterForm(UserCreationForm):
    whatsapp = forms.CharField(
        label="WhatsApp (obrigatório)", max_length=32, required=True,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel", "inputmode": "tel", "placeholder": "(21) 90000-0000"}),
        help_text="Informe seu número com DDD. Ele será usado pelo administrador e pelos líderes responsáveis por suas escalas. Não aparece no diretório e pode ser atualizado ou removido em Minha conta.",
    )

    def clean_whatsapp(self):
        return normalize_whatsapp_number(self.cleaned_data["whatsapp"])

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = [
            "first_name",
            "last_name",
            "username",
            "whatsapp",
        ]

    def __init__(self, *args, email, **kwargs):
        super().__init__(*args, **kwargs)

        self.instance.email = email

        self.fields["first_name"].required = True
        self.fields["last_name"].required = True