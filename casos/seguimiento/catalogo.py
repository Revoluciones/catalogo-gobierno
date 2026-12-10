"""Leer procedimientos del catálogo y dibujarlos con el núcleo compartido (herramientas/procedures_core.py, PR #32).

Los casos nunca escriben en el catálogo: solo lo leen.
"""
import sys
from functools import lru_cache

import yaml
from django.conf import settings

sys.path.insert(0, str(settings.REPO / 'herramientas'))
import procedures_core  # noqa: E402  (vive en herramientas/, compartido con Barda)


@lru_cache(maxsize=1)
def _indice():
    """{id: ruta} de cada ficha. El nombre del archivo es el id (validar.py lo revisa)."""
    indice = {}
    for carpeta in settings.CASOS_PROCEDIMIENTOS:
        for ruta in sorted(carpeta.rglob('*.yaml')) if carpeta.exists() else ():
            indice.setdefault(ruta.stem, ruta)
    return indice


@lru_cache(maxsize=256)
def ficha(id_):
    ruta = _indice().get(id_)
    if ruta is None:
        return None
    with open(ruta, encoding='utf-8') as f:
        return yaml.safe_load(f)


def buscar(texto='', limite=40):
    """Fichas con pasos que se ramifican primero (las escritas a mano), luego el resto por título."""
    texto = texto.lower().strip()
    salida = []
    for id_ in _indice():
        f = ficha(id_)
        if not f or not f.get('steps'):
            continue
        if texto and texto not in f['title'].lower() and texto not in id_:
            continue
        ramas = any(len(s.get('next') or []) > 1 for s in f['steps'])
        salida.append({'id': id_, 'titulo': f['title'], 'ramas': ramas, 'estado': f.get('status', '')})
    salida.sort(key=lambda x: (not x['ramas'], x['titulo']))
    return salida[:limite]


def nodo(n):
    """El id de un paso en el diagrama, como lo escribe procedures_core: S_ más su n."""
    return 'S_' + ''.join(c if c.isalnum() or c == '_' else '_' for c in str(n))


def preparar(id_):
    """(título, last_checked, BPMN, pasos) para empezar un recorrido. pasos = {id del nodo: datos de la ficha}."""
    f = ficha(id_)
    if f is None:
        raise LookupError(id_)
    titulos = {i: (ficha(i) or {}).get('title', i) for i in _indice()} if any(
        s.get('calls') or any(str(x.get('to')) not in {str(t['n']) for t in f['steps']} | {'fin', 'end'} for x in s.get('next') or [])
        for s in f['steps']) else {}
    xml = procedures_core.to_bpmn(f, titulos)
    requisitos = [r.get('name') or r.get('text') or str(r) if isinstance(r, dict) else str(r) for r in f.get('requirements') or []]
    pasos = {}
    for s in f['steps']:
        pasos[nodo(s['n'])] = {'n': str(s['n']), 'actor': s.get('actor', ''), 'accion': ' '.join(str(s.get('action', '')).split()),
                               'nombre': s.get('name') or procedures_core.short(' '.join(str(s.get('action', '')).split())),
                               'plazo': s.get('deadline', ''), 'pregunta': s.get('ask', ''),
                               'fuentes': [c.get('source') for c in s.get('cites') or [] if isinstance(c, dict)]}
    return f['title'], str(f.get('last_checked', '')), xml, {'_requisitos': requisitos, '_estado': f.get('status', ''), **pasos}
