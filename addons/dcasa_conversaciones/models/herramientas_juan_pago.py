"""Cerrar la venta por el chat (decisión del dueño, 2026-12-02): el 95 % de las clientas paga con Yappy y casi todas
las ventas se cierran por WhatsApp. No se le ofrecen todas las formas de pago: el total de su cotización y el enlace de
cobro del Yappy comercial; ella manda la captura del comprobante y una persona valida el pago y coordina el despacho.
Solo si no puede o no quiere pagar con Yappy, o pide transferencia (decisión del dueño, 2026-12-04: «¿Caleb puede dar
los datos de la cuenta? → Sí puede»), los datos para transferencia de Ajustes de Juan (o, con tarjeta, la tienda en
línea).

* ``enlace_de_pago`` (Juan): el enlace propio de su cotización, que cobra el total exacto (``dcasa_enlace_pago``), o,
  sin pasarela, el fijo de Ajustes de Juan (``enlace_pago_yappy``, solo ``https://link.yappy.com.pa/…``), y el TOTAL de
  la cotización abierta de ESTA conversación, calculado por Odoo. Solo después de que la clienta confirmó el resumen
  (``cobro_del_pedido.py``, 2026-12-24). El total es siempre productos más envío (decisión
  del dueño, 2026-12-08). Si el envío ya se eligió y no está, se suma solo; si no se sabe a dónde va, ningún total
  (``sin_envio``). El modelo de IA nunca calcula nada. Sin cotización: que confirme productos, talla, cantidad y
  ubicación y la arme. Sin enlace configurado: cobra una vendedora, como antes.
* ``datos_de_transferencia`` (Juan): los datos de Ajustes de Juan (``datos_transferencia``) tal cual y, si hay una
  cotización abierta, su TOTAL calculado por Odoo. Sin datos configurados: ningún dato de cuenta, a una vendedora. No
  programa un recordatorio y cancela el del enlace de Yappy que estuviera pendiente (``_juan_datos_de_transferencia``).
* ``ver_enlace_de_pago`` (con los datos para transferencia y el recordatorio de pago), ``cambiar_enlace_de_pago``,
  ``cambiar_datos_de_transferencia`` y ``cambiar_recordatorio_de_pago`` (Brian y MCP, solo Gerencia). Cambiar un enlace
  de pago o una cuenta es lo primero que intenta un estafador: son herramientas **sensibles** (se confirman con un clic
  en el panel o en Telegram), quedan en la auditoría de Brian y en el historial de Ajustes de Juan.
"""
from markupsafe import Markup, escape

from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.addons.dcasa_envios.motor.texto import dinero

from .ajustes import (
    RECORDATORIO_PAGO_MAXIMO,
    RECORDATORIO_PAGO_MINIMO,
    enlace_yappy_valido,
    limpiar_datos_transferencia,
    problema_datos_transferencia,
)
from .herramientas_juan import GRUPOS, PREFIJO
from .herramientas_juan_envios import A_VENDEDORA, MAX_COTIZACIONES

GERENCIA = ('sales_team.group_sale_manager',)
INSTRUCCION_PAGO = ('Dele el total exacto y el enlace; dígale que abra el enlace, ponga ese monto exacto en Yappy y al '
                    'terminar le envíe la captura del comprobante por aquí.')
NUNCA_CONFIRMES = (' El pago lo valida siempre una persona: nunca le digas que está pagado ni que ya quedó; cuando '
                   'mande la captura, sigue lo de los comprobantes.')
# Yappy primero (decisión del dueño, 2026-12-02); lo demás solo si no puede o no quiere Yappy, o lo pide (2026-12-04).
OTRAS_FORMAS = (' No le ofrezcas otras formas de pago: solo si no puede o no quiere pagar con Yappy, o pide '
                'transferencia, llama a datos_de_transferencia (con tarjeta, la tienda en línea).')
INSTRUCCION_TRANSFERENCIA = ('Dele el total exacto y los datos de la cuenta tal cual, sin cambiar ni un dígito; dígale '
                             'que transfiera ese monto exacto y al terminar le envíe la captura del comprobante por '
                             'aquí. Puedes acortar la frase, sin cambiar el total ni los datos.')

# Antes de cobrar un pedido a domicilio se le pide marcar su casa en el mapa (``dcasa_ubicacion``, 2026-12-30).
SIN_UBICACION_ANTES_DE_PAGAR = {
    'type': 'boolean', 'description': 'true solo si ya se le pidió marcar su casa en el mapa y dijo que no puede o que '
                                      'no quiere: la ayuda una persona. Nunca la primera vez.'}


