"""Los mensajes que el asistente le manda SOLO a la clienta (sin que una persona toque nada) y sus casillas en Ajustes
de Juan (docs/PLAN_INTERRUPTORES.md).

El dueño, 2026-12-11: al darle «Pago correcto» a una venta a domicilio, Caleb le mandó solo a la clienta el enlace del
mapa aunque la vendedora ya sabía dónde era: «No queremos que se mande solo». Y el 2026-12-14: las casillas «por
defecto deben estar activadas» (lo de hoy sigue igual hasta que Gerencia apague una).

* ``comprobante_automatico`` («Mandar solo el comprobante de pago por WhatsApp», encendida de fábrica): apagada, el
  mantenimiento de cada 5 minutos no manda el comprobante de las facturas pagadas sin «Pago correcto»
  (``comprobante_whatsapp.py``). «Pago correcto» y ``enviar_factura_al_cliente`` lo siguen mandando: los dispara una
  persona. Al volver a encenderla, el mantenimiento cuenta desde ese momento (``CLAVE_DESDE``): las facturas pagadas
  mientras estuvo apagada no salen de golpe.
* El del mapa al confirmar la venta vive en ``dcasa_ubicacion`` (``ubicacion_automatica``), que suma su casilla a
  ``_mensajes_automaticos``. También salen solos el recordatorio de pago y «Volver a pedir», con sus propias casillas.

Brian y el MCP (solo Gerencia, como ``cambiar_recordatorio_de_pago``): ``ver_mensajes_automaticos`` dice cuáles hay y
si están encendidos; ``cambiar_mensajes_automaticos`` prende o apaga uno. Cada cambio queda en el historial de Ajustes
de Juan y en la auditoría de Brian. Una base que ya existía recibe las casillas encendidas: Odoo llena la columna nueva
con el valor de fábrica (``_init_column``).
"""
from odoo import fields, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta

from .comprobante_whatsapp import CLAVE_DESDE
from .herramientas_juan_pago import GERENCIA

# Los que se apagan con cambiar_mensajes_automaticos. «mapa» lo suma dcasa_ubicacion (sin ese módulo, no existe).
MENSAJES = ['mapa', 'comprobante', 'recordatorio_pago', 'recompra']
OTROS = ('También salen solos los seguimientos a quien no volvió a escribir (Ajustes de Juan › Seguimiento) y el '
         'último aviso antes de cancelar una cotización del asistente: siguen sus propios ajustes. Lo que dispara una '
         'persona («Pago correcto», «Pedir ubicación», «Sale hoy» o Brian) no se apaga aquí.')


class JuanAjustesMensajesAutomaticos(models.Model):
    _inherit = 'dcasa.juan.ajustes'

    comprobante_automatico = fields.Boolean(
        'Mandar solo el comprobante de pago por WhatsApp', default=True, tracking=True,
        help='Si una factura de hoy o de ayer queda pagada sin «Pago correcto» (cobrada a mano, por Brian o desde '
             'Contabilidad), el asistente le manda a la clienta el PDF de su comprobante por su chat, unos minutos '
             'después del pago. Apagado: no sale solo; «Pago correcto» y Brian lo siguen mandando. Al volver a '
             'encenderlo, solo sale el de las facturas que se hagan desde ese momento.')

    def write(self, vals):
        encender = bool(vals.get('comprobante_automatico')) and any(not a.comprobante_automatico for a in self)
        resultado = super().write(vals)
        if encender:
            # Lo pagado mientras estuvo apagado no sale de golpe: el mantenimiento cuenta desde ahora. Con sudo, después
            # del write, que ya exigió poder editar los ajustes (Gerencia).
            self.env['ir.config_parameter'].sudo().set_param(
                CLAVE_DESDE, fields.Datetime.to_string(fields.Datetime.now()))
        return resultado

    def _mensajes_automaticos(self):
        """Los mensajes que salen solos, en orden: ``clave`` (la de ``cambiar_mensajes_automaticos``), ``campo`` (su
        casilla), ``nombre``, ``cuando`` sale y qué pasa ``apagado``. Otro módulo suma los suyos
        (``dcasa_ubicacion``: el del mapa al confirmar)."""
        self.ensure_one()
        return [
            {'clave': 'comprobante', 'campo': 'comprobante_automatico', 'nombre': 'Comprobante de pago por WhatsApp',
             'cuando': 'Cuando una factura de hoy o de ayer queda pagada sin «Pago correcto» (cobrada a mano), le '
                       'manda el PDF de su comprobante por su chat, unos minutos después del pago. Una vez por '
                       'factura.',
             'apagado': 'No sale solo: «Pago correcto» y enviar_factura_al_cliente lo siguen mandando. Al volver a '
                        'encenderlo, solo sale el de las facturas que se hagan desde ese momento.'},
            {'clave': 'recordatorio_pago', 'campo': 'recordatorio_pago_activo', 'nombre': 'Recordatorio de pago',
             'cuando': f'Si recibió el enlace de pago y no mandó el comprobante, le recuerda el pago UNA vez a los '
                       f'{self.recordatorio_pago_minutos} minutos, con el mismo total y el mismo enlace.',
             'apagado': 'No se lo recuerda. Los minutos se cambian con cambiar_recordatorio_de_pago.'},
            {'clave': 'recompra', 'campo': 'recompra_activa', 'nombre': 'Volver a pedir',
             'cuando': f'A los {self.recompra_dias} días del pago le ofrece prepararle el mismo pedido: un mensaje por '
                       'compra, por WhatsApp (QR) y en horario laboral.',
             'apagado': 'No le escribe. Los días se cambian con cambiar_recompra.'},
        ]


