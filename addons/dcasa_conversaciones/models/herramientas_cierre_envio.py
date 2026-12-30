"""El envío siempre en la cotización, el envío por agencia y el pago con tarjeta (pedido del jefe, 2026-12-04, puntos
1.1, 3.3 y 3.5, con las decisiones del dueño del 2026-12-08: «cotización y factura con productos + envío» y «¿Caleb ya
puede ofrecer pagar con tarjeta en la tienda en línea? → Sí, ya»).

* **El envío va siempre en la cotización.** En cuanto el asistente sabe a dónde va (lo último que se decidió en ESTA
  conversación: el último ``cotizar_envio`` con precio o el último ``envio_por_agencia``) y hay productos, la cotización
  lleva esa línea, sin preguntarle a la clienta si la suma. ``cotizar`` la pone sola al armar o actualizar la
  cotización, y ``enlace_de_pago``, ``datos_de_transferencia``, ``pagar_con_tarjeta`` y ``anotar_fecha_de_pago``
  también (``_j_asegurar_envio``). Si todavía no se sabe a dónde va, ninguna de ellas da un total: el total y el enlace
  son siempre productos más envío. Un lugar que no está en la calculadora lo pone una persona (desde Ventas, con una
  línea «Flete / envío a domicilio» con su monto, o por Brian con ``poner_envio_en_cotizacion``).
* ``envio_por_agencia`` (Juan, 3.5): al interior el pedido va por la agencia de Ajustes de Juan (Ferguson). Lo que el
  motorizado cobra por llevarlo a la agencia (de Ajustes de Juan, $2.50 de fábrica, lo que dice el conocimiento) va en
  la cotización como el envío; la tarifa de la agencia la paga la clienta al retirar. No pasa a una persona por eso.
  Desde el 2026-12-17 ``cotizar_envio`` ya dice cuándo va por la agencia (estado ``agencia``: el interior, o Panamá
  Oeste si la clienta lo escoge) y a dónde no se envía (``no_enviamos``, Darién): ``envio_por_agencia`` no pone nada
  para esos lugares. La frase dice «al Ferguson», nunca «la agencia» (decisión del dueño).
* ``pagar_con_tarjeta`` (Juan): Yappy va primero; si la clienta quiere tarjeta, el enlace del portal de SU cotización
  (con su llave de acceso, que ya trae el envío) para pagarla ahí, solo si la empresa tiene una pasarela de tarjeta
  activa y publicada (Tilopay). Si no, la invita a la tienda en línea. El enlace lo arma Odoo: el asistente nunca lo
  escribe a mano y la guardia del Worker no deja salir otro.
* ``ver_envio_por_agencia`` (Brian, Ventas) y ``cambiar_envio_por_agencia`` (Brian, Gerencia; sensible: cambia lo que
  pagan las clientas, pide confirmación y queda en el historial de Ajustes de Juan): la agencia, su monto y las tres
  listas de lugares (solo por la agencia, motorizado o agencia, a donde no enviamos).
* ``poner_envio_en_cotizacion`` (Brian, Ventas; sensible: cambia lo que paga la clienta): el envío a un lugar que no
  está en la calculadora, con el monto que acordó el equipo. Queda como envío de la persona: el sistema no lo reemplaza
  solo.
* El envío que una persona del equipo le dio a la clienta en el chat (2026-12-19, conversaciones 241 y 497: la
  vendedora escribió «El envío a Nuevo Tocumen es de $9» y la cotización que armó después el asistente salió sin él):
  si el asistente no calculó otro después, ``_j_asegurar_envio`` lo suma como envío de la persona. Solo si el mensaje
  lo dice claro (un solo monto junto a «envío», sin «gratis», «desde» ni una promoción); si no, como antes: sin total.
"""
import json
import re
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.addons.dcasa_envios.models.venta import PONIENDO, PONIENDO_ENVIO
from odoo.addons.dcasa_envios.motor import buscador
from odoo.addons.dcasa_envios.motor.texto import dinero

from . import crm_reglas as R
from . import envio_regiones as ER
from .ajustes import CAMPOS_REGIONES, MAX_ENVIO_AGENCIA_NOMBRE
from .herramientas_juan import GRUPOS, PREFIJO
from .herramientas_juan_envios import A_VENDEDORA, DICE_AGENCIA, MAX_COTIZACIONES, MAX_LUGAR
from .herramientas_juan_pago import SIN_UBICACION_ANTES_DE_PAGAR

VENTAS = ('sales_team.group_sale_salesman',)
GERENCIA = ('sales_team.group_sale_manager',)
# Lo que decide a dónde va el envío de la conversación: el último precio de la calculadora o la última agencia.
HERRAMIENTAS_DEL_LUGAR = (PREFIJO + 'cotizar_envio', PREFIJO + 'envio_por_agencia')
# Las pasarelas que no son de tarjeta: sin pasarela, la transferencia manual y la de prueba de Odoo.
NO_SON_DE_TARJETA = ('none', 'custom', 'demo')
RE_PARA = re.compile(r'\(para (.+)\)\s*$')
MAX_MONTO_TEXTO = 20
# Las tres listas de lugares (2026-12-17) como las dicen ``ver_envio_por_agencia`` y ``cambiar_envio_por_agencia``.
PARAMETROS_REGIONES = {'lugares_agencia': ER.AGENCIA, 'lugares_ambas': ER.AMBAS, 'lugares_sin_envio': ER.SIN_ENVIO}
NOMBRES_REGIONES = {ER.AGENCIA: 'Solo por la agencia (el interior)', ER.AMBAS: 'Motorizado o agencia, lo que prefiera',
                    ER.SIN_ENVIO: 'A donde no enviamos'}
# El envío que dio una persona del equipo en el chat: «El envío a Nuevo Tocumen es de $9», «Delivery: B/. 9.50».
RE_MENCIONA_ENVIO = re.compile(r'\b(?:env[ií]o|delivery)\b', re.IGNORECASE)
RE_MONTO_DICHO = re.compile(r'(?:\$|B/\.?)\s?(\d{1,3}(?:[.,]\d{1,2})?)(?!\d)')
RE_FIN_DE_ORACION = re.compile(r'(?<![Bb]/\.)(?<=[.!?])\s+|\n')     # «B/. 9» no termina la oración
RE_LUGAR_DICHO = re.compile(r'\b(?:env[ií]o|delivery)\s+(?:a|al|para|hasta)\s+([^$\n,.:]{2,40}?)\s+'
                            r'(?:es|sale|ser[ií]a|cuesta|queda|tiene)\b', re.IGNORECASE)
# Un mensaje con una condición o una promoción no es «el precio del envío»: lo resuelve una persona, como antes.
RE_CONDICION_DEL_ENVIO = re.compile(r'\b(?:gratis|desde|a partir|m[ií]nimo|compras? de|descuento|promoci[oó]n)\b',
                                    re.IGNORECASE)
