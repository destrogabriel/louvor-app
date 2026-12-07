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


class ProfileForm(forms.ModelForm):

    class Meta:
        model = get_user_model()
        fields = ["first_name", "last_name"]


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