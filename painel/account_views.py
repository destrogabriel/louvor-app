from django.contrib.auth.forms import PasswordResetForm
from usuarios.security import allow_password_reset
from django import forms
from django.contrib import messages
from django.contrib.auth import (
    get_user_model,
    update_session_auth_hash,
)
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.shortcuts import render, redirect
from django.db import transaction
from usuarios.models import MemberContact
from usuarios.whatsapp import normalize_whatsapp_number
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.cache import never_cache
from .profile_views import own_profile_context


class ProfileForm(forms.ModelForm):
    whatsapp = forms.CharField(
        label="WhatsApp (opcional)", required=False, max_length=32,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel", "inputmode": "tel", "placeholder": "(21) 90000-0000"}),
        help_text="Ao informar seu número, você autoriza o administrador e os líderes responsáveis por suas escalas a entrarem em contato sobre seus compromissos. Não aparece no diretório. Apague o número para deixar de disponibilizá-lo.",
    )

    def clean_whatsapp(self):
        return normalize_whatsapp_number(self.cleaned_data.get("whatsapp"))

    class Meta:
        model = get_user_model()
        fields = ["first_name", "last_name", "whatsapp"]


@sensitive_post_parameters("whatsapp")
@never_cache
@login_required
def account(request):

    contact = MemberContact.objects.filter(user=request.user).values_list("whatsapp_number", flat=True).first()
    form = ProfileForm(
        request.POST if request.method == "POST" else None,
        instance=request.user,
        initial={"whatsapp": "+" + contact if contact else ""},
    )

    if request.method == "POST" and form.is_valid():

        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=request.user.pk, is_active=True)
            form.save()
            # Older forms that omit the field must not erase a saved contact.
            if "whatsapp" in request.POST:
                number = form.cleaned_data["whatsapp"]
                if number:
                    MemberContact.objects.update_or_create(user=request.user, defaults={"whatsapp_number": number})
                else:
                    MemberContact.objects.filter(user=request.user).delete()

        messages.success(
            request,
            "Dados atualizados com sucesso!"
        )

        return redirect("painel:account")

    return render(request, "painel/account.html", {
        "form": form,
        **own_profile_context(request.user),
    })


@sensitive_post_parameters()
@login_required
def password_change(request):

    form = PasswordChangeForm(
        request.user,
        request.POST if request.method == "POST" else None
    )

    if request.method == "POST" and form.is_valid():

        user = form.save()

        update_session_auth_hash(request, user)

        messages.success(
            request,
            "Senha alterada com sucesso!"
        )

        return redirect("painel:account")

    return render(request, "painel/password_change.html", {
        "form": form,
    })

class SafePasswordResetForm(PasswordResetForm):

    def get_users(self, email):

        return (
            user
            for user in super().get_users(email)
            if user.verified_email
            and user.verified_email == user.email
        )

    def save(self, *args, **kwargs):

        email = self.cleaned_data["email"]

        if allow_password_reset(email):
            return super().save(*args, **kwargs)