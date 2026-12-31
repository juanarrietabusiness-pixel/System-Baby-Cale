"""«Enlace de pago» en la Zona de Ataque: el mismo de Conversaciones, por la MISMA ruta de envío (su confirmación si la
atiende otra vendedora, su «ya se le mandó»). Sin chat, solo se copia."""
from odoo import api, models
from odoo.exceptions import UserError


class ConversacionEnlaceUnico(models.Model):
    _inherit = 'dcasa.conversacion'

    @api.private
    @api.model
    def _orden_del_enlace_como_dict(self, orden):
        Reglas = self.env['dcasa.enlace.pago']
        unico = Reglas._un_solo_enlace(orden)
        return {**super()._orden_del_enlace_como_dict(orden), 'unico': unico,
                'completa': Reglas._lo_que_va_a_completar(orden) if unico else ''}


class ZaCasoEnlaceDePago(models.Model):
    _inherit = 'dcasa.za.caso'

    @api.model
    def panel(self):
        return {**super().panel(), 'enlace_pago': bool(
            self.env['dcasa.juan.ajustes'].obtener().enlace_linea_activo
            and self.env['dcasa.enlace.pago']._hay_como_cobrar())}

    @api.model
    def enlace_para_pagar(self, caso_id, enviar=False, tomar_de=None):
        """Saca el enlace de la cotización de este caso y, con ``enviar``, se lo manda por su chat. Devuelve lo mismo
        que ``dcasa.conversacion.enlace_de_pago``, más ``avisos``."""
        caso = self._pedir(caso_id)
        Conversacion = self.env['dcasa.conversacion']
        orden = self.env['sale.order'].browse(caso.orden_id.id)
        if not orden:
            raise UserError(self.env._('Esta clienta no tiene una cotización por pagar.'))
        if caso.conversacion_id:
            respuesta = Conversacion.enlace_de_pago(caso.conversacion_id.id, orden.id, enviar=enviar is True,
                                                    tomar_de=tomar_de)
        elif enviar:
            raise UserError(self.env._('Esta clienta no tiene un chat: copie el enlace y mándeselo usted.'))
        else:
            Conversacion._exigir_enlace_encendido()
            orden.check_access('read')
            modo, enlace, texto = self.env['dcasa.enlace.pago']._enlace_y_texto(orden)
            orden.sudo().message_post(body=self.env._('%s sacó el enlace de pago.', self.env.user.name),
                                      subtype_xmlid='mail.mt_note')
            respuesta = {'modo': modo, 'enlace': enlace, 'texto': texto, 'orden': orden.name, 'enviado': False,
                         'ya_estaba': False}
        return {**respuesta, 'avisos': self.env['dcasa.enlace.pago']._avisos(orden)}
