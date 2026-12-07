from django import forms
from equipe.models import Team


class TeamForm(forms.ModelForm):

    class Meta:
        model = Team

        fields = [
            "church",
            "name",
            "description",
            "is_active",
        ]

        widgets = {
            "description": forms.Textarea(
                attrs={"rows": 4}
            ),
        }