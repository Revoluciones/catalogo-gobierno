"""Quién es quién en cada teléfono, y qué puede ver o hacer cada rol en un caso.

No hay contraseñas: la sesión del teléfono guarda el id de la Persona después de abrir su invitación.
"""
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from .models import EQUIPO, Caso, Participante, Persona

# Lo que puede hacer cada rol. El equipo (abogado, gestor) ve todo menos las notas privadas de otros.
PUEDE = {
    'abogado': {'ver_todo', 'registrar', 'contestar', 'invitar', 'plazos', 'reporte', 'compartir', 'cerrar'},
    'gestor': {'ver_todo', 'registrar', 'contestar', 'invitar', 'plazos', 'reporte'},
    'cliente': {'registrar_propios'},
    'familia': {'registrar_propios'},
    'observador': set(),
}


def persona(request):
    pid = request.session.get('persona')
    return Persona.objects.filter(pk=pid).first() if pid else None


def entrar(request, quien):
    request.session.cycle_key()
    request.session['persona'] = quien.pk


def participante(request, caso_id):
    """(caso, participante) de quien abre el caso, o 404/403. Nadie entra sin invitación."""
    caso = get_object_or_404(Caso, pk=caso_id)
    quien = persona(request)
    p = Participante.objects.filter(caso=caso, persona=quien, activo=True).first() if quien else None
    if p is None:
        raise PermissionDenied('No tienes acceso a este caso.')
    return caso, p


def puede(p, accion):
    return accion in PUEDE.get(p.rol, set())


def exigir(p, accion):
    if not puede(p, accion):
        raise PermissionDenied('Tu rol en este caso no permite esto.')


def contexto(request):
    from django.utils import timezone
    return {'yo': persona(request) if hasattr(request, 'session') else None, 'EQUIPO': EQUIPO, 'hoy': timezone.now()}
