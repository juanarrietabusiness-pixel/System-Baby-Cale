"""Juan y los envíos: cuánto cuesta el envío, sumarlo a la cotización y la promoción del mes.

Desde el 2026-12-08 (decisión del dueño: «cotización y factura con productos + envío») el envío ya no se pregunta: en
cuanto se sabe a dónde va, va en la cotización (``herramientas_cierre_envio.py``). Lo de abajo, sobre preguntarle si lo
suma, es la historia.

Pedido de la dueña (2026-11-12): «¿Ya Juan puede hacer los cálculos y preguntar bien … cuánto cobrar por estos envíos
para añadirlos a la cotización…?». Lo acordado: Juan pide el barrio o un punto de referencia, busca el lugar en la
tabla de la calculadora, dice el precio si hay uno claro, pregunta cuál si hay varios parecidos y pasa a una vendedora
si no lo encuentra o se cotiza aparte; la fecha de entrega la sigue confirmando una vendedora. Y ella: «me parecería
bien si Juan pregunta si quiere que le sume a la cotización el envío … tienes mi sí».

* ``cotizar_envio`` (lectura): el precio de la calculadora (``dcasa_envios``: la misma tabla, la misma tarifa, el mismo
  texto de «Copiar el precio») y la promoción vigente, aplicada a la cotización de ESTA conversación si hay una. Un
  solo estado por respuesta (``precio``, ``varios``, ``confirmar_lugar``, ``no_encontrado``, ``pedir_ubicacion``,
  ``pedir_referencia``, ``aparte``, ``en_revision``, ``apagado``…), cada uno con la frase lista para el cliente y lo
  que el modelo tiene que hacer.
* ``agregar_envio`` (construcción): suma o reemplaza el envío en la cotización de ESTA conversación (borrador o
  enviada, nunca una venta confirmada) por el mismo camino que «Agregar envío» (``sale.order._dcasa_envio_poner``) y
  vuelve a armar el PDF como ``cotizar``.
* Ninguna cuenta la hace el modelo de IA: el precio sale del motor de la tarifa y la promoción del motor de promociones.
* Sin la tarifa aprobada por Gerencia (o con «Juan cotiza envíos» apagado en Ajustes de Juan) no hay precios: pasa a
  una vendedora.
* Un lugar «Por revisar» (lo agregó alguien del equipo y Gerencia todavía no lo revisó; revisión adversarial I7) no
  tiene precio para el cliente: «el costo te lo confirma una vendedora» (estado ``aparte``) y no se suma.
* Revisión adversarial del 2026-11-12: el lugar «claro» se decide con TODAS las coincidencias, no solo con las que se
  muestran (M3); dos lugares que el cliente ve iguales y no cuestan lo mismo nunca dan un precio (I4); con más de una
  cotización abierta, ``cotizar_envio`` no mide la promoción con ninguna y ``agregar_envio`` pregunta a cuál (I6); y
  ``agregar_envio`` solo suma un lugar cuyo precio dio ``cotizar_envio`` en ESTA conversación (M5: lo dice la
  auditoría de herramientas, ``brian.accion``).
* La dirección exacta del cliente no se guarda (issue #25): la API la quita antes de ejecutar (y de la auditoría) y
  aquí se vuelve a quitar. Juan busca con el barrio, el PH o el punto de referencia.
* Cuando el precio sale de la ubicación del cliente, la frase nombra SU zona (barriada, o corregimiento y distrito) y no
  el lugar de la tabla que pone el precio, que puede ser un sitio conocido cercano (2026-12-02: «Envío a Basílica Menor
  Don Bosco…»). El precio no cambia.

Incidente del 2026-12-14 (una clienta copió tal cual una opción de la lista y Juan le cotizó otro lugar, que no
estaba en la lista): con conversación, el servidor ya no se fía de lo que mande el modelo.

* Recuerda en la conversación (``dcasa.conversacion.envio_eleccion``) las opciones que mostró (2 horas, o hasta otra
  búsqueda). Lo que elige el cliente —«1», «la 2», «el segundo», el nombre o la opción copiada, sin importar
  mayúsculas, tildes ni espacios— se resuelve contra esas opciones, sin buscar de nuevo. Un ``lugar_id`` que no está
  entre ellas se rechaza.
* Antes del precio pregunta «¿El envío es para …?» (estado ``confirmar_lugar``, sin cifras) y solo con el «sí»
  (``lugar_confirmado=true`` con ese mismo lugar) da el precio.
* Si no lo encuentra, o el cliente dice que no es ninguno (``no_es_ninguno``), no adivina: le pide su ubicación por
  WhatsApp (📎 › Ubicación) o, donde no se puede compartir, un punto de referencia.
* El punto que compartió el cliente o la ubicación guardada que confirmó (``dcasa_ubicacion``) no son una suposición:
  dan el precio sin preguntar. El chat de la tienda (sin conversación) sigue como antes.

Por región (decisión del dueño, 2026-12-17: «las provincias van por Ferguson»; ``envio_regiones.py``), con las tres
listas de Ajustes de Juan y solo si la agencia está encendida (si no, como antes):

* Al interior (lista «Solo por la agencia»): estado ``agencia``, con el monto de Ajustes (lo que cobra el motorizado
  por llevarlo al Ferguson), sin pedir la barriada ni pasar a una persona. Lo pone en la cotización
  ``envio_por_agencia`` (o ``cotizar``, que lo suma solo).
* Panamá Oeste (lista «Motorizado o agencia»): estado ``elegir_via``, con las dos opciones (``opciones_envio``: el
  motorizado de la calculadora y el Ferguson). Lo que escoja la clienta se pide con ``lugar="motorizado"`` o
  ``lugar="Ferguson"`` y vuelve como ``precio`` o como ``agencia``.
* A donde no se envía (lista «A donde no enviamos», Darién): estado ``no_enviamos``, sin cifras ni pasar a una persona.
* La ciudad de Panamá no está en ninguna: solo el motorizado.

Los nombres de las cifras no dicen «precio» a propósito: el Worker le pone «+ ITBMS» a todo número que venga en un
campo «precio» (los de los productos). El del envío lleva ITBMS solo si el producto del transportista lo tiene (con la
posición fiscal de la venta), y la frase ya lo dice. ``respaldo_envio`` (que el modelo no ve) le dice a la guardia del
Worker cada cifra del envío con su papel y su lugar (revisión adversarial I1, I2, I5, M1, M2).
"""
import json
import re
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.addons.dcasa_envios.motor import buscador, choferes
from odoo.addons.dcasa_envios.motor import tarjeta as motor_tarjeta
from odoo.addons.dcasa_envios.motor.promocion import con_el_precio_normal, recordar, respaldo, tiene_beneficio
from odoo.addons.dcasa_envios.motor.tarifa import Tarifa
from odoo.addons.dcasa_envios.motor.texto import dinero
from odoo.addons.dcasa_invoice.models import lineas as lineas_factura

from . import crm_reglas as R
from . import envio_regiones as ER
from .herramientas_juan import GRUPOS, PREFIJO

MAX_LUGAR = 120
# Lo que la gente pone antes de su lugar y no lo nombra («soy de…», «vivo en…», «es para…»).
ANTES_DE_SU_LUGAR = frozenset('soy vivo vivimos estoy estamos somos seria es para hasta por favor'.split())
MAX_OPCIONES = 5
MAX_PARECIDOS = 3
# Para decidir si el lugar es claro se miran todas las coincidencias (hasta el máximo de la búsqueda); se muestran 5.
MAX_COINCIDENCIAS = 200
MAX_COTIZACIONES = 5
MAX_COTIZADOS = 50          # cuántas llamadas a cotizar_envio de la conversación se miran en la auditoría
A_VENDEDORA = 'Llama a pasar_a_vendedora y dile al cliente exactamente el texto que devuelva.'
A_VENDEDORA_SEGUIDO = 'llama a pasar_a_vendedora y dile al cliente exactamente el texto que devuelva.'
# El día y la hora de llegada los confirma el equipo; lo único: la condición del mismo día de la base de
# conocimiento (decisión del dueño, 2026-12-02), sin escribir aquí ninguna hora.
FECHA_DE_ENTREGA = ('Si pregunta qué día le llega: lo único que puedes decir es la condición del mismo día tal cual '
                    'la trae buscar_conocimiento (el horario de los envíos: «si el pago entra antes de …, sale hoy»); '
                    'el día y la hora de llegada se los confirma el equipo.')
# Lo que se le mostró al cliente vale 2 horas (o hasta otra búsqueda); el lugar que confirmó, 24 horas.
VIGENCIA_OPCIONES = timedelta(hours=2)
VIGENCIA_CONFIRMADO = timedelta(hours=24)
# Donde el cliente puede mandar su ubicación desde el chat (el pin). En Instagram, Messenger y la tienda, no.
CANALES_CON_PIN = ('whatsapp_qr', 'whatsapp_cloud', 'telegram')
PEDIR_PIN = '¿Me comparte su ubicación? Toque 📎 › Ubicación.'
PEDIR_REFERENCIA = '¿Me dice un punto de referencia cercano, como un barrio, un PH, un súper o una iglesia?'
# Cómo elige de la lista: «1», «la 2», «el segundo», «opción 3», «la última».
ORDINALES = {
    'uno': 1, 'primero': 1, 'primera': 1, 'primer': 1, '1ro': 1, '1ra': 1, '1er': 1, '1o': 1, '1a': 1,
    'dos': 2, 'segundo': 2, 'segunda': 2, '2do': 2, '2da': 2, '2o': 2, '2a': 2,
    'tres': 3, 'tercero': 3, 'tercera': 3, 'tercer': 3, '3ro': 3, '3ra': 3, '3er': 3, '3o': 3, '3a': 3,
    'cuatro': 4, 'cuarto': 4, 'cuarta': 4, '4to': 4, '4ta': 4, '4o': 4, '4a': 4,
    'cinco': 5, 'quinto': 5, 'quinta': 5, '5to': 5, '5ta': 5, '5o': 5, '5a': 5,
    'ultimo': -1, 'ultima': -1,
}
RELLENO_DE_ELEGIR = frozenset((
    'el la los las lo es son de del opcion numero num nro no n seria sera esa ese esta este eso mi mio mia lugar que '
    'por favor porfa si ok dale bueno pues creo yo y a en option ya te le se dije dicho').split(' '))
RE_NO_ALFANUMERICO = re.compile(r'[^a-z0-9ñ]+')
# Se corrige: «no, mejor …», «ay no, el primero», «me equivoqué» (sin tildes). «No sé si llega hoy» no es corregirse.
INTERJECCION = r'(?:(?:ay+|uy+|ups|perdon|perdone|disculpe|disculpa|espere|espera)\b\W*)'
RE_SE_CORRIGE = re.compile(rf'^\W*{INTERJECCION}*(?:no|nop)\s*(?:[,.;:!…]|$|(?:mejor|es|era|el|la|esa?|ese)\b)'
                           r'|\b(?:mejor|me equivoque|equivocad[oa]|corrijo|quise decir)\b', re.IGNORECASE)
RE_ANTES_DE_LA_CORRECCION = re.compile(
    rf'^\W*(?:{INTERJECCION}|(?:no|nop|mejor|me equivoque|corrijo|quise decir)\b\W*)+', re.IGNORECASE)
SIN_CAMBIO = object()       # ``_j_envio_recordar``: lo que no se pasa se queda como estaba
# Con la clienta que ya escogió el motorizado en Panamá Oeste: el precio, sin volver a preguntarle (``elegir_via``).
SOLO_MOTORIZADO = 'juan_envio_solo_motorizado'
# Lo que dice la clienta para escoger en ``elegir_via`` (sin tildes ni mayúsculas); el nombre de la agencia también.
DICE_MOTORIZADO = frozenset(('motorizado', 'motorizada', 'moto', 'delivery', 'domicilio'))
DICE_AGENCIA = frozenset(('agencia', 'encomienda', 'encomiendas'))


def _no_sumado(motivo, mensaje, **extra):
    return {'sumado': False, 'motivo': motivo, 'instruccion': mensaje, **extra}


