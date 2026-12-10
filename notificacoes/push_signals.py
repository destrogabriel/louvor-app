from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver
from .models import PushSubscription
from .push_config import SESSION_KEY


@receiver(user_logged_out, dispatch_uid="louvor_remove_push_on_logout")
def remove_push_on_logout(sender, request, user, **kwargs):
    if request is None or user is None:
        return
    pk = request.session.pop(SESSION_KEY, None)
    if pk:
        PushSubscription.objects.filter(pk=pk, user=user).delete()
