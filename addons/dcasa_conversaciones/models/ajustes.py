"""Ajustes de Juan: un solo registro (singleton) que edita la dueña.

Los valores por defecto son las decisiones de la dueña (docs/JUAN.md y
docs/auditoria/ronda7/crm-whatsapp.md, «Decisiones de la dueña»; en esta copia, las de Baby Caleb en
docs/BABY_CALEB.md): atiende 24/7, nombre público «Baby Caleb Panamá», seguimiento a las 5 h y a los 5 días
(máximo 2, solo en horario laboral),
horario laboral de 8:00 a 17:00 todos los días (hora de Panamá), tope de IA de 30 USD al mes.

Los SECRETOS (``JUAN_ODOO_TOKEN``, ``JUAN_WORKER_TOKEN``) no se guardan aquí: viven en variables
de entorno del contenedor (o, como alternativa, en parámetros del sistema) y esta pantalla solo
dice si están puestos, nunca los muestra.
"""
import logging
import os
import re
from datetime import timedelta
from urllib.parse import urlsplit

from odoo import api, fields, models
from odoo.addons.dcasa_base import sin_itbms
from odoo.exceptions import AccessError, UserError, ValidationError

from . import envio_regiones as ER
from . import horario as H
from .tienda import frase_solo_en_linea

_logger = logging.getLogger(__name__)

# El enlace de cobro del Yappy comercial (decisión del dueño, 2026-12-02: el 95 % de las clientas paga con Yappy). Solo
# ese dominio: un enlace de pago cambiado es una estafa clásica, así que nada más pasa (aquí y en el Worker).
HOST_YAPPY = 'link.yappy.com.pa'
MAX_ENLACE_PAGO = 300
# UN recordatorio de pago después de darle el enlace (decisión del dueño, 2026-12-02): a los 75 minutos, que se cambian
# en Ajustes de Juan. Siempre antes del primer seguimiento (5 h): nunca chocan.
RECORDATORIO_PAGO_MINUTOS = 75
# Cancelación de las cotizaciones del asistente (pedido del dueño, 2026-12-04, punto 1.8): a los 5 días; las que tienen
# fecha de pago (la quincena), 2 días después de esa fecha.
COTIZACION_DIAS_ABIERTA = 5
COTIZACION_DIAS_TRAS_FECHA_PAGO = 2
MAX_DIAS_TRAS_FECHA_PAGO = 15
# El envío al interior por agencia (pedido del jefe, 2026-12-04, punto 3.5, con lo que escribió el dueño el 2026-12-08
# en la entrada «Envíos y delivery» del conocimiento: «al interior y Chepo, por Ferguson; el motorizado cobra $2.50 por
# llevarlo a la agencia, que van como el delivery, y la clienta paga a Ferguson al retirar»). Se cambian en Ajustes de
# Juan o por Brian (``cambiar_envio_por_agencia``, pide confirmación); con el monto en 0, no se ofrece.
# Las listas de lugares del envío por región (2026-12-17), por región de ``envio_regiones.py``.
CAMPOS_REGIONES = {ER.AGENCIA: 'envio_agencia_lugares', ER.AMBAS: 'envio_ambas_lugares',
                   ER.SIN_ENVIO: 'envio_sin_envio_lugares'}
ENVIO_AGENCIA_NOMBRE = 'Ferguson'
ENVIO_AGENCIA_MONTO = 2.5
MAX_ENVIO_AGENCIA_NOMBRE = 60
RECORDATORIO_PAGO_MINIMO = 15
RECORDATORIO_PAGO_MAXIMO = 240
# Los datos para transferencia (decisión del dueño, 2026-12-04: «Transferencia: ¿Caleb puede dar los datos de la
# cuenta? → Sí puede»). Banco, tipo de cuenta, número y titular, en texto; el Worker los deja salir solo tal cual
# (juan/src/dcasa/salvaguardas.ts, ``cuentasAjenas``), así que aquí no entra un enlace ni un texto sin número de cuenta.
MAX_DATOS_TRANSFERENCIA = 400
MIN_DIGITOS_CUENTA = 8
# Una secuencia de dígitos con guiones o espacios sueltos («04-01-01-123456-7», «0401 0112 3456»), que no esté pegada a
# letras, a otros números, a un «$» ni a un «+» (S00042, $52.75 y +507 no cuentan). La misma forma que usa el Worker.
RE_NUMERO_LARGO = re.compile(r'(?<![\w$/.,+-])\d(?:[ -]?\d)+(?![\w/]|[.,]\d)')
RE_CELULAR_PANAMA = re.compile(r'(?:507)?6\d{7}')
RE_ENLACE = re.compile(r'https?:|www\.|://|\b[a-z0-9-]+(?:\.[a-z0-9-]+)+/', re.IGNORECASE)


def enlace_yappy_valido(texto):
    """¿Es un enlace de cobro de Yappy (``https://link.yappy.com.pa/…``)? Sin espacios, sin usuario, sin puerto y con
    algo después del dominio."""
    enlace = (texto or '').strip()
    if not enlace or len(enlace) > MAX_ENLACE_PAGO or any(c.isspace() for c in enlace):
        return False
    try:
        partes = urlsplit(enlace)
        puerto = partes.port
    except ValueError:
        return False
    return (partes.scheme == 'https' and partes.netloc.lower() == HOST_YAPPY and puerto is None
            and partes.path not in ('', '/'))


def limpiar_datos_transferencia(texto):
    """Los datos para transferencia como se guardan y se dan: cada línea sin espacios de más y sin líneas vacías."""
    lineas = (' '.join(linea.split()) for linea in (texto or '').splitlines())
    return '\n'.join(linea for linea in lineas if linea)


def numeros_de_cuenta(texto):
    """Los números que parecen de cuenta: 8 dígitos o más (con o sin guiones o espacios), sin contar un celular de
    Panamá. Solo los dígitos."""
    salida = []
    for encontrado in RE_NUMERO_LARGO.finditer(texto or ''):
        digitos = re.sub(r'\D', '', encontrado.group())
        if len(digitos) >= MIN_DIGITOS_CUENTA and not RE_CELULAR_PANAMA.fullmatch(digitos):
            salida.append(digitos)
    return salida


def problema_datos_transferencia(texto):
    """``None`` si los datos para transferencia sirven; si no, qué les pasa: ``'largo'``, ``'enlace'`` o
    ``'sin_cuenta'`` (el texto para la persona lo pone ``_texto_problema_datos_transferencia``)."""
    datos = limpiar_datos_transferencia(texto)
    if len(datos) > MAX_DATOS_TRANSFERENCIA:
        return 'largo'
    if RE_ENLACE.search(datos):
        return 'enlace'
    if not numeros_de_cuenta(datos):
        return 'sin_cuenta'
    return None


CANALES = [
    ('whatsapp_qr', 'WhatsApp (QR)'),
    ('whatsapp_cloud', 'WhatsApp (API oficial)'),
    ('telegram', 'Telegram'),
    ('messenger', 'Messenger'),
    ('instagram', 'Instagram'),
]
# Dónde se enciende cada canal. WhatsApp por QR y Telegram (pruebas y avisos) arrancan prendidos;
# la API oficial de WhatsApp (plan B), Messenger e Instagram quedan apagados hasta que se activen.
CANALES_PRENDIDOS = {'whatsapp_qr', 'telegram'}

# Los canales cuyo id externo es un celular (E.164 sin «+»).
CANALES_CON_CELULAR = {'whatsapp_qr', 'whatsapp_cloud'}

# Cuánto calla el asistente cuando una persona atiende (2026-12-19). «minutos» con 0 = hasta que lo devuelvan (como
# antes). El tope es el del Worker (14 días).
MODOS_DE_PAUSA = [
    ('minutos', 'Unos minutos'),
    ('resto_del_dia', 'El resto del día'),
    ('hasta_devolver', 'Hasta que lo devuelvan'),
]
MAX_PAUSA_MINUTOS = 60 * 24 * 14

DIAS_CAMPOS = [
    ('dia_domingo', 0), ('dia_lunes', 1), ('dia_martes', 2), ('dia_miercoles', 3),
    ('dia_jueves', 4), ('dia_viernes', 5), ('dia_sabado', 6),
]

PARAM_URL = 'dcasa_conversaciones.juan_url'
PARAM_TOKEN_ODOO = 'dcasa_conversaciones.juan_odoo_token'
PARAM_TOKEN_WORKER = 'dcasa_conversaciones.juan_worker_token'
ENV_URL = 'JUAN_URL'
ENV_TOKEN_ODOO = 'JUAN_ODOO_TOKEN'
ENV_TOKEN_WORKER = 'JUAN_WORKER_TOKEN'
LARGO_MINIMO_TOKEN = 32

PROVEEDORES_IA = [('anthropic', 'Anthropic (Claude)'), ('meta', 'Meta (Muse)'), ('openai', 'OpenAI')]
# Modelos por defecto (rápido, inteligente) de cada proveedor. OpenAI queda vacío a propósito: no se inventa un
# nombre de modelo; la dueña lo escribe (y el formulario no deja guardar sin él).
# Meta: Muse Ember 1.1 en los dos (pedido del dueño, 2026-12-14: «en vez de Muse Spark usaremos Ember»). La
# documentación oficial (dev.meta.ai/docs/choose-a-model y /docs/muse-ember, leídas el 2026-12-14) lo da como el
# modelo de bajo costo para conversar y llamar herramientas, en modo estándar (no entrena con los mensajes) y con el
# mismo cuerpo de petición que Muse Spark. Es solo el valor para una configuración nueva: un modelo ya guardado en
# Odoo nunca se cambia por este.
MODELOS_POR_PROVEEDOR = {
    'anthropic': ('claude-haiku-4-5', 'claude-sonnet-5-5'),
    'meta': ('muse-ember-1.1', 'muse-ember-1.1'),
    'openai': ('', ''),
}
# La forma del nombre de un modelo de cada proveedor: la misma que exige el Worker (juan/src/config.ts,
# FORMA_DE_MODELO). Un nombre con otra forma el Worker lo descarta en silencio y usa el de fábrica; aquí se avisa antes.
FORMA_DE_MODELO = {
    'anthropic': re.compile(r'claude-[a-z0-9.-]{3,60}'),
    'meta': re.compile(r'muse-[a-z0-9.-]{3,60}'),
    'openai': re.compile(r'(?:gpt|chatgpt|o\d)[a-z0-9.-]{0,60}'),
}
COMO_EMPIEZA_EL_MODELO = {'anthropic': '«claude-»', 'meta': '«muse-»', 'openai': '«gpt», «chatgpt» u «o» y un número'}
# Los modelos de Meta en modo estándar que publica la documentación oficial (dev.meta.ai/docs/choose-a-model,
# 2026-12-14). Los «contributor» (entrenan con los mensajes) Meta los retira el 16 de diciembre de 2026 a las 8 a. m.
# hora del Pacífico y desde entonces no contestan: ya no se pueden elegir.
MODELOS_DE_META = ('muse-ember-1.1', 'muse-ember-1.0', 'muse-spark-1.3', 'muse-spark-1.2', 'muse-spark-1.1')
# Elegir la IA de una lista (para el principal y para el respaldo): proveedor, modelo rápido y modelo inteligente.
# «otro» = la dueña escribe los modelos a mano; «ninguno» (solo el respaldo) = sin respaldo.
ATAJOS_IA = {
    'meta_ember': ('meta', 'muse-ember-1.1', 'muse-ember-1.1'),
    'meta_ember_spark': ('meta', 'muse-ember-1.1', 'muse-spark-1.3'),
    'meta_spark': ('meta', 'muse-spark-1.3', 'muse-spark-1.3'),
    'anthropic': ('anthropic', *MODELOS_POR_PROVEEDOR['anthropic']),
}
OPCIONES_ATAJO_IA = [
    ('meta_ember', 'Meta: Muse Ember 1.1 en los dos (el más económico de Meta)'),
    ('meta_ember_spark', 'Meta: Ember 1.1 para lo rápido y Spark 1.3 para lo difícil'),
    ('meta_spark', 'Meta: Muse Spark 1.3 en los dos'),
    ('anthropic', 'Anthropic (Claude): los modelos de fábrica'),
    ('otro', 'Otro: escribo los modelos abajo'),
]
OPCIONES_ATAJO_RESPALDO = [('ninguno', 'Sin respaldo'), *OPCIONES_ATAJO_IA]
CAMPOS_IA = {
    'principal': ('proveedor_ia', 'modelo_rapido', 'modelo_inteligente'),
    'respaldo': ('proveedor_respaldo_ia', 'modelo_rapido_respaldo', 'modelo_inteligente_respaldo'),
}
NIVELES_IA = ('rapido', 'inteligente')
TIPOS_PRECIO = ('entrada', 'salida', 'cache')
# El precio de cada modelo (entrada, salida, caché), por campo de modelo.
PRECIO_DEL_MODELO = {
    f'modelo_{nivel}{sufijo}': tuple(f'precio_{prefijo}{nivel}_{tipo}_usd_mtok' for tipo in TIPOS_PRECIO)
    for prefijo, sufijo in (('', ''), ('respaldo_', '_respaldo')) for nivel in NIVELES_IA
}
MAX_LECCIONES = 20
MAX_LARGO_LECCION = 300
# «Volver a pedir» (decisión del dueño, 2026-12-02; models/recompra.py): a los 20 días del pago, de 7 a 90.
DIAS_RECOMPRA = 20
MIN_DIAS_RECOMPRA, MAX_DIAS_RECOMPRA = 7, 90
# «Máximo de clientes esperándole a la vez» (reparto): de 0 (sin límite) a esto.
MAX_ESPERANDO_A_LA_VEZ = 50