class BrianHerramientasMensajesAutomaticos(models.AbstractModel):
    _inherit = 'brian.herramientas'

    def _mensajes_automaticos_estado(self):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        datos = {
            'mensajes': [{
                'mensaje': m['clave'],
                'nombre': m['nombre'],
                'casilla': ajustes._fields[m['campo']]._description_string(self.env),
                'encendido': bool(ajustes[m['campo']]),
                'cuando_sale': m['cuando'],
                'si_esta_apagado': m['apagado'],
            } for m in ajustes._mensajes_automaticos()],
            'otros': OTROS,
            'como_cambiarlo': 'Con cambiar_mensajes_automaticos o en Ajustes de Juan (solo Gerencia; queda en el '
                              'historial).',
        }
        menu = self.env.ref('dcasa_conversaciones.menu_dcasa_juan_ajustes', raise_if_not_found=False)
        destino = self._b_destino_de_menu(menu, 'Ajustes de Juan') if menu and self._b_menu_visible(menu) else None
        if destino:
            datos['abrir'] = destino
        return datos

    @herramienta(
        nombre='ver_mensajes_automaticos',
        descripcion='Qué mensajes le manda solo el asistente a la clienta, sin que nadie toque nada (su ubicación al '
                    'confirmar la venta, el comprobante de pago, el recordatorio de pago, volver a pedir), si están '
                    'encendidos y qué pasa si se apagan.',
        nivel='lectura', categoria='ventas', grupos=GERENCIA,
        ejemplos=['¿qué mensajes le manda solo el bot a las clientas?',
                  '¿está encendido el mensaje del mapa al confirmar?'],
    )
    def _h_ver_mensajes_automaticos(self):
        return self._mensajes_automaticos_estado()

    @herramienta(
        nombre='cambiar_mensajes_automaticos',
        descripcion='Enciende o apaga un mensaje que el asistente le manda solo a la clienta: mapa (su ubicación al '
                    'confirmar la venta), comprobante (el PDF al quedar pagada), recordatorio_pago o recompra. Queda '
                    'en el historial de Ajustes de Juan.',
        parametros={
            'mensaje': {'type': 'string', 'enum': MENSAJES,
                        'description': 'Cuál: mapa, comprobante, recordatorio_pago o recompra (volver a pedir).'},
            'activo': {'type': 'boolean', 'description': 'true para encenderlo, false para apagarlo.'},
        },
        requeridos=['mensaje', 'activo'],
        nivel='construccion', categoria='ventas', grupos=GERENCIA,
        ejemplos=['que el bot no mande solo el mensaje del mapa → cambiar_mensajes_automaticos(mensaje="mapa", '
                  'activo=false)',
                  'que vuelva a mandar solo el comprobante → cambiar_mensajes_automaticos(mensaje="comprobante", '
                  'activo=true)'],
    )
    def _h_cambiar_mensajes_automaticos(self, mensaje=None, activo=None):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        mensajes = {m['clave']: m for m in ajustes._mensajes_automaticos()}
        clave = mensaje.strip().lower() if isinstance(mensaje, str) else ''
        if clave not in mensajes:
            raise BrianError(f'Dime cuál mensaje: {", ".join(mensajes)}.')
        if not isinstance(activo, bool):
            raise BrianError('«activo» es true (encenderlo) o false (apagarlo).')
        # Como quien pide (sin sudo): solo quien puede editar Ajustes de Juan.
        ajustes.with_env(self.env).check_access('write')
        elegido = mensajes[clave]
        estado = 'encendido' if activo else 'apagado'
        cambiado = bool(ajustes[elegido['campo']]) != activo
        if cambiado:
            ajustes.write({elegido['campo']: activo})
            que_pasa = elegido['cuando'] if activo else elegido['apagado']
            resultado = f'Listo: «{elegido["nombre"]}» quedó {estado}. {que_pasa}'
        else:
            resultado = f'«{elegido["nombre"]}» ya estaba {estado}: no cambié nada.'
        return {'cambiado': cambiado, 'resultado': resultado, **self._mensajes_automaticos_estado()}
