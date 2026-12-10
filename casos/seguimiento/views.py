"""Pantallas de Casos: tablero, caso (equipo y cliente), invitaciones, reporte para el cliente y enlace para compartir."""
import json
from datetime import timedelta
from urllib.parse import quote

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import catalogo
from .models import EQUIPO, ROLES, Caso, Entrada, Hecho, Invitacion, Movimiento, Nota, Participante, Persona, Plazo, Recorrido, huella
from .permisos import entrar, exigir, participante, persona, puede
from .recorridos import adelante, espera_de, trazar

SIN_MOVIMIENTO = timedelta(days=15)


# ---- Lo que se calcula de un caso para mostrarlo -------------------------------------------------------------------

def estado_de(caso, quien=None):
    """Todo lo que las pantallas necesitan de un caso, calculado de sus recorridos, hechos y plazos."""
    recorridos = []
    for r in caso.recorridos.all():
        t = trazar(r)
        hechos = {h.clave: h.valor for h in r.hechos.all()}
        actuales = [{'nodo': n, 'nombre': t['nodos'][n]['name'], 'tipo': t['nodos'][n]['tag'], **r.pasos.get(n, {}),
                     'esperando': t['ultimo'].get(n) == 'waiting',
                     'del_cliente': t['nodos'][n]['tag'] != 'exclusiveGateway' and espera_de(r.pasos.get(n)) == 'cliente'}
                    for n in t['actual']]
        lista = [{'nodo': n, 'nombre': d['name'], 'tipo': d['tag'], 'estado': t['estados'].get(n, ''),
                  'quien': r.pasos.get(n, {}).get('actor', ''), 'respuesta': hechos.get(n, '')}
                 for n, d in t['nodos'].items() if d['tag'] != 'startEvent']
        recorridos.append({'r': r, 't': t, 'hechos': hechos, 'actuales': actuales, 'lista': lista,
                           'adelante': adelante(t, hechos, r.pasos), 'requisitos': r.pasos.get('_requisitos', []),
                           'borrador': r.pasos.get('_estado') == 'borrador',
                           'dibujo': {'xml': r.diagrama, 'estados': t['estados'], 'tomadas': t['tomadas']}})
    abiertos = [x for x in recorridos if x['r'].resultado == 'open']
    paso = (abiertos[0]['actuales'] or [None])[0] if abiertos else None
    espera = caso.espera if caso.espera != 'auto' else (espera_de(paso) if paso and paso['tipo'] != 'exclusiveGateway' else 'despacho')
    ahora = timezone.now()
    plazos = list(caso.plazos.filter(cumplido=False, cuando__gte=ahora - timedelta(days=1)))
    return {'caso': caso, 'recorridos': recorridos, 'paso': paso, 'espera': espera,
            'proximo': plazos[0] if plazos else None, 'plazos': plazos,
            'quieto': ahora - caso.movido > SIN_MOVIMIENTO, 'movido_hoy': caso.movido.date() == timezone.localdate()}


def dibujos_json(e):
    """Los diagramas para casos.js, seguros dentro de <script>."""
    return json.dumps([x['dibujo'] for x in e['recorridos']], ensure_ascii=False).replace('<', '\\u003c')


def historia(caso, equipo, quien):
    """Todo lo que pasó, lo más nuevo primero: pasos de los recorridos y movimientos del caso."""
    filas = []
    for r in caso.recorridos.all():
        for f in trazar(r)['filas']:
            if f['paso'] == 'Start':
                continue
            filas.append({**f, 'cuando': f['at'], 'tipo': 'paso', 'recorrido': r.titulo,
                          'problema': f['problema'] if equipo else '', 'avisos': f['avisos'] if equipo else []})
    for m in caso.movimientos.all():
        if equipo or m.para_cliente:
            filas.append({'cuando': m.cuando, 'tipo': 'movimiento', 'nombre': m.detalle, 'que': m.get_que_display() if hasattr(m, 'get_que_display') else m.que,
                          'por': m.por.nombre if m.por else ''})
    return sorted(filas, key=lambda f: f['cuando'], reverse=True)


# ---- Entrar ----------------------------------------------------------------------------------------------------------

