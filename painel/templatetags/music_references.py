"""Explicit searches; no scraping or outbound server requests."""
from django import template

from painel.music_references import reference_links, safe_music_url

register = template.Library()


@register.simple_tag
def music_references(song):
    return reference_links(song.title, song.artist)


register.filter("safe_reference_url", safe_music_url)
