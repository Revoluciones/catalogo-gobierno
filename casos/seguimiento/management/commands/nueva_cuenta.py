"""Crea la cuenta de un abogado, gestor o persona y escribe su enlace para entrar (se usa una vez, vence en 7 días)."""
from django.core.management.base import BaseCommand

from seguimiento.models import Entrada, Persona


class Command(BaseCommand):
    help = 'Crea una cuenta y escribe su enlace para entrar.'

    def add_arguments(self, parser):
        parser.add_argument('nombre')
        parser.add_argument('--despacho', default='')
        parser.add_argument('--contacto', default='')
        parser.add_argument('--sitio', default='http://localhost:8000', help='Dirección pública de esta instalación.')

    def handle(self, nombre, despacho, contacto, sitio, **_):
        p = Persona.objects.create(nombre=nombre, despacho=despacho, contacto_despacho=contacto)
        token = Entrada.crear(p)
        self.stdout.write(f'{sitio.rstrip("/")}/entrar/{token}/')
