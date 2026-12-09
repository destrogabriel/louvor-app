from django.contrib.admin.apps import AdminConfig


class LouvorAdminConfig(AdminConfig):
    default_site = "config.admin_site.LouvorAdminSite"