VIGENCIA_ENVIO_DEL_EQUIPO = timedelta(hours=72)
# Lo que va antes del destino en la línea de un envío («Envío a domicilio: el Ferguson»).
ANTES_DEL_DESTINO = frozenset('envio delivery flete domicilio a al el la por para hasta de terminal'.split())
MAX_MENSAJES_DEL_EQUIPO = 20
NUNCA_CONFIRMES = (' El pago lo valida siempre una persona: nunca le digas que está pagado ni que ya quedó; cuando '
                   'mande la captura, sigue lo de los comprobantes.')


def _nombres_de_la_linea(texto):
    """Los nombres con que el resumen nombra un envío: la descripción y sus partes («Envío a domicilio: Chepo (Chepo,
    Panamá)» → «Chepo», «Panamá»…), para la guardia del Worker."""
    primera = (texto or '').split('\n')[0]
    partes = [primera] + re.split(r'[:(),]', primera)
    return [p.strip() for p in partes if p.strip()]


def envio_dicho(texto):
    """``(monto, lugar)`` del envío que dice un mensaje del equipo («El envío a Nuevo Tocumen es de $9» → ``(9.0, 'Nuevo
    Tocumen')``; el lugar, vacío si no lo nombra así) o ``None`` si no lo dice claro: ningún monto junto a «envío», dos
    distintos o una condición («gratis», «desde», «por compras de…»)."""
    texto = texto or ''
    if RE_CONDICION_DEL_ENVIO.search(texto):
        return None
    # Los montos de las oraciones que hablan del envío («El envío es $9. El total queda en $64.» → solo el 9).
    del_envio = [o for o in RE_FIN_DE_ORACION.split(texto) if RE_MENCIONA_ENVIO.search(o)]
    montos = {round(float(m.group(1).replace(',', '.')), 2) for o in del_envio for m in RE_MONTO_DICHO.finditer(o)}
    if len(montos) != 1 or min(montos) <= 0:
        return None
    lugar = RE_LUGAR_DICHO.search(texto)
    return montos.pop(), (lugar.group(1).strip() if lugar else '')


class SaleOrderPorAgencia(models.Model):
    _inherit = 'sale.order'

    def _dcasa_envio_agencia_de(self):
        """La agencia por la que va este pedido, o ``''``. La que marcó el sistema (``dcasa_envio_agencia``) o, si el
        envío lo puso una persona, la que nombra su línea («El envío al Ferguson es de $2.50» → «Envío a domicilio:
        Ferguson»): esa línea no lleva la marca, porque entonces el sistema la reemplazaría sola."""
        self.ensure_one()
        lineas = self.sudo()._dcasa_envio_lineas()
        marcada = next((nombre for nombre in lineas.mapped('dcasa_envio_agencia') if nombre), '')
        if marcada:
            return marcada
        nombre = ' '.join((self.env['dcasa.juan.ajustes'].sudo().obtener().envio_agencia_nombre or '').split())
        agencia = ER.palabras(nombre)
        for linea in lineas.filtered(lambda ln: ln._dcasa_envio_ajeno()):
            destino = ER.palabras((linea.name or '').split('\n')[0])
            while destino and destino[0] in ANTES_DEL_DESTINO:
                destino.pop(0)
            if destino and (destino[0] in DICE_AGENCIA or agencia and destino[:len(agencia)] == agencia):
                return nombre or self.env._('la agencia')
        return ''


