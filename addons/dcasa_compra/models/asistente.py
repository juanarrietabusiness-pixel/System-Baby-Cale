"""El asistente con el enlace único: ``enlace_de_pago`` y ``pagar_con_tarjeta`` ya no piden la casa antes, porque el
pin se pone dentro y sin pin la página no deja pagar (la regla del dueño, «sin eso no puede enviar link de pago», la
cumple el servidor). ``datos_de_transferencia`` SIGUE pidiéndola antes. El asistente recibe el enlace y la frase: ningún
dato de la clienta."""
from odoo import api, models
from odoo.addons.dcasa_conversaciones.models.herramientas_juan_envios import A_VENDEDORA
from odoo.addons.dcasa_envios.motor.texto import dinero

from .compra_enlace import AVISO_DEL_ENVIO, RUTA
from .sale_order import DOMICILIO

CON_EL_PIN_DENTRO = ('enlace_de_pago', 'pagar_con_tarjeta')


class SaleOrderCompraAsistente(models.Model):
    _inherit = 'sale.order'

    def _dcasa_falta_antes_de_cobrar(self, conv):
        Reglas = self.env['dcasa.enlace.pago']
        if Reglas._un_solo_enlace(self) and Reglas._asistente_en_linea(self):
            return False
        return super()._dcasa_falta_antes_de_cobrar(conv)

    def _dcasa_como_pagar(self, total, enlace):
        if RUTA not in (enlace or ''):
            return super()._dcasa_como_pagar(total, enlace)
        horas = self.env['dcasa.juan.ajustes'].obtener().enlace_linea_horas
        return self.env._(
            'el total es %(total)s. Aquí confirma su dirección y paga en línea%(como)s: %(enlace)s El enlace vale por '
            '%(horas)s.', total=total, enlace=enlace, como=self.env['dcasa.enlace.pago']._como_paga(self),
            horas=self.env._('1 hora') if horas == 1 else self.env._('%s horas', horas))


class DcasaConversacionCompra(models.Model):
    _inherit = 'dcasa.conversacion'

    def _pago_enlace_no_sirve(self, ajustes):
        """Tampoco se le recuerda pagar lo que ya pagó y está en revisión."""
        orden = self.sudo().pago_enlace_orden_id
        return bool(orden and orden._dcasa_compra_pago_en_revision()) or super()._pago_enlace_no_sirve(ajustes)

    def _intentar_recordatorio_pago(self, ahora, ajustes):
        """Con el enlace único el total que vale es el de hoy: la página lo enseña y por ese cobra. Si cambió desde que
        se le dio (marcó su casa y el envío se ajustó), el recordatorio sale igual, con el total nuevo (pedido del
        dueño, 2027-01-02). Con el enlace fijo de Yappy sigue sin salir: ahí ella escribiría un monto que ya no es."""
        conv = self.sudo()
        orden = conv.pago_enlace_orden_id
        if orden and RUTA in (conv.pago_enlace_url or '') and orden._dcasa_compra_unica():
            total = dinero(orden.amount_total)
            if total != conv.pago_enlace_total:
                conv.pago_enlace_total = total
        return super()._intentar_recordatorio_pago(ahora, ajustes)


