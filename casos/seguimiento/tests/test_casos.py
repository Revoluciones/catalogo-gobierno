"""De punta a punta: abrir un caso, invitar a cliente y abogado, avanzar 3 pasos y tomar una rama.

Usa un procedimiento de prueba (tests/procedimientos/) y nombres inventados.
"""
import re
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from seguimiento import catalogo
from seguimiento.models import Caso, Entrada, Hecho, Invitacion, Participante, Persona, Plazo, Recorrido
from seguimiento.recorridos import trazar

PRUEBA = Path(__file__).parent / 'procedimientos'
PROC = 'prueba-venta-con-credito'


@override_settings(CASOS_PROCEDIMIENTOS=[settings.REPO / 'procedimientos', PRUEBA])
class CasoDePuntaAPunta(TestCase):
    def setUp(self):
        catalogo._indice.cache_clear()
        catalogo.ficha.cache_clear()
        self.abogada = Persona.objects.create(nombre='Lic. Prueba Medina', despacho='Despacho de Prueba', contacto_despacho='664 000 0000')
        self.web = Client()
        token = Entrada.crear(self.abogada)
        self.assertRedirects(self.web.get(f'/entrar/{token}/'), '/')
        self.assertEqual(self.web.get(f'/entrar/{token}/').status_code, 410)  # una sola vez

    def abrir(self):
        r = self.web.post('/casos/nuevo/', {'titulo': 'Venta de la casa (prueba)', 'procedimiento': PROC, 'rol': 'abogado',
                                            'juzgado': 'Juzgado de prueba', 'expediente': '00001/2026'})
        caso = Caso.objects.get()
        self.assertRedirects(r, f'/casos/{caso.pk}/')
        return caso

    def invitar(self, caso, rol, para):
        r = self.web.post(f'/casos/{caso.pk}/invitar/', {'rol': rol, 'para': para})
        url = re.search(r'value="(http[^"]+/i/[^"]+/)"', r.content.decode()).group(1)
        return url.split('testserver')[1]

    def test_caso_completo(self):
        caso = self.abrir()
        rec = caso.recorridos.get()
        self.assertEqual(trazar(rec)['actual'], ['S_1'])

        # Invitar a la clienta y a otro abogado; cada quien abre su enlace en su teléfono.
        url_cliente = self.invitar(caso, 'cliente', 'Ana Prueba')
        url_abogado = self.invitar(caso, 'abogado', 'Lic. Segundo Prueba')
        cliente, otro, intruso = Client(), Client(), Client()
        self.assertContains(cliente.get(url_cliente), 'Entrar al caso')
        self.assertRedirects(cliente.post(url_cliente, {'nombre': 'Ana Prueba'}), f'/casos/{caso.pk}/')
        self.assertRedirects(otro.post(url_abogado, {'nombre': 'Lic. Segundo Prueba'}), f'/casos/{caso.pk}/')
        # El enlace ya abierto no sirve en otro teléfono, pero sí en el de quien lo abrió.
        self.assertEqual(intruso.get(url_cliente).status_code, 410)
        self.assertRedirects(cliente.get(url_cliente), f'/casos/{caso.pk}/')
        self.assertEqual(intruso.get(f'/casos/{caso.pk}/').status_code, 403)
        self.assertEqual(Participante.objects.filter(caso=caso).count(), 3)

        # Paso 1 le toca a la familia: la clienta lo marca desde su vista sencilla.
        vista = cliente.get(f'/casos/{caso.pk}/').content.decode()
        self.assertIn('Este paso te toca a ti', vista)
        self.assertNotIn('Mis notas privadas', vista)
        cliente.post(f'/casos/{caso.pk}/registrar/', {'recorrido': rec.pk, 'nodo': 'S_1', 'resultado': 'done', 'nota': 'Ya junté todo'})
        # La clienta no puede registrar pasos del abogado.
        self.assertEqual(cliente.post(f'/casos/{caso.pk}/registrar/', {'recorrido': rec.pk, 'nodo': 'S_2', 'resultado': 'done'}).status_code, 403)

        # Paso 2 (abogado), con una nota privada que la clienta no ve.
        self.web.post(f'/casos/{caso.pk}/registrar/', {'recorrido': rec.pk, 'nodo': 'S_2', 'resultado': 'done', 'prueba': 'Certificado folio 123'})
        self.web.post(f'/casos/{caso.pk}/nota/', {'texto': 'Nota privada de prueba'})
        self.assertNotContains(cliente.get(f'/casos/{caso.pk}/'), 'Nota privada de prueba')
        self.assertNotContains(otro.get(f'/casos/{caso.pk}/'), 'Nota privada de prueba')
        self.assertContains(self.web.get(f'/casos/{caso.pk}/'), 'Nota privada de prueba')

        # Un hecho que se sabe desde antes (¿Hay dictamen?) ya elige esa rama más adelante.
        rec.refresh_from_db()
        self.web.post(f'/casos/{caso.pk}/contestar/', {'recorrido': rec.pk, 'nodo': 'S_4', 'valor': 'Sin dictamen', 'fuente': 'Dicho por la familia'})
        self.assertEqual(rec.eventos[-1]['step'], 'S_2')  # todavía no llega ahí: solo se guarda el hecho

        # Tomar una rama: el registro sí tiene gravamen.
        self.assertEqual(trazar(Recorrido.objects.get(pk=rec.pk))['actual'], ['Q_S_2'])
        pagina = self.web.get(f'/casos/{caso.pk}/').content.decode()
        self.assertIn('A dónde puede ir', pagina)
        self.assertIn('Sí hay', pagina)
        self.assertIn('No hay', pagina)
        self.web.post(f'/casos/{caso.pk}/contestar/', {'recorrido': rec.pk, 'nodo': 'Q_S_2', 'valor': 'Sí hay', 'fuente': 'Certificado'})
        t = trazar(Recorrido.objects.get(pk=rec.pk))
        self.assertEqual(t['actual'], ['S_3'])
        self.assertEqual(t['problemas'], [])

        # Paso 3 (la autoridad) queda en espera: el caso espera a la autoridad.
        self.web.post(f'/casos/{caso.pk}/registrar/', {'recorrido': rec.pk, 'nodo': 'S_3', 'resultado': 'waiting', 'nota': 'Pedido el saldo'})
        tablero = self.web.get('/').content.decode()
        self.assertIn('espera a la autoridad', tablero)  # el caso cambió hoy; su etiqueta dice a quién espera
        self.assertIn('Venta de la casa (prueba)', tablero)

        # Lo que sigue después de S_3 ya se sabe por el hecho: Sin dictamen → Negociar.
        pagina = self.web.get(f'/casos/{caso.pk}/').content.decode()
        self.assertIn('ya se sabe', pagina)

        # Plazo y reporte con la marca del despacho.
        Plazo.objects.create(caso=caso, tipo='cita', cuando=timezone.now() + timezone.timedelta(days=2), titulo='Cita de prueba')
        rep = self.web.get(f'/casos/{caso.pk}/reporte/').content.decode()
        self.assertIn('Despacho de Prueba', rep)
        self.assertIn('Pedir el saldo', rep)
        self.assertIn('wa.me', rep)
        self.assertNotIn('Nota privada de prueba', rep)
        self.assertContains(cliente.get(f'/casos/{caso.pk}/reporte/'), 'Cita de prueba')

        # Enlace para ver sin cuenta.
        r = self.web.post(f'/casos/{caso.pk}/compartir/', follow=True)
        ver = re.search(r'/v/[^/\s<"]+/', r.content.decode()).group(0)
        self.assertContains(Client().get(ver), 'Pedir el saldo')
        self.assertNotContains(Client().get(ver), 'Ana Prueba')

    def test_historia_solo_crece_y_formato_core(self):
        caso = self.abrir()
        rec = caso.recorridos.get()
        rec.agregar({'step': 'S_1', 'result': 'done', 'by': 'x'})
        run = rec.como_run('Lic. Prueba Medina')
        self.assertEqual(set(run), {'procedure', 'version', 'run', 'subject', 'by', 'started', 'ended', 'outcome', 'events'})
        self.assertEqual([e['step'] for e in run['events']], ['Start', 'S_1'])
        with self.assertRaises(Exception):
            rec.agregar({'step': 'S_2', 'result': 'listo'})  # solo los cinco resultados de CORE.md

    def test_lo_personal_va_cifrado(self):
        caso = self.abrir()
        caso.recorridos.get().agregar({'step': 'S_1', 'result': 'done', 'note': 'nota secreta'})
        with connection.cursor() as cur:
            cur.execute('select titulo, expediente from seguimiento_caso')
            titulo, expediente = cur.fetchone()
            cur.execute('select eventos from seguimiento_recorrido')
            eventos = cur.fetchone()[0]
            cur.execute('select nombre from seguimiento_persona')
            nombres = [r[0] for r in cur.fetchall()]
        self.assertNotIn('Venta', titulo)
        self.assertNotIn('00001', expediente)
        self.assertNotIn('secreta', eventos)
        self.assertFalse(any('Prueba' in n for n in nombres))

    def test_invitacion_revocada_y_rol_abogado(self):
        caso = self.abrir()
        url = self.invitar(caso, 'gestor', 'Gestor Prueba')
        Invitacion.objects.update(revocada=True)
        self.assertEqual(Client().get(url).status_code, 404)
        gestor = Client()
        url = self.invitar(caso, 'gestor', 'Gestor Prueba')
        gestor.post(url, {'nombre': 'Gestor Prueba'})
        # Un gestor puede invitar, pero no a otro abogado.
        self.assertEqual(gestor.post(f'/casos/{caso.pk}/invitar/', {'rol': 'abogado', 'para': 'X'}).status_code, 403)


