"""Dónde va un recorrido y a dónde puede ir.

`trazar` es el trace() de Barda (Revoluciones/barda, portfolio/procedure_runs.py, PR #65), casi línea por línea,
con los textos en español: compara los eventos con el diagrama que se siguió y marca lo hecho, lo que salió mal,
los pasos que se brincaron, dónde va un recorrido abierto y una decisión contestada de un modo y tomada de otro.
Mantenerlos iguales permite que un recorrido de Casos se vea igual en Barda.
"""
from collections import deque
from datetime import datetime
from xml.etree import ElementTree as ET

from django.utils import timezone

from .models import RESULTADOS

BPMN = '{http://www.omg.org/spec/BPMN/20100524/MODEL}'
TIPOS = {'startEvent': 'Inicio', 'task': 'Paso', 'userTask': 'Paso', 'manualTask': 'Paso', 'sendTask': 'Paso',
         'exclusiveGateway': 'Decisión', 'intermediateCatchEvent': 'Espera', 'callActivity': 'Otro procedimiento',
         'endEvent': 'Fin'}


def cuando(valor):
    momento = datetime.fromisoformat(str(valor).replace('Z', '+00:00'))
    return momento if timezone.is_aware(momento) else timezone.make_aware(momento)


def grafo(xml):
    """(nodos {id: {tag, name}}, flechas [(id, origen, destino, etiqueta)]) del diagrama."""
    proceso = ET.fromstring(xml).find(BPMN + 'process')
    nodos, flechas = {}, []
    for hijo in proceso if proceso is not None else ():
        tag = hijo.tag.rpartition('}')[2]
        nombre = ' '.join((hijo.get('name') or '').split())
        if tag in TIPOS:
            nodos[hijo.get('id')] = {'tag': tag, 'name': nombre or TIPOS[tag]}
        elif tag == 'sequenceFlow':
            flechas.append((hijo.get('id'), hijo.get('sourceRef'), hijo.get('targetRef'), nombre))
    return nodos, flechas


def camino(origen, destino, flechas):
    """Las flechas del camino más corto de origen a destino, o None."""
    vistos, cola = {origen: []}, deque([origen])
    while cola:
        aqui = cola.popleft()
        for f in flechas:
            if f[1] == aqui and f[2] not in vistos:
                vistos[f[2]] = vistos[aqui] + [f]
                if f[2] == destino:
                    return vistos[destino]
                cola.append(f[2])
    return None


