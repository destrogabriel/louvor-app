from django import forms
from equipe.models import Team


class TeamForm(forms.ModelForm):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["church"].disabled = True
            self.fields["church"].help_text = "A igreja de uma equipe existente não pode ser alterada."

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