def inicio(request):
    yo = persona(request)
    if yo is None:
        return render(request, 'seguimiento/bienvenida.html')
    mias = Participante.objects.filter(persona=yo, activo=True).select_related('caso')
    tarjetas = []
    for p in mias:
        e = estado_de(p.caso, yo)
        e['rol'] = p.get_rol_display()
        e['equipo'] = p.equipo
        e['nuevo'] = p.caso.movimientos.exclude(por=yo).filter(cuando__date=timezone.localdate()).exists() or any(
            f['por'] != yo.nombre and f['at'].date() == timezone.localdate() for x in e['recorridos'] for f in x['t']['filas'])
        tarjetas.append(e)
    hoy = timezone.localdate()
    plazos_hoy = [(t['caso'], pl) for t in tarjetas for pl in t['plazos'] if timezone.localtime(pl.cuando).date() == hoy]
    semana = [(t['caso'], pl) for t in tarjetas for pl in t['plazos'] if hoy < timezone.localtime(pl.cuando).date() <= hoy + timedelta(days=7)]
    # Cada caso sale en un solo grupo, el primero que le toque en este orden.
    nombres = ['Cambió hoy', 'Espera al cliente', 'Le toca al despacho', 'Espera a la autoridad',
               f'Sin movimiento en {SIN_MOVIMIENTO.days} días', 'Cerrados']
    grupos = {n: [] for n in nombres}
    for t in tarjetas:
        if t['caso'].estado == 'cerrado':
            grupos['Cerrados'].append(t)
        elif t['nuevo']:
            grupos['Cambió hoy'].append(t)
        elif t['quieto']:
            grupos[nombres[4]].append(t)
        else:
            grupos[{'cliente': nombres[1], 'despacho': nombres[2]}.get(t['espera'], nombres[3])].append(t)
    grupos = list(grupos.items())
    abiertos = [t for t in tarjetas if t['caso'].estado != 'cerrado']
    equipo = any(t['equipo'] for t in tarjetas) or not tarjetas
    return render(request, 'seguimiento/tablero.html', {
        'tarjetas': tarjetas, 'grupos': grupos, 'plazos_hoy': sorted(plazos_hoy, key=lambda x: x[1].cuando),
        'semana': sorted(semana, key=lambda x: x[1].cuando), 'equipo': equipo,
        'cambios': sum(1 for t in abiertos if t['nuevo'])})


def entrada(request, token):
    e = Entrada.objects.filter(huella=huella(token)).first()
    if e is None or e.usada or e.vence < timezone.now():
        return render(request, 'seguimiento/enlace_usado.html', {'motivo': 'Este enlace ya se usó o venció.'}, status=410)
    e.usada = timezone.now()
    e.save(update_fields=['usada'])
    entrar(request, e.persona)
    return redirect('inicio')


def invitacion(request, token):
    inv = Invitacion.objects.filter(huella=huella(token)).select_related('caso').first()
    yo = persona(request)
    if inv is None or inv.revocada:
        return render(request, 'seguimiento/enlace_usado.html', {'motivo': 'Este enlace no existe o se canceló.'}, status=404)
    if inv.abierta:  # ya se abrió: solo sirve en el teléfono de quien lo abrió
        if yo and inv.abierta_por_id == yo.pk:
            return redirect('caso', inv.caso_id)
        return render(request, 'seguimiento/enlace_usado.html', {
            'motivo': 'Este enlace ya se abrió en otro teléfono. Pídele uno nuevo a quien te invitó.'}, status=410)
    if inv.vence < timezone.now():
        return render(request, 'seguimiento/enlace_usado.html', {'motivo': 'Este enlace venció. Pide uno nuevo.'}, status=410)
    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()[:120]
        if not yo and not nombre:
            messages.error(request, 'Escribe tu nombre para que el equipo sepa quién eres.')
        else:
            with transaction.atomic():
                inv = Invitacion.objects.select_for_update().get(pk=inv.pk)
                if inv.abierta:
                    return redirect('invitacion', token)
                yo = yo or Persona.objects.create(nombre=nombre)
                p, nuevo = Participante.objects.get_or_create(caso=inv.caso, persona=yo, defaults={'rol': inv.rol})
                if not nuevo and not p.activo:
                    p.activo, p.rol = True, inv.rol
                    p.save()
                inv.abierta, inv.abierta_por = timezone.now(), yo
                inv.save(update_fields=['abierta', 'abierta_por'])
                inv.caso.anotar(yo, 'entró', f'{yo.nombre} entró al caso como {inv.get_rol_display().lower()}.')
            entrar(request, yo)
            return redirect('caso', inv.caso_id)
    return render(request, 'seguimiento/invitacion.html', {'inv': inv, 'yo': yo})


