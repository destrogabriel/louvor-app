from django.db import models
from django.contrib.auth.models import AbstractUser, UserManager
from django.db.models.functions import Lower


class CaseInsensitiveUserManager(UserManager):

    def username_queryset(self, username):
        return self.get_queryset().alias(
            username_lower=Lower("username")
        ).filter(
            username_lower=Lower(models.Value(username))
        )

    def get_by_natural_key(self, username):
        return self.username_queryset(username).get()

    async def aget_by_natural_key(self, username):
        return await self.username_queryset(username).aget()


class User(AbstractUser):

    objects = CaseInsensitiveUserManager()

    class Meta(AbstractUser.Meta):

        constraints = [
            models.UniqueConstraint(
                Lower("username"),
                name="unique_username_case_insensitive",
                violation_error_message=(
                    "Este nome de usuário já está em uso."
                )
            )
        ]