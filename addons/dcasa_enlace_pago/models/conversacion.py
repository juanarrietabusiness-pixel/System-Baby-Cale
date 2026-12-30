"""«Enlace de pago» en la caja de respuesta de Conversaciones (de D'CASA, 2026-12-21; aquí desde el 2026-12-23).

El servidor manda: con el interruptor apagado la llamada se rechaza, la venta tiene que ser de la clienta del chat y
quien llama tiene que poder verla, y la clienta que atiende otra vendedora activa no se toca sin confirmarlo. Mandarlo
sale por la MISMA ruta que una respuesta de la pantalla."""
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.dcasa_conversaciones.models.conversacion_panel import _entero
from odoo.exceptions import AccessError, UserError

# Dos toques seguidos de «Mandárselo» no lo mandan dos veces.
REPETIDO_SI_SALIO_HACE = timedelta(minutes=10)


class DcasaConversacionEnlacePago(models.Model):
    _inherit = 'dcasa.conversacion'

    @api.model
    def iniciar_panel(self):
        datos = super().iniciar_panel()
        encendido = bool(self.env['dcasa.juan.ajustes'].obtener().enlace_linea_activo
                         and self.env['dcasa.enlace.pago']._hay_como_cobrar())
        datos['bot'] = {**datos['bot'], 'enlace_pago': encendido}
        return datos

    @api.private
    @api.model
    def _exigir_enlace_encendido(self):
        if not self.env['dcasa.juan.ajustes'].obtener().enlace_linea_activo:
            raise AccessError(self.env._('El enlace de pago desde Conversaciones está apagado. Lo enciende Gerencia en '
                                         'Ajustes de Juan.'))

    @api.private
    @api.model
    def _para_enlace_de_pago(self, conversacion_id, escritura=False):
        self._exigir_enlace_encendido()
        return self._para_panel(conversacion_id, escritura=escritura)

    @api.private
    @api.model
    def _orden_del_enlace_como_dict(self, orden):
        Reglas = self.env['dcasa.enlace.pago']
        return {'id': orden.id, 'nombre': orden.name, 'modo': Reglas._como_cobra(orden),
                'total': round(orden.amount_total, 2),
                'estado': self.env._('Confirmada') if orden.state == 'sale' else self.env._('Cotización'),
                'avisos': Reglas._avisos(orden)}

    @api.model
    def ordenes_para_enlace(self, conversacion_id):
        """``{cliente, ordenes: [{id, nombre, total, estado, modo, avisos}]}``: las ventas sin pagar de esa clienta."""
        conv = self._para_enlace_de_pago(conversacion_id)
        ordenes = self.env['dcasa.enlace.pago']._ordenes(conv.partner_id)
        return {'cliente': bool(conv.partner_id),
                'ordenes': [self._orden_del_enlace_como_dict(orden) for orden in ordenes]}

    @api.model
    def enlace_de_pago(self, conversacion_id, orden_id, enviar=False, tomar_de=None):
        """Saca el enlace de esa venta y, con ``enviar``, se lo manda a la clienta por el chat. Devuelve
        ``{modo, enlace, texto, orden, enviado, ya_estaba}`` y, si salió, ``mensaje`` y ``conversacion``."""
        conv = self._para_enlace_de_pago(conversacion_id, escritura=True)
        conv._exigir_confirmacion_para_tomar(self.env.user, tomar_de)
        orden = self.env['sale.order'].browse(_entero(orden_id, 'orden_id', minimo=1)).exists()
        cliente = conv.partner_id.sudo().commercial_partner_id
        if not orden or not cliente or orden.sudo().partner_id._dcasa_titular() != cliente:
            raise UserError(self.env._('Esa venta no es de la clienta de esta conversación.'))
        try:
            orden.check_access('read')
        except AccessError:
            raise AccessError(self.env._('Esa venta es de otra vendedora: no le puede sacar el enlace.')) from None
        modo, enlace, texto = self.env['dcasa.enlace.pago']._enlace_y_texto(orden)
        respuesta = {'modo': modo, 'enlace': enlace, 'texto': texto, 'orden': orden.name,
                     'enviado': False, 'ya_estaba': False}
        if not enviar:
            orden.sudo().message_post(body=self.env._('%s sacó el enlace de pago.', self.env.user.name),
                                      subtype_xmlid='mail.mt_note')
            return respuesta
        if self.env['dcasa.mensaje'].sudo().search_count([
                ('conversacion_id', '=', conv.id), ('direccion', '=', 'saliente'), ('texto', '=', texto),
                ('create_date', '>=', fields.Datetime.now() - REPETIDO_SI_SALIO_HACE)], limit=1):
            return {**respuesta, 'ya_estaba': True}
        resultado = self.enviar_respuesta(conv.id, texto, tomar_de=tomar_de)
        if orden.state == 'draft':
            orden.sudo().action_quotation_sent()
        orden.sudo().message_post(body=self.env._('%(quien)s mandó el enlace de pago por el chat.',
                                                  quien=self.env.user.name), subtype_xmlid='mail.mt_note')
        return {**respuesta, **resultado}
