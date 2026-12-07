from django.contrib import admin
from .models import Church


@admin.register(Church)
class ChurchAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "phone", "is_active")
    search_fields = ("name", "city")
    list_filter = ("is_active",)