def salir(request):
    request.session.flush()
    return redirect('inicio')


# ---- Casos -----------------------------------------------------------------------------------------------------------

def nuevo(request):
    yo = persona(request)
    if yo is None:
        raise PermissionDenied('Entra primero con tu enlace.')
    texto = request.GET.get('q', '')
    if request.method == 'POST':
        titulo = request.POST.get('titulo', '').strip()[:200]
        proc = request.POST.get('procedimiento', '').strip()
        rol = request.POST.get('rol') if request.POST.get('rol') in EQUIPO else 'abogado'
        try:
            nombre, revisado, xml, pasos = catalogo.preparar(proc)
        except LookupError:
            messages.error(request, 'Elige un procedimiento de la lista.')
        except Exception as error:  # el núcleo explica por qué no se puede dibujar
            messages.error(request, f'Ese procedimiento no se puede seguir todavía: {error}')
        else:
            if not titulo:
                messages.error(request, 'Ponle un nombre al caso.')
            else:
                with transaction.atomic():
                    caso = Caso.objects.create(titulo=titulo, creado_por=yo, juzgado=request.POST.get('juzgado', '').strip()[:200],
                                               expediente=request.POST.get('expediente', '').strip()[:60])
                    Participante.objects.create(caso=caso, persona=yo, rol=rol)
                    r = Recorrido.objects.create(caso=caso, procedimiento=proc, revisado=revisado, titulo=nombre,
                                                 diagrama=xml, pasos=pasos, etiqueta=f'caso-{caso.pk}')
                    r.agregar({'step': 'Start', 'result': 'done', 'by': yo.nombre})
                    caso.anotar(yo, 'abrió', f'Caso abierto para seguir «{nombre}».')
                return redirect('caso', caso.pk)
    return render(request, 'seguimiento/nuevo.html', {'opciones': catalogo.buscar(texto, 60), 'q': texto, 'post': request.POST})


def caso(request, caso_id):
    c, p = participante(request, caso_id)
    e = estado_de(c, p.persona)
    ctx = {**e, 'p': p, 'equipo': p.equipo,
           'historia': historia(c, p.equipo, p.persona),
           'dibujos': dibujos_json(e),
           'puede': {a: puede(p, a) for a in ('registrar', 'contestar', 'invitar', 'plazos', 'reporte', 'compartir', 'cerrar')}}
    if p.equipo:
        ctx.update({'participantes': c.participantes.filter(activo=True).select_related('persona'),
                    'invitaciones': c.invitaciones.filter(abierta__isnull=True, revocada=False, vence__gt=timezone.now()),
                    'notas': Nota.objects.filter(caso=c, autor=p.persona), 'roles': ROLES, 'tipos_plazo': Plazo.TIPOS,
                    'hechos': Hecho.objects.filter(caso=c).select_related('por')})
        return render(request, 'seguimiento/caso.html', ctx)
    ctx.update(cliente(c, e, p))
    return render(request, 'seguimiento/caso_cliente.html', ctx)