class BrianHerramientasCierreEnvio(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # El envío siempre en la cotización
    # ------------------------------------------------------------------

    @api.model
    def _j_envio_elegido(self, conv):
        """Lo último que se decidió en ESTA conversación sobre a dónde va el envío, según la auditoría de herramientas
        (``brian.accion``): ``('lugar', lugar)`` (el último ``cotizar_envio`` dio un precio), ``('agencia', destino)``
        (el último ``envio_por_agencia`` lo anotó o lo sumó, o el último ``cotizar_envio`` dijo que va por la agencia)
        o ``(None, None)``: no hubo ninguno o lo último no fue un precio (otro lugar que no se encontró, se cotiza
        aparte, falta confirmar la ubicación, falta que escoja entre el motorizado y la agencia, no se envía ahí…)."""
        if not conv:
            return None, None
        accion = self.env['brian.accion'].sudo().search([
            ('herramienta', 'in', HERRAMIENTAS_DEL_LUGAR), ('dcasa_conversacion_id', '=', conv.id),
            ('estado', '=', 'hecha')], order='id desc', limit=1)
        try:
            datos = json.loads(accion.resultado or '{}') if accion else {}
        except ValueError:
            datos = {}
        if not isinstance(datos, dict):
            return None, None
        if accion.herramienta == PREFIJO + 'cotizar_envio' and datos.get('estado') == 'precio':
            lugar_id = (datos.get('lugar') or {}).get('lugar_id')
            lugar = self.env['dcasa.envio.lugar'].sudo().browse(lugar_id).exists() \
                if isinstance(lugar_id, int) and not isinstance(lugar_id, bool) else None
            return ('lugar', lugar) if lugar and lugar.active else (None, None)
        por_agencia = (accion.herramienta == PREFIJO + 'envio_por_agencia' and datos.get('estado') in ('anotado',
                                                                                                    'sumado')) \
            or (accion.herramienta == PREFIJO + 'cotizar_envio' and datos.get('estado') == 'agencia')
        if por_agencia:
            destino = (datos.get('agencia') or {}).get('destino')
            return ('agencia', destino) if isinstance(destino, str) and destino.strip() else (None, None)
        return self._j_envio_que_sigue_confirmado(conv, datos)

    @api.model
    def _j_envio_que_sigue_confirmado(self, conv, datos):
        """Lo último no fue un precio, pero tampoco escogió otro lugar: solo se le volvió a preguntar por el que ya
        había confirmado (la misma lista, o un número sin lista). Ese sigue siendo su envío (conversación 487: la
        cotización salió sin él). Si preguntó por otro lugar, no lo encontró o dijo que no era, ``(None, None)``."""
        confirmado = self._j_envio_memoria(conv).get('confirmado')
        if not confirmado:
            return None, None
        estado, lugar_id = datos.get('estado'), confirmado['lugar_id']
        en_la_lista = estado == 'varios' and lugar_id in [o.get('lugar_id') for o in datos.get('opciones') or []]
        if estado not in ('sin_lista', 'lugar_no_ofrecido') and not en_la_lista:
            return None, None
        lugar = self.env['dcasa.envio.lugar'].sudo().browse(lugar_id).exists()
        return ('lugar', lugar) if lugar and lugar.active else (None, None)

    @api.model
    def _j_asegurar_envio(self, conv, orden):
        """Pone en ``orden`` el envío que ya se eligió en esta conversación, si todavía no lleva ninguno (decisión del
        dueño, 2026-12-08: la cotización lleva siempre el envío). ``{'estado': …}``: ``ya`` (ya tenía uno, también el
        de una persona o «Retiro en tienda»), ``sumado`` (lo puse ahora, con ``tipo``), ``falta`` (no se sabe a dónde
        va, o ese lugar ya no tiene precio para la clienta) o ``no_se_pudo`` (con ``motivo``; si es ``vetado``, con el
        ``lugar`` a donde no enviamos)."""
        orden = orden.sudo()
        envio = self._j_poner_el_envio_elegido(conv, orden)
        nombre = '' if envio.get('motivo') == 'vetado' else self._j_envio_vetado_de(orden)
        return {'estado': 'no_se_pudo', 'motivo': 'vetado', 'lugar': nombre} if nombre else envio

    @api.model
    def _j_envio_vetado_de(self, orden):
        """El lugar a donde no enviamos de una cotización, o ``''``. Si su envío ya es a un lugar que sí se atiende, el
        punto viejo de su ficha no la frena todavía: antes de cobrar se le confirma a dónde va (``dcasa_ubicacion``)."""
        nombre = orden._dcasa_lugar_vetado()
        lugares = orden._dcasa_envio_lineas().dcasa_envio_lugar_id if nombre else None
        if lugares and not any(orden._dcasa_vetos_del_lugar(lugar) for lugar in lugares):
            return ''
        return nombre

    @api.model
    def _j_poner_el_envio_elegido(self, conv, orden):
        if orden._dcasa_envio_lineas() and not self._j_envio_cambio(conv, orden):
            return {'estado': 'ya'}
        tipo, eleccion = self._j_envio_elegido(conv)
        if tipo == 'lugar':
            if self._j_envios_encendidos():
                return {'estado': 'falta'}
            tarjeta = self._j_envio_tarjeta(eleccion)
            if tarjeta.get('veto'):
                return {'estado': 'no_se_pudo', 'motivo': 'vetado', 'lugar': tarjeta['veto']['nombre']}
            if self._j_envio_sin_precio_para_el_cliente(tarjeta):
                return {'estado': 'falta'}
            orden._dcasa_apartar_cotizacion()   # el envío cambia el total: que no se cruce con su pago
            puesto = orden._dcasa_envio_poner(eleccion, tarjeta['total'])
        elif tipo == 'agencia':
            agencia = self.env['dcasa.juan.ajustes'].obtener()._envio_agencia()
            if not agencia:
                return {'estado': 'falta'}
            orden._dcasa_apartar_cotizacion()
            puesto = orden._dcasa_envio_agencia_poner(agencia[0], eleccion, agencia[1])
        else:
            return self._j_poner_envio_del_equipo(conv, orden)
        if not puesto['puesto']:
            fallo = {'estado': 'no_se_pudo', 'motivo': puesto['motivo']}
            return dict(fallo, lugar=eleccion if tipo == 'agencia' else eleccion.name) \
                if puesto['motivo'] == 'vetado' else fallo
        if puesto.get('ya_estaba'):
            return {'estado': 'ya'}
        conv._aviso(self.env._('🚚 El asistente sumó a la cotización %(n)s el envío que ya le había dado a la clienta '
                               '(total %(total)s): la cotización lleva siempre el envío.',
                               n=orden.name, total=dinero(orden.amount_total)))
        return {'estado': 'sumado', 'tipo': tipo}

    @api.model
    def _j_envio_cambio(self, conv, orden):
        """¿La clienta escogió otro lugar DESPUÉS de que el sistema puso el envío de esta cotización? (Pidió cambiar el
        envío y el asistente no llamó a ``agregar_envio``: cobraría el de antes.) El que puso una persona no se toca."""
        lineas = orden._dcasa_envio_lineas()
        del_sistema = lineas.filtered(lambda linea: linea.dcasa_envio_lugar_id or linea.dcasa_envio_agencia)
        if not del_sistema or any(linea._dcasa_envio_ajeno() for linea in orden.order_line):
            return False
        accion = self.env['brian.accion'].sudo().search([
            ('herramienta', 'in', HERRAMIENTAS_DEL_LUGAR), ('dcasa_conversacion_id', '=', conv.id),
            ('estado', '=', 'hecha')], order='id desc', limit=1)
        if not accion or accion.create_date <= max(del_sistema.mapped('write_date')):
            return False
        tipo, eleccion = self._j_envio_elegido(conv)
        if tipo == 'lugar':
            return eleccion not in del_sistema.dcasa_envio_lugar_id
        return tipo == 'agencia'

    @api.model
    def _j_envio_del_equipo(self, conv):
        """``(monto, lugar)`` del envío que una persona del equipo le dio a la clienta en ESTA conversación, o ``None``:
        el último mensaje del equipo que habla del envío, de las últimas 72 h y posterior al último ``cotizar_envio`` o
        ``envio_por_agencia`` (si el asistente calculó otro después, manda ese). Si no lo dice claro, nada."""
        desde = fields.Datetime.now() - VIGENCIA_ENVIO_DEL_EQUIPO
        ultima = self.env['brian.accion'].sudo().search([
            ('herramienta', 'in', HERRAMIENTAS_DEL_LUGAR), ('dcasa_conversacion_id', '=', conv.id),
            ('estado', '=', 'hecha')], order='id desc', limit=1)
        if ultima and ultima.create_date > desde:
            desde = ultima.create_date
        # La hora de un mensaje (``ts``) viene en segundos enteros; ``create_date``, con fracciones. Comparadas a secas,
        # la respuesta de la vendedora en el mismo segundo que el asistente parecía anterior y su envío se perdía: se
        # compara por segundos y, en empate, manda cuál se guardó después.
        segundo = desde.replace(microsecond=0)
        mensajes = self.env['dcasa.mensaje'].sudo().search([
            ('conversacion_id', '=', conv.id), ('tipo', '=', 'mensaje'), ('autor', '=', 'vendedora'),
            ('ts', '>=', segundo)], order='ts desc, id desc', limit=MAX_MENSAJES_DEL_EQUIPO)
        mensajes = mensajes.filtered(lambda m: m.ts > segundo or m.create_date >= desde)
        del_envio = next((m for m in mensajes if RE_MENCIONA_ENVIO.search(m.texto or '')), None)
        return envio_dicho(del_envio.texto) if del_envio else None

    @api.model
    def _j_poner_envio_del_equipo(self, conv, orden):
        """Pone en ``orden`` (sin envío) el que le dio el equipo en el chat, como envío de la persona (el sistema no lo
        reemplaza solo), por el mismo camino que ``poner_envio_en_cotizacion``. ``{'estado': …}`` como
        ``_j_asegurar_envio``."""
        # Con los envíos del asistente apagados, ni este (como el que ya se dio con la calculadora).
        dicho = self._j_envio_del_equipo(conv) if conv and not self._j_envios_encendidos() else None
        if not dicho:
            return {'estado': 'falta'}
        if orden.state not in ('draft', 'sent') or orden.locked:
            return {'estado': 'no_se_pudo', 'motivo': 'confirmada'}
        transportista = orden._dcasa_envio_transportista()
        if not transportista:
            return {'estado': 'no_se_pudo', 'motivo': 'sin_transportista'}
        monto, lugar = dicho
        vetos = orden._dcasa_vetos_del_texto(lugar)
        if vetos:           # lo dijo una persona, pero ahí no se envía: la excepción la pone Gerencia en la venta
            return {'estado': 'no_se_pudo', 'motivo': 'vetado', 'lugar': vetos[0]['nombre']}
        orden._dcasa_apartar_cotizacion()
        orden.with_context(**{PONIENDO_ENVIO: PONIENDO}).set_delivery_line(transportista, monto)
        envio = orden.order_line.filtered(lambda linea: linea.is_delivery and not linea.display_type)[-1:]
        donde = R.quitar_direccion_exacta(' '.join(lugar.split()))[:MAX_LUGAR]
        envio.write({'name': self.env._('Envío a domicilio: %s', donde) if donde else self.env._('Envío a domicilio')})
        orden.message_post(body=Markup('<p>%s</p>') % escape(self.env._(
            '🚚 El asistente sumó el envío que una persona del equipo le dio a la clienta en el chat: %s.',
            dinero(monto))), subtype_xmlid='mail.mt_note')
        conv._aviso(self.env._('🚚 El asistente sumó a la cotización %(n)s el envío que el equipo le dio a la clienta '
                               'en el chat (%(monto)s): total %(total)s. Si no era ese, cámbialo en Ventas.',
                               n=orden.name, monto=dinero(monto), total=dinero(orden.amount_total)))
        return {'estado': 'sumado', 'tipo': 'equipo'}

    @classmethod
    def _j_sin_envio(cls, herramienta, que='enlace', envio=None):
        """Sin el envío no hay total (2026-12-08): lo que hace el asistente en vez de dar un total o un enlace.
        ``envio``: lo que contestó ``_j_asegurar_envio``; si va a un lugar a donde no enviamos, eso es lo que
        se dice."""
        if envio and envio.get('motivo') == 'vetado':
            return dict(cls._j_envio_no_enviamos(envio['lugar']), motivo='vetado')
        return {
            'estado': 'sin_envio',
            'instruccion': 'Su cotización todavía no lleva el envío y el total es siempre productos más envío: no '
                           f'des ningún {que} ni total todavía. Pregúntale en qué barriada o sector se lo entregamos '
                           '(si es al interior, a qué ciudad) y cotízalo con cotizar_envio (si dice que va por la '
                           'agencia, con envio_por_agencia; si le da a escoger entre el motorizado y la agencia, '
                           f'pregúntale cuál prefiere): el envío se suma solo a su cotización. Después vuelve a llamar '
                           f'a {herramienta}.',
        }

    @api.model
    def _j_respaldo_de_la_cotizacion(self, orden):
        """Lo que la guardia del Worker deja decir del envío que YA está en la cotización (el modelo no lo ve), como el
        ``respaldo_envio`` de ``agregar_envio``: cada línea de envío con sus nombres y su monto, lo que rebaja la
        promoción y el total de la cotización. ``None`` si no lleva envío."""
        orden = orden.sudo()
        lineas = orden._dcasa_envio_lineas()
        if not lineas:
            return None
        promocion = lineas.filtered('dcasa_promocion_envio_id')
        ahorro = round(-sum(promocion.mapped('price_subtotal')), 2) if promocion else None
        lleva_itbms = orden._dcasa_envio_lleva_itbms()
        lugares = []
        for envio in lineas - promocion:
            nombres = _nombres_de_la_linea(envio.name)
            if envio.dcasa_envio_lugar_id:
                lugar = envio.dcasa_envio_lugar_id
                nombres += [lugar.name, lugar.corr, lugar.dist]
                rebaja = ahorro
            else:
                rebaja = None
            if envio.dcasa_envio_agencia:
                para = RE_PARA.search((envio.name or '').split('\n')[0])
                nombres += [envio.dcasa_envio_agencia, para.group(1) if para else '']
            normal = round(envio.price_subtotal, 2)
            final = round(normal - rebaja, 2) if rebaja else None
            lugares.append({
                'nombres': [n for n in dict.fromkeys(' '.join(str(n or '').split()) for n in nombres) if n],
                'normal': normal, 'final': final, 'ahorro': rebaja, 'gratis': final == 0,
                'condicional': False, 'minimo': None, 'compra': None, 'cargos': [], 'lleva_itbms': lleva_itbms,
            })
        return {'lugares': lugares, 'total': round(orden.amount_total, 2)}

    # ------------------------------------------------------------------
    # Juan: envio_por_agencia (3.5)
    # ------------------------------------------------------------------

    @api.model
    def _j_agencia_frase(self, agencia, monto, destino=None, lleva_itbms=False):
        """«A Chitré se lo enviamos por Ferguson: el motorizado lo lleva al Ferguson por $2.50…». Dice «al Ferguson»,
        nunca «la agencia» (decisión del dueño, 2026-12-17)."""
        a_donde = f'A {destino}' if destino else 'Al interior'
        return (f'{a_donde} se lo enviamos por {agencia}: el motorizado lo lleva al {agencia} por {dinero(monto)}, '
                f'que va en su cotización como el envío, y la tarifa de {agencia} la paga usted al retirarlo allá.'
                + (' Al envío se le suma el ITBMS.' if lleva_itbms else ''))

    @staticmethod
    def _j_agencia_respaldo(agencia, destino, monto, lleva_itbms):
        """Lo que la guardia del Worker deja decir del envío por la agencia (el modelo no lo ve): su monto y sus
        nombres (la agencia y el destino)."""
        return {'lugares': [{
            'nombres': [agencia, destino, f'agencia {agencia}', f'al {agencia}'], 'normal': monto, 'final': None,
            'ahorro': None, 'gratis': False, 'condicional': False, 'minimo': None, 'compra': None, 'cargos': [],
            'lleva_itbms': lleva_itbms}], 'total': None}

    @herramienta(
        nombre=PREFIJO + 'envio_por_agencia',
        descripcion='Pone en su cotización el envío por la agencia (Ferguson) cuando cotizar_envio lo indica o el '
                    'cliente lo escoge: lo que cobra el motorizado por llevarlo a la agencia; la tarifa de la agencia '
                    'la paga el cliente al retirar. No pasa a persona.',
        parametros={
            'destino': {'type': 'string', 'description': 'La ciudad o el pueblo a donde va, como lo dice el cliente '
                                                         '(p. ej. «Chitré»). Nunca la dirección exacta.'},
            'cotizacion': {'type': 'string', 'description': 'Solo si tiene más de una cotización abierta: el número de '
                                                            'la que eligió el cliente (p. ej. S00042).'},
        },
        requeridos=['destino'], nivel='construccion', categoria='ventas', grupos=GRUPOS,
        ejemplos=['cotizar_envio dijo «agencia» para Chitré y hay cotización → envio_por_agencia(destino="Chitré")'],
    )
    def _juan_envio_por_agencia(self, destino, cotizacion=None):
        conv = self._j_conversacion()
        agencia = self.env['dcasa.juan.ajustes'].obtener()._envio_agencia()
        if not agencia:
            return {'estado': 'apagado', 'sumado': False,
                    'frase_para_el_cliente': 'El envío al interior se lo coordina una persona del equipo.',
                    'instruccion': 'El envío por agencia no está configurado en Ajustes de Juan: no des ninguna cifra '
                                   'del envío. ' + A_VENDEDORA}
        destino = R.quitar_direccion_exacta(' '.join(str(destino or '').split()))[:MAX_LUGAR]
        if not buscador.tokens(destino):
            raise BrianError('Pregúntale a qué ciudad o pueblo va (nunca la dirección exacta) y vuelve a llamar.')
        region, lugar, _agencia = self._j_envio_region(destino, estricto=True)
        if region == ER.SIN_ENVIO:               # Darién (2026-12-17): ni por la agencia
            return dict(self._j_envio_no_enviamos(lugar), sumado=False)
        nombre, monto = agencia
        orden, no = self._j_envio_cotizacion_elegida(conv, cotizacion)
        lleva_itbms = (orden or self.env['sale.order'])._dcasa_envio_lleva_itbms()
        respaldo = self._j_agencia_respaldo(nombre, destino, monto, lleva_itbms)
        base = {'agencia': {'nombre': nombre, 'destino': destino, 'monto': monto, 'monto_texto': dinero(monto)},
                'frase_para_el_cliente': self._j_agencia_frase(nombre, monto, destino, lleva_itbms)}
        if no and no.get('motivo') == 'sin_cotizacion':
            return {**base, 'estado': 'anotado', 'sumado': False, 'respaldo_envio': respaldo,
                    'instruccion': 'Dile la frase (puedes acortarla, sin cambiar ninguna cifra). Todavía no hay '
                                   'cotización: cuando la armes con cotizar, este envío se suma solo.'}
        if no:
            return no
        orden._dcasa_apartar_cotizacion()
        puesto = orden._dcasa_envio_agencia_poner(nombre, destino, monto)
        if not puesto['puesto'] and puesto['motivo'] == 'vetado':
            return dict(self._j_envio_no_enviamos(destino), sumado=False)
        if not puesto['puesto']:
            porque = {'ajeno': 'Esa cotización ya tiene un envío que puso una persona del equipo: no lo cambio. ',
                      'confirmada': 'Esa compra ya no es una cotización abierta. '}.get(puesto['motivo'],
                                                                                        'No pude sumar el envío. ')
            return {'estado': 'no_sumado', 'sumado': False, 'motivo': puesto['motivo'],
                    'instruccion': porque + A_VENDEDORA}
        datos = self._j_cotizacion_como_dict(orden)
        respaldo['total'] = datos['total']
        respuesta = {**base, 'estado': 'sumado', 'sumado': True, 'ya_estaba': bool(puesto['ya_estaba']),
                     'cotizacion': datos, 'resumen_para_el_cliente': self._j_resumen_de_cotizacion(datos),
                     'respaldo_envio': respaldo}
        if not puesto['ya_estaba']:
            conv._aviso(self.env._('🚚 El asistente puso el envío por la agencia %(agencia)s (para %(destino)s, '
                                   '%(monto)s del motorizado) en la cotización %(n)s (total %(total)s). La tarifa de '
                                   'la agencia la paga la clienta al retirar.', agencia=nombre, destino=destino,
                                   monto=dinero(monto), n=orden.name, total=datos['total_texto']))
        if orden.state == 'draft':
            orden.sudo().action_quotation_sent()
        respuesta['instruccion'] = (
            'Dile la frase del envío (puedes acortarla, sin cambiar ninguna cifra) y después el resumen '
            '(«resumen_para_el_cliente») tal cual. Es una cotización: no es una venta ni reserva nada.')
        self._j_pedir_confirmacion(conv, orden, respuesta)
        return respuesta

    # ------------------------------------------------------------------
    # Juan: pagar_con_tarjeta
    # ------------------------------------------------------------------

    @api.model
    def _j_tarjeta_disponible(self, orden):
        """¿La empresa cobra con tarjeta en línea? Una pasarela de tarjeta activa y publicada en su compañía (Tilopay,
        con sus reglas: nunca la de «Modo de prueba» en producción ni la que no se le ofrece a un visitante)."""
        Proveedor = self.env['payment.provider'].sudo()
        proveedores = Proveedor.search([
            *Proveedor._check_company_domain(orden.company_id), ('state', 'in', ('enabled', 'test')),
            ('is_published', '=', True), ('code', 'not in', NO_SON_DE_TARJETA)])

        def ofrecible(proveedor):
            if proveedor.code == 'tilopay' and hasattr(proveedor, '_dcasa_tilopay_ofrecible'):
                return proveedor._dcasa_tilopay_ofrecible() and not proveedor._dcasa_tilopay_solo_para_el_equipo()
            return proveedor.state == 'enabled'
        return bool(proveedores.filtered(ofrecible))

    @api.model
    def _j_enlace_del_portal(self, orden):
        """El enlace del portal de la cotización, con su llave de acceso (lo arma Odoo), listo para pagarla entera con
        tarjeta: sin firma y sin abono (no hay apartado ni abono: 3.6)."""
        orden = orden.sudo()
        cambios = {}
        if not orden.require_payment:
            cambios['require_payment'] = True
        if orden.prepayment_percent != 1.0:
            cambios['prepayment_percent'] = 1.0
        if orden.require_signature:
            cambios['require_signature'] = False
        if cambios:
            orden.write(cambios)
        return orden.get_base_url().rstrip('/') + orden.get_portal_url()

    @herramienta(
        nombre=PREFIJO + 'pagar_con_tarjeta',
        descripcion='Solo si el cliente quiere pagar con tarjeta (Yappy va primero): el enlace de SU cotización, con '
                    'el envío, para pagarla con tarjeta en la tienda en línea. Si la tienda no cobra con tarjeta, lo '
                    'dice. Ese enlace solo sale de aquí.',
        parametros={
            'cotizacion': {'type': 'string', 'description': 'Solo si tiene más de una cotización abierta: el número de '
                                                            'la que va a pagar (p. ej. S00042).'},
            'sin_ubicacion': SIN_UBICACION_ANTES_DE_PAGAR,
        },
        nivel='construccion', categoria='ventas', grupos=GRUPOS,
        ejemplos=['«¿puedo pagar con tarjeta?» (con su cotización armada) → pagar_con_tarjeta()'],
    )
    def _juan_pagar_con_tarjeta(self, cotizacion=None, sin_ubicacion=False):
        conv = self._j_conversacion()
        abiertas = self._j_abiertas_por_cobrar(conv, limite=MAX_COTIZACIONES + 1)
        if not abiertas:
            compra = self._j_compra_de_ahora(conv) or self._j_cotizacion_de_la_conversacion(conv, estados=('sale',))
            if compra:
                return self._j_ya_pago(compra)
            return {'estado': 'sin_cotizacion',
                    'instruccion': 'Todavía no hay una cotización abierta en esta conversación: no des ningún enlace '
                                   'ni total. Confirma los productos, la talla, la cantidad y a dónde se entrega, arma '
                                   'la cotización con cotizar y vuelve a llamar a pagar_con_tarjeta.'}
        orden, no = self._j_pago_cotizacion_elegida(abiertas, cotizacion, herramienta='pagar_con_tarjeta')
        if no:
            return no
        envio = self._j_asegurar_envio(conv, orden)
        if envio['estado'] in ('falta', 'no_se_pudo'):
            return self._j_sin_envio('pagar_con_tarjeta', envio=envio)
        if not self._j_tarjeta_disponible(orden):
            return {'estado': 'sin_tarjeta',
                    'instruccion': 'Por ahora la tienda no cobra con tarjeta en línea por aquí: no des ningún enlace '
                                   'de pago con tarjeta. Invítala con calidez a comprar en nuestra tienda en línea con '
                                   'el enlace del producto (el url de buscar_productos o ver_producto) y recuérdale '
                                   'que por aquí puede pagar con Yappy (enlace_de_pago) o por transferencia.'}
        falta = self._j_falta_para_la_tarjeta(conv, orden) or self._j_con_ubicacion_o_sin(
            sin_ubicacion)._j_falta_confirmar(conv, orden, 'pagar_con_tarjeta')
        if falta:
            return falta
        cobro = self._j_cobro_en_linea(conv, orden)      # el mismo enlace propio que da ``enlace_de_pago``
        if cobro:
            return self._j_dar_cobro(conv, orden, cobro)
        enlace = self._j_enlace_del_portal(orden)
        total = dinero(orden.amount_total)
        conv._recordatorio_pago_cancelar(self.env._('pidió pagar con tarjeta: se le dio el enlace de su cotización'))
        conv._aviso(self.env._('💳 El asistente le dio a la clienta el enlace de su cotización %(n)s para pagarla con '
                               'tarjeta (%(total)s). Si paga, la pasarela lo registra en la venta.',
                               n=orden.name, total=total))
        return {
            'estado': 'listo', 'enlace': enlace, 'cotizacion': orden.name, 'total': round(orden.amount_total, 2),
            'total_texto': total, 'envio_incluido': True,
            'frase_para_el_cliente': (f'Para pagar con tarjeta, abra este enlace de su pedido {orden.name}: {enlace} '
                                      f'Ahí verá el total, {total} (con el envío), y el botón para pagar con su '
                                      'tarjeta.'),
            'instruccion': ('Dale la frase con el enlace tal cual (no lo cambies, no lo acortes y no escribas otro). '
                            'Puedes acortar el resto, sin cambiar el total.' + NUNCA_CONFIRMES),
        }

    # ------------------------------------------------------------------
    # Brian y MCP: el envío por agencia y el envío que pone una persona
    # ------------------------------------------------------------------

    @api.model
    def _agencia_estado(self):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        agencia = ajustes._envio_agencia()
        listas = ajustes._envio_regiones()
        return {
            'activo': bool(agencia),
            'agencia': (ajustes.sudo().envio_agencia_nombre or '').strip() or None,
            'monto_del_motorizado': round(ajustes.sudo().envio_agencia_monto or 0.0, 2),
            # 2026-12-17: por dónde va el envío según el lugar (``envio_regiones.py``).
            'lugares_agencia': listas[ER.AGENCIA],
            'lugares_ambas': listas[ER.AMBAS],
            'lugares_sin_envio': listas[ER.SIN_ENVIO],
            'como_van_los_lugares': ('lugares_sin_envio manda sobre las otras y es la misma lista de Envíos › Lugares '
                                     'a donde no enviamos (ver_lugares_sin_envio). '
                                     'lugares_agencia: solo por la agencia, sin pedir la barriada (el interior). '
                                     'lugares_ambas: el motorizado o la agencia, lo que prefiera la clienta (Panamá '
                                     'Oeste). lugares_sin_envio: «por el momento no enviamos», sin montos. Lo que no '
                                     'está en ninguna (la ciudad), solo el motorizado. Con la agencia apagada, solo '
                                     'cuenta la de no enviamos.'),
            'como_funciona': ('Al interior, el asistente ofrece el envío por esta agencia: lo que cobra el motorizado '
                              'por llevar el pedido a la agencia va en la cotización como el envío, y la tarifa de la '
                              'agencia la paga la clienta al retirar. Si cambia, cámbialo también en el conocimiento '
                              '(«Envíos y delivery»).' if agencia else
                              'Apagado: el asistente no ofrece el envío por agencia y pasa a una persona.'),
            'como_cambiarlo': 'Con cambiar_envio_por_agencia (pide confirmación) o en Ajustes de Juan.',
        }

    @herramienta(
        nombre='ver_envio_por_agencia',
        descripcion='El envío por agencia (Ajustes de Juan): qué agencia ofrece el asistente, cuánto va en la '
                    'cotización por llevar el pedido a la agencia y qué lugares van solo por la agencia, a escoger o '
                    'a donde no enviamos.',
        nivel='lectura', categoria='ventas', grupos=VENTAS,
        ejemplos=['¿por qué agencia manda el bot al interior?', '¿cuánto cobra el bot por llevarlo a Ferguson?',
                  '¿a qué lugares no enviamos?'],
    )
    def _h_ver_envio_por_agencia(self):
        return self._agencia_estado()

    @api.model
    def _agencia_argumentos(self, agencia=None, monto=None, lugares_agencia=None, lugares_ambas=None,
                            lugares_sin_envio=None):
        """Los cambios pedidos, revisados: ``{campo: valor}``. Lo usan la herramienta y su tarjeta de confirmación.
        Una lista de lugares reemplaza a la de ahora (vacía la deja sin lugares)."""
        cambios = self._agencia_listas_pedidas({'lugares_agencia': lugares_agencia, 'lugares_ambas': lugares_ambas,
                                                'lugares_sin_envio': lugares_sin_envio})
        if agencia is not None:
            nombre = ' '.join(str(agencia).split())
            if len(nombre) > MAX_ENVIO_AGENCIA_NOMBRE:
                raise BrianError(f'El nombre de la agencia es de {MAX_ENVIO_AGENCIA_NOMBRE} letras como mucho.')
            cambios['envio_agencia_nombre'] = nombre
        if monto is not None:
            if isinstance(monto, bool):
                raise BrianError('El monto va en número (p. ej. 2.50).')
            try:
                valor = round(float(str(monto).replace('$', '').strip()[:MAX_MONTO_TEXTO]), 2)
            except ValueError:
                raise BrianError('El monto va en número (p. ej. 2.50).') from None
            if valor < 0:
                raise BrianError('El monto no puede ser negativo (0 apaga el envío por agencia).')
            cambios['envio_agencia_monto'] = valor
        if not cambios:
            raise BrianError('Dime qué cambiar: «agencia» (el nombre; vacío la apaga), «monto» (lo que cobra el '
                             'motorizado por llevarlo a la agencia; 0 la apaga) o una lista de lugares '
                             '(lugares_agencia, lugares_ambas, lugares_sin_envio).')
        return cambios

    @api.model
    def _agencia_listas_pedidas(self, pedidas):
        """Las listas de lugares pedidas (``{parametro: texto o None}``), revisadas como las revisa Ajustes de Juan:
        ``{campo: texto}``. Un lugar va en una sola lista, también contra las que no se cambian."""
        listas = self.env['dcasa.juan.ajustes'].obtener()._envio_regiones()
        cambios = {}
        for parametro, texto in pedidas.items():
            if texto is None:
                continue
            if not isinstance(texto, str):
                raise BrianError(f'«{parametro}» es un texto con los lugares separados por comas (vacío: ninguno).')
            if len(texto) > ER.MAX_LISTA:
                raise BrianError(f'«{parametro}» es de {ER.MAX_LISTA} letras como mucho.')
            region = PARAMETROS_REGIONES[parametro]
            lugares = ER.leer_lista(texto)
            largo = next((lugar for lugar in lugares if len(lugar) > ER.MAX_ENTRADA), None)
            if largo:
                raise BrianError(f'«{largo[:80]}» es muy largo para un lugar (hasta {ER.MAX_ENTRADA} letras): '
                                 'sepáralos con comas.')
            listas[region] = lugares
            cambios[CAMPOS_REGIONES[region]] = ER.escribir_lista(lugares)
        repetidos = ER.repetidos(listas) if cambios else []
        if repetidos:
            raise BrianError('Un lugar va en una sola lista: ' + ', '.join(f'«{lugar}»' for lugar in repetidos[:5])
                             + ' quedaría en dos. Quítalo de una (las listas que no mandas se quedan como están).')
        return cambios

    @herramienta(
        nombre='cambiar_envio_por_agencia',
        descripcion='Cambia la agencia del envío, lo que va en la cotización por llevar el pedido a la agencia '
                    '(vacío o 0 lo apaga) o las listas de lugares. Pide confirmación y queda en el historial de '
                    'Ajustes de Juan.',
        parametros={
            'agencia': {'type': 'string', 'description': 'El nombre de la agencia (p. ej. «Ferguson»). Vacío: no se '
                                                         'ofrece el envío por agencia.'},
            'monto': {'type': 'number', 'description': 'Lo que cobra el motorizado por llevarlo a la agencia, en '
                                                       'dólares (p. ej. 2.50). 0: no se ofrece.'},
            'lugares_agencia': {'type': 'string', 'description': 'Lugares que van solo por la agencia (el interior), '
                                                                 'separados por comas. Reemplaza la lista.'},
            'lugares_ambas': {'type': 'string', 'description': 'Lugares donde la clienta escoge motorizado o agencia '
                                                               '(Panamá Oeste), separados por comas. Reemplaza la '
                                                               'lista.'},
            'lugares_sin_envio': {'type': 'string', 'description': 'Lugares a donde por el momento no enviamos, '
                                                                   'separados por comas. Reemplaza la lista (la de '
                                                                   'Envíos › Lugares a donde no enviamos).'},
        },
        nivel='sensible', categoria='ventas', grupos=GERENCIA,
        ejemplos=['el motorizado ahora cobra 3 por llevarlo a Ferguson → cambiar_envio_por_agencia(monto=3)',
                  'ya no enviamos a Yaviza ni a Darién → cambiar_envio_por_agencia(lugares_sin_envio="Darién, '
                  'Yaviza") (con la lista completa)'],
    )
    def _h_cambiar_envio_por_agencia(self, agencia=None, monto=None, lugares_agencia=None, lugares_ambas=None,
                                     lugares_sin_envio=None):
        cambios = self._agencia_argumentos(agencia, monto, lugares_agencia, lugares_ambas, lugares_sin_envio)
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        # Como quien pide (sin sudo): solo quien puede editar Ajustes de Juan.
        ajustes.with_env(self.env).check_access('write')
        antes = self._agencia_estado()
        ajustes.write(cambios)
        nota = self.env._('🚚 %(quien)s cambió el envío por agencia del asistente (por Brian).',
                          quien=self.env.user.name)
        ajustes.message_post(body=Markup('<p>%s</p>') % escape(nota), subtype_xmlid='mail.mt_note')
        return {'cambiado': True,
                'antes': {k: antes[k] for k in ('agencia', 'monto_del_motorizado', 'activo', *PARAMETROS_REGIONES)},
                **self._agencia_estado(),
                'nota': 'Vale para lo que el asistente cotice desde ahora; las cotizaciones que ya lo llevan lo '
                        'conservan. Si cambió el monto, cámbialo también en el conocimiento («Envíos y delivery»).'}

    @api.model
    def _poner_envio_revisado(self, cotizacion, monto, lugar):
        """``(orden, monto, lugar)`` pedidos, revisados como los ve quien pide. Lo usan la herramienta y su tarjeta."""
        orden = self._cierre_buscar(cotizacion)
        if orden.state not in ('draft', 'sent') or orden.locked:
            raise BrianError(f'{orden.name} ya no es una cotización abierta: el envío no se le cambia.')
        if isinstance(monto, bool):
            raise BrianError('El monto va en número (p. ej. 8).')
        try:
            valor = round(float(str(monto).replace('$', '').strip()[:MAX_MONTO_TEXTO]), 2)
        except ValueError:
            raise BrianError('El monto va en número (p. ej. 8).') from None
        if valor <= 0:
            raise BrianError('El monto del envío es mayor que 0 (para quitarlo, quita la línea en Ventas).')
        donde = R.quitar_direccion_exacta(' '.join(str(lugar or '').split()))[:MAX_LUGAR]
        if not buscador.tokens(donde):
            raise BrianError('Dime a dónde va (el barrio, el pueblo o un punto de referencia; sin la dirección '
                             'exacta).')
        vetos = orden.sudo()._dcasa_vetos_del_texto(donde)
        if vetos:
            raise BrianError(f"No enviamos a {vetos[0]['nombre']} (Envíos › Lugares a donde no enviamos). Si esta "
                             'venta sí se va a llevar, Gerencia pone la excepción en la venta: «Enviar de todas '
                             'formas».')
        return orden, valor, donde

    @herramienta(
        nombre='poner_envio_en_cotizacion',
        descripcion='Pone el envío en una cotización abierta con el monto que acordó el equipo (un lugar que no está '
                    'en la calculadora): reemplaza el que tenga y queda como envío de la persona. Pide confirmación: '
                    'lo paga la clienta.',
        parametros={
            'cotizacion': {'type': 'string', 'description': 'El número de la cotización (p. ej. S00042).'},
            'monto': {'type': 'number', 'description': 'Lo que paga la clienta por el envío, en dólares (más de 0).'},
            'lugar': {'type': 'string', 'description': 'A dónde va, como se le dirá a la clienta (p. ej. «Chepo»). '
                                                       'Sin la dirección exacta.'},
        },
        requeridos=['cotizacion', 'monto', 'lugar'], nivel='sensible', categoria='ventas', grupos=VENTAS,
        texto_externo=True,   # el nombre del cliente
        ejemplos=['el envío de S00042 a Chepo es de 8 → poner_envio_en_cotizacion(cotizacion="S00042", monto=8, '
                  'lugar="Chepo")'],
    )
    def _h_poner_envio_en_cotizacion(self, cotizacion, monto, lugar):
        orden, valor, donde = self._poner_envio_revisado(cotizacion, monto, lugar)
        transportista = orden._dcasa_envio_transportista()
        if not transportista:
            raise BrianError('No hay un método de entrega a domicilio configurado: agrega el envío en Ventas con una '
                             'línea «Flete / envío a domicilio».')
        orden.check_access('write')     # como la vendedora en Ventas
        # Como la persona (sin sudo): la línea es suya y el sistema no la reemplaza sola. Sin recalcularla con el punto
        # de la clienta (``dcasa_ubicacion``): el monto es el que acordó el equipo.
        orden.with_context(**{PONIENDO_ENVIO: PONIENDO}).set_delivery_line(transportista, valor)
        envio = orden.order_line.filtered(lambda linea: linea.is_delivery and not linea.display_type)[-1:]
        envio.write({'name': self.env._('Envío a domicilio: %s', donde)})
        orden.message_post(body=Markup('<p>%s</p>') % escape(self.env._(
            '🚚 %(quien)s puso el envío a %(lugar)s: %(monto)s (por Brian).', quien=self.env.user.name, lugar=donde,
            monto=dinero(valor))), subtype_xmlid='mail.mt_note')
        conv = orden._dcasa_conversacion_de_la_cotizacion()
        if conv:
            conv._aviso(self.env._('🚚 %(quien)s puso el envío a %(lugar)s (%(monto)s) en la cotización %(n)s: el '
                                   'total queda en %(total)s.', quien=self.env.user.name, lugar=donde,
                                   monto=dinero(valor), n=orden.name, total=dinero(orden.amount_total)))
        return {'puesto': True, 'cotizacion': orden.name, 'envio': dinero(valor),
                'total': dinero(orden.amount_total),
                'nota': 'El envío quedó como de la persona: el asistente no lo cambia solo. Si la conversación vuelve '
                        'al asistente, su total y su enlace de pago ya lo llevan.'}


class BrianPoliticaCierreEnvio(models.AbstractModel):
    _inherit = 'brian.politica'

    @staticmethod
    def _agencia_argumentos_de(argumentos):
        return {clave: argumentos.get(clave) for clave in ('agencia', 'monto', *PARAMETROS_REGIONES)}

    def _verificar_cambiar_envio_por_agencia(self, argumentos):
        """Un nombre, un monto o una lista que no sirven no llegan ni a la tarjeta «¿Lo hago?»."""
        self.env['brian.herramientas']._agencia_argumentos(**self._agencia_argumentos_de(argumentos))

    def _resumir_cambiar_envio_por_agencia(self, argumentos):
        """La tarjeta «¿Lo hago?»: la agencia y el monto de ahora y los nuevos, y cada lista que cambia."""
        herramientas = self.env['brian.herramientas']
        antes = herramientas._agencia_estado()
        cambios = herramientas._agencia_argumentos(**self._agencia_argumentos_de(argumentos))
        partes = []
        if {'envio_agencia_nombre', 'envio_agencia_monto'} & set(cambios):
            agencia = cambios.get('envio_agencia_nombre', antes['agencia'] or '')
            monto = cambios.get('envio_agencia_monto', antes['monto_del_motorizado'])
            nuevo = f'{agencia}, {dinero(monto)}' if agencia and monto > 0 else 'apagado (pasa a una persona)'
            ahora = (f'{antes["agencia"]}, {dinero(antes["monto_del_motorizado"])}' if antes['activo']
                     else 'apagado')
            partes.append('Cambiar el envío por agencia: lo que va en la cotización por llevar el pedido a la '
                          f'agencia.\n• Ahora: {ahora}\n• Nuevo: {nuevo}\n'
                          'Las clientas pagan ese monto como el envío; cámbialo también en el conocimiento.')
        for parametro, region in PARAMETROS_REGIONES.items():
            campo = CAMPOS_REGIONES[region]
            if campo in cambios:
                nueva = ER.leer_lista(cambios[campo])
                partes.append(f'Cambiar la lista «{NOMBRES_REGIONES[region]}».\n'
                              f'• Ahora: {", ".join(antes[parametro]) or "ninguno"}\n'
                              f'• Nueva: {", ".join(nueva) or "ninguno"}')
        return '\n'.join(partes)

    def _verificar_poner_envio_en_cotizacion(self, argumentos):
        """Una cotización cerrada, un monto o un lugar que no sirven no llegan ni a la tarjeta «¿Lo hago?»."""
        self.env['brian.herramientas']._poner_envio_revisado(argumentos.get('cotizacion'), argumentos.get('monto'),
                                                             argumentos.get('lugar'))

    def _resumir_poner_envio_en_cotizacion(self, argumentos):
        """La tarjeta «¿Lo hago?»: el envío de ahora y el nuevo, que paga la clienta."""
        orden, valor, donde = self.env['brian.herramientas']._poner_envio_revisado(
            argumentos.get('cotizacion'), argumentos.get('monto'), argumentos.get('lugar'))
        lineas = orden.sudo()._dcasa_envio_lineas()
        ahora = '; '.join(f'{(linea.name or "").splitlines()[0]} ({dinero(linea.price_subtotal)})' for linea in lineas)
        return (f'Poner el envío en la cotización {orden.name}: lo paga la clienta con su pedido.\n'
                f'• Ahora: {ahora or "sin envío"}\n• Nuevo: envío a domicilio a {donde}, {dinero(valor)} (reemplaza '
                f'el de ahora)\nTotal de ahora: {dinero(orden.amount_total)}. Con el envío nuevo, el asistente le da a '
                'la clienta el total y el enlace de pago que lo incluyen; no se lo cambia solo.')
