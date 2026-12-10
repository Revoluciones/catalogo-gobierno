"""Casos: una situación real que sigue uno o más procedimientos del catálogo, con las personas que trabajan en ella.

Cada procedimiento que sigue un caso es un Recorrido con la forma de un *run* de CORE.md: una lista de eventos que
solo crece ({at, step, result, by, answer, note, problem, evidence}). El estado de cada paso no se guarda: se calcula
de los eventos (recorridos.trazar), así la historia y el estado nunca se contradicen.

Lo que identifica a una persona (nombres, contacto, notas, hechos, historia) va cifrado (cifrado.py).
"""
import hashlib
import secrets

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from .cifrado import JSONCifrado, TextoCifrado

RESULTADOS = {'done': 'Hecho', 'skipped': 'Se saltó', 'failed': 'No se pudo', 'waiting': 'En espera',
              'off-procedure': 'Fuera del procedimiento'}
ROLES = [('abogado', 'Abogado o abogada'), ('gestor', 'Gestor'), ('cliente', 'Cliente'), ('familia', 'Familia'),
         ('observador', 'Solo ver')]
EQUIPO = {'abogado', 'gestor'}  # ven todo el caso; cliente, familia y observador ven la vista sencilla
MAX_EVENTOS = 500


def huella(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Persona(models.Model):
    """Alguien que usa Casos desde uno o más teléfonos. No hay contraseña: entra con su enlace de invitación."""
    nombre = TextoCifrado()
    despacho = TextoCifrado(blank=True, default='', help_text='Va en los reportes para el cliente, en vez de nuestra marca.')
    contacto_despacho = TextoCifrado(blank=True, default='', help_text='Teléfono o correo que ve el cliente en el reporte.')
    creada = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return self.nombre


class Caso(models.Model):
    ESTADOS = [('abierto', 'Abierto'), ('espera', 'En espera'), ('cerrado', 'Cerrado')]
    ESPERA = [('auto', 'Según el paso actual'), ('cliente', 'Espera al cliente'), ('autoridad', 'Espera a la autoridad'),
              ('despacho', 'Le toca al despacho')]
    titulo = TextoCifrado(help_text='Por ejemplo: «Venta de la casa con crédito Infonavit».')
    estado = models.CharField(max_length=8, choices=ESTADOS, default='abierto')
    espera = models.CharField(max_length=10, choices=ESPERA, default='auto')
    juzgado = TextoCifrado(blank=True, default='')
    expediente = TextoCifrado(blank=True, default='')
    creado_por = models.ForeignKey(Persona, on_delete=models.PROTECT, related_name='casos_creados')
    abierto = models.DateTimeField(default=timezone.now)
    cerrado = models.DateTimeField(null=True, blank=True)
    movido = models.DateTimeField(default=timezone.now, help_text='Último movimiento, para el tablero.')
    compartir_huella = models.CharField(max_length=64, blank=True, default='')
    compartir_vence = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-movido']

    def __str__(self):
        return self.titulo

    def anotar(self, persona, que, detalle=''):
        """Agrega un movimiento a la historia del caso (lo que no es un paso de un procedimiento)."""
        Movimiento.objects.create(caso=self, por=persona, que=que, detalle=detalle)
        self.movido = timezone.now()
        self.save(update_fields=['movido'])

    def nuevo_enlace_compartir(self, dias=30):
        token = secrets.token_urlsafe(24)
        self.compartir_huella, self.compartir_vence = huella(token), timezone.now() + timezone.timedelta(days=dias)
        self.save(update_fields=['compartir_huella', 'compartir_vence'])
        return token


class Participante(models.Model):
    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name='participantes')
    persona = models.ForeignKey(Persona, on_delete=models.CASCADE, related_name='participaciones')
    rol = models.CharField(max_length=10, choices=ROLES)
    desde = models.DateTimeField(default=timezone.now)
    activo = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['caso', 'persona'], name='participante_unico')]

    @property
    def equipo(self):
        return self.rol in EQUIPO


