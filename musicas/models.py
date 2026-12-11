from django.db import models
from .repertoire_models import EventSong
from django.core.validators import (
    MinValueValidator,
    MaxValueValidator,
    URLValidator,
)

from equipe.models import Team


class Song(models.Model):

    team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name="songs",
        verbose_name="Equipe"
    )

    title = models.CharField("Título", max_length=200)

    artist = models.CharField(
        "Artista", max_length=150, blank=True
    )

    original_key = models.CharField(
        "Tom original", max_length=12, blank=True
    )

    bpm = models.PositiveSmallIntegerField(
        "BPM",
        null=True,
        blank=True,
        validators=[
            MinValueValidator(1),
            MaxValueValidator(400)
        ]
    )

    youtube_url = models.URLField(
        "Link do YouTube",
        max_length=500,
        blank=True,
        validators=[
            URLValidator(schemes=["http", "https"])
        ]
    )

    chord_url = models.URLField(
        "Link da cifra",
        max_length=500,
        blank=True,
        validators=[
            URLValidator(schemes=["http", "https"])
        ]
    )

    chord_key = models.CharField("Tom da cifra", max_length=8, blank=True)

    chord_text = models.TextField(
        "Cifra própria ou autorizada", max_length=20000, blank=True
    )

    notes = models.TextField("Observações", blank=True)

    is_active = models.BooleanField("Ativa", default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Música"
        verbose_name_plural = "Músicas"
        ordering = ["title", "artist"]

        constraints = [
            models.UniqueConstraint(
                fields=["team", "title", "artist"],
                name="unique_song_per_team"
            )
        ]

    def __str__(self):
        return self.title