# Baby Caleb (decisión del dueño, 2026-11-24): el asistente saluda como la tienda, con el saludo de su CRM, sin nombre
# propio («Juan» es solo el nombre interno).
# El primer mensaje es corto; el aviso largo de privacidad no se manda por el chat (vive en la política del sitio).
# Lo que no cambia: Juan nunca afirma ser humano y, si alguien pregunta de verdad, dice que es el asistente virtual.
# El dueño de Baby Caleb, 2026-12-02: el asistente de las clientas se llama «Caleb» (antes, sin nombre propio).
NOMBRE_ASISTENTE = 'Caleb'
BIENVENIDA = "Buenas, un gusto atenderle. Soy Caleb, de Baby Caleb Panamá 👼🏻"
# Un nombre de verdad: letras, espacios, apóstrofo o guion, de 2 a 30 caracteres (va dentro del prompt). El Worker lo
# vuelve a revisar con la misma regla (juan/src/config.ts › nombreDeAsistente) y, si no pasa, habla sin nombre propio.
RE_NOMBRE_ASISTENTE = re.compile(r"^[^\W\d_][^\W\d_ '’-]*(?:[ '’-]+[^\W\d_]+)*$")
# Comentarios de Instagram y Facebook (2026-11-12, la dueña: «Corto y lo demás por privado»). Lo público nunca lleva
# nada que escriba quien comenta, ni su nombre (decisión del coordinador, 2.ª vuelta de la revisión, 2026-11-13): sin
# {nombre}.
# De usted, como habla Caleb (lote del jefe, 3.11, 2026-12-04; antes «Te escribimos»). Solo la fábrica: el texto
# guardado en producción no cambia solo.
TEXTO_PUBLICO_COMENTARIOS = '¡Hola! Le escribimos por mensaje directo con los detalles.'
MAX_TEXTO_PUBLICO_COMENTARIOS = 300
MAX_TOPE_COMENTARIOS_HORA = 200
# Por persona y por 24 horas (revisión del 2026-11-13): 1 respuesta pública y 3 privadas, en comentarios distintos.
MAX_COMENTARIOS_POR_PERSONA = 10
# Una dirección web, con esquema o sin él («https://…», «www.…», «bit.ly/x», «tienda.com/ofertas», un correo): algo
# con forma de dominio que no esté pegado a otra letra. Igual que el Worker (juan/src/config.ts → DIRECCION_WEB).
RE_DIRECCION_WEB = re.compile(
    r'https?://|www\.|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,24}(?![\w-])', re.IGNORECASE)
# Que la frase «quede bien»: empieza con una letra o una cifra (o con ¡ ¿ « " ( delante) y sin pares vacíos como «¡!».
RE_BUEN_INICIO = re.compile(r'^[¡¿«"(]?[^\W_]')
RE_PAR_VACIO = re.compile(r'¡\s*!|¿\s*\?|\(\s*\)|«\s*»')


def quitar_nombre(texto):
    """Quita un ``{nombre}`` de antes sin dejar la frase rota (igual que el Worker: ``quitarNombre`` en config.ts).

    «¡Hola, {nombre}! Te escribimos…» → «¡Hola! Te escribimos…»; «{nombre}: te escribimos» → «Te escribimos»;
    «¡{nombre}, gracias!» → «¡Gracias!»."""
    if '{nombre}' not in (texto or ''):
        return texto
    t = re.sub(r'([^\W\d_])\s+\{nombre\}\s*,', r'\1,', texto)
    t = re.sub(r',\s*\{nombre\}', '', t)
    t = re.sub(r'\{nombre\}\s*,\s*', '', t)
    t = re.sub(r'\s*\{nombre\}', '', t)
    t = RE_PAR_VACIO.sub(' ', t)
    t = re.sub(r'\s+([!?.,:;])', r'\1', t)
    t = re.sub(r'\s+', ' ', t).strip()
    t = re.sub(r'^[\s:;,.!?\-–—]+', '', t)
    t = re.sub(r'^([¡¿«"(]?)\s+', r'\1', t)
    letra = re.search(r'[^\W\d_]', t)
    return t[:letra.start()] + t[letra.start()].upper() + t[letra.start() + 1:] if letra else t


def modelo_retirado(modelo):
    """Un modelo «contributor» de Meta: retirado el 16 de diciembre de 2026 (dev.meta.ai/docs/pricing-rate-limits)."""
    return 'contributor' in (modelo or '').lower()


def modelo_con_forma(proveedor, modelo):
    """El nombre tiene la forma de un modelo de ese proveedor (la que exige el Worker)."""
    forma = FORMA_DE_MODELO.get(proveedor)
    return bool(forma and forma.fullmatch((modelo or '').strip()))


def atajo_de(proveedor, rapido, inteligente):
    """La opción de la lista que corresponde a este proveedor y estos modelos, o «otro»."""
    elegido = (proveedor or '', (rapido or '').strip(), (inteligente or '').strip())
    return next((clave for clave, valores in ATAJOS_IA.items() if valores == elegido), 'otro')


def problema_de_modelos(env, proveedor, rapido, inteligente, papel='principal'):
    """Qué está mal en estos modelos, en palabras de la dueña, o '' si sirven (el formulario, Brian y el MCP)."""
    quien = env._('del respaldo') if papel == 'respaldo' else env._('principal')
    nombre = dict(PROVEEDORES_IA).get(proveedor, proveedor or '')
    for escrito in (rapido, inteligente):
        modelo = (escrito or '').strip()
        if not modelo:
            return env._('Escribe el modelo rápido y el inteligente %(quien)s (%(proveedor)s). Para OpenAI no hay uno '
                         'por defecto: pon el que quieras usar.', quien=quien, proveedor=nombre)
        if modelo_retirado(modelo):
            return env._('«%(modelo)s» es un modelo «contributor»: Meta los retira el 16 de diciembre de 2026 y desde '
                         'entonces no contestan. Elige otro, p. ej. %(ejemplo)s.',
                         modelo=modelo, ejemplo=MODELOS_POR_PROVEEDOR['meta'][0])
        if not modelo_con_forma(proveedor, modelo):
            return env._('«%(modelo)s» no es un modelo de %(proveedor)s (%(quien)s): su nombre empieza por '
                         '%(comienzo)s, en minúsculas y sin espacios.', modelo=modelo[:100], proveedor=nombre,
                         quien=quien, comienzo=COMO_EMPIEZA_EL_MODELO.get(proveedor, ''))
    return ''


PRIVACIDAD = ""
PALABRAS_PROHIBIDAS = "remate\ncorre\n¡¡\n!!"


