"""Fechas como se dicen en México: «miércoles 9 de diciembre, 12:30»."""
from django import template
from django.utils import timezone

register = template.Library()
DIAS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']
MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']


def _local(valor):
    return timezone.localtime(valor) if timezone.is_aware(valor) else valor


@register.filter
def dia(valor):
    """9 de diciembre"""
    v = _local(valor)
    return f'{v.day} de {MESES[v.month - 1]}'


@register.filter
def larga(valor, hora=True):
    """Miércoles 9 de diciembre, 12:30"""
    v = _local(valor)
    texto = f'{DIAS[v.weekday()].capitalize()} {v.day} de {MESES[v.month - 1]}'
    return f'{texto}, {v:%H:%M}' if hora and hora != 'sin-hora' else texto
