# Casos · Por dentro

Seguimiento de casos sobre el catálogo de Por dentro. Un caso es uno o más recorridos de un procedimiento del catálogo (formato «Runs» de CORE.md: eventos que solo se agregan, nunca se reescriben), más las personas que lo siguen, sus fechas, lo que se sabe del caso y notas privadas del despacho.

Los datos de cada caso viven solo en la base de datos de cada instalación, cifrados. Nada de eso va al repositorio.

## Instalar

```bash
pip install -r casos/requirements.txt
cd casos
python3 manage.py migrate
python3 manage.py nueva_cuenta "Lic. Nombre" --despacho "Mi despacho" --contacto "WhatsApp ..." --sitio http://localhost:8000
python3 manage.py runserver
```

`nueva_cuenta` imprime un enlace para entrar. No hay contraseñas: cada enlace se usa una vez y deja la sesión abierta en ese aparato.

## Variables

| Variable | Para qué |
| --- | --- |
| `CASOS_DATOS` | Carpeta de la base de datos y las llaves (por omisión `casos/datos/`). Respáldala. |
| `CASOS_SECRET_KEY`, `CASOS_LLAVE` | Si no se dan, se crean en `CASOS_DATOS`. `CASOS_LLAVE` cifra los datos; si se pierde, no se pueden leer. |
| `CASOS_POSTGRES` | URL de Postgres, si no se quiere SQLite. |
| `CASOS_DEBUG`, `CASOS_HOSTS`, `CASOS_ORIGENES` | Modo de desarrollo, dominios permitidos y orígenes de confianza. |
| `CASOS_ZONA` | Zona horaria (por omisión `America/Tijuana`). |
| `CASOS_PROCEDIMIENTOS_EXTRA` | Carpetas con procedimientos privados, separadas por `:`. |

## Pruebas

```bash
cd casos && python3 manage.py test seguimiento
```
