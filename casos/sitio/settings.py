"""Ajustes de Casos. Todo lo que cambia entre instalaciones viene de variables de entorno (ver casos/README.md)."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent      # casos/
REPO = BASE_DIR.parent                                  # la raíz del catálogo
DATOS = Path(os.environ.get('CASOS_DATOS', BASE_DIR / 'datos'))  # base de datos y llave; nunca va a git
DATOS.mkdir(parents=True, exist_ok=True)


def _secreto(nombre, crear):
    """Lee un secreto del entorno o de un archivo en DATOS; si no existe, lo crea una vez."""
    if os.environ.get(nombre):
        return os.environ[nombre]
    archivo = DATOS / nombre.lower()
    if not archivo.exists():
        archivo.write_text(crear())
        archivo.chmod(0o600)
    return archivo.read_text().strip()


SECRET_KEY = _secreto('CASOS_SECRET_KEY', lambda: secrets.token_urlsafe(50))
# Llave para cifrar en la base de datos los nombres, notas, hechos y la historia (Fernet). Respáldala aparte.
CASOS_LLAVE = _secreto('CASOS_LLAVE', lambda: __import__('cryptography.fernet', fromlist=['Fernet']).Fernet.generate_key().decode())
DEBUG = os.environ.get('CASOS_DEBUG', '') == '1'
ALLOWED_HOSTS = [h for h in os.environ.get('CASOS_HOSTS', 'localhost,127.0.0.1').split(',') if h]
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get('CASOS_ORIGENES', '').split(',') if o]

# Carpetas extra de procedimientos (separadas por ":") que todavía no están en el catálogo, como un borrador que
# espera la revisión de un abogado. Se leen igual que procedimientos/.
CASOS_PROCEDIMIENTOS = [REPO / 'procedimientos'] + [Path(p) for p in os.environ.get('CASOS_PROCEDIMIENTOS_EXTRA', '').split(':') if p]

INSTALLED_APPS = ['django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles', 'seguimiento']
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'sitio.urls'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': ['django.template.context_processors.request',
                                       'django.contrib.messages.context_processors.messages',
                                       'seguimiento.permisos.contexto']},
}]
WSGI_APPLICATION = 'sitio.wsgi.application'

if os.environ.get('CASOS_POSTGRES'):  # postgres://usuario:clave@host:5432/base
    from urllib.parse import urlparse
    u = urlparse(os.environ['CASOS_POSTGRES'])
    DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql', 'NAME': u.path.lstrip('/'), 'USER': u.username,
                             'PASSWORD': u.password, 'HOST': u.hostname, 'PORT': u.port or 5432}}
else:
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': DATOS / 'casos.sqlite3'}}
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Una sesión por teléfono: la invitación queda ligada a ella. Dura un año; se puede cerrar desde el caso.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 365
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEBUG and os.environ.get('CASOS_HTTPS', '1') == '1'

LANGUAGE_CODE = 'es-mx'
TIME_ZONE = os.environ.get('CASOS_ZONA', 'America/Tijuana')
USE_I18N = True
USE_TZ = True
STATIC_URL = 'estatico/'
STATIC_ROOT = DATOS / 'estatico'
