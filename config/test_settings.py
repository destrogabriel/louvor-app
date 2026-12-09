"""Isolated test configuration. Never use this module for deployment."""
import os

# Prevent the regular settings module from loading the production .env.
# These values exist only in this test process.
os.environ.update({
    "DJANGO_ENV_FILE": ".env.tests-not-used",
    "DJANGO_SECRET_KEY": "test-only-not-for-deployment",
    "DJANGO_DEBUG": "True",
    "DB_NAME": "unused", "DB_USER": "unused", "DB_PASSWORD": "unused",
    "DB_HOST": "localhost", "DB_PORT": "5432",
    "RENDER_EXTERNAL_HOSTNAME": "",
})

from .settings import *  # noqa: F403,E402

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:", "TEST": {"NAME": ":memory:"}}}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
INVITATIONS_ENABLED = True
PASSWORD_RESET_ENABLED = True
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
