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
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.cache import never_cache
from .profile_views import own_profile_context


class ProfileForm(forms.ModelForm):

    class Meta:
        model = get_user_model()
        fields = ["first_name", "last_name"]


@never_cache
@login_required
def account(request):

    form = ProfileForm(
        request.POST if request.method == "POST" else None,
        instance=request.user
    )

    if request.method == "POST" and form.is_valid():

        form.save()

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