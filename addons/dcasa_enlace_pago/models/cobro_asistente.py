"""El enlace propio en lo que el asistente le escribe solo a la clienta: el recordatorio de pago y el último aviso antes
de cancelar la cotización (decisión del dueño, 2026-12-24: «el recordatorio de pago también usa ese»). Si el enlace ya
venció, sale el mismo con sus horas completas otra vez."""
from odoo import models

# Cómo se reconoce el enlace de una cotización (el fijo de Yappy es de otro sitio).
RUTA_DEL_PEDIDO = '/my/orders/'


class SaleOrderCobroAsistente(models.Model):
    _inherit = 'sale.order'

    def _dcasa_cobrable_en_linea(self):
        """¿Se le puede cobrar ESTA cotización con su enlace? (sin contar lo vencido: el enlace la extiende)"""
        self.ensure_one()
        Reglas = self.env['dcasa.enlace.pago']
        return Reglas._asistente_en_linea(self) and not self._dcasa_cobro_en_marcha() \
            and not Reglas._agotados_que_frenan(self)

    def _dcasa_se_puede_cobrar(self, ajustes):
        if self.env['dcasa.enlace.pago']._asistente_en_linea(self):
            return self._dcasa_cobrable_en_linea()
        return super()._dcasa_se_puede_cobrar(ajustes)

    def _dcasa_enlace_para_el_aviso(self, ajustes):
        Reglas = self.env['dcasa.enlace.pago']
        if Reglas._asistente_en_linea(self):
            return Reglas._enlace_del_asistente(self)
        return super()._dcasa_enlace_para_el_aviso(ajustes)

    def _dcasa_como_pagar(self, total, enlace):
        if RUTA_DEL_PEDIDO not in (enlace or ''):
            return super()._dcasa_como_pagar(total, enlace)
        horas = self.env['dcasa.juan.ajustes'].obtener().enlace_linea_horas
        return self.env._(
            'el total es %(total)s y lo puede pagar en línea%(como)s en este enlace: %(enlace)s El enlace ya lleva el '
            'monto exacto y vale por %(horas)s.', total=total, enlace=enlace,
            como=self.env['dcasa.enlace.pago']._como_paga(self),
            horas=self.env._('1 hora') if horas == 1 else self.env._('%s horas', horas))


class DcasaConversacionCobroAsistente(models.Model):
    _inherit = 'dcasa.conversacion'

    def _pago_enlace_no_sirve(self, ajustes):
        conv = self.sudo()
        if RUTA_DEL_PEDIDO not in (conv.pago_enlace_url or ''):
            return super()._pago_enlace_no_sirve(ajustes)
        return not conv.pago_enlace_orden_id._dcasa_cobrable_en_linea()

    def _recordatorio_pago_texto(self):
        conv = self.sudo()
        if RUTA_DEL_PEDIDO in (conv.pago_enlace_url or ''):
            conv.pago_enlace_url = self.env['dcasa.enlace.pago']._enlace_del_asistente(conv.pago_enlace_orden_id)
        return super()._recordatorio_pago_texto()