class JuanAjustes(models.Model):
    _name = 'dcasa.juan.ajustes'
    _description = 'Ajustes de Juan (conversaciones con clientes)'
    _inherit = ['mail.thread']
    _rec_name = 'nombre_publico'

    nombre_publico = fields.Char(
        'Nombre público', required=True, default='Baby Caleb Panamá', tracking=True,
        help="El nombre del negocio con que habla el asistente («somos …»). «Juan» es solo el nombre interno.")
    nombre_asistente = fields.Char(
        'Nombre del asistente', default=NOMBRE_ASISTENTE, tracking=True,
        help="Cómo se llama el asistente ante los clientes, por WhatsApp, redes y el chat de la web (p. ej. «Caleb»). "
             "Vacío: no tiene nombre propio y habla solo como el negocio (el nombre público). «Juan» y «Andrés» son "
             "solo los nombres "
             "internos.")

    # --- Encendido -----------------------------------------------------------------------------
    bot_activo_global = fields.Boolean(
        'Asistente encendido', default=True, tracking=True,
        help='Apágalo para que el asistente no conteste a nadie (las vendedoras siguen atendiendo).')
    canal_whatsapp_qr = fields.Boolean('WhatsApp (QR)', default=True, tracking=True)
    canal_whatsapp_cloud = fields.Boolean('WhatsApp (API oficial)', default=False, tracking=True)
    canal_telegram = fields.Boolean('Telegram', default=True, tracking=True)
    telegram_abierto = fields.Boolean(
        'Telegram abierto a cualquiera', default=False, tracking=True,
        help='Apagado (de fábrica): Juan solo contesta a la lista de abajo y a quienes vincularon Brian. Encendido: '
             'cualquiera que conozca el @ del bot de Juan puede escribirle; cada mensaje gasta IA y puede crear '
             'oportunidades, y si alguien abusa, el límite de tu proveedor de IA se agota y Juan deja de contestar a '
             'los clientes reales. Los clientes escriben por WhatsApp; Telegram es de pruebas.')
    telegram_chats_permitidos = fields.Text(
        'Chats de Telegram con permiso', tracking=True,
        help='Telegram es el canal de PRUEBAS del equipo, no una puerta abierta: Juan solo contesta a los chats de '
             'esta lista y a quienes vincularon su Telegram con Brian. Un chat por línea (el número que da el '
             'comando /miid del bot de Juan). Cualquier otro chat se ignora sin gastar IA.')
    canal_messenger = fields.Boolean('Messenger', default=False, tracking=True)
    canal_instagram = fields.Boolean('Instagram', default=False, tracking=True)

    # --- Comentarios de Instagram y Facebook (2026-11-12) -----------------------------------------
    # Decisiones de la dueña: «Solo los que preguntan», «Corto y lo demás por privado», «Apagado hasta que lo pruebes».
    comentarios_activo = fields.Boolean(
        'Responder comentarios', default=False, tracking=True,
        help='Juan contesta los comentarios de las publicaciones que preguntan algo (precio, talla, si hay, '
             'envío o ganas de comprar): en público, con la frase corta de abajo, y por mensaje privado con la '
             'respuesta completa. No contesta etiquetas de amigos, emojis sueltos, saludos ni elogios. Las quejas no '
             'las contesta: avisa a Gerencia por Telegram y lo deja en la conversación. Si lo apagas, Juan para '
             'enseguida, aunque estuviera a mitad de una respuesta. Viene apagado: enciéndelo cuando lo pruebes. '
             'Necesita Messenger (para Facebook) o Instagram encendidos en «Dónde contesta».')
    comentarios_facebook = fields.Boolean(
        'Comentarios de Facebook', default=True, tracking=True,
        help='Los comentarios de las publicaciones de la página de Facebook (la respuesta privada llega por '
             'Messenger).')
    comentarios_instagram = fields.Boolean(
        'Comentarios de Instagram', default=True, tracking=True,
        help='Los comentarios de las publicaciones de Instagram (la respuesta privada llega a sus mensajes).')
    comentarios_texto_publico = fields.Char(
        'Texto de la respuesta pública', default=TEXTO_PUBLICO_COMENTARIOS, tracking=True,
        help='Lo que Juan escribe debajo del comentario, igual para todos: corto, sin enlaces y sin el nombre de '
             'nadie (lo que ve todo el mundo no lleva nada que escriba quien comenta). Lo demás va por mensaje '
             'privado.')
    comentarios_tope_hora = fields.Integer(
        'Respuestas públicas por hora (máximo)', default=30, tracking=True,
        help='Para que no parezca spam: pasado este número en una hora, Juan sigue respondiendo por privado pero ya no '
             f'en público. 0 = nunca en público. Máximo {MAX_TOPE_COMENTARIOS_HORA}.')
    comentarios_publicas_persona = fields.Integer(
        'Respuestas públicas por persona en 24 horas', default=1, tracking=True,
        help='A una misma persona, Juan le responde en público como mucho estas veces en 24 horas (en comentarios '
             f'distintos); lo de más queda anotado sin responder. 0 = nunca en público. Máximo '
             f'{MAX_COMENTARIOS_POR_PERSONA}.')
    comentarios_privadas_persona = fields.Integer(
        'Respuestas privadas por persona en 24 horas', default=3, tracking=True,
        help='A una misma persona, Juan le responde por privado como mucho estas veces en 24 horas (en comentarios '
             f'distintos); lo de más queda anotado en su conversación sin responder. De 1 a '
             f'{MAX_COMENTARIOS_POR_PERSONA}.')

    # --- Horario del equipo (hora de Panamá): avisos, seguimientos y despacho; no es el horario de un local ----------
    horario_inicio = fields.Float('Desde', default=8.0, tracking=True, help='Hora a la que empieza el horario laboral.')
    horario_fin = fields.Float('Hasta', default=17.0, tracking=True, help='Hora a la que termina el horario laboral.')
    horario_fin_domingo = fields.Float(
        'El domingo cierran a las', default=0.0, tracking=True,
        help='Si el domingo cierran más temprano (o más tarde) que los demás días. 0:00 = a la misma hora que los '
             'demás días.')
    dia_domingo = fields.Boolean('Domingo', default=True)
    dia_lunes = fields.Boolean('Lunes', default=True)
    dia_martes = fields.Boolean('Martes', default=True)
    dia_miercoles = fields.Boolean('Miércoles', default=True)
    dia_jueves = fields.Boolean('Jueves', default=True)
    dia_viernes = fields.Boolean('Viernes', default=True)
    dia_sabado = fields.Boolean('Sábado', default=True)
    zona_horaria = fields.Char('Zona horaria', default=H.ZONA_PANAMA, readonly=True)

    # --- Seguimiento ------------------------------------------------------------------------------
    seguimiento_primero_horas = fields.Float(
        'Primer seguimiento (horas)', default=5.0,
        help='Horas después del último mensaje, si la persona preguntó y no volvió a escribir.')
    seguimiento_segundo_dias = fields.Float(
        'Segundo seguimiento (días)', default=5.0,
        help='Días después del primer seguimiento, si sigue sin responder.')
    seguimiento_mas_adelante_dias = fields.Integer(
        'Si dice «más adelante» (días)', default=7, tracking=True,
        help='A quien dice que compra «luego» o «más adelante» sin decir qué día, el asistente le escribe una sola vez '
             'a estos días. Si dice el día, le escribe ese día. 0 = no se le escribe.')
    seguimiento_solo_horario_laboral = fields.Boolean(
        'Solo en horario laboral', default=True,
        help='Si le toca fuera del horario laboral, espera al siguiente horario laboral.')
    seguimiento_maximo = fields.Integer(
        'Máximo de seguimientos', default=2, tracking=True,
        help='Como máximo cuántos mensajes de seguimiento recibe una persona.')
    # Issue #25: tras una caída, un despliegue o con el asistente apagado, lo vencido salía todo de golpe (de 50 en 50)
    # aunque tuviera días. 6 h aguantan un reinicio, un despliegue (15 a 45 min) o una mañana con el asistente apagado,
    # y cortan lo que ya no tiene sentido mandar (el cron corre cada 15 min: lo normal es llegar con minutos de atraso).
    seguimiento_atraso_maximo_horas = fields.Integer(
        'No enviar seguimientos atrasados más de (horas)', default=6, tracking=True,
        help='Si un seguimiento se atrasa más que esto (el sistema estuvo detenido o el asistente apagado), ya no se '
             'manda tarde: se salta y sigue el siguiente. 0 = mandarlo igual, por atrasado que vaya.')

    # --- IA ---------------------------------------------------------------------------------------
    proveedor_ia = fields.Selection(
        PROVEEDORES_IA, 'Proveedor de IA', default='anthropic', required=True, tracking=True,
        help='Quién pone el modelo que conversa con los clientes. Las claves de acceso NO se guardan en Odoo: '
             'viven solo en el Worker de Juan.')
    proveedor_respaldo_ia = fields.Selection(
        PROVEEDORES_IA, 'Proveedor de respaldo', tracking=True,
        help='Opcional: si el proveedor principal falla, el Worker intenta con este.')
    presupuesto_ia_mensual_usd = fields.Float(
        'Tope de IA al mes (USD)', default=30.0, tracking=True,
        help='Al llegar, el asistente baja al modelo barato; nunca se queda sin contestar por dinero.')
    # Los modelos se calculan del proveedor solo cuando no le sirven (al cambiar de proveedor, o en una base nueva):
    # uno que ya está guardado y tiene la forma del proveedor no se toca nunca (pedido del dueño, 2026-12-14).
    modelo_rapido = fields.Char(
        'Modelo rápido (barato)', compute='_compute_modelo_rapido', store=True, readonly=False, tracking=True,
        help='El nombre exacto del modelo. Meta: ' + ', '.join(MODELOS_DE_META) + '.')
    modelo_inteligente = fields.Char(
        'Modelo inteligente', compute='_compute_modelo_inteligente', store=True, readonly=False, tracking=True,
        help='El de las preguntas difíciles. Puede ser el mismo que el rápido.')
    # El respaldo con sus propios modelos (2026-12-14): antes Odoo no los mandaba y el Worker usaba siempre los de
    # fábrica del proveedor de respaldo, sin que la dueña pudiera elegirlos ni cargar su precio.
    modelo_rapido_respaldo = fields.Char(
        'Modelo rápido del respaldo', compute='_compute_modelo_rapido_respaldo', store=True, readonly=False,
        tracking=True, help='El modelo rápido que usa el respaldo si el principal falla.')
    modelo_inteligente_respaldo = fields.Char(
        'Modelo inteligente del respaldo', compute='_compute_modelo_inteligente_respaldo', store=True, readonly=False,
        tracking=True, help='El modelo inteligente que usa el respaldo si el principal falla.')
    # Elegir de una lista, sin escribir nombres: pone el proveedor y los dos modelos (o deja escribirlos a mano).
    ia_principal_atajo = fields.Selection(
        OPCIONES_ATAJO_IA, 'IA de la lista', compute='_compute_atajo_principal', inverse='_inverse_atajo_principal',
        help='Elige y se llenan solos el proveedor y los dos modelos. «Otro» deja escribirlos a mano.')
    ia_respaldo_atajo = fields.Selection(
        OPCIONES_ATAJO_RESPALDO, 'Respaldo de la lista', compute='_compute_atajo_respaldo',
        inverse='_inverse_atajo_respaldo',
        help='Elige y se llenan solos el proveedor de respaldo y sus dos modelos. Tiene que ser de otro proveedor.')
    aviso_contributor = fields.Boolean('Modelo que Meta retira', compute='_compute_aviso_contributor')
    # Precios en dólares por millón de tokens. Vacío (0) = sin precio verificado: no se inventa ninguno.
    precio_rapido_entrada_usd_mtok = fields.Float('Rápido: entrada', digits=(12, 4), tracking=True)
    precio_rapido_salida_usd_mtok = fields.Float('Rápido: salida', digits=(12, 4), tracking=True)
    precio_rapido_cache_usd_mtok = fields.Float('Rápido: caché', digits=(12, 4), tracking=True)
    precio_inteligente_entrada_usd_mtok = fields.Float('Inteligente: entrada', digits=(12, 4), tracking=True)
    precio_inteligente_salida_usd_mtok = fields.Float('Inteligente: salida', digits=(12, 4), tracking=True)
    precio_inteligente_cache_usd_mtok = fields.Float('Inteligente: caché', digits=(12, 4), tracking=True)
    precio_respaldo_rapido_entrada_usd_mtok = fields.Float('Respaldo rápido: entrada', digits=(12, 4), tracking=True)
    precio_respaldo_rapido_salida_usd_mtok = fields.Float('Respaldo rápido: salida', digits=(12, 4), tracking=True)
    precio_respaldo_rapido_cache_usd_mtok = fields.Float('Respaldo rápido: caché', digits=(12, 4), tracking=True)
    precio_respaldo_inteligente_entrada_usd_mtok = fields.Float(
        'Respaldo inteligente: entrada', digits=(12, 4), tracking=True)
    precio_respaldo_inteligente_salida_usd_mtok = fields.Float(
        'Respaldo inteligente: salida', digits=(12, 4), tracking=True)
    precio_respaldo_inteligente_cache_usd_mtok = fields.Float(
        'Respaldo inteligente: caché', digits=(12, 4), tracking=True)

    # --- Textos ------------------------------------------------------------------------------------
    mensaje_bienvenida = fields.Text('Mensaje de bienvenida', default=BIENVENIDA, translate=False)
    texto_privacidad_corto = fields.Text(
        'Aviso de privacidad (corto)', default=PRIVACIDAD, translate=False,
        help='Se manda una sola vez, pegado a la bienvenida. Vacío = no se manda nada (lo normal: el aviso completo '
             'vive en la política de privacidad del sitio y en la descripción del bot o el perfil del negocio).')
    palabras_prohibidas = fields.Text(
        'Palabras prohibidas', default=PALABRAS_PROHIBIDAS,
        help='Una por línea. El asistente no las usa jamás.')
    lecciones_aprendidas = fields.Text(
        'Lecciones aprendidas', tracking=True,
        help=f'Una por línea, hasta {MAX_LECCIONES}. Lo que el asistente debe recordar siempre, p. ej. «cuando '
             'pregunten por X, haz Y». El Worker las suma a sus instrucciones.')
    # Cuánto calla el asistente (pedido del dueño, 2026-12-19: «Caleb pelea con Yuli»). Dos casos aparte: cuando una
    # persona escribe o toma la conversación, y cuando el asistente mismo la pasa (un comprobante, una queja, «quiero
    # hablar con alguien»). Se lee siempre con ``fin_de_pausa``; también por Brian/MCP (``ver_pausa_del_asistente``).
    pausa_al_atender_modo = fields.Selection(
        MODOS_DE_PAUSA, 'Cuando una persona escribe, el asistente calla', default='minutos', required=True,
        tracking=True,
        help='Cuando una vendedora le escribe al cliente (desde el panel, el CRM o el teléfono) o toma la '
             'conversación. «Unos minutos»: los de «Pausa al atender»; cada mensaje suyo la renueva. «El resto del '
             'día»: hasta la medianoche. «Hasta que lo devuelvan»: no vuelve a hablar en esa conversación hasta que '
             'alguien toque «Devolver al asistente».')
    pausa_por_defecto_minutos = fields.Integer(
        'Pausa al atender (minutos)', default=120, tracking=True,
        help='Con «Unos minutos»: cuánto calla el asistente cuando una vendedora escribe o toma la conversación. '
             'Cada mensaje de la vendedora la renueva. 0 = hasta que la devuelvan.')
    pausa_al_pasar_modo = fields.Selection(
        [('igual', 'Igual que cuando una persona escribe')] + MODOS_DE_PAUSA,
        'Cuando el asistente pasa la conversación, calla', default='igual', required=True, tracking=True,
        help='Cuando el asistente mismo pasa la conversación a una vendedora: un comprobante, una queja o el cliente '
             'pidió una persona. «Hasta que lo devuelvan»: no vuelve a hablar hasta que una persona la devuelva '
             '(así no contesta un «¿ya lo vieron?» sin saber si el pago está bien).')
    pausa_al_pasar_minutos = fields.Integer(
        'Pausa al pasarla (minutos)', default=120, tracking=True,
        help='Con «Unos minutos»: cuánto calla el asistente después de pasar la conversación. 0 = hasta que la '
             'devuelvan.')

    # --- Avisos -------------------------------------------------------------------------------------
    responsable_id = fields.Many2one(
        'res.users', 'Responsable por defecto', default=lambda self: self.env.ref('base.user_admin', False),
        domain=[('share', '=', False)],
        help='A quién se le asigna la actividad cuando el asistente pasa una conversación a una vendedora '
             'y nadie la tiene asignada.')
    avisar_comprobantes = fields.Boolean(
        'Avisar de comprobantes y documentos', default=True, tracking=True,
        help='Cuando un cliente manda un comprobante de pago (la prueba de un pago hecho: el precio de una publicación '
             'no cuenta) o su cédula, se avisa por Telegram a esas personas EN PARALELO: el asistente sigue atendiendo '
             'y ellas deciden si intervienen. También cuando manda algo que Juan no pudo leer (un PDF, o una foto que '
             'no alcanzó a leer o salió borrosa): puede ser un comprobante. De esos, a lo más un aviso cada 10 minutos '
             'por conversación.')
    avisar_archivos = fields.Boolean(
        'Avisar de fotos y archivos', default=False, tracking=True,
        help='Cuando un cliente manda cualquier otra foto o video (por ejemplo la captura de un producto o una '
             'publicación de Instagram), también se avisa por Telegram, a lo más una vez cada 10 minutos por '
             'conversación. Viene apagado: esas fotos se ven en el chat, sin aviso (pedido de la dueña, 2026-11-13).')
    cotizacion_automatica = fields.Boolean(
        'Juan envía las cotizaciones solo', default=True, tracking=True,
        help='Cuando el cliente pide una cotización o el total de varios productos, Juan la arma con productos del '
             'catálogo, a precio de lista y sin descuentos, y le manda el resumen sin esperar a una vendedora. '
             'Queda un borrador en Ventas y un aviso en la conversación, y nunca confirma una venta. Si lo apagas, '
             'Juan le dice al cliente que una vendedora se la prepara y le pasa la conversación; ellas la mandan a '
             'mano con el botón «Cotización» de la pantalla de Conversaciones, que funciona igual con esto '
             'encendido o apagado.')
    cotizar_envios = fields.Boolean(
        'Juan cotiza envíos', default=True, tracking=True,
        help='Cuando el cliente pregunta cuánto cuesta el envío, Juan busca el lugar en la tabla de Envíos (la de '
             'la calculadora), le dice el precio y la promoción de envío vigente (Envíos › Promoción de envío) y se '
             'lo suma a su cotización: la cotización lleva siempre el envío (decisión del dueño, 2026-12-08). Si hay '
             'varios lugares parecidos pregunta cuál; si no lo '
             'encuentra o se cotiza aparte, pasa la conversación a una vendedora. La fecha de entrega la confirma '
             'siempre el equipo. Mientras Gerencia no apruebe la tarifa de envíos, Juan no da precios y pasa a '
             'una vendedora. Si lo apagas, Juan pasa a una vendedora cada vez que le pregunten por el costo del envío. '
             '(La dueña dio su «sí», 2026-11-12.)')
    cotizacion_dias_abierta = fields.Integer(
        'Días que queda abierta una cotización del chatbot o de la web', default=COTIZACION_DIAS_ABIERTA, tracking=True,
        help='Las cotizaciones que arma el asistente y las de la página web que nadie confirmó se cancelan solas '
             'pasados estos días (pedido del dueño, 2026-12-04: por defecto 5; antes 3). El último día, en horario '
             'laboral, el asistente le manda a la clienta UN último mensaje con el total y el enlace de pago, sin '
             'presión. Si quedó una fecha de pago (la quincena), se le escribe ese día y no se cancela hasta los días '
             'de abajo después de esa fecha. No se borran: quedan canceladas, con una nota, y se pueden reabrir con '
             '«Establecer como cotización». Las de las vendedoras no se tocan, ni una con un pago en curso, ni una en '
             'la que la clienta mandó un archivo (puede ser el comprobante). 0 = nunca; máximo 60.')
    cotizacion_dias_tras_fecha_pago = fields.Integer(
        'Días que espera una cotización con fecha de pago', default=COTIZACION_DIAS_TRAS_FECHA_PAGO, tracking=True,
        help='Si la clienta dijo que paga en una fecha (la quincena, el día 30…), el asistente la anota, le escribe '
             'ese día con el total y el enlace, y la cotización no se cancela hasta estos días después de esa fecha '
             '(pedido del dueño, 2026-12-04: 2). De 0 a 15.')
    envio_agencia_nombre = fields.Char(
        'Agencia para el interior', default=ENVIO_AGENCIA_NOMBRE, tracking=True,
        help='Al interior el pedido va por esta agencia de encomiendas: el motorizado lo lleva a la agencia y la '
             'clienta lo retira allá y le paga a la agencia su tarifa (entrada «Envíos y delivery» del conocimiento; '
             'pedido del dueño, 2026-12-04). Vacío: el asistente no ofrece el envío por agencia y pasa a una persona.')
    envio_agencia_monto = fields.Float(
        'Lo que cobra el motorizado por llevarlo a la agencia', default=ENVIO_AGENCIA_MONTO, digits=(16, 2),
        tracking=True,
        help='Va en la cotización como el envío cuando el pedido sale por la agencia (de fábrica $2.50, lo que dice '
             'el conocimiento, 2026-12-08). La tarifa de la agencia no va en la cotización: la paga la clienta al '
             'retirar. Si cambia, cámbialo aquí y en el conocimiento. 0: el asistente no ofrece el envío por agencia.')
    # Por dónde va el envío según la región (decisión del dueño, 2026-12-17; ``envio_regiones.py``). Un lugar por
    # coma o por renglón, sin importar mayúsculas ni tildes.
    envio_agencia_lugares = fields.Text(
        'Solo por la agencia (el interior)', default=ER.escribir_lista(ER.LUGARES_DE_FABRICA[ER.AGENCIA]),
        tracking=True,
        help='Provincias y ciudades a donde el pedido va solo por la agencia de arriba: el asistente da de una vez lo '
             'que cobra el motorizado por llevarlo a la agencia, sin pedir la barriada ni pasar a una persona. Un '
             'lugar por coma. Con la agencia apagada, estos lugares se cotizan como antes.')
    envio_ambas_lugares = fields.Text(
        'Motorizado o agencia, lo que prefiera', default=ER.escribir_lista(ER.LUGARES_DE_FABRICA[ER.AMBAS]),
        tracking=True,
        help='Lugares donde la clienta escoge (Panamá Oeste): el asistente le da los dos montos, el del motorizado '
             '(la calculadora) y el de la agencia, y pone en la cotización el que ella prefiera. Un lugar por coma. '
             'La ciudad de Panamá no va en ninguna lista: solo motorizado.')
    envio_sin_envio_lugares = fields.Text(
        'A donde no enviamos', compute='_compute_envio_sin_envio_lugares', inverse='_inverse_envio_sin_envio_lugares',
        default=lambda self: ER.escribir_lista(self.env['dcasa.envio.veto']._lista()), tracking=True,
        help='La misma lista de Envíos › Lugares a donde no enviamos (los de «ninguna forma»): lo que se cambia aquí '
             'cambia allá, y al revés. Nadie puede pagar un envío a estos lugares y el asistente lo dice («por el '
             'momento no enviamos a …»), sin dar montos ni pasar a una persona. Un lugar por coma. Manda sobre las '
             'otras dos listas.')
    crm_automatico = fields.Boolean(
        'El CRM se ajusta solo', default=True, tracking=True,
        help='Las oportunidades que nacen de una conversación se mueven solas con hechos que Odoo ya sabe: pasan a '
             '«Propuesta» cuando se envía la cotización, a «Ganada» cuando se paga la factura, reciben una '
             'temperatura (frío, tibio, caliente) y se archivan como «Sin respuesta» tras los días de abajo. Nunca '
             'retroceden y, si una persona cambia la etapa o la temperatura, esa oportunidad queda en sus manos. '
             'Apágalo y todo se queda como está.')
    crm_dias_para_perdida = fields.Integer(
        'Días sin respuesta para archivarla', default=30, tracking=True,
        help='Si la conversación no tiene ningún mensaje en este tiempo y ninguna vendedora tiene algo pendiente con '
             'ella, la oportunidad se archiva como «Sin respuesta» (se puede restaurar). 0 = nunca; si no, de 14 a '
             '365 días (los seguimientos terminan antes de una semana).')
    resumen_ia_activo = fields.Boolean(
        'Resumir conversaciones con IA', default=True, tracking=True,
        help='Muestra el botón «Resumir» en la pantalla de Conversaciones: la IA lee los mensajes de esa conversación '
             '(los que viajaron por el canal; nunca las notas internas ni los archivos) y escribe unas líneas para '
             'quien la recibe. Solo se pide cuando alguien aprieta el botón y el resumen se guarda en la conversación.')
    busqueda_semantica = fields.Boolean(
        'Buscar en el conocimiento por significado', default=False, tracking=True,
        help='Además de las palabras, el asistente encuentra la entrada que habla de lo mismo aunque use otras (por '
             'ejemplo «¿hacen envíos?» → «entrega a domicilio»). Usa Workers AI dentro de la cuenta de '
             'Cloudflare de la empresa (cuesta centavos al mes): el Worker de Juan necesita el binding «AI». Si algo '
             'falla, el asistente sigue buscando por palabras. Solo completa lo que las palabras no encontraron.')
    reparto_modo = fields.Selection(
        [('manual', 'Nadie: la toma quien quiera'),
         ('parejo', 'Parejo: a quien lleva menos hoy (recomendado)'),
         ('turnos', 'Por turnos entre quienes estén disponibles')],
        'Reparto de conversaciones', default='manual', required=True, tracking=True,
        help='Qué pasa cuando el asistente pasa una conversación a una vendedora. «Nadie»: no se asigna a nadie; la '
             'toma quien quiera. «Parejo»: se asigna entre las vendedoras disponibles (no marcaron «No disponible» ni '
             'Gerencia las sacó del reparto): si el cliente ya hablaba con una de ellas hace poco, vuelve con ella; si '
             'no, le toca a quien lleva menos conversaciones recibidas hoy (y, con empate, a quien tiene menos '
             'clientes esperándole). «Por turnos»: a quien lleva más tiempo sin recibir una, sin mirar cuántas lleva. '
             'En los dos últimos se le avisa a ella y solo reciben las vendedoras: Gerencia y los administradores '
             'pueden intervenir en cualquier conversación, pero no reciben. Si nadie está disponible, la tarea va al '
             'responsable por defecto y se avisa a todo el equipo, como siempre.')
    reparto_nadie_de_noche = fields.Boolean(
        'De noche nadie recibe clientes', default=True, tracking=True,
        help='Fuera del horario laboral Juan atiende y anota; nadie recibe clientes ni avisos. Al abrir, los que '
             'esperan se reparten parejo entre las que van llegando, y a cada una le llega un solo aviso con su lista. '
             'El cliente que ya era de una vendedora sigue siendo suyo. Las menciones en una nota y los avisos a '
             'Gerencia llegan a cualquier hora. Apagado, de noche todo es como de día.')
    reparto_dias_misma_vendedora = fields.Integer(
        'Días que un cliente sigue con su vendedora', default=14, tracking=True,
        help='Con el reparto «parejo»: si el cliente habló con una vendedora (o se la asignaron) en los últimos días '
             'que pongas aquí y ella está disponible, la conversación vuelve con ella en vez de repartirse de nuevo. '
             '0 = sin memoria: siempre se reparte parejo. Máximo 365.')
    reparto_activa_minutos = fields.Integer(
        'Recibe solo quien usó el sistema hace poco (minutos)', default=30, tracking=True,
        help='Con el reparto encendido, Juan solo le pasa clientes a la vendedora que usó Odoo (o le escribió a un '
             'cliente, también desde Telegram) en estos últimos minutos. Si no vino, no entró al sistema y no recibe, '
             'aunque nadie la haya marcado «No disponible» (pedido de la dueña, 2026-11-03: los turnos rotan). Si '
             'nadie está activa, la conversación queda sin dueña, se avisa a todo el equipo como siempre y se le da a '
             'la primera que se active. 0 = no mirarlo (recibe toda la que esté «Disponible»). Máximo 480.')
    reparto_reasignar_minutos = fields.Integer(
        'Pasar a otra si no contesta (minutos)', default=15, tracking=True,
        help='Con el reparto encendido y dentro del horario laboral: si la vendedora a la que Juan le pasó un cliente '
             'no le contesta en estos minutos, el cliente pasa solo a otra vendedora activa, queda escrito en la '
             'conversación y se avisa a Gerencia. No toca las conversaciones que una persona tomó o asignó a mano. '
             '0 = nunca. De 5 a 240.')
    reparto_max_esperando = fields.Integer(
        'Máximo de clientes esperándole a la vez', default=3, tracking=True,
        help='Con el reparto encendido. «Esperándole» = clientes que el reparto le dio y que nadie ha contestado. '
             'Los clientes que escribieron antes de abrir (de noche) se reparten de a pocos: a quien ya tiene estos '
             'esperándole no se le da otro hasta que conteste uno, y las que van llegando reciben los demás. Pasar a '
             'otra un cliente que no contestaron tampoco se lo da a quien ya tiene estos (si no hay otra, se queda con '
             'quien lo tenía). Un cliente que llega dentro del horario se le da a una vendedora activa aunque todas '
             'tengan estos esperándole (a la que lleva menos). Con «Parejo», un cliente nuevo va primero a quien '
             'tiene lugar, pero si ya habló con una vendedora vuelve con ella aunque tenga clientes esperándole. «Por '
             'turnos» no lo mira al dar un cliente nuevo. 0 = sin límite. Máximo 50.')
    aviso_espera_minutos = fields.Integer(
        'Avisar si un cliente espera (minutos)', default=10, tracking=True,
        help='Si una persona tiene la conversación y el cliente lleva tantos minutos sin respuesta, se avisa por '
             'Telegram (a quien la atiende; si nadie, a las personas de arriba) y en la lista se ve cuánto espera. '
             '0 = no avisar.')
    aviso_espera_solo_horario = fields.Boolean(
        'Avisar solo en horario laboral', default=True, tracking=True,
        help='Fuera del horario laboral nadie está para contestar: el aviso espera a que abran. Con «De noche nadie '
             'recibe clientes» encendido, de noche no se avisa aunque esto esté apagado.')
    # --- Cobro (decisión del dueño, 2026-12-02) -------------------------------------------------
    enlace_pago_yappy = fields.Char(
        'Enlace de pago (Yappy comercial)', default='', tracking=True, copy=False,
        help='El enlace de cobro del Yappy Comercial del negocio (https://link.yappy.com.pa/…). Cuando la clienta ya '
             'confirmó lo que lleva y quiere pagar, el asistente le da el total exacto de su cotización y este enlace, '
             'y le pide la captura del comprobante (un pago lo valida siempre una persona). Vacío: el asistente pasa '
             'la conversación a una vendedora para cobrar. Solo Gerencia lo cambia y cada cambio queda en el '
             'historial.')
    recordatorio_pago_activo = fields.Boolean(
        'Recordarle el pago una vez', default=True, tracking=True,
        help='Si la clienta recibió el enlace de pago y no mandó el comprobante, el asistente le escribe UNA vez, a '
             'los minutos de abajo, con el mismo total y el mismo enlace (una vez por cotización). Solo en horario '
             'laboral (si toca fuera, no se manda), nunca si la atiende una persona, si ya mandó un archivo, si pidió '
             'que no la contacten o si la cotización cambió.')
    recordatorio_pago_minutos = fields.Integer(
        'Recordatorio de pago a los (minutos)', default=RECORDATORIO_PAGO_MINUTOS, tracking=True,
        help=f'Minutos después de darle el enlace de pago (de {RECORDATORIO_PAGO_MINIMO} a '
             f'{RECORDATORIO_PAGO_MAXIMO}).')
    datos_transferencia = fields.Text(
        'Datos para transferencia', default='', tracking=True, copy=False,
        help='Banco, tipo de cuenta, número y titular de la cuenta del negocio (decisión del dueño, 2026-12-04). El '
             'asistente ofrece primero el enlace de Yappy; solo si la clienta no puede o no quiere pagar con Yappy, o '
             'pide transferencia, le da estos datos tal cual, con el total de su cotización, y le pide la captura del '
             'comprobante (un pago lo valida siempre una persona). El asistente no puede escribir ningún otro número '
             f'de cuenta. Hasta {MAX_DATOS_TRANSFERENCIA} caracteres, sin enlaces. Vacío: la transferencia la '
             'coordina una vendedora. Solo Gerencia lo cambia y cada cambio queda en el historial.')
    guardar_foto_perfil = fields.Boolean(
        'Guardar la foto de perfil del cliente', default=True, tracking=True,
        help='El asistente trae la foto de perfil de quien escribe (Telegram, WhatsApp, Messenger, Instagram) y la '
             'guarda en la conversación para que se vea en la pantalla de Conversaciones. Es un dato personal: se '
             'guarda reducida, solo la ven quienes atienden conversaciones, se renueva a lo más una vez por semana, '
             'NUNCA se manda a la IA y se borra con la conversación. Apágalo para dejar de pedirla (las ya guardadas '
             'se quedan).')
    # «Volver a pedir» (decisión del dueño, 2026-12-02; ver models/recompra.py).
    recompra_activa = fields.Boolean(
        'Recordar volver a pedir', default=True, tracking=True,
        help='A los días de abajo desde que se pagó su compra, el asistente le escribe al cliente por WhatsApp (QR), '
             'de usted y en horario laboral, para ofrecerle preparar el mismo pedido (dice qué se llevó, sin precios). '
             'Un mensaje por compra. Nunca a quien pidió que no lo contacten, a quien ya volvió a comprar, a quien '
             'atiende una persona ni a quien escribió en los últimos dos días. Empieza con las compras que se pagan '
             'desde que existe esta opción.')
    recompra_dias = fields.Integer(
        'Días después de la compra', default=DIAS_RECOMPRA, tracking=True,
        help='Cuántos días después del pago se le escribe (de 7 a 90). El 31 % de quienes compran vuelve a comprar, '
             'a los 24 días (mediana, datos del dueño): por eso 20.')
    usuarios_aviso_ids = fields.Many2many(
        'res.users', 'dcasa_juan_ajustes_aviso_rel', 'ajustes_id', 'user_id', string='Avisar por Telegram a',
        domain=[('share', '=', False)],
        help='Quienes reciben los avisos por Telegram (cuando se pide una vendedora o llega un comprobante o un '
             'archivo; necesitan haber vinculado su Telegram con Brian). Vacío: todas las personas de ventas con '
             'Telegram vinculado.')

    # --- Conexión con el Worker (sin secretos) ----------------------------------------------------------
    juan_url = fields.Char(
        'Dirección del Worker de Juan', compute='_compute_juan_url', inverse='_inverse_juan_url',
        help='URL base del Worker «juan» (https://…). Se guarda en el parámetro dcasa_conversaciones.juan_url '
             'o se toma de la variable JUAN_URL.')
    token_odoo_configurado = fields.Boolean('JUAN_ODOO_TOKEN puesto', compute='_compute_tokens')
    token_worker_configurado = fields.Boolean('JUAN_WORKER_TOKEN puesto', compute='_compute_tokens')

    _nombre_largo = models.Constraint(
        'CHECK(char_length(nombre_publico) > 0)', 'El nombre público no puede estar vacío.')

    # ------------------------------------------------------------------
    # Singleton
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def obtener(self):
        """El único registro de ajustes (lo crea con los valores por defecto si no existe)."""
        ajustes = self.sudo().search([], limit=1)
        return ajustes or self.sudo().create({})

    @api.model
    def _nombre_ante_el_equipo(self, inicio=False):
        """Cómo se le dice al asistente de los clientes en lo que lee el equipo (los avisos por Telegram, sus botones):
        su nombre público («Caleb», *Nombre del asistente*) o, si no tiene, «el asistente». «Juan» es solo el nombre
        interno: «Juan anotó…» en un aviso confundía al dueño (2026-12-02). ``inicio``: para empezar una frase."""
        nombre = ' '.join((self.obtener().nombre_asistente or '').split())
        if nombre:
            return nombre
        return self.env._('El asistente') if inicio else self.env._('el asistente')

    @api.model_create_multi
    def create(self, vals_list):
        if len(vals_list) > 1 or self.sudo().search_count([]):
            raise UserError(self.env._('Solo hay un registro de ajustes de Juan: edita el que ya existe.'))
        return super().create(vals_list)

    def unlink(self):
        raise UserError(self.env._('Los ajustes de Juan no se borran: se editan.'))

    @api.model
    def action_abrir(self):
        self.check_access('read')
        ajustes = self.obtener()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Ajustes de Juan'),
            'res_model': self._name,
            'res_id': ajustes.id,
            'view_mode': 'form',
            'target': 'current',
        }

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------

    @api.constrains('horario_inicio', 'horario_fin', 'horario_fin_domingo', 'dia_domingo', 'dia_lunes', 'dia_martes',
                    'dia_miercoles', 'dia_jueves', 'dia_viernes', 'dia_sabado')
    def _check_horario(self):
        for registro in self:
            if not 0 <= registro.horario_inicio < 24 or not 0 < registro.horario_fin <= 24:
                raise ValidationError(self.env._('El horario va de 0:00 a 24:00.'))
            if registro.horario_fin >= 24:
                raise ValidationError(self.env._('El horario termina antes de las 24:00 (por ejemplo, 23:59).'))
            if not registro.horario_inicio < registro.horario_fin:
                raise ValidationError(self.env._('La hora de inicio tiene que ser anterior a la hora de fin.'))
            if registro.horario_fin_domingo and not registro.horario_inicio < registro.horario_fin_domingo < 24:
                raise ValidationError(self.env._(
                    'El domingo tiene que cerrar después de la hora de inicio y antes de las 24:00 (o deja 0:00 para '
                    'que cierre a la misma hora que los demás días).'))
            if not registro._dias():
                raise ValidationError(self.env._('Marca al menos un día de atención.'))

    @api.constrains('seguimiento_primero_horas', 'seguimiento_segundo_dias', 'seguimiento_maximo',
                    'seguimiento_atraso_maximo_horas', 'seguimiento_mas_adelante_dias')
    def _check_seguimiento(self):
        for registro in self:
            if registro.seguimiento_primero_horas < 0 or registro.seguimiento_segundo_dias < 0:
                raise ValidationError(self.env._('Los tiempos de seguimiento no pueden ser negativos.'))
            if not 0 <= registro.seguimiento_atraso_maximo_horas <= 72:
                raise ValidationError(self.env._(
                    'El atraso máximo de un seguimiento es de 0 (mandarlo igual) a 72 horas.'))
            if not 0 <= registro.seguimiento_mas_adelante_dias <= 60:
                raise ValidationError(self.env._('Los días de «más adelante» van de 0 (no escribirle) a 60.'))
            if not 0 <= registro.seguimiento_maximo <= 2:
                raise ValidationError(self.env._(
                    'El seguimiento admite como máximo 2 mensajes (decisión de la dueña): pon 0, 1 o 2.'))

    @api.constrains('nombre_asistente')
    def _check_nombre_asistente(self):
        for r in self:
            nombre = ' '.join((r.nombre_asistente or '').split())
            if nombre and not (2 <= len(nombre) <= 30 and RE_NOMBRE_ASISTENTE.match(nombre)):
                raise ValidationError(self.env._(
                    'El nombre del asistente tiene que ser un nombre: solo letras (puede llevar espacio, apóstrofo o '
                    'guion), de 2 a 30 caracteres. Por ejemplo, «Caleb». Déjalo vacío para que hable solo como el '
                    'negocio.'))

    @api.constrains('recompra_dias')
    def _check_recompra_dias(self):
        for registro in self:
            if not MIN_DIAS_RECOMPRA <= registro.recompra_dias <= MAX_DIAS_RECOMPRA:
                raise ValidationError(self.env._(
                    'Los días para recordar volver a pedir van de %(minimo)s a %(maximo)s.',
                    minimo=MIN_DIAS_RECOMPRA, maximo=MAX_DIAS_RECOMPRA))

    @api.constrains('enlace_pago_yappy')
    def _check_enlace_pago_yappy(self):
        for registro in self:
            if registro.enlace_pago_yappy and not enlace_yappy_valido(registro.enlace_pago_yappy):
                raise ValidationError(self.env._(
                    'El enlace de pago tiene que ser el de cobro de Yappy, que empieza con https://link.yappy.com.pa/ '
                    '(cópielo de la app de Yappy comercial). Déjelo vacío para que el cobro lo haga una vendedora.'))

    @api.constrains('recordatorio_pago_minutos')
    def _check_recordatorio_pago(self):
        for registro in self:
            if not RECORDATORIO_PAGO_MINIMO <= registro.recordatorio_pago_minutos <= RECORDATORIO_PAGO_MAXIMO:
                raise ValidationError(self.env._(
                    'El recordatorio de pago va de %(minimo)s a %(maximo)s minutos después de darle el enlace (para '
                    'apagarlo, desmarque «Recordarle el pago una vez»).',
                    minimo=RECORDATORIO_PAGO_MINIMO, maximo=RECORDATORIO_PAGO_MAXIMO))

    def _enlace_pago_yappy(self):
        """El enlace de cobro de Yappy, limpio, o ``''`` si no hay uno válido."""
        self.ensure_one()
        enlace = (self.sudo().enlace_pago_yappy or '').strip()
        return enlace if enlace_yappy_valido(enlace) else ''

    @api.constrains('datos_transferencia')
    def _check_datos_transferencia(self):
        for registro in self:
            problema = registro.datos_transferencia and problema_datos_transferencia(registro.datos_transferencia)
            if problema:
                raise ValidationError(registro._texto_problema_datos_transferencia(problema))

    def _texto_problema_datos_transferencia(self, problema):
        """Lo que se le dice a la persona cuando los datos para transferencia no sirven (``problema_datos_…``)."""
        return {
            'largo': self.env._('Los datos para transferencia son muy largos: el máximo es %(maximo)s caracteres.',
                                maximo=MAX_DATOS_TRANSFERENCIA),
            'enlace': self.env._('Los datos para transferencia no pueden llevar enlaces: el único enlace de pago es el '
                                 'de Yappy, que va en «Enlace de pago (Yappy comercial)».'),
            'sin_cuenta': self.env._('A los datos para transferencia les falta el número de cuenta (de %(minimo)s '
                                     'dígitos o más; un celular no cuenta). Escriba el banco, el tipo de cuenta, el '
                                     'número y el titular, o déjelo vacío para que la transferencia la coordine una '
                                     'vendedora.', minimo=MIN_DIGITOS_CUENTA),
        }[problema]

    def _datos_transferencia(self):
        """Los datos para transferencia, limpios, o ``''`` si no hay o no sirven."""
        self.ensure_one()
        datos = limpiar_datos_transferencia(self.sudo().datos_transferencia)
        return datos if datos and not problema_datos_transferencia(datos) else ''

    @api.constrains('cotizacion_dias_abierta')
    def _check_cotizacion_dias_abierta(self):
        for registro in self:
            if not 0 <= registro.cotizacion_dias_abierta <= 60:
                raise ValidationError(self.env._(
                    'Los días que queda abierta una cotización del chatbot o de la web son de 0 (nunca se cancelan) '
                    'a 60.'))

    @api.constrains('cotizacion_dias_tras_fecha_pago')
    def _check_cotizacion_dias_tras_fecha_pago(self):
        for registro in self:
            if not 0 <= registro.cotizacion_dias_tras_fecha_pago <= MAX_DIAS_TRAS_FECHA_PAGO:
                raise ValidationError(self.env._(
                    'Los días que espera una cotización con fecha de pago son de 0 a %s.', MAX_DIAS_TRAS_FECHA_PAGO))

    @api.constrains('envio_agencia_monto', 'envio_agencia_nombre')
    def _check_envio_agencia(self):
        for registro in self:
            if registro.envio_agencia_monto < 0:
                raise ValidationError(self.env._('Lo que cobra el motorizado por llevarlo a la agencia no puede ser '
                                                 'negativo (0: no se ofrece el envío por agencia).'))
            if len(registro.envio_agencia_nombre or '') > MAX_ENVIO_AGENCIA_NOMBRE:
                raise ValidationError(self.env._('El nombre de la agencia es de %s letras como mucho.',
                                                 MAX_ENVIO_AGENCIA_NOMBRE))

    def _compute_envio_sin_envio_lugares(self):
        for registro in self:
            registro.envio_sin_envio_lugares = ER.escribir_lista(self.env['dcasa.envio.veto'].sudo()._lista())

    def _inverse_envio_sin_envio_lugares(self):
        """Escribir la lista cambia los vetos. Con ``sudo``: quien llega aquí ya puede editar Ajustes de Juan (y queda
        su nombre en el historial de cada veto)."""
        Veto = self.env['dcasa.envio.veto'].sudo()
        for registro in self:
            Veto._poner_lista(ER.leer_lista(registro.envio_sin_envio_lugares))
            # Como quedó (no se invalida: durante la escritura Odoo no lo vuelve a calcular y se leería vacío).
            registro.envio_sin_envio_lugares = ER.escribir_lista(Veto._lista())

    def _envio_agencia(self):
        """``(agencia, monto)`` del envío por agencia, o ``None`` si está apagado (sin nombre o con el monto en 0)."""
        self.ensure_one()
        registro = self.sudo()
        agencia = ' '.join((registro.envio_agencia_nombre or '').split())
        monto = round(registro.envio_agencia_monto or 0.0, 2)
        return (agencia, monto) if agencia and monto > 0 else None

    def _envio_regiones(self):
        """Las tres listas de lugares (``{region: [lugares]}``, ver ``envio_regiones.py``), como se escribieron."""
        self.ensure_one()
        registro = self.sudo()
        listas = {region: ER.leer_lista(registro[campo]) for region, campo in CAMPOS_REGIONES.items()}
        # La de «no enviamos», siempre de los vetos: se pueden haber cambiado en Envíos después de leer esta ficha.
        return dict(listas, **{ER.SIN_ENVIO: self.env['dcasa.envio.veto'].sudo()._lista()})

    @api.constrains(*CAMPOS_REGIONES.values())
    def _check_envio_regiones(self):
        for registro in self:
            listas = {}
            for region, campo in CAMPOS_REGIONES.items():
                texto = registro[campo] or ''
                if len(texto) > ER.MAX_LISTA:
                    raise ValidationError(self.env._('Cada lista de lugares del envío es de %s letras como mucho.',
                                                     ER.MAX_LISTA))
                listas[region] = ER.leer_lista(texto)
                largo = next((lugar for lugar in listas[region] if len(lugar) > ER.MAX_ENTRADA), None)
                if largo:
                    raise ValidationError(self.env._(
                        '«%(lugar)s» es muy largo para un lugar (hasta %(max)s letras): sepáralos con comas.',
                        lugar=largo[:80], max=ER.MAX_ENTRADA))
            repetidos = ER.repetidos(listas)
            if repetidos:
                raise ValidationError(self.env._(
                    'Un lugar va en una sola lista del envío: %s está en dos. Quítalo de una.',
                    ', '.join(f'«{lugar}»' for lugar in repetidos[:5])))

    @api.constrains('crm_dias_para_perdida')
    def _check_crm_dias_para_perdida(self):
        for registro in self:
            dias = registro.crm_dias_para_perdida
            if dias and not 14 <= dias <= 365:
                raise ValidationError(self.env._(
                    'Los días sin respuesta son 0 (nunca) o de 14 a 365: los seguimientos terminan antes de '
                    'una semana.'))

    @api.constrains(*CAMPOS_IA['principal'], *CAMPOS_IA['respaldo'])
    def _check_ia(self):
        for registro in self:
            if registro.proveedor_respaldo_ia and registro.proveedor_respaldo_ia == registro.proveedor_ia:
                raise ValidationError(self.env._('El proveedor de respaldo tiene que ser distinto del principal.'))
            for papel, (proveedor, rapido, inteligente) in CAMPOS_IA.items():
                if papel == 'respaldo' and not registro.proveedor_respaldo_ia:
                    continue
                problema = problema_de_modelos(
                    self.env, registro[proveedor], registro[rapido], registro[inteligente], papel)
                if problema:
                    raise ValidationError(problema)

    @api.constrains(*[f'precio_{p}{n}_{t}_usd_mtok' for p in ('', 'respaldo_') for n in NIVELES_IA
                      for t in TIPOS_PRECIO])
    def _check_precios(self):
        for registro in self:
            for prefijo in ('', 'respaldo_'):
                for nivel in NIVELES_IA:
                    for tipo in TIPOS_PRECIO:
                        if registro[f'precio_{prefijo}{nivel}_{tipo}_usd_mtok'] < 0:
                            raise ValidationError(self.env._('Los precios de la IA no pueden ser negativos.'))

    @api.constrains('lecciones_aprendidas')
    def _check_lecciones(self):
        for registro in self:
            lecciones = registro.lista_lecciones()
            if len(lecciones) > MAX_LECCIONES:
                raise ValidationError(self.env._(
                    'Son demasiadas lecciones (%(n)s): el máximo es %(max)s. Junta o quita algunas.',
                    n=len(lecciones), max=MAX_LECCIONES))
            if any(len(leccion) > MAX_LARGO_LECCION for leccion in lecciones):
                raise ValidationError(self.env._(
                    'Cada lección admite hasta %s caracteres. Acórtala.', MAX_LARGO_LECCION))

    @api.constrains('reparto_dias_misma_vendedora', 'reparto_activa_minutos', 'reparto_reasignar_minutos',
                    'reparto_max_esperando')
    def _check_reparto(self):
        for registro in self:
            if not 0 <= registro.reparto_dias_misma_vendedora <= 365:
                raise ValidationError(self.env._(
                    'Los días que un cliente sigue con su vendedora van de 0 (sin memoria) a 365.'))
            if not 0 <= registro.reparto_activa_minutos <= 480:
                raise ValidationError(self.env._(
                    'Los minutos para contar a una vendedora como activa van de 0 (no mirarlo) a 480.'))
            minutos = registro.reparto_reasignar_minutos
            if minutos and not 5 <= minutos <= 240:
                raise ValidationError(self.env._(
                    'Los minutos para pasar el cliente a otra vendedora van de 5 a 240 (0 = nunca).'))
            if not 0 <= registro.reparto_max_esperando <= MAX_ESPERANDO_A_LA_VEZ:
                raise ValidationError(self.env._(
                    'El máximo de clientes esperándole a una vendedora va de 0 (sin límite) a %s.',
                    MAX_ESPERANDO_A_LA_VEZ))

    @api.constrains('comentarios_texto_publico')
    def _check_texto_publico(self):
        for registro in self:
            texto = (registro.comentarios_texto_publico or '').strip()
            if not texto:
                raise ValidationError(self.env._('Escribe el texto de la respuesta pública a los comentarios.'))
            if len(texto) > MAX_TEXTO_PUBLICO_COMENTARIOS:
                raise ValidationError(self.env._(
                    'El texto de la respuesta pública es de hasta %s caracteres: lo demás va por privado.',
                    MAX_TEXTO_PUBLICO_COMENTARIOS))
            if re.search(r'[{}]', texto):
                raise ValidationError(self.env._(
                    'La respuesta pública ya no lleva {nombre} ni nada entre llaves: es igual para todos, sin el '
                    'nombre de nadie. Por ejemplo: «%s»', TEXTO_PUBLICO_COMENTARIOS))
            if RE_DIRECCION_WEB.search(texto):
                raise ValidationError(self.env._(
                    'La respuesta pública no lleva enlaces ni direcciones web (Meta la puede marcar como spam): lo '
                    'demás va por privado. Si es un punto entre dos palabras, deja un espacio después del punto.'))
            if (not RE_BUEN_INICIO.match(texto) or RE_PAR_VACIO.search(texto)
                    or len(re.findall(r'[^\W\d_]', texto)) < 2):
                raise ValidationError(self.env._(
                    'La respuesta pública tiene que quedar bien escrita: que empiece con una palabra (puede llevar ¡ o '
                    '¿ delante) y sin signos vacíos como «¡!». Por ejemplo: «%s»', TEXTO_PUBLICO_COMENTARIOS))

    @api.constrains('comentarios_tope_hora', 'comentarios_publicas_persona', 'comentarios_privadas_persona')
    def _check_comentarios(self):
        for registro in self:
            if not 0 <= registro.comentarios_tope_hora <= MAX_TOPE_COMENTARIOS_HORA:
                raise ValidationError(self.env._(
                    'Las respuestas públicas por hora van de 0 (nunca en público) a %s.', MAX_TOPE_COMENTARIOS_HORA))
            if not 0 <= registro.comentarios_publicas_persona <= MAX_COMENTARIOS_POR_PERSONA:
                raise ValidationError(self.env._(
                    'Las respuestas públicas por persona van de 0 (nunca en público) a %s.',
                    MAX_COMENTARIOS_POR_PERSONA))
            if not 1 <= registro.comentarios_privadas_persona <= MAX_COMENTARIOS_POR_PERSONA:
                raise ValidationError(self.env._(
                    'Las respuestas privadas por persona van de 1 a %s.', MAX_COMENTARIOS_POR_PERSONA))

    @api.constrains('presupuesto_ia_mensual_usd', 'pausa_por_defecto_minutos', 'aviso_espera_minutos',
                    'pausa_al_pasar_minutos')
    def _check_numeros(self):
        for registro in self:
            for minutos in (registro.pausa_por_defecto_minutos, registro.pausa_al_pasar_minutos):
                if not 0 <= minutos <= MAX_PAUSA_MINUTOS:
                    raise ValidationError(self.env._(
                        'La pausa del asistente va de 0 a %s minutos (14 días); 0 = hasta que la devuelvan.',
                        MAX_PAUSA_MINUTOS))
            if not 0 <= registro.aviso_espera_minutos <= 1440:
                raise ValidationError(self.env._('El aviso de espera va de 0 a 1.440 minutos.'))
            if registro.presupuesto_ia_mensual_usd < 0:
                raise ValidationError(self.env._('El tope de IA no puede ser negativo.'))

    # ------------------------------------------------------------------
    # Lectura (usada por la API y por el resto del módulo)
    # ------------------------------------------------------------------

    def _dias(self):
        self.ensure_one()
        return frozenset(dia for campo, dia in DIAS_CAMPOS if self[campo])

    @api.private
    def horario(self):
        """El horario laboral como objeto puro (ver ``horario.py``)."""
        self.ensure_one()
        return H.Horario(
            inicio=H.float_a_hora(self.horario_inicio), fin=H.float_a_hora(self.horario_fin),
            dias=self._dias(), zona=self.zona_horaria or H.ZONA_PANAMA,
            fin_domingo=H.float_a_hora(self.horario_fin_domingo) if self.horario_fin_domingo else None)

    @api.private
    def pausa_de(self, cuando):
        """``(modo, minutos)`` de la pausa del asistente. ``cuando``: ``'atender'`` (una persona escribe o la toma) o
        ``'pasar'`` (el asistente la pasó). «minutos» con 0 cuenta como «hasta que lo devuelvan»."""
        self.ensure_one()
        if cuando == 'pasar' and self.pausa_al_pasar_modo != 'igual':
            modo, minutos = self.pausa_al_pasar_modo, self.pausa_al_pasar_minutos
        else:
            modo, minutos = self.pausa_al_atender_modo, self.pausa_por_defecto_minutos
        if modo == 'minutos' and minutos <= 0:
            modo = 'hasta_devolver'
        return modo, minutos

    @api.private
    def fin_de_pausa(self, cuando, ahora):
        """Hasta cuándo calla el asistente (UTC ingenuo), o ``False`` = hasta que lo devuelvan (ver ``pausa_de``)."""
        modo, minutos = self.pausa_de(cuando)
        if modo == 'hasta_devolver':
            return False
        if modo == 'resto_del_dia':
            return H.medianoche_siguiente(ahora, self.zona_horaria or H.ZONA_PANAMA)
        return ahora + timedelta(minutes=minutos)

    @api.private
    def pausa_para_el_worker(self, cuando):
        """La pausa como la lee el Worker de Juan: ``{'modo', 'minutos'}`` (el Worker calcula el fin con su reloj)."""
        modo, minutos = self.pausa_de(cuando)
        return {'modo': modo, 'minutos': minutos if modo == 'minutos' else 0}

    @api.private
    def regla_seguimiento(self):
        self.ensure_one()
        return H.ReglaSeguimiento(
            primero_horas=self.seguimiento_primero_horas, segundo_dias=self.seguimiento_segundo_dias,
            solo_horario_laboral=self.seguimiento_solo_horario_laboral, maximo=self.seguimiento_maximo)

    @api.private
    def canal_activo(self, canal):
        self.ensure_one()
        return bool(self.bot_activo_global and canal in dict(CANALES) and self[f'canal_{canal}'])

    @api.private
    def canales_activos(self):
        self.ensure_one()
        return {canal: bool(self[f'canal_{canal}']) for canal, _nombre in CANALES}

    @api.depends('modelo_rapido', 'modelo_inteligente', 'modelo_rapido_respaldo', 'modelo_inteligente_respaldo')
    def _compute_aviso_contributor(self):
        for registro in self:
            registro.aviso_contributor = any(modelo_retirado(registro[campo]) for campo in (
                'modelo_rapido', 'modelo_inteligente', 'modelo_rapido_respaldo', 'modelo_inteligente_respaldo'))

    def _poner_modelo_del_proveedor(self, papel, nivel):
        """El modelo de un nivel pasa al del proveedor solo si no le sirve (vacío o de otro proveedor).

        Un modelo guardado que tiene la forma del proveedor se queda tal cual, aunque sea viejo o «contributor»: nunca
        se cambia en silencio (si Meta lo retira, el formulario y /salud lo avisan). Un cálculo por campo, no uno para
        los dos: si se guarda un solo modelo junto con el proveedor, el otro igual pasa al del proveedor nuevo."""
        campo_proveedor = CAMPOS_IA[papel][0]
        campo = CAMPOS_IA[papel][1 + NIVELES_IA.index(nivel)]
        for registro in self:
            proveedor = registro[campo_proveedor]
            actual = (registro[campo] or '').strip()
            de_fabrica = MODELOS_POR_PROVEEDOR.get(proveedor or '', ('', ''))[NIVELES_IA.index(nivel)]
            registro[campo] = actual if proveedor and modelo_con_forma(proveedor, actual) else (de_fabrica or False)

    @api.depends('proveedor_ia')
    def _compute_modelo_rapido(self):
        self._poner_modelo_del_proveedor('principal', 'rapido')

    @api.depends('proveedor_ia')
    def _compute_modelo_inteligente(self):
        self._poner_modelo_del_proveedor('principal', 'inteligente')

    @api.depends('proveedor_respaldo_ia')
    def _compute_modelo_rapido_respaldo(self):
        self._poner_modelo_del_proveedor('respaldo', 'rapido')

    @api.depends('proveedor_respaldo_ia')
    def _compute_modelo_inteligente_respaldo(self):
        self._poner_modelo_del_proveedor('respaldo', 'inteligente')

    @api.depends(*CAMPOS_IA['principal'])
    def _compute_atajo_principal(self):
        for registro in self:
            registro.ia_principal_atajo = atajo_de(*(registro[c] for c in CAMPOS_IA['principal']))

    @api.depends(*CAMPOS_IA['respaldo'])
    def _compute_atajo_respaldo(self):
        for registro in self:
            registro.ia_respaldo_atajo = (atajo_de(*(registro[c] for c in CAMPOS_IA['respaldo']))
                                          if registro.proveedor_respaldo_ia else 'ninguno')

    @api.model
    def _valores_de_atajo(self, papel, atajo):
        """Los campos que pone una opción de la lista (el proveedor primero); vacío para «otro»."""
        if papel == 'respaldo' and atajo == 'ninguno':
            return {'proveedor_respaldo_ia': False}
        if atajo not in ATAJOS_IA:
            return {}
        return dict(zip(CAMPOS_IA[papel], ATAJOS_IA[atajo], strict=True))

    @api.onchange('ia_principal_atajo')
    def _onchange_ia_principal_atajo(self):
        self.update(self._valores_de_atajo('principal', self.ia_principal_atajo))

    @api.onchange('ia_respaldo_atajo')
    def _onchange_ia_respaldo_atajo(self):
        self.update(self._valores_de_atajo('respaldo', self.ia_respaldo_atajo))

    def _inverse_atajo_principal(self):
        for registro in self:
            valores = self._valores_de_atajo('principal', registro.ia_principal_atajo)
            if valores:
                registro.write(valores)

    def _inverse_atajo_respaldo(self):
        for registro in self:
            valores = self._valores_de_atajo('respaldo', registro.ia_respaldo_atajo)
            if valores:
                registro.write(valores)

    def write(self, vals):
        """Un precio es de UN modelo: si el modelo de un nivel cambia y su precio no llega en el mismo guardado, el
        precio viejo vuelve a 0 (sin precio verificado). Así el Worker no le cuenta al modelo nuevo la tarifa de otro
        (más barata o más cara): sin precio usa su tarifa de reserva y avisa en /salud y en Costos de IA."""
        if not any(campo in vals for campo in (*CAMPOS_IA['principal'], *CAMPOS_IA['respaldo'],
                                               'ia_principal_atajo', 'ia_respaldo_atajo')):
            return super().write(vals)
        antes = {registro.id: {campo: registro[campo] or '' for campo in PRECIO_DEL_MODELO} for registro in self}
        resultado = super().write(vals)
        for registro in self:
            viejos = {}
            for campo, precios in PRECIO_DEL_MODELO.items():
                if (registro[campo] or '') != antes[registro.id][campo] and not any(p in vals for p in precios):
                    viejos.update({p: 0.0 for p in precios if registro[p]})
            if viejos:
                super(JuanAjustes, registro).write(viejos)
        return resultado

    @api.private
    def lista_lecciones(self):
        self.ensure_one()
        return [linea.strip() for linea in (self.lecciones_aprendidas or '').splitlines() if linea.strip()]

    @api.private
    def precios_ia(self, papel='principal'):
        """Precios por nivel y tipo; ``None`` donde no hay precio verificado (0 o vacío): nunca una cifra inventada."""
        self.ensure_one()
        prefijo = 'respaldo_' if papel == 'respaldo' else ''
        return {nivel: {tipo: (self[f'precio_{prefijo}{nivel}_{tipo}_usd_mtok'] or None) for tipo in TIPOS_PRECIO}
                for nivel in NIVELES_IA}

    @api.private
    def precios_por_modelo(self):
        """Los mismos precios, por NOMBRE de modelo: ``{'claude-haiku-4-5': {'entrada', 'salida', 'entrada_cache'?}}``.

        Es lo que lee el Worker (``precios_ia`` en ``/config``): calcula el gasto por modelo, no por nivel. Un
        modelo sin precio de entrada y de salida no aparece (el Worker no lo cuenta como gratis: usa una tarifa de
        reserva y avisa). Si el rápido y el inteligente son el mismo modelo, vale el más caro, para no subestimar.
        """
        self.ensure_one()
        resultado = {}
        filas = [(self[f'modelo_{nivel}'], self.precios_ia()[nivel]) for nivel in NIVELES_IA]
        if self.proveedor_respaldo_ia:
            filas += [(self[f'modelo_{nivel}_respaldo'], self.precios_ia('respaldo')[nivel]) for nivel in NIVELES_IA]
        for nombre, precios in filas:
            modelo = (nombre or '').strip()
            if not modelo or not precios['entrada'] or not precios['salida']:
                continue
            fila = {'entrada': precios['entrada'], 'salida': precios['salida']}
            if precios['cache']:
                fila['entrada_cache'] = precios['cache']
            previo = resultado.get(modelo)
            if not previo or fila['entrada'] + fila['salida'] > previo['entrada'] + previo['salida']:
                resultado[modelo] = fila
        return resultado

    @api.private
    def telegram_chats(self):
        """Los chats de Telegram que pueden hablar con Juan: los de la lista y los de quienes vincularon Brian."""
        self.ensure_one()
        escritos = re.findall(r'\d{3,20}', self.telegram_chats_permitidos or '')
        vinculados = self.env['brian.telegram.enlace'].sudo().search([('activo', '=', True)]).mapped('chat_id')
        return sorted({chat for chat in (*escritos, *vinculados) if re.fullmatch(r'\d{3,20}', chat or '')})

    @api.private
    def lista_palabras_prohibidas(self):
        self.ensure_one()
        return [linea.strip() for linea in (self.palabras_prohibidas or '').splitlines() if linea.strip()]

    @api.private
    def como_json(self):
        """La configuración tal como la lee el Worker (``GET /dcasa/juan/v1/config``)."""
        self.ensure_one()
        return {
            'nombre_publico': self.nombre_publico,
            'nombre_asistente': ' '.join((self.nombre_asistente or '').split()),
            # Baby Caleb no cobra ITBMS (DCASA_COBRA_ITBMS=0, dcasa_base.aplicar_sin_itbms): el Worker no le pone
            # «+ ITBMS» a ningún precio.
            'cobra_itbms': not sin_itbms(self.env),
            'bot_activo_global': bool(self.bot_activo_global),
            'canales_activos': self.canales_activos(),
            'horario': self.horario().como_json(),
            'seguimiento': {
                'primero_horas': _entero_si_se_puede(self.seguimiento_primero_horas),
                'segundo_dias': _entero_si_se_puede(self.seguimiento_segundo_dias),
                'solo_horario_laboral': bool(self.seguimiento_solo_horario_laboral),
                'maximo': self.seguimiento_maximo,
            },
            'presupuesto_ia_mensual_usd': _entero_si_se_puede(self.presupuesto_ia_mensual_usd),
            'proveedor_ia': self.proveedor_ia,
            'proveedor_respaldo_ia': self.proveedor_respaldo_ia or None,
            'modelo_rapido': self.modelo_rapido or '',
            'modelo_inteligente': self.modelo_inteligente or '',
            # Los modelos del respaldo (2026-12-14); vacíos sin respaldo (el Worker usa entonces los de fábrica).
            'modelo_rapido_respaldo': (self.modelo_rapido_respaldo or '') if self.proveedor_respaldo_ia else '',
            'modelo_inteligente_respaldo': (self.modelo_inteligente_respaldo or '') if self.proveedor_respaldo_ia
            else '',
            'modelos_por_defecto': {proveedor: {'rapido': rapido, 'inteligente': inteligente}
                                    for proveedor, (rapido, inteligente) in MODELOS_POR_PROVEEDOR.items()},
            'precios': self.precios_ia(),
            'precios_ia': self.precios_por_modelo(),
            # «Siempre a la vista» (2026-12-17): las reglas de venta que el asistente tiene delante en cada turno, sin
            # buscarlas: [{'id', 'titulo', 'contenido'}] de las entradas activas marcadas, por id y con un tope de
            # letras (``dcasa.conocimiento._conocimiento_fijo``). Vacía si no hay ninguna.
            'conocimiento_fijo': self.env['dcasa.conocimiento']._conocimiento_fijo()[0],
            'lecciones': self.lista_lecciones(),
            'mensaje_bienvenida': self.mensaje_bienvenida or '',
            # El cobro por el chat (2026-12-02): solo un enlace de link.yappy.com.pa; si no, vacío (cobra una persona).
            'enlace_pago_yappy': self._enlace_pago_yappy(),
            # Los datos para transferencia (2026-12-04): la guardia del Worker deja salir solo estos números de cuenta.
            'datos_transferencia': self._datos_transferencia(),
            # Sin tienda física (el interruptor de la web, 2026-12-04): la frase oficial que el asistente dice tal
            # cual; vacía si hay tienda. Con ella, la guardia del Worker no deja ofrecer un local, una visita ni «cómo
            # llegar».
            'venta_solo_en_linea': frase_solo_en_linea(self.env),
            'texto_privacidad_corto': self.texto_privacidad_corto or '',
            'palabras_prohibidas': self.lista_palabras_prohibidas(),
            'pausa_por_defecto_minutos': self.pausa_por_defecto_minutos,
            # 2026-12-19: cuánto calla el asistente cuando una persona escribe y cuando él mismo pasa la conversación.
            'pausa_al_atender': self.pausa_para_el_worker('atender'),
            'pausa_al_pasar': self.pausa_para_el_worker('pasar'),
            'guardar_foto_perfil': bool(self.guardar_foto_perfil),
            'telegram_chats': self.telegram_chats(),
            'telegram_abierto': bool(self.telegram_abierto),
            'comentarios': {
                'activo': bool(self.comentarios_activo),
                'facebook': bool(self.comentarios_facebook),
                'instagram': bool(self.comentarios_instagram),
                'texto_publico': quitar_nombre((self.comentarios_texto_publico or TEXTO_PUBLICO_COMENTARIOS).strip()),
                'tope_por_hora': self.comentarios_tope_hora,
                'publicas_por_persona': self.comentarios_publicas_persona,
                'privadas_por_persona': self.comentarios_privadas_persona,
            },
        }

    # ------------------------------------------------------------------
    # Conexión con el Worker: URL y secretos (el valor del secreto nunca sale de aquí por la interfaz)
    # ------------------------------------------------------------------

    @api.model
    def _parametro(self, clave):
        return (self.env['ir.config_parameter'].sudo().get_param(clave) or '').strip()

    @api.private
    @api.model
    def url_worker(self):
        return (os.environ.get(ENV_URL) or self._parametro(PARAM_URL)).strip().rstrip('/')

    @api.private
    @api.model
    def token_odoo(self):
        """Token que el Worker presenta a Odoo. Vacío o demasiado corto = no configurado."""
        token = (os.environ.get(ENV_TOKEN_ODOO) or self._parametro(PARAM_TOKEN_ODOO)).strip()
        return token if len(token) >= LARGO_MINIMO_TOKEN else ''

    @api.private
    @api.model
    def token_worker(self):
        """Token que Odoo presenta al Worker."""
        token = (os.environ.get(ENV_TOKEN_WORKER) or self._parametro(PARAM_TOKEN_WORKER)).strip()
        return token if len(token) >= LARGO_MINIMO_TOKEN else ''

    def _compute_juan_url(self):
        url = self.url_worker()
        for registro in self:
            registro.juan_url = url

    def _inverse_juan_url(self):
        for registro in self:
            valor = (registro.juan_url or '').strip().rstrip('/')
            if valor and not self.env['dcasa.juan.cliente']._url_valida(valor):
                raise ValidationError(self.env._(
                    'La dirección del Worker debe empezar con https:// (o http://localhost para pruebas).'))
            self.env['ir.config_parameter'].sudo().set_param(PARAM_URL, valor)

    def _compute_tokens(self):
        odoo, worker = bool(self.token_odoo()), bool(self.token_worker())
        for registro in self:
            registro.token_odoo_configurado = odoo
            registro.token_worker_configurado = worker

    def action_probar_conexion(self):
        """Botón «Probar conexión»: le pregunta su salud al Worker."""
        if not self.env.su and not self.env.user.has_group('sales_team.group_sale_manager'):
            raise AccessError(self.env._('Solo Gerencia prueba la conexión con el Worker.'))
        self.ensure_one()
        resultado = self.env['dcasa.juan.cliente'].salud()
        if resultado.get('ok'):
            canales = resultado.get('canales') or {}
            detalle = ', '.join(
                f'{nombre}: {_estado_del_canal(estado)}' for nombre, estado in canales.items()) or 'sin detalle'
            mensaje = self.env._('El Worker respondió. Canales: %s.', detalle)
            tipo = 'success'
            if resultado.get('con_problemas'):
                # El Worker contesta, pero dice que algo le falta (secretos, un canal): se le pasa tal cual.
                mensaje = f"{mensaje} {str(resultado.get('mensaje') or '')[:300]}".strip()
                tipo = 'warning'
        else:
            mensaje = self.env._('No pude hablar con el Worker: %s', resultado.get('error') or 'sin respuesta')
            tipo = 'warning'
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': self.env._('Conexión con Juan'), 'message': mensaje, 'type': tipo,
                           'sticky': False}}


def _estado_del_canal(estado):
    """Un canal del informe de salud del Worker en palabras: apagado, sin configurar (qué falta), conectado…"""
    if not isinstance(estado, dict):
        return str(estado)
    if not estado.get('activo', True):
        return 'apagado'
    if not estado.get('configurado', True):
        faltan = ', '.join(str(f) for f in estado.get('faltan') or [])
        return f'sin configurar ({faltan})' if faltan else 'sin configurar'
    conectado = estado.get('conectado')
    return 'conectado' if conectado else ('desconectado' if conectado is False else 'listo')


def _entero_si_se_puede(valor):
    """5.0 → 5 (el Worker espera 5, no 5.0); 5.5 se queda."""
    return int(valor) if float(valor).is_integer() else valor