def cliente(c, e, p):
    """La vista sencilla: lo que hizo el abogado, lo que hizo el cliente, lo que falta, lo que sigue."""
    hizo_equipo, hizo_cliente = [], []
    nombres_equipo = {q.persona.nombre for q in c.participantes.filter(rol__in=EQUIPO).select_related('persona')}
    for x in e['recorridos']:
        for f in x['t']['filas']:
            if f['paso'] == 'Start' or f['resultado'] not in ('done', 'waiting'):
                continue
            item = {'cuando': f['at'], 'nombre': f['nombre'], 'respuesta': f['respuesta'], 'espera': f['resultado'] == 'waiting', 'nota': f['nota']}
            del_equipo = f.get('rol') in EQUIPO if f.get('rol') else f['por'] in nombres_equipo
            (hizo_equipo if del_equipo else hizo_cliente).append(item)
    falta = [a for x in e['recorridos'] for a in x['actuales'] if espera_de(a) == 'cliente' and a['tipo'] != 'exclusiveGateway']
    return {'hizo_equipo': hizo_equipo[::-1], 'hizo_cliente': hizo_cliente[::-1], 'falta': falta,
            **quien_lleva(c),
            'plazos_cliente': [pl for pl in e['plazos'] if pl.para_cliente]}


def quien_lleva(c):
    """Quién lleva el caso, como lo lee el cliente. Un gestor o una oficina que coordina no es «tu abogado».

    responsable: el primer abogado activo; si no hay, el primer gestor activo.
    quien: el nombre del despacho si lo tiene; si no, «tu abogado» o «quien lleva tu caso».
    """
    activos = c.participantes.filter(activo=True, rol__in=EQUIPO).select_related('persona')
    responsable = activos.filter(rol='abogado').first() or activos.filter(rol='gestor').first()
    if responsable and responsable.persona.despacho:
        quien = responsable.persona.despacho
    elif responsable and responsable.rol == 'abogado':
        quien = 'tu abogado'
    else:
        quien = 'quien lleva tu caso'
    return {'abogado': c.participantes.filter(rol='abogado', activo=True).select_related('persona').first(),
            'responsable': responsable, 'quien': quien}


@require_POST
def registrar(request, caso_id):
    c, p = participante(request, caso_id)
    r = get_object_or_404(Recorrido, pk=request.POST.get('recorrido'), caso=c)
    nodo, resultado = request.POST.get('nodo', ''), request.POST.get('resultado', 'done')
    paso = r.pasos.get(nodo, {})
    if not puede(p, 'registrar') and not (puede(p, 'registrar_propios') and espera_de(paso) == 'cliente'):
        raise PermissionDenied('Este paso le toca al equipo del caso.')
    evento = {'step': nodo, 'result': resultado, 'by': p.persona.nombre, 'rol': p.rol,
              'note': request.POST.get('nota', '').strip()[:1000],
              'problem': request.POST.get('problema', '').strip()[:500] if resultado == 'failed' else '',
              'evidence': [s.strip() for s in request.POST.get('prueba', '').split('\n') if s.strip()][:10]}
    try:
        r.agregar(evento)
    except ValidationError as error:
        messages.error(request, ' '.join(error.messages))
        return redirect('caso', c.pk)
    trazado = trazar(r)
    if trazado['termino'] and r.resultado == 'open':
        r.resultado, r.terminado = 'done', timezone.now()
        r.save(update_fields=['resultado', 'terminado'])
    c.movido = timezone.now()
    c.save(update_fields=['movido'])
    messages.success(request, 'Listo, quedó en la historia del caso.')
    return redirect(request.POST.get('volver') or reverse('caso', args=[c.pk]))


@require_POST
def contestar(request, caso_id):
    """Guarda un hecho (la respuesta a una decisión). Si el caso está en esa decisión, también avanza por esa rama."""
    c, p = participante(request, caso_id)
    exigir(p, 'contestar')
    r = get_object_or_404(Recorrido, pk=request.POST.get('recorrido'), caso=c)
    t = trazar(r)
    nodo, valor = request.POST.get('nodo', ''), request.POST.get('valor', '').strip()
    validas = [f[3] for f in t['flechas'] if f[1] == nodo]
    if nodo not in t['nodos'] or t['nodos'][nodo]['tag'] != 'exclusiveGateway' or valor not in validas:
        messages.error(request, 'Elige una de las respuestas de esa pregunta.')
        return redirect('caso', c.pk)
    fuente = request.POST.get('fuente', '').strip()[:300]
    Hecho.objects.create(caso=c, recorrido=r, clave=nodo, pregunta=t['nodos'][nodo]['name'], valor=valor, fuente=fuente, por=p.persona)
    c.anotar(p.persona, 'hecho', f'{t["nodos"][nodo]["name"]} {valor}' + (f' (fuente: {fuente})' if fuente else ''))
    if nodo in t['actual']:
        r.agregar({'step': nodo, 'result': 'done', 'answer': valor, 'by': p.persona.nombre, 'rol': p.rol, 'note': fuente})
    messages.success(request, 'Guardado. El caso ya muestra esa rama.')
    return redirect('caso', c.pk)


