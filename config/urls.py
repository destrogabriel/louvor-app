from django.contrib import admin
from django.urls import path, include

admin.site.site_header = "Louvor App"
admin.site.site_title = "Louvor App"
admin.site.index_title = "Painel de gerenciamento"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("painel.urls")),
]