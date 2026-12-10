"""Campos que se guardan cifrados en la base de datos (Fernet: AES-128-CBC con HMAC-SHA256).

La llave vive fuera de la base de datos (settings.CASOS_LLAVE). Quien copie solo la base de datos no puede leer
nombres, notas, hechos ni la historia de un caso. Los campos cifrados no se pueden buscar ni ordenar en SQL:
por eso las fechas, los roles y los ids de procedimiento van sin cifrar.
"""
import json
from functools import lru_cache

from cryptography.fernet import Fernet
from django.conf import settings
from django.db import models


@lru_cache(maxsize=1)
def _fernet():
    return Fernet(settings.CASOS_LLAVE.encode())


def cifrar(texto):
    return _fernet().encrypt(texto.encode()).decode()


def descifrar(token):
    return _fernet().decrypt(token.encode()).decode()


class TextoCifrado(models.TextField):
    """Texto que en la base de datos es un token Fernet."""

    def from_db_value(self, value, expression, connection):
        return None if value is None else descifrar(value)

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        return None if value is None else cifrar(str(value))


class JSONCifrado(models.TextField):
    """Un valor JSON (lista o diccionario) guardado como un token Fernet."""

    def from_db_value(self, value, expression, connection):
        return None if value is None else json.loads(descifrar(value))

    def to_python(self, value):
        return json.loads(value) if isinstance(value, str) else value

    def get_prep_value(self, value):
        return None if value is None else cifrar(json.dumps(value, ensure_ascii=False))