def invitar(request, caso_id):
    c, p = participante(request, caso_id)
    exigir(p, 'invitar')
    enlace = None
    if request.method == 'POST':
        if request.POST.get('revocar'):
            Invitacion.objects.filter(caso=c, pk=request.POST['revocar']).update(revocada=True)
            messages.success(request, 'Enlace cancelado.')
            return redirect('invitar', c.pk)
        if request.POST.get('quitar'):
            q = get_object_or_404(Participante, caso=c, pk=request.POST['quitar'])
            if q.persona_id == c.creado_por_id:
                raise PermissionDenied('No se puede quitar a quien abrió el caso.')
            q.activo = False
            q.save(update_fields=['activo'])
            c.anotar(p.persona, 'quitó', f'{q.persona.nombre} ya no tiene acceso al caso.')
            return redirect('invitar', c.pk)
        rol = request.POST.get('rol')
        if rol not in dict(ROLES) or (rol == 'abogado' and p.rol != 'abogado'):
            raise PermissionDenied('Ese rol no se puede invitar desde tu cuenta.')
        para = request.POST.get('para', '').strip()[:120] or dict(ROLES)[rol]
        inv, token = Invitacion.crear(c, rol, para, p.persona)
        c.anotar(p.persona, 'invitó', f'Invitación para {para} ({inv.get_rol_display().lower()}).')
        enlace = request.build_absolute_uri(reverse('invitacion', args=[token]))
        texto = f'Hola {para}. Este es tu enlace para ver el caso «{c.titulo}». Ábrelo en tu teléfono; solo funciona en el primero donde lo abras: {enlace}'
        enlace = {'url': enlace, 'para': para, 'rol': inv.get_rol_display(), 'whatsapp': 'https://wa.me/?text=' + quote(texto),
                  'correo': f'mailto:?subject={quote("Tu caso: " + c.titulo)}&body={quote(texto)}'}
    return render(request, 'seguimiento/invitar.html', {
        'caso': c, 'p': p, 'enlace': enlace, 'roles': [r for r in ROLES if r[0] != 'abogado' or p.rol == 'abogado'],
        'participantes': c.participantes.filter(activo=True).select_related('persona'),
        'pendientes': c.invitaciones.filter(abierta__isnull=True, revocada=False, vence__gt=timezone.now())})


@require_POST
def plazo(request, caso_id):
    c, p = participante(request, caso_id)
    exigir(p, 'plazos')
    try:
        cuando = timezone.make_aware(timezone.datetime.fromisoformat(request.POST['cuando']))
    except (KeyError, ValueError):
        messages.error(request, 'Escribe la fecha y la hora.')
        return redirect('caso', c.pk)
    tipo = request.POST.get('tipo') if request.POST.get('tipo') in dict(Plazo.TIPOS) else 'plazo'
    pl = Plazo.objects.create(caso=c, tipo=tipo, cuando=cuando, titulo=request.POST.get('titulo', '').strip()[:200] or dict(Plazo.TIPOS)[tipo],
                              fuente=request.POST.get('fuente', '').strip()[:300], para_cliente=bool(request.POST.get('para_cliente')))
    c.anotar(p.persona, 'plazo', f'{pl.get_tipo_display()}: {pl.titulo}, {timezone.localtime(cuando):%d/%m/%Y %H:%M}.')
    return redirect('caso', c.pk)


