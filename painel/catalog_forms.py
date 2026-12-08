from django import forms
from django.utils import timezone

from equipe.models import MinistryFunction, Team
from escalas.models import Event, EventAssignment
from igrejas.models import Church


class ChurchForm(forms.ModelForm):
    class Meta:
        model = Church
        fields = [
            "name", "description", "address", "city",
            "phone", "email", "is_active",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = {
            "is_active": "Desative as equipes ativas antes de desativar a igreja.",
        }

    def clean_is_active(self):
        is_active = self.cleaned_data["is_active"]
        if (
            not is_active
            and self.instance.pk
            and self.instance.is_active
            and Team.objects.filter(church=self.instance, is_active=True).exists()
        ):
            raise forms.ValidationError(
                "Esta igreja possui equipes ativas. Desative-as primeiro."
            )
        return is_active


class MinistryFunctionForm(forms.ModelForm):
    class Meta:
        model = MinistryFunction
        fields = ["name", "category", "is_active"]
        help_texts = {
            "is_active": "Funções inativas não poderão ser utilizadas em novas escalações.",
        }

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if MinistryFunction.objects.filter(name__iexact=name).exclude(
            pk=self.instance.pk
        ).exists():
            raise forms.ValidationError("Já existe uma função com este nome.")
        return name

    def clean_is_active(self):
        is_active = self.cleaned_data["is_active"]
        if (
            not is_active
            and self.instance.pk
            and self.instance.is_active
            and EventAssignment.objects.filter(
                function=self.instance,
                event__status=Event.Status.SCHEDULED,
                event__end_at__gt=timezone.now(),
                status__in=[
                    EventAssignment.Status.PENDING,
                    EventAssignment.Status.CONFIRMED,
                ],
            ).exists()
        ):
            raise forms.ValidationError(
                "Esta função está em uso em uma escala pendente ou confirmada "
                "de um evento ainda não encerrado. Ajuste a escala primeiro."
            )
        return is_active