class FichasDelCatalogo(TestCase):
    def test_las_fichas_con_ramas_se_pueden_seguir(self):
        """Toda ficha escrita a mano que se ramifica se puede abrir como caso, y su paso inicial se encuentra."""
        catalogo._indice.cache_clear()
        con_ramas = [o for o in catalogo.buscar('', 2000) if o['ramas']]
        self.assertTrue(con_ramas)
        persona = Persona.objects.create(nombre='Prueba')
        for o in con_ramas:
            titulo, revisado, xml, pasos = catalogo.preparar(o['id'])
            caso = Caso.objects.create(titulo=titulo, creado_por=persona)
            r = Recorrido.objects.create(caso=caso, procedimiento=o['id'], titulo=titulo, diagrama=xml, pasos=pasos, etiqueta='x')
            self.assertTrue(trazar(r)['actual'], o['id'])


@override_settings(CASOS_PROCEDIMIENTOS=[settings.REPO / 'procedimientos', PRUEBA])
class VistaDelClienteConGestor(TestCase):
    """Cuando el caso lo lleva una oficina que coordina (gestor), el cliente no lee «tu abogado»."""

    def setUp(self):
        catalogo._indice.cache_clear()
        catalogo.ficha.cache_clear()
        self.gestor = Persona.objects.create(nombre='Gestor Prueba', despacho='Oficina de Prueba', contacto_despacho='664 000 0001')
        self.web = Client()
        self.web.get(f'/entrar/{Entrada.crear(self.gestor)}/')
        self.web.post('/casos/nuevo/', {'titulo': 'Venta (prueba gestor)', 'procedimiento': PROC, 'rol': 'gestor'})
        self.caso = Caso.objects.get()
        r = self.web.post(f'/casos/{self.caso.pk}/invitar/', {'rol': 'cliente', 'para': 'Ana Prueba'})
        url = re.search(r'value="(http[^"]+/i/[^"]+/)"', r.content.decode()).group(1).split('testserver')[1]
        self.cliente = Client()
        self.cliente.post(url, {'nombre': 'Ana Prueba'})

    def test_nombra_a_la_oficina_y_no_a_un_abogado(self):
        vista = self.cliente.get(f'/casos/{self.caso.pk}/').content.decode()
        self.assertIn('Te lleva: Gestor Prueba · Oficina de Prueba', vista)
        self.assertIn('Lo que hizo Oficina de Prueba', vista)
        self.assertIn('Avisar a Oficina de Prueba', vista)
        for frase in ('tu abogado', 'mi abogado'):
            self.assertNotIn(frase, vista.lower())

    def test_comentarios_llegan_al_equipo_y_no_salen_en_la_vista_del_cliente(self):
        r = self.cliente.post(f'/casos/{self.caso.pk}/comentario/', {'texto': 'Me gustaría ver las fechas en calendario'})
        self.assertRedirects(r, f'/casos/{self.caso.pk}/#comentarios', fetch_redirect_response=False)
        self.assertContains(self.web.get(f'/casos/{self.caso.pk}/'), 'Me gustaría ver las fechas en calendario')
        self.assertNotContains(self.cliente.get(f'/casos/{self.caso.pk}/'), 'Me gustaría ver las fechas en calendario')
        self.assertEqual(Client().post(f'/casos/{self.caso.pk}/comentario/', {'texto': 'x'}).status_code, 403)
