"""Cerrar la venta por el chat (decisión del dueño, 2026-12-02): el 95 % de las clientas paga con Yappy y casi todas
las ventas se cierran por WhatsApp. No se le ofrecen todas las formas de pago: el total de su cotización y el enlace de
cobro del Yappy comercial; ella manda la captura del comprobante y una persona valida el pago y coordina el despacho.

* ``enlace_de_pago`` (Juan): el enlace de Ajustes de Juan (``enlace_pago_yappy``, solo ``https://link.yappy.com.pa/…``)
  y el TOTAL de la cotización abierta de ESTA conversación, calculado por Odoo (con la línea del envío si se sumó). El
  modelo de IA nunca calcula nada. Sin cotización: que confirme productos, talla, cantidad y ubicación y la arme. Sin
  enlace configurado: cobra una vendedora, como antes.
* ``ver_enlace_de_pago`` (con el recordatorio de pago), ``cambiar_enlace_de_pago`` y ``cambiar_recordatorio_de_pago``
  (Brian y MCP, solo Gerencia). Cambiar un enlace de pago es lo
  primero que intenta un estafador: es una herramienta **sensible** (se confirma con un clic en el panel o en Telegram),
  queda en la auditoría de Brian y en el historial de Ajustes de Juan.
"""
from markupsafe import Markup, escape

from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.addons.dcasa_envios.motor.texto import dinero

from .ajustes import RECORDATORIO_PAGO_MAXIMO, RECORDATORIO_PAGO_MINIMO, enlace_yappy_valido
from .herramientas_juan import GRUPOS, PREFIJO
from .herramientas_juan_envios import A_VENDEDORA, MAX_COTIZACIONES

GERENCIA = ('sales_team.group_sale_manager',)
INSTRUCCION_PAGO = ('Dele el total exacto y el enlace; dígale que abra el enlace, ponga ese monto exacto en Yappy y al '
                    'terminar le envíe la captura del comprobante por aquí.')
NUNCA_CONFIRMES = (' El pago lo valida siempre una persona: nunca le digas que está pagado ni que ya quedó; cuando '
                   'mande la captura, sigue lo de los comprobantes.')