def trazar(recorrido):
    """Filas para la historia, estado de cada nodo para el dibujo, flechas tomadas, problemas y dónde va."""
    nodos, flechas = grafo(recorrido.diagrama)
    inicio = next((i for i, n in nodos.items() if n['tag'] == 'startEvent'), None)
    eventos = recorrido.eventos
    estados, tomadas, filas, aqui, contestada = ({inicio: 'done'} if inicio and eventos else {}), [], [], inicio, None
    ultimo = {}
    for ev in eventos:
        paso, resultado = str(ev['step']), ev['result']
        nodo = nodos.get(paso)
        avisos = [str(ev['problem'])] if ev.get('problem') else []
        fila = {'at': cuando(ev['at']), 'paso': paso, 'nombre': nodo['name'] if nodo else paso, 'resultado': resultado,
                'resultado_texto': RESULTADOS[resultado], 'por': ev.get('by', ''), 'rol': ev.get('rol', ''), 'nota': ev.get('note', ''),
                'respuesta': ev.get('answer', ''), 'evidencia': [str(e) for e in ev.get('evidence') or []],
                'problema': ev.get('problem', ''), 'avisos': avisos, 'desvio': resultado == 'off-procedure'}
        filas.append(fila)
        if nodo is None:
            avisos.append('Este paso no está en la versión de la ficha que se siguió.')
            continue
        ultimo[paso] = resultado
        if resultado == 'failed' and not ev.get('problem'):
            avisos.append('Este paso no se pudo hacer.')
        if resultado == 'skipped':
            avisos.append('Este paso se saltó.')
        if resultado != 'off-procedure' and paso != aqui:
            via = camino(aqui, paso, flechas) if aqui else None
            if via is None:
                avisos.append(f'La ficha no tiene camino de «{nodos[aqui]["name"]}» a este paso.' if aqui else 'La ficha no tiene inicio.')
            else:
                brincados = [nodos[f[2]]['name'] for f in via[:-1]]
                if brincados:
                    avisos.append(f'Se pasó sin registrar: {", ".join(brincados)}.')
                if contestada and via[0][3].lower() != contestada.lower():
                    avisos.append(f'La respuesta fue «{contestada}», pero se tomó «{via[0][3] or "la flecha sin nombre"}».')
                tomadas += [f[0] for f in via]
                for f in via[:-1]:
                    estados.setdefault(f[2], 'detour')
            aqui, contestada = paso, None
        if nodo['tag'] == 'exclusiveGateway' and fila['respuesta']:
            contestada = fila['respuesta']
            if contestada.lower() not in {f[3].lower() for f in flechas if f[1] == paso}:
                avisos.append(f'Ninguna respuesta de esta decisión dice «{contestada}».')
        if avisos:
            estados[paso] = 'problem'
        elif resultado != 'off-procedure' and estados.get(paso) != 'problem':
            estados[paso] = 'done' if resultado in ('done', 'skipped') else 'waiting'
        else:
            estados.setdefault(paso, 'detour')
    problemas = [f'{f["nombre"]}: {a}' for f in filas for a in f['avisos']]
    termino = bool(aqui and nodos[aqui]['tag'] == 'endEvent')
    if recorrido.resultado != 'open' and not termino:
        problemas.append(f'Se marcó {recorrido.get_resultado_display().lower()} sin llegar a un fin de la ficha.')

    # Dónde va: el paso registrado al último si no está hecho; si ya está hecho, lo que sigue.
    actual = []
    if recorrido.resultado == 'open' and aqui:
        if ultimo.get(aqui, 'done' if aqui == inicio else None) not in ('done', 'skipped') and aqui != inicio:
            actual = [aqui]
        else:
            salidas = [f for f in flechas if f[1] == aqui]
            if nodos[aqui]['tag'] == 'exclusiveGateway' and contestada:
                salidas = [f for f in salidas if f[3].lower() == contestada.lower()] or salidas
            actual = list(dict.fromkeys(f[2] for f in salidas))
    for a in actual:
        estados[a] = 'current' if estados.get(a) not in ('problem',) else 'problem'
    return {'filas': filas, 'estados': estados, 'tomadas': list(dict.fromkeys(tomadas)), 'problemas': problemas,
            'aqui': aqui, 'actual': actual, 'ultimo': ultimo, 'termino': termino, 'nodos': nodos, 'flechas': flechas}


def opciones(nodo, nodos, flechas):
    """Las ramas que salen de una decisión: [(etiqueta, destino, nombre del destino)]."""
    return [(f[3], f[2], nodos[f[2]]['name']) for f in flechas if f[1] == nodo]


def adelante(traza, hechos, pasos):
    """A dónde puede ir el caso desde donde va.

    Sigue el camino desde el paso actual hasta la próxima decisión y lista sus ramas. Si un hecho del caso ya
    contesta esa decisión, marca la rama elegida y sigue mirando más adelante (hasta 3 decisiones).
    """
    nodos, flechas = traza['nodos'], traza['flechas']
    salida, vistos = [], set()
    frente = list(traza['actual'])
    while frente and len(salida) < 3:
        n = frente.pop(0)
        if n in vistos or n not in nodos:
            continue
        vistos.add(n)
        if nodos[n]['tag'] == 'exclusiveGateway':
            ramas = opciones(n, nodos, flechas)
            elegido = hechos.get(n)
            salida.append({'nodo': n, 'pregunta': nodos[n]['name'], 'actual': n in traza['actual'],
                           'ramas': [{'etiqueta': e, 'destino': d, 'nombre': nombre, 'elegida': bool(elegido) and e.lower() == elegido.lower(),
                                      'quien': pasos.get(d, {}).get('actor', '')} for e, d, nombre in ramas],
                           'elegido': elegido})
            if elegido:
                frente += [d for e, d, _ in ramas if e.lower() == elegido.lower()]
            continue
        if nodos[n]['tag'] == 'endEvent':
            continue
        frente += [f[2] for f in flechas if f[1] == n]
    return salida


def espera_de(paso):
    """¿A quién le toca el paso? Por las palabras de su actor en la ficha."""
    actor = (paso or {}).get('actor', '').lower()
    if any(p in actor for p in ('familia', 'titular', 'cliente', 'tú', 'solicitante', 'interesad', 'persona')):
        return 'cliente'
    if any(p in actor for p in ('abogad', 'gestor', 'despacho', 'revoluciones')):
        return 'despacho'
    return 'autoridad'