class BrianHerramientasJuanEnvios(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Lo común
    # ------------------------------------------------------------------

    @api.model
    def _j_envios_encendidos(self):
        """``None`` si Juan puede dar precios de envío; si no, la respuesta que corresponde (apagado o en revisión)."""
        if not self.env['dcasa.juan.ajustes'].obtener().cotizar_envios:
            return {'estado': 'apagado',
                    'frase_para_el_cliente': 'El costo del envío se lo confirma una vendedora.',
                    'instruccion': 'Los envíos los cotiza una vendedora. ' + A_VENDEDORA}
        if not self.env['dcasa.envio.tarifa'].sudo()._estado_publico()['aprobada']:
            return {'estado': 'en_revision',
                    'frase_para_el_cliente': 'El costo del envío se lo confirma una vendedora.',
                    'instruccion': 'La tarifa de envíos todavía no está aprobada por Gerencia: no des ningún precio de '
                                   'envío. ' + A_VENDEDORA + ' En el motivo pon a dónde va el envío (sin la dirección '
                                   'exacta).'}
        return None

    @api.model
    def _j_cotizaciones_de_la_conversacion(self, conv, estados=('draft', 'sent'), limite=None):
        """Las cotizaciones de ESTA conversación, la más reciente primero: del cliente y armadas para ella (Juan o una
        vendedora desde la pantalla las crean con el origen «Conversación …»; las demás quedan ligadas a su oportunidad
        al mandarlas)."""
        partner = conv.partner_id.sudo()
        if not partner:
            return self.env['sale.order']
        dominio = [('partner_id', 'child_of', partner.commercial_partner_id.id), ('state', 'in', list(estados))]
        de_la_conversacion = [('origin', '=', self.env._('Conversación %s', conv.name or conv.id_externo))]
        if conv.oportunidad_id:
            de_la_conversacion = ['|', ('opportunity_id', '=', conv.oportunidad_id.id)] + de_la_conversacion
        return self.env['sale.order'].sudo().search(dominio + de_la_conversacion, order='id desc', limit=limite)

    @api.model
    def _j_cotizacion_de_la_conversacion(self, conv, estados=('draft', 'sent')):
        """La cotización más reciente de ESTA conversación."""
        return self._j_cotizaciones_de_la_conversacion(conv, estados, limite=1)

    @api.model
    def _j_cotizaciones_para_preguntar(self, ordenes):
        """Las cotizaciones abiertas para que el cliente diga a cuál (número y total, como en su PDF)."""
        return [{'numero': orden.name, 'total_texto': dinero(orden.amount_total)} for orden in ordenes]

    @api.model
    def _j_envio_cotizacion_previa(self, conv, lugar_id):
        """Lo que devolvió ``cotizar_envio`` la última vez que le dio al cliente el precio de este lugar en ESTA
        conversación (estado «precio»), o ``None``. Lo dice la auditoría de herramientas (``brian.accion``), que guarda
        lo que devolvió cada llamada."""
        acciones = self.env['brian.accion'].sudo().search([
            ('herramienta', '=', PREFIJO + 'cotizar_envio'), ('dcasa_conversacion_id', '=', conv.id),
            ('estado', '=', 'hecha')], order='id desc', limit=MAX_COTIZADOS)
        for accion in acciones:
            try:
                datos = json.loads(accion.resultado or '{}')
            except ValueError:
                continue
            if isinstance(datos, dict) and datos.get('estado') == 'precio' \
                    and (datos.get('lugar') or {}).get('lugar_id') == lugar_id:
                return datos
        return None

    @api.model
    def _j_envio_ultima_cotizacion(self, conv):
        """Lo que devolvió el último ``cotizar_envio`` de ESTA conversación (``{}`` si no hubo o no se puede leer)."""
        accion = self.env['brian.accion'].sudo().search([
            ('herramienta', '=', PREFIJO + 'cotizar_envio'), ('dcasa_conversacion_id', '=', conv.id),
            ('estado', '=', 'hecha')], order='id desc', limit=1)
        try:
            datos = json.loads(accion.resultado or '{}') if accion else {}
        except ValueError:
            return {}
        return datos if isinstance(datos, dict) else {}

    @api.model
    def _j_envio_cotizado_en_la_conversacion(self, conv, lugar_id):
        """¿``cotizar_envio`` le dio al cliente el precio de este lugar en ESTA conversación (estado «precio»)?"""
        return self._j_envio_cotizacion_previa(conv, lugar_id) is not None

    @api.model
    def _j_envio_lugar(self, lugar_id):
        if isinstance(lugar_id, str) and lugar_id.strip().isdigit():
            lugar_id = int(lugar_id.strip())
        if isinstance(lugar_id, float) and lugar_id.is_integer():
            lugar_id = int(lugar_id)
        if isinstance(lugar_id, bool) or not isinstance(lugar_id, int) or lugar_id <= 0:
            raise BrianError('«lugar_id» es el número del lugar que devolvió cotizar_envio.')
        lugar = self.env['dcasa.envio.lugar'].sudo().browse(lugar_id).exists()
        if not lugar or not lugar.active:
            raise BrianError('Ese lugar ya no está en la tabla de envíos: vuelve a buscarlo con cotizar_envio.')
        return lugar

    @api.model
    def _j_envio_tarjeta(self, lugar):
        """Lo que la calculadora muestra de ese lugar (precio, zona, chips, texto de «Copiar el precio»)."""
        tarifa = self.env['dcasa.envio.tarifa'].sudo()._vigente_motor() or Tarifa({})
        datos = lugar._como_motor()
        return dict(motor_tarjeta.tarjeta(datos, tarifa), id=lugar.id, prov=datos['prov'], dist=datos['dist'],
                    corr=datos['corr'])

    @api.model
    def _j_envio_aparte(self, tarjeta, destino=None):
        """``destino``: la zona del cliente, si el envío sale de su ubicación (ver ``motor_tarjeta.con_destino``)."""
        por_que = ', '.join(c['texto'] for c in tarjeta['chips'] if c['clase'] == 'aparte') or 'se cotiza aparte'
        nombre = destino or tarjeta['nombre']
        return {
            'estado': 'aparte', 'motivo': 'aparte', 'lugar': {'nombre': nombre, 'zona': tarjeta['zona']},
            'por_que': por_que,
            'frase_para_el_cliente': f'El envío a {nombre} se cotiza aparte: se lo confirma una vendedora.',
            'instruccion': f'Este envío no tiene precio en la tabla ({por_que}): no des ninguna cifra. {A_VENDEDORA}',
        }

    @api.model
    def _j_envio_sin_revisar(self, tarjeta, destino=None):
        """Un lugar que agregó alguien del equipo y Gerencia todavía no revisó: sin precio para el cliente."""
        nombre = destino or tarjeta['nombre']
        return {
            'estado': 'aparte', 'motivo': 'sin_revisar',
            'lugar': {'nombre': nombre, 'zona': tarjeta['zona']},
            'por_que': 'lugar agregado hace poco, todavía sin revisar por Gerencia',
            'frase_para_el_cliente': f'El costo del envío a {nombre} se lo confirma una vendedora.',
            'instruccion': 'Ese lugar lo agregó hace poco alguien del equipo y Gerencia todavía no lo revisó: no des '
                           'ninguna cifra. ' + A_VENDEDORA,
        }

    @api.model
    def _j_envio_lo_prometido(self, orden, tarjeta):
        """Si la cotización ya tiene ESE envío con su promoción sumada y vigente (no venció): ``(resultado, terminos)``
        con los términos con que se sumó; si no, ``(None, None)``."""
        if len(orden) != 1:
            return None, None
        envio = orden.order_line.filtered(lambda linea: linea.dcasa_envio_lugar_id.id == tarjeta['id'])
        promocion = orden.order_line.filtered('dcasa_promocion_envio_id')
        if not envio or len(promocion) != 1 or not promocion._dcasa_promocion_coherente():
            return None, None
        _envio, resultado, terminos, _porque = orden._dcasa_promocion_revisar()
        return resultado, terminos

    @api.model
    def _j_envio_con_promocion(self, conv, tarjeta, orden=None, resultado=None, prometido=None):
        """El precio normal, la promoción y la frase.

        * Si la cotización de esta conversación ya tiene ese envío con su promoción sumada (y no venció), se recuerda
          lo prometido con los términos con que se sumó, sin «hasta cuándo» (la promoción puede haber terminado).
        * Si no, la promoción vigente HOY: con la compra de la cotización si hay una, o con sus condiciones si no.
          Juan nunca ofrece una promoción que ya terminó (revisión adversarial, segunda vuelta, I-1).

        ``resultado`` / ``prometido``: los que ya usó ``_dcasa_envio_poner`` al sumar el envío."""
        if orden is None:
            orden = self._j_cotizacion_de_la_conversacion(conv)
        if resultado is None:
            resultado, prometido = self._j_envio_lo_prometido(orden, tarjeta)
        if resultado is None:
            compra = orden._dcasa_envio_compra() if len(orden) == 1 else None
            resultado, _promocion = self.env['dcasa.envio.promocion'].sudo()._aplicar(
                tarjeta['total'], tarjeta['prov'], tarjeta['dist'], compra)
        # El ITBMS del envío: el del producto del transportista con la posición fiscal de la venta (M2).
        lleva_itbms = (orden or self.env['sale.order'])._dcasa_envio_lleva_itbms()
        itbms = ' Al envío se le suma el ITBMS.' if lleva_itbms else ''
        desglose = (self._j_envio_desglose(tarjeta) + itbms.strip()).strip()
        if prometido and resultado['aplica']:
            normal = f'El envío a {self._j_envio_como_lo_ve(tarjeta)} cuesta normalmente {tarjeta["total_txt"]}.'
            frase = ' '.join(p for p in (normal, desglose, recordar(prometido, resultado)) if p)
        elif tiene_beneficio(resultado):
            # (1) el precio normal dicho como normal, (2) lo que D'CASA resta con la promoción, (3) hasta cuándo.
            frase = con_el_precio_normal(resultado, self._j_envio_como_lo_ve(tarjeta), desglose)
        else:
            frase = ' '.join(p for p in (tarjeta['texto_cliente'] + itbms, resultado['frase']) if p)
        datos = {
            'estado': 'precio',
            # Con la ubicación del cliente, su zona (``destino``): el lugar de la tabla puede ser un sitio conocido.
            'lugar': {'lugar_id': tarjeta['id'], 'nombre': tarjeta.get('destino') or tarjeta['nombre'],
                      'zona': tarjeta['zona']},
            'envio_normal': tarjeta['total'], 'envio_normal_texto': tarjeta['total_txt'],
            'envio_lleva_itbms': lleva_itbms,
            'promocion': self._j_promocion_como_dict(resultado) if resultado['hay_promocion'] else None,
            'frase_para_el_cliente': frase,
            'respaldo_envio': self._j_envio_respaldo(tarjeta, resultado, lleva_itbms),
        }
        if prometido and resultado['aplica']:
            datos['promocion']['ya_sumada'] = True
            # La frase de recordar no dice el mínimo: la guardia no lo deja decir como condición nueva.
            datos['respaldo_envio']['lugares'][0]['minimo'] = None
        return datos, orden, resultado

    @staticmethod
    def _j_envio_respaldo(tarjeta, resultado, lleva_itbms, total=None):
        """Lo que la guardia del Worker deja decir del envío (el modelo no lo ve): las cifras de ESTE lugar, cada una
        con su papel (ver ``motor/promocion.respaldo``), y el total de la cotización si se acaba de sumar el envío."""
        cargos = []
        if tarjeta.get('extras'):        # el desglose que dice la frase: «Tarifa $45 + peaje $5.»
            cargos = [{'nombre': 'tarifa', 'monto': tarjeta['base']}] + [
                {'nombre': c['nombre'].lower(), 'monto': c['monto']} for c in tarjeta['extras']]
        # Con la ubicación del cliente, la frase nombra su zona («Envío a Brisas del Golf, San Miguelito»): cada parte
        # es un nombre de este lugar para la guardia (si no, «lugarNoCotizado» la tomaba por un lugar sin cotizar).
        de_su_zona = [p.strip() for p in (tarjeta.get('destino') or '').split(',')]
        lugar = respaldo(resultado, nombres=(tarjeta['nombre'], tarjeta.get('corr'), tarjeta.get('dist'), *de_su_zona),
                         cargos=cargos, lleva_itbms=lleva_itbms)
        return {'lugares': [lugar], 'total': total}

    @staticmethod
    def _j_envio_desglose(tarjeta):
        """«Tarifa $45 + peaje $5.» si el envío tiene cargos aparte (lo mismo que dice «Copiar el precio»), o «»."""
        if not tarjeta.get('extras'):
            return ''
        cargos = ' + '.join(f"{c['nombre'].lower()} {dinero(c['monto'])}" for c in tarjeta['extras'])
        return f"Tarifa {dinero(tarjeta['base'])} + {cargos}. "

    @staticmethod
    def _j_promocion_como_dict(resultado):
        fila = {'nombre': resultado['nombre'], 'aplica': resultado['aplica'], 'motivo': resultado['motivo'],
                'condicional': resultado['condicional']}
        if resultado['aplica']:
            fila.update(envio_con_promocion=resultado['precio_final'],
                        envio_con_promocion_texto=dinero(resultado['precio_final']),
                        ahorro=resultado['ahorro'], ahorro_texto=dinero(resultado['ahorro']))
        if resultado['compra_medida'] is not None:
            fila['compra_medida_texto'] = dinero(resultado['compra_medida'])
        return fila

    # ------------------------------------------------------------------
    # cotizar_envio
    # ------------------------------------------------------------------

    @staticmethod
    def _j_envio_como_lo_ve(tarjeta):
        """«Inversiones Ensayo (Los Ensayos, La Chorrera)»: el lugar como se lo nombra al cliente (el corregimiento y el
        distrito, como en «Copiar el precio»), sin «Zona:» ni «(aprox.)». Si el envío sale de la ubicación del cliente,
        su zona (``motor_tarjeta.con_destino``)."""
        return tarjeta.get('destino') or motor_tarjeta.lugar_con_zona(tarjeta)

    @classmethod
    def _j_envio_grupos(cls, resultados, revisados=None):
        """Los encontrados juntados por lo que ve el cliente (nombre y zona): ``[(tarjeta, mismo_precio)]``.

        Dos lugares que el cliente no puede distinguir (el archivo real trae casos con el mismo nombre en la misma zona)
        son uno solo si cuestan lo mismo; si no cuestan lo mismo, ``mismo_precio`` es falso y no se puede preguntar
        cuál: se pide un punto de referencia. Un lugar «Por revisar» (``revisados``: los ids revisados) no cuenta para
        eso si en el grupo hay uno revisado, y el revisado es el que representa al grupo (M-3)."""
        grupos = {}
        for tarjeta in resultados:
            # Sin tildes ni mayúsculas: «José» y «Jose» son el mismo lugar para la clienta (conversación 487).
            grupos.setdefault(buscador.sin_tildes(cls._j_envio_como_lo_ve(tarjeta)), []).append(tarjeta)
        salida = []
        for grupo in grupos.values():
            cuentan = grupo
            if revisados is not None and any(t['id'] in revisados for t in grupo):
                cuentan = [t for t in grupo if t['id'] in revisados]
            salida.append((cuentan[0], len({(t['con_precio'], t.get('total')) for t in cuentan}) == 1))
        return salida

    @api.model
    def _j_envio_gemelo_con_otro_precio(self, tarjeta):
        """¿Hay otro lugar que el cliente ve igual (mismo nombre, corregimiento y distrito), revisado por Gerencia, y
        que no cuesta lo mismo? Entonces el cliente no puede decir cuál es y no se da ningún precio (I4). Un gemelo «Por
        revisar» no le quita el precio al lugar de verdad (M-3)."""
        Lugar = self.env['dcasa.envio.lugar'].sudo()
        lugar = Lugar.browse(tarjeta['id'])
        nombre = buscador.sin_tildes(lugar.name)
        indice, ids = Lugar._indice()
        iguales = [i for i, otro in zip(ids, indice.lugares, strict=True)
                   if i != lugar.id and buscador.sin_tildes(otro.get('nombre')) == nombre]
        otros = Lugar.search([('id', 'in', iguales), ('dist', '=', lugar.dist), ('revisado', '=', True)],
                             limit=MAX_OPCIONES)
        como_lo_ve = buscador.sin_tildes(self._j_envio_como_lo_ve(tarjeta))
        for otro in otros:
            gemela = self._j_envio_tarjeta(otro)
            if buscador.sin_tildes(self._j_envio_como_lo_ve(gemela)) == como_lo_ve and \
                    (gemela['con_precio'], gemela.get('total')) != (tarjeta['con_precio'], tarjeta.get('total')):
                return True
        return False

    @staticmethod
    def _j_envio_mismo_nombre(tarjeta):
        return {
            'estado': 'no_encontrado', 'motivo': 'mismo_nombre', 'parecidos': [],
            'frase_para_el_cliente': f'Hay más de un lugar llamado «{tarjeta["nombre"]}» en esa zona. ¿Me dice un '
                                     'punto de referencia cercano, como un súper, una iglesia o un PH?',
            'instruccion': 'Hay dos lugares con el mismo nombre y la misma zona y no cuestan lo mismo: no des ningún '
                           'precio. Pídele un punto de referencia cercano (nunca la dirección exacta) y vuelve a '
                           'llamar. Si no lo sabe, ' + A_VENDEDORA_SEGUIDO,
        }

    @api.model
    def _j_envio_claro(self, texto, grupos):
        """El lugar claro: si hay uno solo, o si uno (y solo uno) se llama exactamente como lo escribió el cliente (sin
        tildes, abreviaturas ni palabras de relleno). ``(tarjeta, mismo_precio)``, o ``(None, None)`` si hay que
        preguntar cuál."""
        if len(grupos) == 1:
            return grupos[0]
        buscado = list(dict.fromkeys(buscador.tokens(texto)))
        iguales = [g for g in grupos if buscado and list(dict.fromkeys(buscador.tokens(g[0]['nombre']))) == buscado]
        if not iguales and buscado:               # el nombre con su zona, como lo muestra la lista
            iguales = [g for g in grupos if buscado in (
                list(dict.fromkeys(buscador.tokens(f"{g[0]['nombre']} {zona}")))
                for zona in (g[0].get('corr'), f"{g[0].get('corr')} {g[0].get('dist')}"))]
        if not iguales and buscado:               # su barriada y su zona, en cualquier orden y sin nada más
            iguales = [g for g in grupos if self._j_envio_es_su_nombre_y_su_zona(buscado, g[0])]
        return iguales[0] if len(iguales) == 1 else (None, None)

    @staticmethod
    def _j_envio_es_su_nombre_y_su_zona(dichas, tarjeta):
        """¿Escribió el nombre entero de este lugar y lo demás es solo su zona? («24 de Diciembre, Felipillo» es la
        barriada, no la lavandería ni el parque que se llaman como ella: conversación 736, 2026-12-29.)"""
        nombre = buscador.tokens(tarjeta['nombre'])   # entero: «Ensayo» solo no es «PH Torre Ensayo»
        zona = {p for parte in ('corr', 'dist', 'prov') for p in buscador.tokens(tarjeta.get(parte))}
        resto = set(dichas) - set(nombre) - buscador.GENERICAS - ANTES_DE_SU_LUGAR
        return bool(nombre) and set(nombre) <= set(dichas) and resto <= zona

    @api.model
    def _j_envio_solo_dijo_el_distrito(self, texto, tarjetas):
        """El distrito de estos lugares si lo único que escribió fue eso («soy de Chorrera», conversación 711): no hay
        lista que valga entre cien barriadas; se le dice que sí llegamos y se le pregunta la suya."""
        dichas = set(buscador.tokens(texto)) - buscador.GENERICAS - ANTES_DE_SU_LUGAR
        distritos = {t.get('dist') for t in tarjetas if t.get('dist')}
        suyos = [d for d in distritos if dichas and dichas <= set(buscador.tokens(d))]
        return suyos[0] if len(suyos) == 1 else None

    @staticmethod
    def _j_envio_pedir_barriada(distrito):
        return {
            'estado': 'pedir_barriada', 'motivo': 'solo_distrito', 'distrito': distrito,
            'frase_para_el_cliente': f'Sí llegamos a {distrito}. ¿En qué barriada o sector está?',
            'instruccion': 'Solo dijo el distrito: dile que SÍ llegamos y hazle esa pregunta tal cual, sin darle una '
                           'lista de lugares ni ningún precio. Cuando conteste, vuelve a llamar con lugar=lo que '
                           'escriba.',
        }

    @api.model
    def _j_envio_sin_hacerla_escoger(self, conv, memoria, texto):
        """Salieron varios lugares: ¿se puede contestar sin mandarle la lista? Todos en su corregimiento y al mismo
        precio, solo dijo el distrito, o todos se llaman así y cuestan lo mismo. Si no, ``None``: se pregunta cuál."""
        todos_iguales = self._j_envio_todos_en_un_corregimiento(conv, memoria, texto)
        if todos_iguales:
            return todos_iguales
        encontrados = self.env['dcasa.envio.lugar'].sudo().buscar_para_cotizar(texto, limite=MAX_OPCIONES)
        distrito = self._j_envio_solo_dijo_el_distrito(texto, encontrados['resultados'])
        if distrito:
            return self._j_envio_todo_el_distrito_por_la_agencia(conv, texto, distrito) \
                or self._j_envio_pedir_barriada(distrito)
        return self._j_envio_todos_cuestan_lo_mismo(conv, texto)

    @api.model
    def _j_envio_todo_el_distrito_por_la_agencia(self, conv, texto, distrito):
        """Si a todo ese distrito se manda por la agencia, preguntarle la barriada no cambia nada: esa respuesta de una
        vez. ``None`` si a algún lugar sí llega el motorizado."""
        encontrados = self.env['dcasa.envio.lugar'].sudo().buscar_para_cotizar(texto, limite=MAX_COINCIDENCIAS)
        tarjetas = [t for t in encontrados['resultados'] if t.get('dist') == distrito]
        vetos = self.env['dcasa.envio.veto'].sudo()._de_un_lugar(
            {'dist': distrito, 'prov': tarjetas[0].get('prov') if tarjetas else ''})
        if vetos:                     # el distrito entero (o su provincia): no se le pregunta la barriada
            cual, lugar, agencia = self._j_envio_region_con_veto(vetos[0], '')
            return self._j_envio_no_enviamos(lugar) if cual == ER.SIN_ENVIO \
                else self._j_envio_por_la_agencia(conv, distrito, 'interior', agencia)
        if len(encontrados['resultados']) < encontrados['total'] or any(t['con_precio'] for t in tarjetas):
            return None
        respuesta = None
        for tarjeta in tarjetas:
            respuesta = self._j_envio_por_region_del_lugar(conv, tarjeta, destino=distrito)
            if not respuesta or respuesta['estado'] != 'agencia':
                return None
        return respuesta

    @api.model
    def _j_envio_todos_cuestan_lo_mismo(self, conv, texto):
        """Todos los lugares que se llaman como ella escribió están en su distrito y cuestan lo mismo: se le da ese
        precio sin hacerla escoger de una lista (nota del dueño sobre el envío; conversación 638). ``None`` si alguno
        cuesta distinto, no tiene precio, falta revisarlo o solo se le parece."""
        encontrados = self.env['dcasa.envio.lugar'].sudo().buscar_para_cotizar(texto, limite=MAX_COINCIDENCIAS)
        tarjetas = encontrados['resultados']
        if len(tarjetas) < 2 or len(tarjetas) < encontrados['total']:
            return None
        if len({(t['dist'], t['prov'], t.get('total')) for t in tarjetas}) != 1:
            return None
        dichas = set(buscador.tokens(texto)) - buscador.GENERICAS - ANTES_DE_SU_LUGAR
        zona = {p for t in tarjetas for parte in ('corr', 'dist', 'prov') for p in buscador.tokens(t.get(parte))}
        suyas = dichas - zona
        if not suyas or not all(suyas <= set(buscador.tokens(t['nombre'])) for t in tarjetas) \
                or any(self._j_envio_sin_precio_para_el_cliente(t) for t in tarjetas):
            return None
        # El que la representa: el corregimiento o la barriada antes que un edificio o un comercio.
        orden = {tipo: i for i, tipo in enumerate(buscador.TIPOS)}
        Lugar = self.env['dcasa.envio.lugar'].sudo()
        tarjeta = min(tarjetas, key=lambda t: orden.get(Lugar.browse(t['id']).tipo, len(orden)))
        datos = self._j_envio_precio(conv, tarjeta, destino=texto)
        if datos.get('estado') in ('precio', 'elegir_via'):
            self._j_envio_recordar(conv, opciones=None, pendiente=None, buscado=texto,
                                   confirmado=self._j_envio_candidato(tarjeta))
            datos['instruccion'] += (' Hay varios lugares con ese nombre y todos cuestan lo mismo: no le '
                                     'preguntes cuál es.')
        return datos

    @herramienta(
        nombre=PREFIJO + 'cotizar_envio',
        descripcion='Cuánto cuesta el envío a donde dice el cliente (barrio, PH, punto de referencia o ciudad del '
                    'interior; nunca la dirección exacta), con la promoción vigente. Devuelve el estado, la frase y '
                    'qué hacer. Esas cifras solo salen de aquí.',
        parametros={
            'lugar': {'type': 'string', 'description': 'A dónde va, como lo escribe el cliente: «Villa Lucre», «PH '
                                                       'Ocean Park», «cerca del hospital». Si elige de la lista («la '
                                                       '2», el nombre que copió), tal cual. Si escogió en '
                                                       '«elegir_via»: «motorizado» o el nombre de la agencia. Sin '
                                                       'número de casa, apartamento ni piso.'},
            'lugar_id': {'type': 'integer', 'description': 'Solo el lugar_id de una opción que devolvió esta '
                                                           'herramienta (estado «varios» o «confirmar_lugar»).'},
            'lugar_confirmado': {'type': 'boolean', 'description': 'true solo con el lugar_id de «confirmar_lugar», '
                                                                   'después de que el cliente dijo que sí es ahí.'},
            'no_es_ninguno': {'type': 'boolean', 'description': 'true si el cliente dijo que no es ninguno de la '
                                                                'lista o que no es ese lugar.'},
            'confirmada': {'type': 'boolean', 'description': 'Sin lugar: true solo después de que el cliente te '
                                                             'confirmó que el envío va a la ubicación que ya teníamos '
                                                             '(estado «confirmar_ubicacion»). Nunca si dijo que se '
                                                             'mudó o que está en otro sitio.'},
        },
        nivel='lectura', categoria='ventas', grupos=GRUPOS,
        ejemplos=['«¿cuánto cuesta el envío a Villa Lucre?» → cotizar_envio(lugar=Villa Lucre)',
                  'eligió «la 2» de la lista → cotizar_envio(lugar=la 2) o cotizar_envio(lugar_id=…)',
                  '«sí, ahí es» (confirmar_lugar) → cotizar_envio(lugar_id=…, lugar_confirmado=true)',
                  '«no es ninguno» → cotizar_envio(no_es_ninguno=true)',
                  '«mejor por Ferguson» (elegir_via) → cotizar_envio(lugar=Ferguson)',
                  '«sí, a la misma de la vez pasada» → cotizar_envio(confirmada=true)'],
    )
    def _juan_cotizar_envio(self, lugar=None, lugar_id=None, confirmada=False, lugar_confirmado=False,
                            no_es_ninguno=False):
        por_ubicacion = self.env.context.get('juan_envio_por_ubicacion')
        # La zona del cliente (si la API la sacó de su ubicación): nombra el destino en vez del lugar de la tabla.
        destino = self.env.context.get('juan_envio_destino') if por_ubicacion else None
        datos = self._j_cotizar_envio(lugar, lugar_id, confirmada=confirmada is True, destino=destino,
                                      lugar_confirmado=lugar_confirmado is True, no_es_ninguno=no_es_ninguno is True)
        if por_ubicacion:
            # El lugar salió de la ubicación del cliente (la API la cambió por el lugar más cercano): lo dice, sin
            # coordenadas (contrato de «Brian de la tienda» §4).
            datos['por_ubicacion'] = True
        return datos

    @api.model
    def _j_conversacion_opcional(self):
        """La conversación si la API la puso; si no (``cotizar_envio`` desde el chat de la tienda), vacía."""
        conversacion_id = self.env.context.get('juan_conversacion_id')
        return self.env['dcasa.conversacion'].sudo().browse(conversacion_id).exists() if conversacion_id \
            else self.env['dcasa.conversacion']

    @api.model
    def _j_cotizar_envio(self, lugar=None, lugar_id=None, confirmada=False, destino=None, lugar_confirmado=False,
                         no_es_ninguno=False, de_confianza=False):
        """``confirmada``: el cliente confirmó que el envío va a su ubicación guardada (lo usa ``dcasa_ubicacion``; aquí
        no hay ubicación guardada). ``destino``: la zona del cliente («Brisas del Golf, San Miguelito») cuando el lugar
        sale de su ubicación: la frase lo nombra así y no con el lugar de la tabla, que puede ser un sitio conocido
        (2026-12-02). El precio y la promoción no cambian.

        Con conversación (incidente del 2026-12-14): el lugar sale de lo que se le mostró al cliente y el precio, de su
        «sí» (``lugar_confirmado``). ``de_confianza``: el lugar no es una suposición (el punto que compartió o la
        ubicación guardada que confirmó, ``dcasa_ubicacion``): precio sin preguntar, y queda como el confirmado."""
        conv = self._j_conversacion_opcional()
        apagado = self._j_envios_encendidos()
        if apagado:
            return apagado
        if conv and not de_confianza:
            return self._j_cotizar_envio_eligiendo(conv, lugar, lugar_id, lugar_confirmado, no_es_ninguno)
        if no_es_ninguno and lugar_id is None and not (isinstance(lugar, str) and lugar.strip()):
            return self._j_envio_pedir_ubicacion(conv)
        if lugar_id is not None:
            tarjeta = self._j_envio_tarjeta(self._j_envio_lugar(lugar_id))
        else:
            por_region = self._j_envio_por_region_del_texto(conv, lugar)
            if por_region:                       # el interior (por la agencia) o a donde no se envía
                return por_region
            tarjeta = self._j_envio_buscar(lugar)
            if 'estado' in tarjeta:              # no encontrado, varios o dos iguales con otro precio
                tarjeta.pop('_candidatos', None)
                return tarjeta
        datos = self._j_envio_precio(conv, tarjeta, destino)
        if conv and datos.get('estado') in ('precio', 'elegir_via'):
            # Su punto manda sobre la lista o la pregunta de antes, que ya no valen. Con su zona (``destino``), para
            # nombrarla igual si después escoge el motorizado o la agencia.
            confirmado = self._j_envio_candidato(tarjeta)
            if destino:
                confirmado['destino'] = destino
            self._j_envio_recordar(conv, opciones=None, pendiente=None, confirmado=confirmado)
        return datos

    @api.model
    def _j_envio_precio(self, conv, tarjeta, destino=None):
        """El precio de un lugar ya decidido (o la respuesta sin precio: aparte, sin revisar, dos iguales)."""
        destino = ' '.join(str(destino or '').split())[:MAX_LUGAR] or None
        por_region = self._j_envio_por_region_del_lugar(conv, tarjeta, destino)
        if por_region:                            # el interior, sin motorizado en Panamá Oeste o a donde no se envía
            return por_region
        sin_precio = self._j_envio_sin_precio_para_el_cliente(tarjeta, destino=destino)
        if sin_precio:
            return sin_precio
        # El destino se pone DESPUÉS de revisar el precio: los gemelos (I4) se comparan con el nombre de la tabla.
        tarjeta = motor_tarjeta.con_destino(tarjeta, destino)
        abiertas = self._j_abiertas_por_cobrar(conv, limite=MAX_COTIZACIONES + 1) if conv \
            else self.env['sale.order']
        # Con más de una cotización abierta no se sabe de cuál habla el cliente: la promoción se dice con sus
        # condiciones (sin «tu compra pasa de…») y, para sumar el envío, se le pregunta a cuál (I6).
        datos, orden, resultado = self._j_envio_con_promocion(
            conv, tarjeta, orden=abiertas if len(abiertas) == 1 else abiertas.browse())
        datos.update(self._j_envio_que_sigue(tarjeta, abiertas, orden) if conv else self._j_envio_que_sigue_tienda())
        if destino:
            # La zona de su ubicación (barriada o corregimiento y distrito; nunca la dirección exacta):
            # ``agregar_envio`` la vuelve a usar, y el modelo la puede decir si pregunta a dónde va.
            datos['zona_de_entrega'] = destino
        if resultado['condicional'] or resultado['aplica']:
            datos['instruccion'] += ' No calcules nada: las cifras de la promoción son las de la frase.'
        if not self.env.context.get(SOLO_MOTORIZADO):
            agencia = self._j_envio_agencia_si(tarjeta, ER.AMBAS)
            if agencia:                           # Panamá Oeste: el motorizado o la agencia, lo que prefiera
                return self._j_envio_elegir_via(conv, tarjeta, datos, agencia)
        return datos

    # ------------------------------------------------------------------
    # Por región (2026-12-17): el interior por la agencia, Panamá Oeste a escoger y a Darién no se envía
    # ------------------------------------------------------------------

    @api.model
    def _j_envio_region(self, texto, estricto=False):
        """``(region, lugar, agencia)``: la región del texto según los vetos de Envíos y las listas de Ajustes de Juan
        (``envio_regiones``), el lugar que la nombró y ``(nombre, monto)`` de la agencia. Con la agencia apagada, el
        interior y Panamá Oeste se cotizan como antes (``(None, None, None)``); a donde no se envía, igual no se envía.
        ``estricto``: ya no se le va a preguntar cuál es (el destino de la agencia)."""
        vetos = self.env['dcasa.envio.veto'].sudo()._de_un_texto(texto, estricto=estricto)
        return self._j_envio_region_con_veto(vetos[0] if vetos else None, texto)

    @api.model
    def _j_envio_region_con_veto(self, veto, texto):
        """La región de ``texto`` con las listas de Ajustes, pero primero el veto (Envíos › Lugares a donde no
        enviamos): «de ninguna forma» no se envía; «a domicilio no» va por la agencia y, si está apagada, tampoco se
        envía."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        agencia = ajustes._envio_agencia()
        if veto:
            por_la_agencia = agencia and veto['alcance'] != 'todo'
            return ER.AGENCIA if por_la_agencia else ER.SIN_ENVIO, veto['nombre'], agencia
        listas = {cual: lugares for cual, lugares in ajustes._envio_regiones().items() if cual != ER.SIN_ENVIO}
        region, lugar = ER.region(texto, listas)
        if region and not agencia:
            return None, None, None
        return region, lugar, agencia

    @api.model
    def _j_envio_region_del_lugar(self, tarjeta):
        """Como ``_j_envio_region``, de un lugar de la tabla: su veto ya viene en la tarjeta y su región sale del
        distrito y la provincia, no de su nombre (un barrio puede llamarse «Colón» y estar en La Chorrera)."""
        return self._j_envio_region_con_veto(
            tarjeta.get('veto'), ', '.join(p for p in (tarjeta.get('dist'), tarjeta.get('prov')) if p))

    @api.model
    def _j_envio_agencia_si(self, tarjeta, region):
        """``(nombre, monto)`` de la agencia si el lugar de la tabla es de ``region`` (y la agencia está encendida)."""
        cual, _lugar, agencia = self._j_envio_region_del_lugar(tarjeta)
        return agencia if cual == region else None

    @api.model
    def _j_envio_por_region_del_texto(self, conv, texto):
        """Lo que escribió nombra el interior (``agencia``: directo, sin buscar la barriada) o un lugar a donde no se
        envía (``no_enviamos``); si no, ``None`` (Panamá Oeste necesita el lugar de la tabla para el motorizado)."""
        cual, lugar, agencia = self._j_envio_region(texto)
        if cual == ER.SIN_ENVIO:
            return self._j_envio_no_enviamos(lugar)
        if cual == ER.AGENCIA:
            return self._j_envio_por_la_agencia(conv, lugar, 'interior', agencia)
        return None

    @api.model
    def _j_envio_por_region_del_lugar(self, conv, tarjeta, destino=None):
        """Por la región del lugar de la tabla: el interior va por la agencia, Panamá Oeste sin precio del motorizado
        (se cotiza aparte) también, y a donde no se envía no se envía. ``None``: sigue con el precio de la tabla."""
        cual, lugar, agencia = self._j_envio_region_del_lugar(tarjeta)
        if cual == ER.SIN_ENVIO:
            return self._j_envio_no_enviamos(lugar)
        nombre = destino or tarjeta['nombre']
        if cual == ER.AGENCIA:
            return self._j_envio_por_la_agencia(conv, nombre, 'interior', agencia)
        if cual == ER.AMBAS:
            sin_precio = self._j_envio_sin_precio_para_el_cliente(tarjeta, destino=destino)
            if sin_precio and sin_precio.get('motivo') == 'aparte':
                return self._j_envio_por_la_agencia(conv, nombre, 'sin_motorizado', agencia)
        if cual is None and self._j_envio_queda_lejos(tarjeta):
            # Más lejos de lo que cubre la tabla (pedido del dueño, 2026-12-23): primero la agencia, no una vendedora.
            agencia = self.env['dcasa.juan.ajustes'].obtener()._envio_agencia()
            sin_precio = self._j_envio_sin_precio_para_el_cliente(tarjeta, destino=destino) if agencia else None
            if sin_precio and sin_precio.get('motivo') == 'aparte':
                datos = self._j_envio_por_la_agencia(conv, nombre, 'lejos', agencia)
                datos['instruccion'] += (f' Ofrécele primero {agencia[0]}. Solo si insiste en que se lo lleven a la '
                                         'puerta: ' + A_VENDEDORA_SEGUIDO)
                return datos
        return None

    @staticmethod
    def _j_envio_queda_lejos(tarjeta):
        """¿No tiene precio porque pasa del máximo de km de la tarifa? (no por no tener carretera o medida)."""
        return not tarjeta['con_precio'] and any(
            c['clase'] == 'aparte' and c['texto'].startswith('más de ') for c in tarjeta['chips'])

    @staticmethod
    def _j_envio_no_enviamos(lugar):
        """A ese lugar por el momento no se envía (Darién): sin cifras y sin pasar a una persona."""
        return {
            'estado': 'no_enviamos', 'lugar': {'nombre': lugar},
            'frase_para_el_cliente': f'Por el momento no enviamos a {lugar}.',
            'instruccion': 'Dile la frase tal cual: no des ningún monto de envío, no lo cotices de otra forma y no '
                           'pases la conversación a una persona por eso. Si quiere que se lo enviemos a otro lugar, '
                           'vuelve a llamar a cotizar_envio con ese lugar.',
        }

    @api.model
    def _j_envio_por_la_agencia(self, conv, destino, motivo, agencia):
        """Estado ``agencia``: el envío va por la agencia de Ajustes de Juan (el Ferguson) con su monto (lo que cobra el
        motorizado por llevarlo a la agencia). ``motivo``: ``interior``, ``sin_motorizado`` (Panamá Oeste, sin precio
        del motorizado), ``lejos`` (pasa del máximo de km de la tarifa) o ``eligio`` (lo escogió en ``elegir_via``). No
        escribe nada (``cotizar_envio`` es de lectura): lo pone ``envio_por_agencia`` o, sin cotización todavía,
        ``cotizar`` lo suma solo."""
        nombre, monto = agencia
        destino = ' '.join(str(destino or '').split())[:MAX_LUGAR]
        abiertas = self._j_abiertas_por_cobrar(conv, limite=MAX_COTIZACIONES + 1) if conv \
            else self.env['sale.order']
        orden = abiertas if len(abiertas) == 1 else abiertas.browse()
        lleva_itbms = (orden or self.env['sale.order'])._dcasa_envio_lleva_itbms()
        datos = {
            'estado': 'agencia', 'motivo': motivo,
            'agencia': {'nombre': nombre, 'destino': destino, 'monto': monto, 'monto_texto': dinero(monto)},
            'lugar': {'nombre': destino},
            'envio_lleva_itbms': lleva_itbms,
            'frase_para_el_cliente': self._j_agencia_frase(nombre, monto, destino, lleva_itbms),
            'respaldo_envio': self._j_agencia_respaldo(nombre, destino, monto, lleva_itbms),
        }
        if not conv:
            datos.update(cotizacion=None, instruccion='Dile al cliente la frase tal cual (puedes acortarla, sin '
                                                      'cambiar ninguna cifra).')
            return datos
        dilo = ('Dile al cliente la frase tal cual (puedes acortarla, sin cambiar ninguna cifra); no le pidas la '
                'barriada ni pases la conversación a una persona por el envío. ')
        if len(abiertas) > 1:
            datos.update(
                cotizacion=None, cotizaciones=self._j_cotizaciones_para_preguntar(abiertas[:MAX_COTIZACIONES]),
                instruccion=dilo + 'Tiene más de una cotización abierta: pregúntale para cuál es (con su número y su '
                            f'total, de «cotizaciones») y llama a envio_por_agencia con destino="{destino}" y '
                            'cotizacion=<el número que elija>.')
        elif orden:
            ya = orden.order_line.filtered(lambda linea: linea.dcasa_envio_agencia == nombre and linea.is_delivery
                                           and f'(para {destino})' in (linea.name or ''))
            datos.update(
                cotizacion={'numero': orden.name, 'envio_ya_sumado': bool(ya)},
                instruccion=dilo + ('Ese envío ya está en su cotización.' if ya else
                                    'La cotización lleva siempre el envío: en este mismo turno llama a '
                                    f'envio_por_agencia con destino="{destino}", sin preguntarle si lo sumas, y '
                                    'mándale el resumen que devuelva.'))
        else:
            datos.update(cotizacion=None, instruccion=dilo + 'Todavía no hay una cotización en esta conversación: '
                                                             'cuando la armes con cotizar, este envío se suma solo.')
        return datos

    @api.model
    def _j_envio_elegir_via(self, conv, tarjeta, datos, agencia):
        """Estado ``elegir_via`` (Panamá Oeste): las dos opciones, el motorizado (``datos``, el precio de la tabla con
        su promoción) y la agencia, para que la clienta escoja. No se suma nada hasta que escoja."""
        nombre, monto = agencia
        destino = datos['lugar']['nombre']
        promocion = datos.get('promocion') or {}
        con_promocion = bool(promocion.get('aplica'))
        motorizado = promocion['envio_con_promocion'] if con_promocion else datos['envio_normal']
        # Con la promoción que ya le toca, lo que paga (la frase de esa opción dice el precio normal y el ahorro).
        motorizado_texto = ('gratis' if not motorizado else dinero(motorizado)) + (' con la promoción'
                                                                                 if con_promocion else '')
        lleva_itbms = datos['envio_lleva_itbms']
        agencia_frase = self._j_agencia_frase(nombre, monto, destino, lleva_itbms)
        frase = (f'¿Prefiere que se lo lleve el motorizado ({motorizado_texto}) o enviarlo por {nombre} '
                 f'({dinero(monto)})? Por {nombre}, el motorizado lo lleva al {nombre} y la tarifa de {nombre} la '
                 'paga usted al retirarlo allá.' + (' A los dos se les suma el ITBMS.' if lleva_itbms else ''))
        respaldo = self._j_agencia_respaldo(nombre, destino, monto, lleva_itbms)
        respuesta = {
            'estado': 'elegir_via',
            'lugar': datos['lugar'],
            'opciones_envio': [
                {'via': 'motorizado', 'monto': motorizado, 'monto_texto': dinero(motorizado),
                 'con_promocion': con_promocion, 'lugar_id': tarjeta['id'],
                 'envio_normal': datos['envio_normal'], 'envio_normal_texto': datos['envio_normal_texto'],
                 'promocion': datos['promocion'], 'frase': datos['frase_para_el_cliente']},
                {'via': 'agencia', 'agencia': nombre, 'destino': destino, 'monto': monto, 'monto_texto': dinero(monto),
                 'frase': agencia_frase},
            ],
            'envio_lleva_itbms': lleva_itbms,
            'frase_para_el_cliente': frase,
            'respaldo_envio': {'lugares': datos['respaldo_envio']['lugares'] + respaldo['lugares'], 'total': None},
        }
        if datos.get('zona_de_entrega'):
            respuesta['zona_de_entrega'] = datos['zona_de_entrega']
        if not conv:
            respuesta.update(cotizacion=None, instruccion='Dile al cliente las dos opciones con la frase tal cual '
                                                          '(puedes acortarla, sin cambiar ninguna cifra). La '
                                                          'promoción del motorizado solo se confirma con la compra.')
            return respuesta
        respuesta.update(
            cotizacion=datos.get('cotizacion'),
            instruccion='Hazle al cliente esa pregunta tal cual (puedes acortarla, sin cambiar ninguna cifra) y no '
                        'sumes ningún envío todavía. Cuando escoja, vuelve a llamar a cotizar_envio con '
                        f'lugar="motorizado" o lugar="{nombre}": esa respuesta dice cómo ponerlo en su cotización. Si '
                        'pregunta por la promoción del motorizado, usa la frase de esa opción («opciones_envio»).')
        return respuesta

    @classmethod
    def _j_envio_via_que_dice(cls, texto, agencia):
        """``'motorizado'``, ``'agencia'`` o ``None``: lo que escogió en ``elegir_via``, por sus palabras («el
        motorizado», «mejor por Ferguson», «por la agencia»). Las dos a la vez, o ninguna, no es escoger."""
        dichas = set(ER.palabras(texto))
        de_la_agencia = DICE_AGENCIA | set(ER.palabras(agencia[0]))
        motorizado, por_agencia = bool(dichas & DICE_MOTORIZADO), bool(dichas & de_la_agencia)
        if motorizado == por_agencia:
            return None
        return 'motorizado' if motorizado else 'agencia'

    @api.model
    def _j_envio_con_lo_que_escogio(self, conv, memoria, texto):
        """Después de ``elegir_via``: el motorizado (estado ``precio`` del lugar que confirmó) o la agencia (estado
        ``agencia``). ``None`` si no hay a qué escoger (el lugar confirmado no es de Panamá Oeste) o el texto no escoge
        ni nombra otro lugar de las listas."""
        confirmado = memoria.get('confirmado') or {}
        if not confirmado:
            return None
        lugar = self.env['dcasa.envio.lugar'].sudo().browse(confirmado['lugar_id']).exists()
        if not lugar or not lugar.active:
            return None
        tarjeta = self._j_envio_tarjeta(lugar)
        agencia = self._j_envio_agencia_si(tarjeta, ER.AMBAS)
        if not agencia or self._j_envio_region(texto)[0]:
            return None                           # no hay a qué escoger, o nombra otro lugar de las listas
        via = self._j_envio_via_que_dice(texto, agencia)
        if not via:
            return None
        destino = confirmado.get('destino') if isinstance(confirmado.get('destino'), str) else None
        if via == 'agencia':
            return self._j_envio_por_la_agencia(conv, destino or tarjeta['nombre'], 'eligio', agencia)
        datos = self.with_context(**{SOLO_MOTORIZADO: True})._j_envio_precio(conv, tarjeta, destino)
        if destino and datos.get('estado') == 'precio':
            datos['por_ubicacion'] = True         # para que agregar_envio vuelva a nombrar su zona
        return datos

    # ------------------------------------------------------------------
    # cotizar_envio con conversación: elegir de lo mostrado y confirmar antes del precio (2026-12-14)
    # ------------------------------------------------------------------

    @api.model
    def _j_cotizar_envio_eligiendo(self, conv, lugar, lugar_id, lugar_confirmado, no_es_ninguno):
        memoria = self._j_envio_memoria(conv)
        if no_es_ninguno:
            por_su_corregimiento = self._j_envio_ninguno_pero_dijo_su_corregimiento(conv, memoria)
            if por_su_corregimiento:              # ya había dicho su corregimiento: ese precio, sin otra pregunta
                return por_su_corregimiento
            # No es ninguno de la lista, o no es el lugar que se le preguntó: no se adivina otro.
            self._j_envio_recordar(conv, opciones=None, pendiente=None)
            return self._j_envio_pedir_ubicacion(conv)
        texto = R.quitar_direccion_exacta(' '.join(str(lugar or '').split()))[:MAX_LUGAR]
        if texto and lugar_id is None:
            escogido = self._j_envio_con_lo_que_escogio(conv, memoria, texto)
            if escogido:                          # «motorizado» o «Ferguson», después de «elegir_via»
                return escogido
        candidato, respuesta, de_ella = self._j_envio_cual_escogio(conv, memoria, texto, lugar_id)
        if respuesta:
            return respuesta
        if candidato:
            tarjeta = self._j_envio_tarjeta(self._j_envio_lugar(candidato['lugar_id']))
        else:
            # Lo que escribió no es de lo mostrado: una búsqueda nueva, que reemplaza la lista.
            tarjeta, respuesta = self._j_envio_busqueda_nueva(conv, memoria, texto)
            if respuesta:
                return respuesta
            memoria = self._j_envio_memoria(conv)
        # Por la región del lugar (el interior, Panamá Oeste sin motorizado o a donde no se envía): sin «¿El envío es
        # para …?», porque el monto de la agencia no depende del lugar exacto.
        por_region = self._j_envio_por_region_del_lugar(conv, tarjeta)
        if por_region:
            return por_region
        sin_precio = self._j_envio_sin_precio_para_el_cliente(tarjeta)
        if sin_precio:                            # aparte, sin revisar o dos iguales: no hay precio que confirmar
            return sin_precio
        elegido = self._j_envio_candidato(tarjeta)
        ya_confirmado = (memoria.get('confirmado') or {}).get('lugar_id') == elegido['lugar_id']
        preguntado = (memoria.get('pendiente') or {}).get('lugar_id') == elegido['lugar_id']
        # Si lo escogió ella misma de la lista (su número o el nombre que copió), ya contestó: no se le repite.
        ya_lo_escogio = bool(de_ella) and de_ella['lugar_id'] == elegido['lugar_id']
        if not ya_confirmado and not ya_lo_escogio and not (preguntado and lugar_confirmado):
            # Primero, «¿El envío es para …?», sin precio. Sin esa pregunta antes, un «true» no vale.
            self._j_envio_recordar(conv, pendiente=elegido)
            return self._j_envio_confirmar_lugar(tarjeta, elegido)
        datos = self._j_envio_precio(conv, tarjeta)
        if datos.get('estado') in ('precio', 'elegir_via'):
            self._j_envio_recordar(conv, opciones=None, pendiente=None, confirmado=elegido)
        return datos

    @api.model
    def _j_envio_cual_escogio(self, conv, memoria, texto, lugar_id):
        """``(opción, respuesta, de_ella)``: el lugar ya mostrado del que se habla, o la respuesta que toca (la lista
        otra vez), o nada: hay que buscarlo. Lo que ELLA escribió manda sobre cómo lo mandó el modelo (conversación 487:
        contestó «2» y le volvió la lista); ``de_ella`` es esa opción."""
        candidato, respuesta = self._j_envio_resolver(memoria, texto, lugar_id)
        de_ella, fue_lo_ultimo, anulada = self._j_envio_lo_que_escogio_ella(conv, memoria)
        if anulada and candidato and candidato['lugar_id'] == anulada['lugar_id']:
            return None, self._j_envio_otra_vez_la_lista(memoria), None     # ya dijo que esa no: se le pregunta
        if de_ella and (fue_lo_ultimo or candidato or respuesta):
            return de_ella, None, de_ella
        if not respuesta and not candidato and lugar_id is None:
            candidato = self._j_envio_sigue_siendo_el_confirmado(memoria, texto)
        return candidato, respuesta, de_ella

    @api.model
    def _j_envio_lo_que_escogio_ella(self, conv, memoria):
        """``(opción, fue_lo_último, anulada)``: la opción de la lista que la clienta escogió con sus palabras («2», «ya
        te dije, la 2», el nombre que copió), leída de SUS mensajes posteriores a la lista y no de lo que mandó el
        modelo. Manda lo último que escribió: si después de un número se corrigió («no, mejor …») sin escoger otra de la
        lista, no hay opción y ``anulada`` es la que ya no quiere. Sin una clara, ``(None, False, None)``."""
        opciones = memoria.get('opciones')
        if not opciones:
            return None, False, None
        mensajes = self.env['dcasa.mensaje'].sudo().search([
            ('conversacion_id', '=', conv.id), ('tipo', '=', 'mensaje'), ('autor', '=', 'cliente'),
            ('ts', '>=', memoria['opciones_el'])], order='ts desc, id desc', limit=MAX_OPCIONES)
        se_corrigio = False
        for posicion, mensaje in enumerate(mensajes):
            texto = buscador.sin_tildes(mensaje.texto or '')
            como, elegidos = self._j_envio_elegir(texto, {'opciones': opciones})
            if como != 'uno':
                corregido = RE_ANTES_DE_LA_CORRECCION.sub('', texto)
                if corregido != texto:
                    como, elegidos = self._j_envio_elegir(corregido, {'opciones': opciones})
            if como == 'uno':
                return (None, False, elegidos[0]) if se_corrigio else (elegidos[0], posicion == 0, None)
            se_corrigio = se_corrigio or bool(RE_SE_CORRIGE.search(texto))
        return None, False, None

    @api.model
    def _j_envio_sigue_siendo_el_confirmado(self, memoria, texto):
        """El lugar que ya confirmó, si lo que se busca ahora es ese mismo dicho más corto («Escuela Prueba» por
        «Colegio Escuela Prueba (Monte Prisma)»): no se le muestra otra vez la lista. Con una palabra que no es de ese
        lugar (otro corregimiento, otro nombre) o con una lista nueva por contestar, ``None``: se busca."""
        confirmado = memoria.get('confirmado')
        if not confirmado or memoria.get('opciones'):
            return None
        dichas = {p for p in buscador.tokens(texto) if p not in buscador.GENERICAS}
        nombre = set(buscador.tokens(confirmado.get('nombre')))
        zona = {p for parte in confirmado.get('partes') or [] for p in buscador.tokens(parte)}
        return confirmado if dichas <= nombre | zona and dichas & (nombre - zona) else None

    @api.model
    def _j_envio_busqueda_nueva(self, conv, memoria, texto):
        """``(tarjeta, None)`` con el lugar claro, o ``(None, respuesta)``: va por la agencia, no se envía, es el precio
        de su corregimiento (``herramientas_envio_corregimiento.py``), hay que preguntar cuál o no está en la tabla."""
        if RE_SE_CORRIGE.search(buscador.sin_tildes(texto)):    # «no, mejor Costa Inventada»: se busca solo el lugar
            texto = RE_ANTES_DE_LA_CORRECCION.sub('', texto) or texto
        por_region = self._j_envio_por_region_del_texto(conv, texto)
        if por_region:                            # el interior (por la agencia) o a donde no se envía
            self._j_envio_recordar(conv, opciones=None, pendiente=None)
            return None, por_region
        por_su_corregimiento = self._j_envio_por_su_corregimiento(conv, memoria, texto)
        if por_su_corregimiento:                  # nombró su corregimiento y su edificio no está en la tabla
            return None, por_su_corregimiento
        tarjeta = self._j_envio_buscar(texto)
        if tarjeta.get('estado') == 'varios':
            sin_escoger = self._j_envio_sin_hacerla_escoger(conv, memoria, texto)
            if sin_escoger:
                return None, sin_escoger
        self._j_envio_recordar(conv, buscado=texto)
        if 'estado' in tarjeta:
            return None, self._j_envio_recordar_busqueda(conv, tarjeta)
        self._j_envio_recordar(conv, opciones=None, pendiente=None)
        return tarjeta, None

    @api.model
    def _j_envio_resolver(self, memoria, texto, lugar_id):
        """``(candidato, None)`` con la opción que eligió (o ``(None, None)``: es otro lugar, a buscar), o ``(None,
        respuesta)``: no quedó claro cuál, la lista venció o el ``lugar_id`` no se le mostró."""
        candidato = None
        if texto:
            como, elegidos = self._j_envio_elegir(texto, memoria)
            if como == 'numero_sin_lista':
                return None, self._j_envio_lista_vencida()
            if como == 'ambiguo':
                # Dos opciones que se llaman igual: el lugar_id dice cuál de ESAS (y se le confirma antes del precio).
                ofrecido = self._j_envio_ofrecido(memoria, lugar_id)
                if not ofrecido or ofrecido['lugar_id'] not in {c['lugar_id'] for c in elegidos}:
                    return None, self._j_envio_otra_vez_la_lista(memoria)
                candidato = ofrecido
            if como == 'uno':
                candidato = elegidos[0]
        if lugar_id is None:
            return candidato, None
        ofrecido = self._j_envio_ofrecido(memoria, lugar_id)
        if candidato and ofrecido and candidato['lugar_id'] != ofrecido['lugar_id']:
            return None, self._j_envio_otra_vez_la_lista(memoria)       # dijo una cosa y mandó el id de otra
        if not candidato and not ofrecido:
            return None, self._j_envio_lugar_no_ofrecido(memoria)
        return candidato or ofrecido, None

    @api.model
    def _j_envio_recordar_busqueda(self, conv, datos):
        """Una búsqueda nueva sin un lugar claro: «varios» reemplaza la lista; «no encontrado» la olvida (y por WhatsApp
        pide su ubicación)."""
        candidatos = datos.pop('_candidatos', None)
        if datos['estado'] == 'varios':
            self._j_envio_recordar(conv, opciones=candidatos, pendiente=None)
        elif datos['estado'] == 'no_encontrado':
            self._j_envio_recordar(conv, opciones=None, pendiente=None)
            datos = self._j_envio_no_encontrado_con_pin(conv, datos)
        return datos

    @staticmethod
    def _j_envio_ahora():
        return fields.Datetime.now()

    @api.model
    def _j_envio_memoria(self, conv):
        """Lo que la conversación recuerda de lo mostrado, sin lo vencido: ``opciones`` (la lista de «varios», en
        orden), ``pendiente`` (el lugar de «¿El envío es para …?»), ``confirmado`` (el que dijo que sí) y ``buscado``
        (lo último que escribió para buscar, por si nombró su corregimiento)."""
        guardado = conv.sudo().envio_eleccion
        guardado = guardado if isinstance(guardado, dict) else {}
        ahora = self._j_envio_ahora()

        def vigente(cuando, vigencia):
            try:
                return bool(cuando) and fields.Datetime.to_datetime(cuando) + vigencia >= ahora
            except (TypeError, ValueError):
                return False

        def valido(candidato):
            return isinstance(candidato, dict) and isinstance(candidato.get('lugar_id'), int) \
                and not isinstance(candidato.get('lugar_id'), bool)

        memoria = {}
        opciones = guardado.get('opciones')
        if isinstance(opciones, list) and vigente(guardado.get('opciones_el'), VIGENCIA_OPCIONES):
            memoria['opciones'] = [o for o in opciones if valido(o)]
            memoria['opciones_el'] = guardado['opciones_el']
        for clave, vigencia in (('pendiente', VIGENCIA_OPCIONES), ('confirmado', VIGENCIA_CONFIRMADO)):
            valor = guardado.get(clave)
            if valido(valor) and vigente(valor.get('el'), vigencia):
                memoria[clave] = valor
        if isinstance(guardado.get('buscado'), str) and vigente(guardado.get('buscado_el'), VIGENCIA_OPCIONES):
            memoria.update(buscado=guardado['buscado'], buscado_el=guardado['buscado_el'])
        return memoria

    @api.model
    def _j_envio_recordar(self, conv, opciones=SIN_CAMBIO, pendiente=SIN_CAMBIO, confirmado=SIN_CAMBIO,
                          buscado=SIN_CAMBIO):
        """Guarda en la conversación lo mostrado (``None`` lo olvida; lo que no se pasa, se queda como estaba)."""
        memoria = self._j_envio_memoria(conv)
        cuando = fields.Datetime.to_string(self._j_envio_ahora())
        if opciones is not SIN_CAMBIO:
            memoria.pop('opciones', None)
            memoria.pop('opciones_el', None)
            if opciones:
                memoria.update(opciones=list(opciones), opciones_el=cuando)
        for clave, valor in (('pendiente', pendiente), ('confirmado', confirmado)):
            if valor is not SIN_CAMBIO:
                memoria.pop(clave, None)
                if valor:
                    memoria[clave] = dict(valor, el=cuando)
        if buscado is not SIN_CAMBIO:
            memoria.pop('buscado', None)
            memoria.pop('buscado_el', None)
            if buscado:
                memoria.update(buscado=buscado, buscado_el=cuando)
        conv.sudo().write({'envio_eleccion': memoria or False})

    @classmethod
    def _j_envio_candidato(cls, tarjeta):
        """Un lugar como se le muestra al cliente, para recordarlo: id, nombre, «como lo ve» y las partes de la zona."""
        nombre = tarjeta.get('nombre') or ''
        corr = tarjeta.get('corr') or ''
        partes = [p for p in (corr if corr != nombre else '', tarjeta.get('dist') or '') if p]
        return {'lugar_id': tarjeta['id'], 'nombre': nombre, 'etiqueta': cls._j_envio_como_lo_ve(tarjeta),
                'partes': partes, 'zona': tarjeta.get('zona') or ''}

    @staticmethod
    def _j_envio_compacto(texto):
        """Para comparar lo que escribió con una opción: sin tildes, mayúsculas, signos, espacios ni palabras de relleno
        o genéricas («PH», «torre»): «Costa inventada (santa prueba, panama)» = «Costa Inventada (Santa Prueba,
        Panamá)»."""
        return ''.join(t for t in buscador.tokens(texto) if t not in buscador.GENERICAS)

    @classmethod
    def _j_envio_formas(cls, candidato):
        """Cómo puede nombrar el cliente esa opción: el nombre, el nombre con su corregimiento o distrito, o la opción
        completa como se le mostró."""
        nombre, partes = candidato.get('nombre') or '', [p for p in candidato.get('partes') or [] if p]
        formas = {nombre, candidato.get('etiqueta') or '', ' '.join([nombre] + partes)}
        formas.update(f'{nombre} {parte}' for parte in partes)
        return {f for f in map(cls._j_envio_compacto, formas) if f}

    @staticmethod
    def _j_envio_numero_elegido(texto):
        """El número de la opción si eligió por número («1», «la 2», «el segundo», «opción 3», «la última»); si no,
        ``None``. -1 es la última."""
        palabras = [p for p in RE_NO_ALFANUMERICO.split(buscador.sin_tildes(texto)) if p]
        resto = [p for p in palabras if p not in RELLENO_DE_ELEGIR]
        if len(resto) != 1:
            return None
        palabra = resto[0]
        if palabra.isdigit():
            return int(palabra) if len(palabra) <= 2 else None
        return ORDINALES.get(palabra)

    @api.model
    def _j_envio_elegir(self, texto, memoria):
        """Qué eligió de lo mostrado: ``('uno', [candidato])``, ``('ambiguo', [...])`` (más de uno, o un número que no
        está en la lista), ``('numero_sin_lista', [])`` (eligió por número y la lista ya venció) o ``('ninguno', [])``
        (no es de lo mostrado: es otro lugar)."""
        opciones = memoria.get('opciones') or []
        numero = self._j_envio_numero_elegido(texto)
        if numero is not None:
            if not opciones:
                return 'numero_sin_lista', []
            if numero == -1:
                return 'uno', [opciones[-1]]
            return ('uno', [opciones[numero - 1]]) if 1 <= numero <= len(opciones) else ('ambiguo', [])
        buscado = self._j_envio_compacto(texto)
        if not buscado:
            return 'ninguno', []
        candidatos = list(opciones) + [memoria[c] for c in ('pendiente', 'confirmado') if memoria.get(c)]
        iguales = {}
        for candidato in candidatos:
            if buscado in self._j_envio_formas(candidato):
                iguales.setdefault(candidato['lugar_id'], candidato)
        if len(iguales) == 1:
            return 'uno', list(iguales.values())
        return ('ambiguo', list(iguales.values())) if iguales else ('ninguno', [])

    @staticmethod
    def _j_envio_ofrecido(memoria, lugar_id):
        """La opción mostrada (o el lugar preguntado o confirmado) con ese ``lugar_id``, o ``None``."""
        if isinstance(lugar_id, str) and lugar_id.strip().isdigit():
            lugar_id = int(lugar_id.strip())
        if isinstance(lugar_id, float) and lugar_id.is_integer():
            lugar_id = int(lugar_id)
        if isinstance(lugar_id, bool) or not isinstance(lugar_id, int):
            return None
        candidatos = list(memoria.get('opciones') or []) + [memoria[c] for c in ('pendiente', 'confirmado')
                                                            if memoria.get(c)]
        return next((c for c in candidatos if c['lugar_id'] == lugar_id), None)

    @staticmethod
    def _j_envio_lista_numerada(candidatos):
        return '; '.join(f'{i}) {c["etiqueta"]}' for i, c in enumerate(candidatos, 1))

    @classmethod
    def _j_envio_varios(cls, candidatos, frase):
        return {
            'estado': 'varios',
            'opciones': [{'numero': i, 'lugar_id': c['lugar_id'], 'nombre': c['nombre'], 'zona': c.get('zona') or ''}
                         for i, c in enumerate(candidatos, 1)],
            'frase_para_el_cliente': frase,
            'instruccion': 'Pregúntale cuál es con la frase (número, nombre y zona; sin precios) y no le des ningún '
                           'precio todavía. Cuando conteste, vuelve a llamar a cotizar_envio con lo que eligió: el '
                           'lugar_id de esa opción, o lugar=lo que escribió («la 2», el nombre que copió), tal cual. '
                           'Nunca busques otro lugar ni uses un lugar_id que no esté en «opciones». Si dice que no es '
                           'ninguno, llama con no_es_ninguno=true.',
        }

    @api.model
    def _j_envio_otra_vez_la_lista(self, memoria):
        """No quedó claro cuál eligió: la misma lista otra vez."""
        opciones = memoria.get('opciones') or []
        if not opciones:
            return self._j_envio_lista_vencida()
        return self._j_envio_varios(
            opciones, f'¿Cuál de estos es el suyo? {self._j_envio_lista_numerada(opciones)}. Me dice el número, por '
                      'favor.')

    @staticmethod
    def _j_envio_lista_vencida():
        return {
            'estado': 'sin_lista', 'motivo': 'lista_vencida',
            'frase_para_el_cliente': '¿Me confirma a qué barrio, PH o punto de referencia va el envío?',
            'instruccion': 'La lista de lugares que le mostraste ya venció (o no hay ninguna): no adivines cuál era ni '
                           'des ningún precio. Pregúntale otra vez a dónde va el envío y llama a cotizar_envio con '
                           'lugar=lo que escriba.',
        }

    @api.model
    def _j_envio_lugar_no_ofrecido(self, memoria):
        """Un ``lugar_id`` que no se le mostró al cliente (ni se le preguntó): no se usa."""
        opciones = memoria.get('opciones') or []
        if opciones:
            datos = self._j_envio_otra_vez_la_lista(memoria)
            datos.update(motivo='lugar_no_ofrecido',
                         instruccion='Ese lugar_id no es de la lista que le mostraste: no lo uses ni des ningún '
                                     'precio. ' + datos['instruccion'])
            return datos
        return {
            'estado': 'lugar_no_ofrecido', 'motivo': 'lugar_no_ofrecido',
            'instruccion': 'Ese lugar_id no salió de una búsqueda de esta conversación (o ya venció): no lo uses ni '
                           'des ningún precio. Llama a cotizar_envio con lugar=lo que escribió el cliente (el barrio, '
                           'el PH o el punto de referencia).',
        }

    @staticmethod
    def _j_envio_confirmar_lugar(tarjeta, elegido):
        return {
            'estado': 'confirmar_lugar',
            'lugar': {'lugar_id': elegido['lugar_id'], 'nombre': elegido['nombre'], 'zona': tarjeta.get('zona') or ''},
            'frase_para_el_cliente': f'¿El envío es para {elegido["etiqueta"]}?',
            'instruccion': 'Todavía no hay precio: hazle al cliente esa pregunta tal cual, sin ninguna cifra. Si dice '
                           f'que sí, vuelve a llamar a cotizar_envio con lugar_id={elegido["lugar_id"]} y '
                           'lugar_confirmado=true. Si dice que no, llama con no_es_ninguno=true. Si nombra otro '
                           'lugar, llama con lugar=lo que escribió.',
        }

    @api.model
    def _j_envio_con_pin(self, conv):
        """¿El cliente puede mandar su ubicación desde este chat (WhatsApp)? En Instagram, Messenger y la tienda, no."""
        return bool(conv) and conv.canal in CANALES_CON_PIN

    @api.model
    def _j_envio_pedir_ubicacion(self, conv):
        """No es ninguno de la lista (o no es el lugar que se le preguntó): su ubicación, o un punto de referencia."""
        if self._j_envio_con_pin(conv):
            return {
                'estado': 'pedir_ubicacion', 'motivo': 'no_es_ninguno',
                'frase_para_el_cliente': PEDIR_PIN,
                'instruccion': 'No adivines otro lugar ni des ningún precio: pídele su ubicación con la frase. Cuando '
                               'la comparta, el sistema la cotiza solo. Si prefiere escribirlo, llama a cotizar_envio '
                               'con el barrio, el PH o el punto de referencia que diga (nunca la dirección exacta).',
            }
        return {
            'estado': 'pedir_referencia', 'motivo': 'no_es_ninguno',
            'frase_para_el_cliente': PEDIR_REFERENCIA,
            'instruccion': 'No adivines otro lugar ni des ningún precio: pídele un punto de referencia cercano (nunca '
                           'la dirección exacta) y vuelve a llamar con lugar=lo que diga. Si no lo sabe, '
                           + A_VENDEDORA_SEGUIDO,
        }

    @api.model
    def _j_envio_no_encontrado_con_pin(self, conv, datos):
        """No está en la tabla: por WhatsApp se le pide su ubicación en vez de adivinar (2026-12-14)."""
        if not self._j_envio_con_pin(conv):
            return datos
        texto = datos.get('buscado') or ''
        return dict(
            datos,
            frase_para_el_cliente=f'No encontré «{texto}» en nuestra tabla de envíos. {PEDIR_PIN}',
            instruccion='No está en la tabla: no adivines ni des ningún precio. Si alguno de «parecidos» parece ser lo '
                        'que quiso decir, pregúntale si es ese. Si no, pídele su ubicación con la frase: cuando la '
                        'comparta, el sistema la cotiza solo. Si no puede, pídele un punto de referencia cercano '
                        '(nunca la dirección exacta). Si ya lo intentaste o no lo sabe, ' + A_VENDEDORA_SEGUIDO)

    @api.model
    def _j_envio_buscar(self, lugar):
        """El lugar claro (su tarjeta) o la respuesta que toca: no encontrado, varios o dos iguales con otro precio.
        Con «varios», ``_candidatos`` (que quien llama quita) trae las opciones mostradas para recordarlas."""
        texto = R.quitar_direccion_exacta(' '.join(str(lugar or '').split()))[:MAX_LUGAR]
        if not buscador.tokens(texto):
            raise BrianError('Pregúntale al cliente a dónde va el envío: el barrio, el PH o un punto de referencia '
                             'cercano (nunca la dirección exacta).')
        # Todas las coincidencias (M3): con solo las 5 primeras, un sexto lugar con el mismo nombre en otra zona no se
        # vería y el lugar parecería claro.
        datos = self.env['dcasa.envio.lugar'].sudo().buscar_para_cotizar(texto, limite=MAX_COINCIDENCIAS)
        if not datos['total']:
            return {
                'estado': 'no_encontrado', 'buscado': texto,
                'parecidos': [s['nombre'] for s in datos['sugerencias']][:MAX_PARECIDOS],
                'frase_para_el_cliente': f'No encontré «{texto}» en nuestra tabla de envíos. {PEDIR_REFERENCIA}',
                'instruccion': 'No está en la tabla. Si alguno de «parecidos» parece ser lo que quiso decir, '
                               'pregúntale si es ese. Si no, pídele un punto de referencia cercano (nunca la dirección '
                               'exacta) y vuelve a llamar. Si ya lo intentaste o no lo sabe, ' + A_VENDEDORA_SEGUIDO,
            }
        ids = [t['id'] for t in datos['resultados']]
        revisados = set(self.env['dcasa.envio.lugar'].sudo().search([('id', 'in', ids), ('revisado', '=', True)]).ids)
        grupos = self._j_envio_grupos(datos['resultados'], revisados)
        completos = len(datos['resultados']) >= datos['total']
        tarjeta, mismo_precio = self._j_envio_claro(texto, grupos) if completos else (None, None)
        if tarjeta is not None:
            return tarjeta if mismo_precio else self._j_envio_mismo_nombre(tarjeta)
        # Se muestran los primeros, numerados. Dos que el cliente ve iguales son UNA opción (con el id del primero): si
        # no cuestan lo mismo, al elegirla se le pide un punto de referencia (``_j_envio_sin_precio_para_el_cliente``).
        candidatos = [self._j_envio_candidato(g[0]) for g in grupos[:MAX_OPCIONES]]
        datos = self._j_envio_varios(
            candidatos, f'Encontré varios lugares parecidos: {self._j_envio_lista_numerada(candidatos)}. ¿Cuál es el '
                        'suyo?')
        datos['_candidatos'] = candidatos
        return datos

    @api.model
    def _j_envio_sin_precio_para_el_cliente(self, tarjeta, destino=None):
        """``None`` si se le puede dar al cliente el precio de este lugar; si no, la respuesta: lo agregó el equipo y
        Gerencia no lo revisó (I7), dos lugares que ve iguales y no cuestan lo mismo (I4), o se cotiza aparte.
        ``destino``: la zona del cliente si el lugar salió de su ubicación (la frase la nombra a ella)."""
        if tarjeta.get('veto'):       # a donde no enviamos: manda sobre todo lo demás
            return dict(self._j_envio_no_enviamos(tarjeta['veto']['nombre']), motivo='vetado')
        if not self.env['dcasa.envio.lugar'].sudo().browse(tarjeta['id']).revisado:
            return self._j_envio_sin_revisar(tarjeta, destino=destino)
        if self._j_envio_gemelo_con_otro_precio(tarjeta):
            return self._j_envio_mismo_nombre(tarjeta)
        if not tarjeta['con_precio']:
            return self._j_envio_aparte(tarjeta, destino=destino)
        return None

    @staticmethod
    def _j_envio_que_sigue_tienda():
        """Sin conversación (el chat de la tienda, «Brian de la tienda»): no hay cotización ni ``agregar_envio``."""
        return {
            'cotizacion': None,
            'instruccion': 'Dile al cliente la frase tal cual (puedes acortarla, sin cambiar ninguna cifra ni la '
                           'condición). La promoción solo se confirma con la compra. ' + FECHA_DE_ENTREGA,
        }

    @api.model
    def _j_envio_lugar_cercano(self, lat, lon):
        """El lugar de la tabla más cercano a ``lat``, ``lon`` (a no más de 3 km, como «Usar mi ubicación» de la
        calculadora de choferes), o ``None`` si las coordenadas no son de Panamá o no hay ninguno cerca. Las
        coordenadas no se guardan ni se escriben en el registro: solo se usan aquí."""
        punto = choferes.ubicacion_valida(lat, lon)
        if not punto:
            return None
        Lugar = self.env['dcasa.envio.lugar'].sudo()
        indice, ids = Lugar._indice()
        cercanos = choferes.cercanos(indice.lugares, punto[0], punto[1], maximo=1)
        if not cercanos:
            return None
        return Lugar.browse(ids[cercanos[0][0]]).exists() or None

    @staticmethod
    def _j_envio_sin_lugar_cerca():
        """La ubicación del cliente no cae cerca de ningún lugar de la tabla (o no es de Panamá)."""
        return {
            'estado': 'no_encontrado', 'motivo': 'lejos', 'por_ubicacion': True, 'parecidos': [],
            'frase_para_el_cliente': 'No encontré un lugar de nuestra tabla de envíos cerca de su ubicación. ¿Me '
                                     'dice el barrio, el PH o un punto de referencia?',
            'instruccion': 'No des ningún precio. Pídele el barrio, el PH o un punto de referencia (nunca la dirección '
                           'exacta) y vuelve a llamar con «lugar». Si no lo sabe, ofrece WhatsApp.',
        }

    @api.model
    def _j_envio_que_sigue(self, tarjeta, abiertas, orden):
        """``{cotizacion, instruccion}`` (y ``cotizaciones`` si hay que preguntar a cuál) después de dar el precio."""
        dilo = 'Dile al cliente la frase tal cual (puedes acortarla, sin cambiar ninguna cifra ni la condición). '
        if len(abiertas) > 1:
            return {
                'cotizacion': None,
                'cotizaciones': self._j_cotizaciones_para_preguntar(abiertas[:MAX_COTIZACIONES]),
                'instruccion': dilo + 'Tiene más de una cotización abierta: la promoción se confirma con la compra '
                               'de la cotización a la que se sume el envío. Pregúntale para cuál es (con su número y '
                               'su total, de «cotizaciones») y llama a agregar_envio con '
                               f'lugar_id={tarjeta["id"]} y cotizacion=<el número que elija>. ' + FECHA_DE_ENTREGA,
            }
        if orden:
            ya = orden.order_line.filtered(lambda linea: linea.dcasa_envio_lugar_id.id == tarjeta['id'])
            return {
                'cotizacion': {'numero': orden.name, 'envio_ya_sumado': bool(ya)},
                'instruccion': dilo + ('Ese envío ya está en su cotización. ' if ya else
                                       'La cotización lleva siempre el envío: en este mismo turno llama a '
                                       f'agregar_envio con lugar_id={tarjeta["id"]}, sin preguntarle si lo sumas, y '
                                       'mándale el resumen que devuelva. ')
                + FECHA_DE_ENTREGA,
            }
        return {
            'cotizacion': None,
            'instruccion': dilo + 'Todavía no hay una cotización en esta conversación: cuando la armes con cotizar, '
                           'este envío se suma solo (no le preguntes si lo sumas). La promoción solo se confirma con '
                           'la compra de la cotización. ' + FECHA_DE_ENTREGA,
        }

    # ------------------------------------------------------------------
    # agregar_envio
    # ------------------------------------------------------------------

    @herramienta(
        nombre=PREFIJO + 'agregar_envio',
        descripcion='Pone el envío (y su promoción) en la cotización de ESTA conversación con el lugar_id de '
                    'cotizar_envio, sin preguntar: la cotización lleva siempre el envío. Devuelve el resumen con el '
                    'total para que lo confirme. El PDF solo si lo pide (con_pdf).',
        parametros={
            'lugar_id': {'type': 'integer', 'description': 'El lugar_id que devolvió cotizar_envio.'},
            'cotizacion': {'type': 'string', 'description': 'Solo si tiene más de una cotización abierta: el número '
                                                            'de la que eligió el cliente (p. ej. S00042).'},
            'con_pdf': {'type': 'boolean', 'description': 'true SOLO si el cliente pidió el PDF de la cotización.'},
        },
        requeridos=['lugar_id'], nivel='construccion', categoria='ventas', grupos=GRUPOS,
        ejemplos=['cotizar_envio dio el precio y ya hay cotización → agregar_envio(lugar_id=…)'],
    )
    def _juan_agregar_envio(self, lugar_id, cotizacion=None, con_pdf=False):
        conv = self._j_conversacion()
        apagado = self._j_envios_encendidos()
        if apagado:
            return dict(apagado, sumado=False, motivo=apagado['estado'])
        lugar = self._j_envio_lugar(lugar_id)
        orden, no = self._j_envio_cotizacion_elegida(conv, cotizacion)
        no = no or self._j_envio_no_va_en_motorizado(conv)    # por región: falta escoger o va por la agencia
        if no:
            return no
        tarjeta = self._j_envio_tarjeta(lugar)
        previa = self._j_envio_cotizacion_previa(conv, lugar.id)
        # Si ese precio salió de su ubicación, la frase vuelve a nombrar su zona (no el lugar de la tabla).
        destino = (previa or {}).get('zona_de_entrega') if (previa or {}).get('por_ubicacion') else None
        destino = destino if isinstance(destino, str) else None
        sin_precio = self._j_envio_sin_precio_para_el_cliente(tarjeta, destino=destino)
        if sin_precio:                           # su ``motivo``: mismo_nombre, aparte o sin_revisar
            return dict(sin_precio, sumado=False)
        if previa is None:
            return _no_sumado('sin_cotizar_envio', 'No le has dado al cliente el precio de ese lugar: no sumé nada. '
                                                   'Llama primero a cotizar_envio con el lugar que dijo el cliente, '
                                                   'dile la frase y suma el envío con el lugar_id que devuelva.')
        orden._dcasa_apartar_cotizacion()   # el envío cambia el total: que no se cruce con su pago
        puesto = orden._dcasa_envio_poner(lugar, tarjeta['total'])
        if not puesto['puesto']:
            if puesto['motivo'] == 'vetado':
                return dict(self._j_envio_no_enviamos(tarjeta['nombre']), sumado=False, motivo='vetado')
            if puesto['motivo'] == 'ajeno':
                return _no_sumado('ya_tiene_envio', 'Esa cotización ya tiene un envío que puso una vendedora: no lo '
                                                    'cambio. ' + A_VENDEDORA)
            if puesto['motivo'] == 'confirmada':
                return _no_sumado('confirmada', 'Esa compra ya no es una cotización abierta. ' + A_VENDEDORA)
            return _no_sumado(puesto['motivo'], 'No pude sumar el envío. ' + A_VENDEDORA)
        # La frase con lo que de verdad quedó en la cotización (el mismo resultado del motor que puso las líneas; si ya
        # estaba ese envío con su promoción, lo prometido).
        ya_estaba = puesto.get('ya_estaba')
        datos, _orden, _resultado = self._j_envio_con_promocion(
            conv, motor_tarjeta.con_destino(tarjeta, destino), orden=orden, resultado=puesto['resultado'],
            prometido=puesto.get('terminos') if ya_estaba else None)
        cotizacion = self._j_cotizacion_como_dict(orden)
        respaldo_envio = dict(datos['respaldo_envio'], total=cotizacion['total'])     # «el total queda en $X» (M1)
        listo = (f'Ese envío ya estaba en su cotización {orden.name}.' if ya_estaba else
                 f'Listo, le sumé el envío a la cotización {orden.name}.')
        respuesta = {
            'sumado': True, 'ya_estaba': bool(ya_estaba), 'cotizacion': cotizacion, 'respaldo_envio': respaldo_envio,
            'envio_normal_texto': datos['envio_normal_texto'], 'promocion': datos['promocion'],
            'frase_para_el_cliente': (f'{listo} {datos["frase_para_el_cliente"]} El total de la cotización queda en '
                                      f'{cotizacion["total_texto"]}.'),
        }
        # El resumen corto (pedido del jefe, 2026-12-04, 1.1), para que lo confirme antes de pagar.
        respuesta['resumen_para_el_cliente'] = self._j_resumen_de_cotizacion(cotizacion)
        if con_pdf is not True:
            conv._aviso(self.env._('El asistente sumó el envío a %(lugar)s a la cotización %(n)s (total %(total)s) '
                                   'y le manda el resumen a la clienta. Está en Ventas sin confirmar.',
                                   lugar=tarjeta['nombre'], n=orden.name, total=cotizacion['total_texto']))
            if orden.state == 'draft':
                orden.sudo().action_quotation_sent()
            respuesta['instruccion'] = (
                'Dile al cliente la frase del envío (puedes acortarla, sin cambiar ninguna cifra ni la condición), '
                'después el resumen («resumen_para_el_cliente») tal cual. No le mandes ni le prometas un PDF: solo si '
                'lo pide, con con_pdf=true. Es una cotización: no es una venta ni reserva nada. ' + FECHA_DE_ENTREGA)
            self._j_pedir_confirmacion(conv, orden, respuesta)
            return respuesta
        pdf = self._j_pdf_de_cotizacion(orden)
        if not pdf:
            conv._aviso(self.env._('Juan sumó el envío a la cotización %s pero no pudo generar el PDF. Ábrela en '
                                   'Ventas y mándala a mano.', orden.name))
            return dict(respuesta, pdf_adjunto=False,
                        instruccion='Sumé el envío pero no pude preparar el PDF. Dile al cliente la frase y que una '
                                    'vendedora le manda el documento. ' + A_VENDEDORA)
        aviso = self.env._('Juan sumó el envío a %(lugar)s a la cotización %(n)s (total %(total)s) y se la manda al '
                           'cliente en PDF. Está en Ventas sin confirmar.',
                           lugar=tarjeta['nombre'], n=orden.name, total=cotizacion['total_texto'])
        respuesta['documento'] = self._j_dejar_pdf_en_el_hilo(conv, orden, pdf, cotizacion['total_texto'], aviso=aviso)
        if orden.state == 'draft':
            orden.sudo().action_quotation_sent()
        respuesta['instruccion'] = ('Dile al cliente la frase tal cual (puedes acortarla, sin cambiar ninguna cifra) y '
                                    'que el PDF va adjunto. Es una cotización: no es una venta ni reserva nada. '
                                    + FECHA_DE_ENTREGA)
        self._j_pedir_confirmacion(conv, orden, respuesta)
        return respuesta

    @api.model
    def _j_envio_no_va_en_motorizado(self, conv):
        """Por región (2026-12-17): si el último ``cotizar_envio`` fue «escoge el motorizado o la agencia» o «va por
        la agencia», ``agregar_envio`` no suma el envío del motorizado (la respuesta que lo dice); si no, ``None``."""
        ultima = self._j_envio_ultima_cotizacion(conv)
        if ultima.get('estado') == 'elegir_via':
            return _no_sumado('elegir_via', 'Todavía no escogió cómo se lo llevamos: no sumé nada. Hazle la pregunta '
                                            'de cotizar_envio (el motorizado o la agencia) y, cuando escoja, llama a '
                                            'cotizar_envio con lugar="motorizado" o con el nombre de la agencia.')
        if ultima.get('estado') == 'agencia':
            destino = (ultima.get('agencia') or {}).get('destino') or ''
            return _no_sumado('por_agencia', 'Ese envío va por la agencia: no sumé el del motorizado. Llama a '
                                             f'envio_por_agencia con destino="{destino}".')
        return None

    @api.model
    def _j_envio_cotizacion_elegida(self, conv, cotizacion):
        """``(orden, None)`` con la cotización abierta a la que se suma el envío, o ``(vacía, respuesta)`` si no hay,
        ya está confirmada, el número no es de las suyas o hay varias y no dijo cuál (I6)."""
        Orden = self.env['sale.order']
        abiertas = self._j_abiertas_por_cobrar(conv)
        if not abiertas:
            if self._j_compra_de_ahora(conv) or self._j_cotizacion_de_la_conversacion(conv, estados=('sale',)):
                return Orden, _no_sumado('confirmada', 'La compra de este cliente ya está confirmada: el envío lo '
                                                       'agrega una vendedora. ' + A_VENDEDORA)
            return Orden, _no_sumado('sin_cotizacion', 'No hay una cotización abierta en esta conversación: cuando '
                                                       'la armes con cotizar, el envío que ya le diste se suma solo.')
        numero = ' '.join(str(cotizacion or '').split()).upper()
        if not numero and len(abiertas) == 1:
            return abiertas, None
        orden = abiertas.filtered(lambda o: (o.name or '').upper() == numero) if numero else Orden
        if orden:
            return orden, None
        cuales = self._j_cotizaciones_para_preguntar(abiertas[:MAX_COTIZACIONES])
        if numero:
            return Orden, _no_sumado('cotizacion_no_encontrada', f'«{numero}» no es una de sus cotizaciones abiertas: '
                                     'no sumé nada. Pregúntale a cuál le sumo el envío (con su número y su total, de '
                                     '«cotizaciones») y vuelve a llamar.', cotizaciones=cuales)
        return Orden, _no_sumado('cual_cotizacion', 'Tiene más de una cotización abierta y no sé a cuál sumarle el '
                                 'envío: no sumé nada. Pregúntale a cuál (con su número y su total, de «cotizaciones») '
                                 'y vuelve a llamar a agregar_envio con cotizacion=<el número que elija>.',
                                 cotizaciones=cuales)

    @api.model
    def _j_envio_como_dict(self, orden):
        """El envío de la cotización (si tiene), sin la palabra «precio» en las claves (ver arriba)."""
        envio = orden.order_line.filtered(lambda linea: not linea.display_type and linea._dcasa_es_envio())
        if not envio:
            return None
        return {
            # Sin la referencia de la casa delante («[DCASA-ENTREGA] …»): el asistente se lo puede leer a la clienta.
            'lineas': [{'descripcion': lineas_factura.codigo_y_descripcion(
                linea.name, linea.product_id.default_code)[1].split('\n')[0],
                        'monto_texto': dinero(linea.price_subtotal)
                        if linea.price_subtotal >= 0 else '−' + dinero(-linea.price_subtotal)} for linea in envio],
            'total_envio_texto': dinero(sum(envio.mapped('price_subtotal'))),
        }