class BrianHerramientasJuanPago(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Juan: enlace_de_pago
    # ------------------------------------------------------------------

    @herramienta(
        nombre=PREFIJO + 'enlace_de_pago',
        descripcion='Para cerrar la venta: el enlace de pago de Yappy de la tienda y el total exacto de la cotización '
                    'de ESTA conversación (con el envío, si se sumó). Úsala cuando el cliente ya confirmó lo que lleva '
                    'y quiere pagar. Esas cifras y ese enlace solo salen de aquí.',
        parametros={
            'cotizacion': {'type': 'string', 'description': 'Solo si tiene más de una cotización abierta: el número de '
                                                            'la que va a pagar (p. ej. S00042).'},
        },
        nivel='construccion', categoria='ventas', grupos=GRUPOS,
        ejemplos=['«listo, ¿cómo le pago?» (con su cotización armada) → enlace_de_pago()'],
    )
    def _juan_enlace_de_pago(self, cotizacion=None):
        conv = self._j_conversacion()
        enlace = self.env['dcasa.juan.ajustes'].obtener()._enlace_pago_yappy()
        if not enlace:
            return {
                'estado': 'sin_enlace',
                'instruccion': 'Todavía no hay un enlace de pago configurado: el cobro lo hace una vendedora. No des '
                               'ningún enlace ni datos de cuenta. ' + A_VENDEDORA,
            }
        abiertas = self._j_cotizaciones_de_la_conversacion(conv, limite=MAX_COTIZACIONES + 1)
        if not abiertas:
            if self._j_cotizacion_de_la_conversacion(conv, estados=('sale',)):
                return {
                    'estado': 'ya_confirmada',
                    'instruccion': 'Su compra ya está confirmada: el cobro lo coordina una vendedora. No des ningún '
                                   'enlace ni total. ' + A_VENDEDORA,
                }
            return {
                'estado': 'sin_cotizacion',
                'instruccion': 'Todavía no hay una cotización abierta en esta conversación: no des ningún enlace ni '
                               'total. Confirma con el cliente los productos, la talla y la cantidad, y a dónde se le '
                               'entrega (su ubicación); arma la cotización con cotizar, suma el envío (cotizar_envio y '
                               'agregar_envio) y vuelve a llamar a enlace_de_pago.',
            }
        orden, no = self._j_pago_cotizacion_elegida(abiertas, cotizacion)
        if no:
            return no
        con_envio = bool(orden.order_line.filtered(lambda linea: not linea.display_type and linea._dcasa_es_envio()))
        total_texto = dinero(orden.amount_total)
        datos = {
            'estado': 'listo',
            'enlace': enlace,
            'cotizacion': orden.name,
            'total': round(orden.amount_total, 2),
            'total_texto': total_texto,
            'envio_incluido': con_envio,
            'frase_para_el_cliente': (f'El total de su pedido ({orden.name}) es {total_texto}. Para pagar con Yappy, '
                                      f'abra este enlace: {enlace}, ponga exactamente {total_texto} y, al terminar, '
                                      'envíenos por aquí la captura del comprobante.'),
            'instruccion': INSTRUCCION_PAGO + ' Puedes acortar la frase, sin cambiar el total ni el enlace. No '
                           'ofrezcas otras formas de pago.' + NUNCA_CONFIRMES,
        }
        if not con_envio:
            datos['instruccion'] += (' Ojo: este total no lleva el envío. Si es a domicilio y todavía no le sumaste el '
                                     'envío, primero confirma su ubicación y súmalo (cotizar_envio y agregar_envio) y '
                                     'vuelve a llamar a enlace_de_pago.')
        conv._aviso(self.env._('💳 El asistente le dio el enlace de pago de Yappy por %(total)s (cotización %(n)s). '
                               'Falta la captura del comprobante.', total=total_texto, n=orden.name))
        # UN recordatorio con este mismo total y este mismo enlace, si no manda el comprobante (recordatorio_pago.py).
        conv._recordatorio_pago_programar(orden, total_texto, enlace)
        return datos

    @api.model
    def _j_pago_cotizacion_elegida(self, abiertas, cotizacion):
        """``(orden, None)`` con la cotización que va a pagar o ``(vacía, respuesta)`` si hay varias y no dijo cuál."""
        numero = ' '.join(str(cotizacion or '').split()).upper()
        if not numero and len(abiertas) == 1:
            return abiertas, None
        orden = abiertas.filtered(lambda o: (o.name or '').upper() == numero) if numero else abiertas.browse()
        if orden:
            return orden, None
        cuales = self._j_cotizaciones_para_preguntar(abiertas[:MAX_COTIZACIONES])
        if numero:
            mensaje = (f'«{numero[:20]}» no es una de sus cotizaciones abiertas: no des ningún enlace ni total. '
                       'Pregúntale cuál va a pagar (con su número y su total, de «cotizaciones») y vuelve a llamar.')
            return abiertas.browse(), {'estado': 'cotizacion_no_encontrada', 'cotizaciones': cuales,
                                       'instruccion': mensaje}
        return abiertas.browse(), {
            'estado': 'cual_cotizacion', 'cotizaciones': cuales,
            'instruccion': 'Tiene más de una cotización abierta: no des ningún enlace ni total todavía. Pregúntale '
                           'cuál va a pagar (con su número y su total, de «cotizaciones») y vuelve a llamar a '
                           'enlace_de_pago con cotizacion=<el número que elija>.',
        }

    # ------------------------------------------------------------------
    # Brian y MCP (solo Gerencia)
    # ------------------------------------------------------------------

    @herramienta(
        nombre='ver_enlace_de_pago',
        descripcion='El enlace de pago de Yappy que el asistente les da a las clientas para pagar y su recordatorio de '
                    'pago (encendido y a cuántos minutos), de Ajustes de Juan.',
        nivel='lectura', categoria='ventas', grupos=GERENCIA,
        ejemplos=['¿qué enlace de pago está dando el bot?', '¿el bot les recuerda el pago a las clientas?'],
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
            'recordatorio': self._pago_recordatorio(ajustes),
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
