"""El enlace único en las reglas del enlace de pago: con el interruptor encendido, una COTIZACIÓN da la página donde la
clienta completa lo que falta, confirma su dirección y paga (``/mi-compra/…``). Todos los que piden el enlace (el
asistente, Conversaciones, la Zona, Brian, los recordatorios) pasan por aquí, así que todos dan el mismo. Una venta ya
confirmada sigue con la página del pedido, y sin pasarela, con el enlace fijo de Yappy."""
from odoo import api, models
from odoo.addons.dcasa_enlace_pago.models.sale_order import COTIZACION, dia_y_hora
from odoo.addons.dcasa_envios.motor.texto import dinero

from .compra_enlace import PAGINA_DEL_PEDIDO, RUTA
from .sale_order import DOMICILIO


class DcasaEnlacePagoCompra(models.AbstractModel):
    _inherit = 'dcasa.enlace.pago'

    @api.private
    @api.model
    def _un_solo_enlace(self, orden):
        """¿A esta venta se le da el enlace único? No a la que ya empezó a pagar con el enlace de antes: con el pago a
        medio abrir la página no la dejaría poner su casa. Termina con el suyo; si lo deja, en 2 horas sale el único."""
        orden = orden.sudo()
        if not orden.dcasa_compra_enlace and orden._dcasa_compra_pago_a_medias():
            return False
        return bool(orden.state in COTIZACION and orden.partner_id and not orden.partner_id.is_public
                    and self.env['dcasa.juan.ajustes'].obtener().un_solo_enlace)

    @api.private
    @api.model
    def _pagos_que_lo_frenan(self, orden):
        """Con el enlace único, una orden de Yappy que se cerró sin aprobarse no frena: puede pagar otra vez."""
        pagos = super()._pagos_que_lo_frenan(orden)
        return pagos.filtered(lambda t: not t._dcasa_compra_se_quedo()) if orden._dcasa_compra_unica() else pagos

    @api.private
    @api.model
    def _lugar_que_lo_frena(self, orden):
        """El enlace único sí sale: su página no deja pagar hacia un lugar vetado y ahí mismo ella pone otra dirección.
        Con el enlace fijo de Yappy no hay página que lo frene: ese sigue sin salir."""
        if self._un_solo_enlace(orden) and self._formas_de_pago(orden):
            return ''
        return super()._lugar_que_lo_frena(orden)

    @api.private
    @api.model
    def _url(self, orden):
        if self.env.context.get(PAGINA_DEL_PEDIDO) or not self._un_solo_enlace(orden):
            return super()._url(orden)
        self._exigir_enlace(orden)
        orden = orden.sudo()
        orden._dcasa_marcar_enlace()
        self._se_paga_completa(orden)
        return self.env['dcasa.compra.enlace']._para(orden)._url()

    @api.private
    @api.model
    def _lo_que_va_a_completar(self, orden):
        """«su nombre y apellido, su correo y su casa en el mapa», o ``''`` si no le falta nada."""
        nombres = {
            'nombre': self.env._('su nombre y apellido'), 'cedula': self.env._('su cédula, pasaporte o RUC'),
            'correo': self.env._('su correo'), 'entrega': self.env._('cómo se lo entregamos'),
            'casa': self.env._('su casa en el mapa')}
        partes = [nombres[codigo] for codigo in orden.sudo()._dcasa_compra_faltan() if codigo in nombres]
        return self.env._(' y ').join(p for p in (', '.join(partes[:-1]), partes[-1]) if p) if partes else ''

    @api.private
    @api.model
    def _envio_se_ajusta(self, orden):
        """¿El envío de esta cotización puede cambiar cuando la clienta diga en la página a dónde va? Solo el que
        lleva el motorizado y sale de la tabla: no el de una agencia (es fijo), ni el que puso una persona, ni el de
        la casa que ya confirmó, ni con un pago en curso."""
        orden = orden.sudo()
        return bool(orden._dcasa_compra_como() == DOMICILIO and not orden._dcasa_ubic_no_recalcular()
                    and not orden._dcasa_compra_sin_costo()
                    and not (orden._dcasa_compra_confirmada()
                             and orden._dcasa_compra_destino()._dcasa_ubic_confiable()))

    @api.private
    @api.model
    def _avisos_de_sus_datos(self, orden):
        """Los datos que faltan los pide la página: aquí solo lo que de verdad no la dejaría pagar."""
        if not self._un_solo_enlace(orden) or self._como_cobra(orden) != 'en_linea':
            return super()._avisos_de_sus_datos(orden)
        avisos, vetado = [], orden.sudo()._dcasa_lugar_vetado()
        if vetado:
            avisos.append(self.env._('Por ahora no enviamos a %s: la página no la deja pagar hasta que ponga otra '
                                     'dirección.', vetado))
        if orden.sudo()._dcasa_compra_sin_costo():
            avisos.append(self.env._('Su casa no tiene tarifa de envío: póngale el envío a la cotización para que '
                                     'pueda pagar.'))
        return avisos

    @api.private
    @api.model
    def _falta_correo_para_tarjeta(self, orden):
        """El correo lo pide la página antes de pagar."""
        return not self._un_solo_enlace(orden) and super()._falta_correo_para_tarjeta(orden)

    @api.private
    @api.model
    def _texto(self, orden, enlace):
        if RUTA not in (enlace or ''):
            return super()._texto(orden, enlace)
        orden = orden.sudo()
        return self.env._(
            'Aquí confirma su dirección y paga su pedido %(pedido)s, sin crear cuenta:\n%(enlace)s\n\nEl total es '
            '%(total)s%(envio)s. %(completa)sEl enlace vale hasta %(vence)s.', pedido=orden.name, enlace=enlace,
            total=dinero(orden.amount_total),
            envio=self.env._(' (con el envío)') if orden._dcasa_envio_lineas() else '',
            completa=self.env._('Si nos falta algún dato, lo llena una sola vez. ')
            if self._lo_que_va_a_completar(orden) else '',
            vence=dia_y_hora(orden.dcasa_enlace_vence))