class BrianHerramientasCompra(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _j_falta_confirmar(self, conv, orden, herramienta):
        orden = orden.sudo()
        if orden._dcasa_compra_unica() and orden._dcasa_compra_sin_costo():
            # Marcó en la página una casa sin tarifa: tampoco los datos bancarios, hasta que le pongan el envío.
            return self._j_envio_lo_pone_una_persona(orden)
        return super()._j_falta_confirmar(conv, orden, herramienta)

    @api.model
    def _j_falta_ubicacion(self, conv, orden, herramienta):
        orden, conv = orden.sudo(), conv.sudo()
        Reglas = self.env['dcasa.enlace.pago']
        if orden.dcasa_compra_enlace and orden._dcasa_compra_como() == DOMICILIO and orden._dcasa_compra_confirmada() \
                and orden._dcasa_compra_destino()._dcasa_ubic_confiable():
            # Ya dijo en la página a dónde va: nada de cambiarle la dirección ni de volver a preguntarle.
            return None
        if herramienta in CON_EL_PIN_DENTRO and Reglas._un_solo_enlace(orden) and Reglas._asistente_en_linea(orden):
            if conv.partner_id and orden._dcasa_ubic_la_lleva_el_motorizado():
                destino = conv._dcasa_ubic_destino()
                if self._j_ubicacion_lista(conv, destino, orden):
                    return self._j_envio_a_su_casa(conv, orden, destino, herramienta)
            return None
        return super()._j_falta_ubicacion(conv, orden, herramienta)

    @api.model
    def _j_pago_en_revision(self, orden):
        """Ya entró un pago suyo y lo mira una persona: no se le cobra otra vez, se la pasa. ``None`` si no."""
        aviso = orden.sudo()._dcasa_compra_pago_en_revision()
        if not aviso:
            return None
        return {'estado': 'pago_en_revision', 'cotizacion': orden.sudo().name, 'frase_para_el_cliente': aviso,
                'instruccion': 'Ya entró un pago de este pedido y lo revisa una persona: no des ningún enlace, dato de '
                               'cuenta ni total, y no le pidas pagar. ' + A_VENDEDORA}

    @api.model
    def _j_pago_cotizacion_elegida(self, abiertas, cotizacion, *args, **kwargs):
        orden, no = super()._j_pago_cotizacion_elegida(abiertas, cotizacion, *args, **kwargs)
        revision = None if no else self._j_pago_en_revision(orden)
        return (abiertas.browse(), revision) if revision else (orden, no)

    @api.model
    def _j_cobro(self, conv, orden):
        """También cuando el cobro sale solo, al marcar la casa."""
        revision = self._j_pago_en_revision(orden)
        return {'no': revision} if revision else super()._j_cobro(conv, orden)

    @api.model
    def _j_ya_pago(self, orden):
        """Si no aprobó Yappy a tiempo, el asistente le da su mismo enlace para pagar otra vez. El pedido sigue sin
        tocarse: el aviso del primer pago todavía puede llegar."""
        datos, orden = super()._j_ya_pago(orden), orden.sudo()
        Reglas = self.env['dcasa.enlace.pago']
        aviso = orden._dcasa_compra_aviso_de_reintento()
        if datos['estado'] != 'pago_en_proceso' or not aviso or not Reglas._asistente_en_linea(orden) \
                or Reglas._por_que_no(orden):
            return datos
        enlace = Reglas._url(orden)
        return {
            **datos, 'enlace': enlace, 'frase_para_el_cliente': f'{aviso} Es este mismo enlace: {enlace}',
            'instruccion': (f'El pago con Yappy del pedido {orden.name} no se confirmó a tiempo. Dale la frase tal '
                            'cual: puede pagar otra vez en ese enlace, por el mismo total. Si dice que ya le '
                            'descontaron, no le des el enlace ni le pidas pagar: lo revisa una persona. No cambies '
                            'el pedido ni armes otra cotización. ' + A_VENDEDORA)}

    @api.model
    def _j_cobro_en_linea(self, conv, orden):
        Reglas = self.env['dcasa.enlace.pago']
        if not Reglas._asistente_en_linea(orden) or not Reglas._un_solo_enlace(orden):
            return super()._j_cobro_en_linea(conv, orden)
        # Si el envío va a un lugar vetado, ``_j_asegurar_envio`` ya contestó ``no_enviamos`` antes de llegar aquí.
        cobro = super()._j_cobro_en_linea(conv, orden)
        enlace = cobro.get('enlace') or ''
        if RUTA not in enlace:
            return cobro
        horas = self.env['dcasa.juan.ajustes'].obtener().enlace_linea_horas
        una_vez = ' Si nos falta algún dato suyo, lo llena una sola vez.' \
            if Reglas._lo_que_va_a_completar(orden) else ''
        # El aviso va dentro de la frase (pedido del dueño, 2027-01-02) y solo si el envío de verdad puede cambiar.
        se_ajusta = Reglas._envio_se_ajusta(orden)
        aviso = f' {AVISO_DEL_ENVIO}' if se_ajusta else ''
        # Este es el total que se le dice: contra el envío de ahora compara la página si su casa lo cambia.
        orden.sudo()._dcasa_compra_decir_envio()
        return {
            **cobro,
            'frase': (f'El total de su pedido ({orden.name}) es {self._j_total_texto(orden)}, con el envío. Aquí '
                      f'confirma su dirección y paga en línea{Reglas._como_paga(orden)}: {enlace}{aviso}{una_vez} El '
                      f'enlace vale por {horas} {"hora" if horas == 1 else "horas"}.'),
            'instruccion': ('Dale la frase con el enlace tal cual: no lo cambies, no lo acortes y no escribas otro. En '
                            'ese mismo enlace ella marca su casa en el mapa, completa lo que falte y paga: no le pidas '
                            'tú su cédula ni su correo, ni le mandes además el enlace de ubicación. '
                            + ('La frase ya le avisa que el envío se ajusta con su ubicación: no lo repitas con tus '
                               'palabras. ' if se_ajusta else '')
                            + 'El sistema registra el pago solo: no le pidas escribir el monto ni mandar la captura. '
                            'Si dice que ya pagó, que el enlace venció o que no le abre, vuelve a llamar a '
                            'enlace_de_pago y sigue lo que diga. Solo si no puede pagar en línea o pide '
                            'transferencia, llama a datos_de_transferencia. Nunca digas que está pagado si la '
                            'herramienta no lo dice.'),
        }