class Invitacion(models.Model):
    """Un enlace para entrar a un caso con un rol. Solo se guarda la huella del token.

    Funciona hasta que alguien lo abre; desde ahí solo sirve en ese mismo teléfono (la sesión de esa persona).
    """
    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name='invitaciones')
    rol = models.CharField(max_length=10, choices=ROLES)
    para = TextoCifrado(help_text='A quién se la mandas, para reconocerla en la lista.')
    huella = models.CharField(max_length=64, unique=True)
    creada_por = models.ForeignKey(Persona, on_delete=models.PROTECT, related_name='+')
    creada = models.DateTimeField(default=timezone.now)
    vence = models.DateTimeField()
    abierta = models.DateTimeField(null=True, blank=True)
    abierta_por = models.ForeignKey(Persona, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    revocada = models.BooleanField(default=False)

    @classmethod
    def crear(cls, caso, rol, para, por, dias=14):
        token = secrets.token_urlsafe(24)
        inv = cls.objects.create(caso=caso, rol=rol, para=para, huella=huella(token), creada_por=por,
                                 vence=timezone.now() + timezone.timedelta(days=dias))
        return inv, token


class Recorrido(models.Model):
    """Un procedimiento seguido por un caso: un run de CORE.md. Su historia solo crece."""
    RESULTADOS_FINALES = [('open', 'En curso'), ('done', 'Terminado'), ('stopped', 'Detenido')]
    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name='recorridos')
    procedimiento = models.CharField(max_length=200, help_text='id del procedimiento en el catálogo.')
    revisado = models.CharField(max_length=20, blank=True, help_text='last_checked de la ficha que se siguió.')
    titulo = models.CharField(max_length=300)
    diagrama = models.TextField(help_text='El BPMN de la ficha cuando empezó el recorrido; no cambia aunque la ficha cambie.')
    pasos = models.JSONField(default=dict, help_text='Datos públicos de cada paso de la ficha (quién, qué, documentos).')
    etiqueta = models.CharField(max_length=60)
    empezado = models.DateTimeField(default=timezone.now)
    terminado = models.DateTimeField(null=True, blank=True)
    resultado = models.CharField(max_length=8, choices=RESULTADOS_FINALES, default='open')
    eventos = JSONCifrado(default=list)

    class Meta:
        ordering = ['empezado']

    def agregar(self, evento):
        """Agrega un evento al final. Nunca cambia uno anterior: una corrección es un evento nuevo."""
        if evento.get('result') not in RESULTADOS or not evento.get('step'):
            raise ValidationError('Cada evento necesita un paso y un resultado válido.')
        if len(self.eventos) >= MAX_EVENTOS:
            raise ValidationError(f'Un recorrido guarda hasta {MAX_EVENTOS} eventos.')
        evento = {'at': timezone.now().isoformat(timespec='seconds'), **{k: v for k, v in evento.items() if v not in (None, '', [])}}
        self.eventos = [*self.eventos, evento]
        self.save(update_fields=['eventos'])
        return evento

    def como_run(self, por=''):
        """El recorrido en el formato de CORE.md, el mismo que carga Barda con import_procedure_runs."""
        return {'procedure': self.procedimiento, 'version': self.revisado, 'run': self.etiqueta, 'subject': self.titulo,
                'by': por, 'started': self.empezado.isoformat(timespec='seconds'),
                'ended': self.terminado.isoformat(timespec='seconds') if self.terminado else None,
                'outcome': self.resultado, 'events': self.eventos}


class Hecho(models.Model):
    """Lo que se sabe del caso y elige una rama: la respuesta a la pregunta de una decisión.

    `clave` es el id de la decisión en el diagrama (S_5 o Q_S_2); `valor` es una de las etiquetas de sus flechas
    (el `when` de la ficha). Se puede saber antes de llegar a esa decisión: entonces el caso ya muestra la rama.
    """
    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name='hechos')
    recorrido = models.ForeignKey(Recorrido, on_delete=models.CASCADE, related_name='hechos')
    clave = models.CharField(max_length=60)
    pregunta = models.CharField(max_length=300)
    valor = TextoCifrado()
    fuente = TextoCifrado(blank=True, default='')
    por = models.ForeignKey(Persona, on_delete=models.PROTECT, related_name='+')
    cuando = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['cuando']


class Plazo(models.Model):
    TIPOS = [('audiencia', 'Audiencia'), ('plazo', 'Plazo legal'), ('cita', 'Cita'), ('entrega', 'Entrega')]
    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name='plazos')
    tipo = models.CharField(max_length=10, choices=TIPOS)
    cuando = models.DateTimeField()
    titulo = TextoCifrado()
    fuente = TextoCifrado(blank=True, default='', help_text='El acuerdo, la ley o el aviso de donde sale la fecha.')
    paso = models.CharField(max_length=60, blank=True, default='')
    para_cliente = models.BooleanField(default=True, help_text='El cliente lo ve en su vista y en el reporte.')
    cumplido = models.BooleanField(default=False)

    class Meta:
        ordering = ['cuando']


class Nota(models.Model):
    """Privada: solo la ve quien la escribió."""
    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name='notas')
    autor = models.ForeignKey(Persona, on_delete=models.CASCADE, related_name='+')
    texto = TextoCifrado()
    cuando = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-cuando']


class Movimiento(models.Model):
    """Historia del caso fuera de los pasos: invitaciones, hechos, plazos, reportes. Solo crece."""
    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name='movimientos')
    por = models.ForeignKey(Persona, null=True, on_delete=models.SET_NULL, related_name='+')
    que = models.CharField(max_length=40)
    detalle = TextoCifrado(blank=True, default='')
    cuando = models.DateTimeField(default=timezone.now)
    para_cliente = models.BooleanField(default=True)

    class Meta:
        ordering = ['-cuando']


class Entrada(models.Model):
    """Enlace para entrar por primera vez a una cuenta (lo crea `manage.py nueva_cuenta`). Se usa una vez."""
    persona = models.ForeignKey(Persona, on_delete=models.CASCADE, related_name='entradas')
    huella = models.CharField(max_length=64, unique=True)
    vence = models.DateTimeField()
    usada = models.DateTimeField(null=True, blank=True)

    @classmethod
    def crear(cls, persona, dias=7):
        token = secrets.token_urlsafe(24)
        cls.objects.create(persona=persona, huella=huella(token), vence=timezone.now() + timezone.timedelta(days=dias))
        return token