@require_POST
def comentario(request, caso_id):
    """Comentarios sobre la herramienta (no sobre el caso). Los lee el equipo en la historia; el cliente no los ve ahí."""
    c, p = participante(request, caso_id)
    if request.method != 'POST':
        return redirect('caso', c.pk)
    texto = request.POST.get('texto', '').strip()[:4000]
    if texto:
        Movimiento.objects.create(caso=c, por=p.persona, que='comentario', detalle=f'Comentario sobre Casos: {texto}', para_cliente=False)
        messages.success(request, 'Gracias. Lo leemos todo.')
    return redirect(reverse('caso', args=[c.pk]) + '#comentarios')


def nota(request, caso_id):
    c, p = participante(request, caso_id)
    texto = request.POST.get('texto', '').strip()[:4000]
    if texto:
        Nota.objects.create(caso=c, autor=p.persona, texto=texto)
    return redirect(reverse('caso', args=[c.pk]) + '#notas')


def reporte(request, caso_id):
    """Una página con el estado del caso para el cliente, con la marca del abogado. Se imprime o se manda."""
    c, p = participante(request, caso_id)
    e = estado_de(c, p.persona)
    abogado = c.participantes.filter(rol='abogado', activo=True).select_related('persona').first()
    cli = cliente(c, e, p)
    desde = c.movimientos.filter(que='reporte').first()
    desde = desde.cuando if desde else c.abierto
    ctx = {**e, **cli, 'p': p, 'abogado': abogado, 'desde': desde, 'equipo': p.equipo,
           'recientes': [h for h in cli['hizo_equipo'] if h['cuando'] >= desde] or cli['hizo_equipo'][:5]}
    if p.equipo and request.method == 'POST':
        c.anotar(p.persona, 'reporte', 'Se mandó un reporte al cliente.')
        messages.success(request, 'Anotado en la historia: reporte enviado.')
        return redirect('reporte', c.pk)
    if p.equipo:
        url = request.build_absolute_uri(reverse('caso', args=[c.pk]))
        siguiente = e['paso']['nombre'] if e['paso'] else 'el siguiente paso'
        texto = (f'Hola. Así va tu caso «{c.titulo}»: ahora estamos en «{siguiente}».'
                 + (f' Próxima fecha: {e["proximo"].titulo}, {timezone.localtime(e["proximo"].cuando):%d/%m/%Y}.' if e['proximo'] and e['proximo'].para_cliente else '')
                 + (f' Te toca: {", ".join(a["nombre"] for a in cli["falta"])}.' if cli['falta'] else '')
                 + f' Lo ves completo aquí (solo se abre en tu teléfono): {url}')
        ctx.update({'whatsapp': 'https://wa.me/?text=' + quote(texto), 'correo': f'mailto:?subject={quote("Así va tu caso")}&body={quote(texto)}'})
    return render(request, 'seguimiento/reporte.html', ctx)


@require_POST
def compartir(request, caso_id):
    c, p = participante(request, caso_id)
    exigir(p, 'compartir')
    token = c.nuevo_enlace_compartir()
    c.anotar(p.persona, 'compartió', 'Se creó un enlace para ver el avance sin cuenta (vence en 30 días).')
    messages.success(request, request.build_absolute_uri(reverse('ver', args=[token])))
    return redirect('caso', c.pk)


def ver(request, token):
    """Ver el avance sin cuenta: diagrama, paso actual y próxima fecha. Nada más."""
    c = Caso.objects.filter(compartir_huella=huella(token), compartir_vence__gt=timezone.now()).first()
    if c is None:
        raise Http404
    e = estado_de(c)
    return render(request, 'seguimiento/ver.html', {**e, 'dibujos': dibujos_json(e),
                                                    'proximo': next((pl for pl in e['plazos'] if pl.para_cliente), None)})


def marca(request):
    """El nombre del despacho y su contacto, para los reportes."""
    yo = persona(request)
    if yo is None:
        raise PermissionDenied
    if request.method == 'POST':
        yo.nombre = request.POST.get('nombre', yo.nombre).strip()[:120] or yo.nombre
        yo.despacho = request.POST.get('despacho', '').strip()[:120]
        yo.contacto_despacho = request.POST.get('contacto', '').strip()[:200]
        yo.save()
        messages.success(request, 'Guardado.')
        return redirect('inicio')
    return render(request, 'seguimiento/marca.html')