class BrianHerramientasJuanPago(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Juan: enlace_de_pago
    # ------------------------------------------------------------------

    @herramienta(
        nombre=PREFIJO + 'enlace_de_pago',
        descripcion='Para cerrar la venta: el enlace para pagar la cotización de ESTA conversación y su total exacto '
                    '(productos más envío); ahí mismo confirma su dirección y completa lo que falte. '
                    'Úsala cuando ya confirmó el resumen, si el enlace venció o si dice que ya '
                    'pagó. Solo salen de aquí.',
        parametros={
            'cotizacion': {'type': 'string', 'description': 'Solo si tiene más de una cotización abierta: el número de '
                                                            'la que va a pagar (p. ej. S00042).'},
            'sin_ubicacion': SIN_UBICACION_ANTES_DE_PAGAR,
        },
        nivel='construccion', categoria='ventas', grupos=GRUPOS,
        ejemplos=['«listo, ¿cómo le pago?» (con su cotización armada) → enlace_de_pago()'],
    )
    def _juan_enlace_de_pago(self, cotizacion=None, sin_ubicacion=False):
        conv = self._j_conversacion()
        if not self._j_hay_como_cobrar():
            return self._j_sin_enlace()
        abiertas = self._j_abiertas_por_cobrar(conv, limite=MAX_COTIZACIONES + 1)
        if not abiertas:
            compra = self._j_compra_de_ahora(conv) or self._j_cotizacion_de_la_conversacion(conv, estados=('sale',))
            if compra:
                return self._j_ya_pago(compra)
            return {
                'estado': 'sin_cotizacion',
                'instruccion': 'Todavía no hay una cotización abierta en esta conversación: no des ningún enlace ni '
                               'total. Confirma con el cliente los productos, la talla y la cantidad, y a dónde se le '
                               'entrega (su barriada o sector); arma la cotización con cotizar (el envío va siempre '
                               'en ella) y vuelve a llamar a enlace_de_pago.',
            }
        orden, no = self._j_pago_cotizacion_elegida(abiertas, cotizacion)
        if no:
            return no
        # El total es siempre productos más envío (decisión del dueño, 2026-12-08): sin el envío, ningún total.
        envio = self._j_asegurar_envio(conv, orden)
        if envio['estado'] in ('falta', 'no_se_pudo'):
            return self._j_sin_envio('enlace_de_pago', envio=envio)
        falta = self._j_con_ubicacion_o_sin(sin_ubicacion)._j_falta_confirmar(conv, orden, 'enlace_de_pago')
        if falta:
            return falta
        return self._j_dar_cobro(conv, orden, self._j_cobro(conv, orden))

    @api.model
    def _j_con_ubicacion_o_sin(self, sin_ubicacion):
        return self.with_context(juan_sin_ubicacion=True) if sin_ubicacion is True else self

    @api.model
    def _j_dar_cobro(self, conv, orden, cobro):
        """Lo que recibe el asistente para que la clienta pague (``_j_cobro``), con su aviso y su recordatorio."""
        if cobro.get('no'):
            return cobro['no']
        total_texto = self._j_total_texto(orden)
        conv._aviso(cobro['aviso'])
        # UN recordatorio con este mismo total y este mismo enlace, si no paga (recordatorio_pago.py).
        conv._recordatorio_pago_programar(orden, total_texto, cobro['enlace'])
        return {
            'estado': 'listo', 'modo': cobro['modo'], 'enlace': cobro['enlace'], 'cotizacion': orden.name,
            'total': round(orden.amount_total, 2), 'total_texto': total_texto, 'envio_incluido': True,
            'frase_para_el_cliente': cobro['frase'], 'instruccion': cobro['instruccion'],
        }

    @api.model
    def _j_total_texto(self, orden):
        return dinero(orden.sudo().amount_total)

    @api.model
    def _j_pago_cotizacion_elegida(self, abiertas, cotizacion, herramienta='enlace_de_pago', que='enlace'):
        """``(orden, None)`` con la cotización que va a pagar o ``(vacía, respuesta)`` si hay varias y no dijo cuál.
        ``herramienta`` y ``que`` (lo que no se da todavía): las de ``enlace_de_pago`` o las de
        ``datos_de_transferencia``."""
        numero = ' '.join(str(cotizacion or '').split()).upper()
        if not numero and len(abiertas) == 1:
            return abiertas, None
        orden = abiertas.filtered(lambda o: (o.name or '').upper() == numero) if numero else abiertas.browse()
        if orden:
            return orden, None
        cuales = self._j_cotizaciones_para_preguntar(abiertas[:MAX_COTIZACIONES])
        if numero:
            mensaje = (f'«{numero[:20]}» no es una de sus cotizaciones abiertas: no des ningún {que} ni total. '
                       'Pregúntale cuál va a pagar (con su número y su total, de «cotizaciones») y vuelve a llamar.')
            return abiertas.browse(), {'estado': 'cotizacion_no_encontrada', 'cotizaciones': cuales,
                                       'instruccion': mensaje}
        return abiertas.browse(), {
            'estado': 'cual_cotizacion', 'cotizaciones': cuales,
            'instruccion': f'Tiene más de una cotización abierta: no des ningún {que} ni total todavía. Pregúntale '
                           'cuál va a pagar (con su número y su total, de «cotizaciones») y vuelve a llamar a '
                           f'{herramienta} con cotizacion=<el número que elija>.',
        }

    # ------------------------------------------------------------------
    # Juan: datos_de_transferencia (decisión del dueño, 2026-12-04)
    # ------------------------------------------------------------------

    @herramienta(
        nombre=PREFIJO + 'datos_de_transferencia',
        descripcion='Solo si el cliente no puede o no quiere pagar con Yappy, o pide transferencia: los datos de la '
                    'cuenta de la tienda (banco, tipo, número y titular) y el total de su cotización. Ningún otro '
                    'número de cuenta sirve: solo salen de aquí.',
        parametros={
            'cotizacion': {'type': 'string', 'description': 'Solo si tiene más de una cotización abierta: el número de '
                                                            'la que va a pagar (p. ej. S00042).'},
            'sin_ubicacion': SIN_UBICACION_ANTES_DE_PAGAR,
        },
        nivel='construccion', categoria='ventas', grupos=GRUPOS,
        ejemplos=['«no tengo Yappy, ¿le puedo transferir?» (con su cotización armada) → datos_de_transferencia()'],
    )
    def _juan_datos_de_transferencia(self, cotizacion=None, sin_ubicacion=False):
        """Los datos para transferencia tal cual y el total de la cotización abierta (si la hay), calculado por Odoo.

        No programa un recordatorio de pago: la decisión del dueño (2026-12-02) es UN recordatorio con el mismo total
        y el mismo ENLACE de Yappy, y su texto fijo habla de ese enlace. Si se pide la transferencia es porque no puede
        o no quiere pagar con Yappy: el recordatorio del enlace que estuviera pendiente se cancela (con su nota), para
        no recordarle un pago por Yappy a quien dijo que no lo usa. El seguimiento de las 5 h sigue sus reglas."""
        conv = self._j_conversacion()
        datos = self.env['dcasa.juan.ajustes'].obtener()._datos_transferencia()
        if not datos:
            return {
                'estado': 'sin_datos',
                'instruccion': 'Todavía no hay datos para transferencia configurados: no des ningún número de cuenta '
                               'ni dato bancario; la transferencia la coordina una vendedora. ' + A_VENDEDORA,
            }
        abiertas = self._j_abiertas_por_cobrar(conv, limite=MAX_COTIZACIONES + 1)
        if not abiertas:
            compra = self._j_compra_de_ahora(conv) or self._j_cotizacion_de_la_conversacion(conv, estados=('sale',))
            if compra:
                return self._j_ya_pago(compra)
            if self._j_transferencia_solo_con_pedido():
                return self._j_transferencia_despues('sin_cotizacion')
            self._j_transferencia_sin_recordatorio(conv)
            conv._aviso(self.env._('🏦 El asistente le dio los datos para transferencia (todavía sin cotización).'))
            return {
                'estado': 'sin_cotizacion',
                'datos': datos,
                'frase_para_el_cliente': (f'Estos son los datos para transferencia:\n{datos}\nAntes de transferir, '
                                          'confirmemos su pedido para darle el total exacto.'),
                'instruccion': 'Todavía no hay una cotización abierta: dale los datos tal cual, sin cambiar ni un '
                               'dígito, pero ningún total. Si ya quiere comprar, confirma los productos, la talla, la '
                               'cantidad y a dónde se entrega, arma la cotización con cotizar (el envío va siempre en '
                               'ella) y vuelve a llamar a datos_de_transferencia para darle el total.'
                               + NUNCA_CONFIRMES,
            }
        orden, no = self._j_pago_cotizacion_elegida(abiertas, cotizacion, herramienta='datos_de_transferencia',
                                                    que='dato de cuenta')
        if no:
            return no
        envio = self._j_asegurar_envio(conv, orden)
        if envio.get('motivo') == 'vetado':       # a donde no enviamos: ni los datos de la cuenta
            return self._j_sin_envio('datos_de_transferencia', envio=envio)
        if envio['estado'] in ('falta', 'no_se_pudo'):
            if self._j_transferencia_solo_con_pedido():
                return self._j_transferencia_despues('sin_envio')
            # Como sin cotización (la transferencia, igual que hoy): los datos sí; el total, con el envío.
            self._j_transferencia_sin_recordatorio(conv)
            conv._aviso(self.env._('🏦 El asistente le dio los datos para transferencia, sin total: su cotización %s '
                                   'todavía no lleva el envío.', orden.name))
            return {
                'estado': 'sin_envio',
                'datos': datos,
                'frase_para_el_cliente': (f'Estos son los datos para transferencia:\n{datos}\nAntes de transferir, '
                                          'confirmemos a dónde se lo entregamos para darle el total exacto, con el '
                                          'envío.'),
                'instruccion': 'Dale los datos tal cual, sin cambiar ni un dígito, pero ningún total: su cotización '
                               'todavía no lleva el envío y el total es siempre productos más envío. Pregúntale en '
                               'qué barriada o sector se lo entregamos (si es al interior, a qué ciudad) y cotízalo '
                               'con cotizar_envio (si dice que va por la agencia, con envio_por_agencia; si da a '
                               'escoger, pregúntale cuál prefiere): el envío se suma solo. Después vuelve a llamar a '
                               'datos_de_transferencia para darle el total.' + NUNCA_CONFIRMES,
            }
        falta = self._j_con_ubicacion_o_sin(sin_ubicacion)._j_falta_confirmar(conv, orden, 'datos_de_transferencia')
        if falta:
            return falta
        total_texto = dinero(orden.amount_total)
        respuesta = {
            'estado': 'listo',
            'datos': datos,
            'cotizacion': orden.name,
            'total': round(orden.amount_total, 2),
            'total_texto': total_texto,
            'envio_incluido': True,
            'frase_para_el_cliente': (f'El total de su pedido ({orden.name}) es {total_texto}. Puede transferirlo a '
                                      f'esta cuenta:\n{datos}\nPor favor, transfiera exactamente {total_texto} y, al '
                                      'terminar, envíenos por aquí la captura del comprobante.'),
            'instruccion': INSTRUCCION_TRANSFERENCIA + NUNCA_CONFIRMES,
        }
        self._j_transferencia_sin_recordatorio(conv)
        orden._dcasa_marcar_datos_de_pago()   # un archivo después puede ser el comprobante (cierre_cotizacion.py)
        conv._aviso(self.env._('🏦 El asistente le dio los datos para transferencia por %(total)s (cotización %(n)s). '
                               'Falta la captura del comprobante.', total=total_texto, n=orden.name))
        return respuesta

    @api.model
    def _j_transferencia_solo_con_pedido(self):
        """¿Los datos de la cuenta salen solo con el pedido armado y su total? (``dcasa_ubicacion``: la casa en el mapa
        va antes de cualquier forma de pago)."""
        return False

    @api.model
    def _j_transferencia_despues(self, estado):
        return {
            'estado': estado,
            'frase_para_el_cliente': 'Sí, puede pagar por transferencia. Primero confirmemos su pedido y a dónde se lo '
                                     'llevamos, y le paso los datos de la cuenta con el total exacto.',
            'instruccion': 'Todavía no le des ningún dato de la cuenta ni total. Confirma los productos, la talla, la '
                           'cantidad y en qué barriada o sector se lo entregamos (o a qué ciudad), arma la cotización '
                           'con cotizar y su envío con cotizar_envio (o envio_por_agencia), y vuelve a llamar a '
                           'datos_de_transferencia.' + NUNCA_CONFIRMES,
        }

    @api.model
    def _j_transferencia_sin_recordatorio(self, conv):
        """Cancela el recordatorio del enlace de Yappy que estuviera pendiente (pidió transferencia: no usa Yappy)."""
        conv._recordatorio_pago_cancelar(
            self.env._('se le dieron los datos para transferencia (no puede o no quiere pagar con Yappy)'))

    # ------------------------------------------------------------------
    # Brian y MCP (solo Gerencia)
    # ------------------------------------------------------------------

    @herramienta(
        nombre='ver_enlace_de_pago',
        descripcion='Cómo cobra el asistente (Ajustes de Juan): el enlace de pago de Yappy que les da a las clientas, '
                    'los datos de la cuenta para transferencia y el recordatorio de pago (encendido y a cuántos '
                    'minutos).',
        nivel='lectura', categoria='ventas', grupos=GERENCIA,
        ejemplos=['¿qué enlace de pago está dando el bot?', '¿qué cuenta les da el bot para transferir?',
                  '¿el bot les recuerda el pago a las clientas?'],
    )
    def _h_ver_enlace_de_pago(self):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        enlace = ajustes._enlace_pago_yappy()
        return {
            'enlace': enlace or None,
            'configurado': bool(enlace),
            'nota': ('El asistente lo da con el total de la cotización y pide la captura del comprobante; un pago lo '
                     'valida siempre una persona.' if enlace else
                     'No hay enlace: el asistente pasa la conversación a una vendedora para cobrar.'),
            'como_cambiarlo': 'Con cambiar_enlace_de_pago (pide confirmación) o en Ajustes de Juan.',
            'transferencia': self._pago_transferencia(ajustes),
            'recordatorio': self._pago_recordatorio(ajustes),
        }

    @api.model
    def _pago_transferencia(self, ajustes):
        datos = ajustes._datos_transferencia()
        return {
            'datos': datos or None,
            'configurados': bool(datos),
            'nota': ('El asistente ofrece primero el enlace de Yappy; estos datos los da tal cual solo si la clienta '
                     'no puede o no quiere pagar con Yappy, o pide transferencia, con el total de su cotización. No '
                     'puede escribir ningún otro número de cuenta; un pago lo valida siempre una persona.' if datos else
                     'Sin datos: si la clienta pide transferencia, el asistente pasa la conversación a una vendedora.'),
            'como_cambiarlos': 'Con cambiar_datos_de_transferencia (pide confirmación) o en Ajustes de Juan.',
        }

    @api.model
    def _pago_recordatorio(self, ajustes):
        activo = bool(ajustes.recordatorio_pago_activo)
        return {
            'activo': activo,
            'minutos': ajustes.recordatorio_pago_minutos,
            'nota': (f'Si no manda el comprobante, el asistente le recuerda el pago UNA vez a los '
                     f'{ajustes.recordatorio_pago_minutos} minutos, con el mismo total y el mismo enlace (solo en '
                     'horario laboral, nunca si la atiende una persona).' if activo else
                     'Apagado: el asistente no les recuerda el pago.'),
            'como_cambiarlo': 'Con cambiar_recordatorio_de_pago o en Ajustes de Juan.',
        }

    @herramienta(
        nombre='cambiar_recordatorio_de_pago',
        descripcion='Enciende o apaga el recordatorio de pago del asistente (UNA vez, con el mismo total y enlace, si '
                    'la clienta no manda el comprobante) o cambia a los cuántos minutos va '
                    f'({RECORDATORIO_PAGO_MINIMO} a {RECORDATORIO_PAGO_MAXIMO}).',
        parametros={
            'activo': {'type': 'boolean', 'description': 'true para encenderlo, false para apagarlo.'},
            'minutos': {'type': 'integer',
                        'description': f'Minutos después de darle el enlace de pago ({RECORDATORIO_PAGO_MINIMO} a '
                                       f'{RECORDATORIO_PAGO_MAXIMO}).'},
        },
        nivel='construccion', categoria='ventas', grupos=GERENCIA,
        ejemplos=['apaga el recordatorio de pago del bot → cambiar_recordatorio_de_pago(activo=false)',
                  'que el bot recuerde el pago a la hora y media → cambiar_recordatorio_de_pago(minutos=90)'],
    )
    def _h_cambiar_recordatorio_de_pago(self, activo=None, minutos=None):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        cambios = {}
        if isinstance(activo, bool):
            cambios['recordatorio_pago_activo'] = activo
        if minutos is not None:
            try:
                minutos = int(minutos)
            except (TypeError, ValueError):
                raise BrianError('Los minutos van en número (p. ej. 75).') from None
            if not RECORDATORIO_PAGO_MINIMO <= minutos <= RECORDATORIO_PAGO_MAXIMO:
                raise BrianError(f'El recordatorio va de {RECORDATORIO_PAGO_MINIMO} a {RECORDATORIO_PAGO_MAXIMO} '
                                 'minutos después de darle el enlace (para apagarlo, activo=false).')
            cambios['recordatorio_pago_minutos'] = minutos
        if not cambios:
            raise BrianError('Dime si lo enciendo o lo apago (activo) o a cuántos minutos va (minutos).')
        # Como quien pide (sin sudo): solo quien puede editar Ajustes de Juan.
        ajustes.with_env(self.env).check_access('write')
        ajustes.write(cambios)
        return {'cambiado': True, 'recordatorio': self._pago_recordatorio(ajustes)}

    @herramienta(
        nombre='cambiar_enlace_de_pago',
        descripcion='Cambia (o quita) el enlace de pago de Yappy que el asistente les da a las clientas para pagar. '
                    'Tiene que ser de Yappy (https://link.yappy.com.pa/…). Pide confirmación y queda en el historial.',
        parametros={
            'enlace': {'type': 'string', 'description': 'El enlace nuevo, tal cual lo da la app de Yappy comercial '
                                                        '(https://link.yappy.com.pa/…).'},
            'quitar': {'type': 'boolean', 'description': 'true para quitar el enlace (cobra una vendedora).'},
        },
        nivel='sensible', categoria='ventas', grupos=GERENCIA,
        ejemplos=['cambia el enlace de pago del bot a https://link.yappy.com.pa/stc/…',
                  'quita el enlace de pago del bot → cambiar_enlace_de_pago(quitar=true)'],
    )
    def _h_cambiar_enlace_de_pago(self, enlace=None, quitar=False):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        nuevo = '' if quitar is True else (enlace or '').strip()
        if quitar is not True and not nuevo:
            raise BrianError('Dime el enlace nuevo (https://link.yappy.com.pa/…) o quitar=true para quitarlo.')
        if nuevo and not enlace_yappy_valido(nuevo):
            raise BrianError('Ese no es un enlace de cobro de Yappy: tiene que empezar con https://link.yappy.com.pa/ '
                             '(cópialo de la app de Yappy comercial).')
        # Como quien pide (sin sudo): solo quien puede editar Ajustes de Juan.
        ajustes.with_env(self.env).check_access('write')
        antes = ajustes._enlace_pago_yappy()
        if antes == nuevo:
            return {'cambiado': False, 'enlace': nuevo or None,
                    'mensaje': 'Ese ya es el enlace de pago: no cambié nada.'}
        ajustes.write({'enlace_pago_yappy': nuevo})
        nota = self.env._('💳 %(quien)s cambió el enlace de pago de Yappy que da el asistente (por Brian).',
                          quien=self.env.user.name)
        ajustes.message_post(body=Markup('<p>%s</p>') % escape(nota), subtype_xmlid='mail.mt_note')
        return {'cambiado': True, 'antes': antes or None, 'enlace': nuevo or None,
                'mensaje': 'Listo: desde ya el asistente da este enlace.' if nuevo
                else 'Listo: el asistente ya no da enlace; el cobro lo hace una vendedora.'}

    @herramienta(
        nombre='cambiar_datos_de_transferencia',
        descripcion='Cambia (o quita) los datos de la cuenta que el asistente da para pagar por transferencia: banco, '
                    'tipo, número y titular. Pide confirmación y queda en el historial.',
        parametros={
            'datos': {'type': 'string', 'description': 'Los datos nuevos tal cual los verá la clienta: banco, tipo de '
                                                       'cuenta, número y titular (pueden ir en varias líneas).'},
            'quitar': {'type': 'boolean', 'description': 'true para quitarlos (la transferencia la coordina una '
                                                         'vendedora).'},
        },
        nivel='sensible', categoria='ventas', grupos=GERENCIA,
        ejemplos=['pon en el bot la cuenta de ahorros del banco …, número …, a nombre de … → '
                  'cambiar_datos_de_transferencia(datos=…)',
                  'quita los datos de transferencia del bot → cambiar_datos_de_transferencia(quitar=true)'],
    )
    def _h_cambiar_datos_de_transferencia(self, datos=None, quitar=False):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        nuevo = '' if quitar is True else limpiar_datos_transferencia(datos if isinstance(datos, str) else '')
        if quitar is not True and not nuevo:
            raise BrianError('Dime los datos nuevos (banco, tipo de cuenta, número y titular) o quitar=true para '
                             'quitarlos.')
        problema = nuevo and problema_datos_transferencia(nuevo)
        if problema:
            raise BrianError(ajustes._texto_problema_datos_transferencia(problema))
        # Como quien pide (sin sudo): solo quien puede editar Ajustes de Juan.
        ajustes.with_env(self.env).check_access('write')
        antes = ajustes._datos_transferencia()
        if antes == nuevo:
            return {'cambiado': False, 'datos': nuevo or None,
                    'mensaje': 'Esos ya son los datos para transferencia: no cambié nada.'}
        ajustes.write({'datos_transferencia': nuevo})
        nota = self.env._('🏦 %(quien)s cambió los datos para transferencia que da el asistente (por Brian).',
                          quien=self.env.user.name)
        ajustes.message_post(body=Markup('<p>%s</p>') % escape(nota), subtype_xmlid='mail.mt_note')
        return {'cambiado': True, 'antes': antes or None, 'datos': nuevo or None,
                'mensaje': 'Listo: desde ya el asistente da estos datos a quien pida transferencia.' if nuevo
                else 'Listo: el asistente ya no da datos de cuenta; la transferencia la coordina una vendedora.'}


class BrianPoliticaPago(models.AbstractModel):
    _inherit = 'brian.politica'

    def _verificar_cambiar_enlace_de_pago(self, argumentos):
        """Un enlace que no es de Yappy no llega ni a la tarjeta «¿Lo hago?»."""
        enlace = str(argumentos.get('enlace') or '').strip()
        if argumentos.get('quitar') is not True and enlace and not enlace_yappy_valido(enlace):
            raise BrianError('Ese no es un enlace de cobro de Yappy: tiene que empezar con https://link.yappy.com.pa/ '
                             '(cópialo de la app de Yappy comercial).')

    def _resumir_cambiar_enlace_de_pago(self, argumentos):
        """La tarjeta «¿Lo hago?»: el enlace de ahora y el nuevo, completos (para ver que es el de la tienda)."""
        antes = self.env['dcasa.juan.ajustes'].obtener()._enlace_pago_yappy() or 'ninguno'
        nuevo = 'ninguno (cobra una vendedora)' if argumentos.get('quitar') is True \
            else str(argumentos.get('enlace') or '').strip() or '—'
        return ('Cambiar el enlace de pago de Yappy que el asistente les da a las clientas.\n'
                f'• Ahora: {antes}\n• Nuevo: {nuevo}\n'
                'Revisa que sea el de la tienda: con este enlace las clientas le pagan a quien sea su dueño.')

    def _verificar_cambiar_datos_de_transferencia(self, argumentos):
        """Unos datos que no sirven (sin número de cuenta, con un enlace, muy largos) no llegan ni a la tarjeta."""
        if argumentos.get('quitar') is True:
            return
        datos = argumentos.get('datos')
        nuevo = limpiar_datos_transferencia(datos if isinstance(datos, str) else '')
        if not nuevo:
            raise BrianError('Dime los datos nuevos (banco, tipo de cuenta, número y titular) o quitar=true para '
                             'quitarlos.')
        problema = problema_datos_transferencia(nuevo)
        if problema:
            raise BrianError(self.env['dcasa.juan.ajustes'].obtener()._texto_problema_datos_transferencia(problema))

    def _resumir_cambiar_datos_de_transferencia(self, argumentos):
        """La tarjeta «¿Lo hago?»: los datos de ahora y los nuevos, completos (que la cuenta sea de la tienda)."""
        antes = self.env['dcasa.juan.ajustes'].obtener()._datos_transferencia() or 'ninguno'
        datos = argumentos.get('datos')
        nuevo = 'ninguno (la transferencia la coordina una vendedora)' if argumentos.get('quitar') is True \
            else limpiar_datos_transferencia(datos if isinstance(datos, str) else '') or '—'
        return ('Cambiar los datos de la cuenta que el asistente les da a las clientas para pagar por transferencia.\n'
                f'• Ahora:\n{antes}\n• Nuevos:\n{nuevo}\n'
                'Revisa que la cuenta sea de la tienda: con estos datos las clientas le pagan a quien sea su dueño.')
