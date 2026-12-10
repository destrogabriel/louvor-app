"""Presentation-only icon mapping. Never grants scheduling permissions."""
import unicodedata


def role_icon(function):
    name = ''.join(c for c in unicodedata.normalize('NFKD', function.name.casefold())
                   if not unicodedata.combining(c))
    category = function.category
    if category == 'MINISTRY':
        return 'minister'
    if category == 'VOCAL':
        return 'voice'
    if category == 'TECHNICAL':
        return 'technical'
    if category != 'INSTRUMENT':
        return 'other'
    if any(word in name for word in ('bateria', 'percuss', 'cajon', 'drum')):
        return 'drums'
    if any(word in name for word in ('baixo', 'bass')):
        return 'bass'
    if any(word in name for word in ('teclado', 'piano', 'orgao', 'keyboard')):
        return 'keys'
    if 'guitarra' in name:
        return 'electric'
    if 'violao' in name or 'guitar' in name:
        return 'acoustic'
    return 'instrument'
