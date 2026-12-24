"""«Pagos por validar» en el Inicio (idea de D'CASA, pedida por el dueño el 2026-12-23): los comprobantes que esperan,
con la imagen, el monto y dos respuestas, sin entrar a la conversación. Lo pinta ``dcasa_interfaz``.

No hay una segunda forma de validar: «Sí entró» es «✅ Pago correcto» y «No entró» es «❌ No llegó» del aviso de la
conversación (``pago_validacion.py``), con sus mismas reglas y permisos. La vista de columnas tampoco agrega nada que
escriba: soltar una tarjeta en «Validados» es «Sí entró» y en «Rechazados», «No entró». Lo ya resuelto no se mueve: no
existe una reversa del pago.

Lo que la pantalla no puede resolver con un toque (el comprobante sin cotización, o de una que se canceló) sale con su
motivo y el botón para abrir la conversación."""
from datetime import datetime, time

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from . import horario as H
from .mensaje import adjunto_como_dict
from .pago_validacion import puede_validar

MAX_EN_INICIO = 20
MAX_RESUELTOS = 12
MINUTOS_LARGOS = 60


def espera_en_palabras(minutos):
    """«Espera hace 25 min», «Espera hace 3 h» o «Espera hace 2 días»."""
    minutos = max(int(minutos), 0)
    if minutos < 1:
        return 'Acaba de llegar'
    if minutos < 60:
        return f'Espera hace {minutos} min'
    if minutos < 48 * 60:
        return f'Espera hace {minutos // 60} h'
    return f'Espera hace {minutos // (24 * 60)} días'


class DcasaPagoValidacionInicio(models.Model):
    _inherit = 'dcasa.pago.validacion'

    @api.model
    def _para_inicio(self):
        """Lo que pinta la tarjeta, o ``None`` si quien mira no valida pagos (o es un agente de IA)."""
        if not self._valida_en_inicio():
            return None
        dominio = [('estado', '=', 'pendiente')]
        ahora = fields.Datetime.now()
        filas = []
        for validacion in self.sudo().search(dominio, order='id', limit=MAX_EN_INICIO):
            minutos = (ahora - validacion.create_date).total_seconds() / 60
            freno = validacion._freno_en_inicio()
            imagen = validacion._imagen_del_comprobante()
            filas.append({
                'id': validacion.id, 'cliente': validacion._cliente_en_inicio(),
                'orden': validacion.orden_id.name or '',
                'monto': validacion._total_a_facturar()[0] if validacion.orden_id else 0.0,
                'comprobantes': validacion.comprobantes, 'espera': espera_en_palabras(minutos),
                'espera_larga': minutos >= MINUTOS_LARGOS, 'imagen': imagen, 'freno': freno,
                'arrastra': not freno})
        return {'cantidad': self.sudo().search_count(dominio), 'filas': filas,
                'validados': self._resueltos_de_hoy('pagado'), 'rechazados': self._resueltos_de_hoy('no_llego')}

    @api.model
    def _valida_en_inicio(self):
        usuario = self.env.user
        return puede_validar(usuario) and not usuario._brian_es_agente()

    def _cliente_en_inicio(self):
        self.ensure_one()
        return self.partner_id.display_name or self.orden_id.partner_id.display_name \
            or self.conversacion_id.display_name or self.env._('Clienta sin nombre')

    def _freno_en_inicio(self):
        """Por qué no se resuelve con un toque desde el Inicio (``''``: sí se puede)."""
        self.ensure_one()
        if not self.orden_id:
            return self.env._('no se sabe de qué cotización es. Ábrala en la conversación.')
        if self.orden_id.state == 'cancel':
            return self.env._('la cotización %s se canceló. Revíselo en la conversación.', self.orden_id.name)
        return ''

    def _imagen_del_comprobante(self):
        """La miniatura del último comprobante que mandó, o ``''`` (un PDF, o ya no está)."""
        self.ensure_one()
        for mensaje in self.mensaje_ids.sorted('id', reverse=True):
            for adjunto in mensaje.adjunto_ids:
                miniatura = adjunto_como_dict(adjunto)['miniatura']
                if miniatura:
                    return miniatura
        return ''

    @api.model
    def _resueltos_de_hoy(self, estado):
        """Las columnas «Validados» y «Rechazados»: lo resuelto hoy (día de Panamá), lo último primero. Solo para
        mirar, sin imagen."""
        horario = self.env['dcasa.juan.ajustes'].obtener().horario()
        hoy = H.a_local(fields.Datetime.now(), horario)
        desde = H.a_utc(datetime.combine(hoy.date(), time.min, tzinfo=hoy.tzinfo))
        dominio = [('estado', '=', estado), ('resuelta_el', '>=', desde)]
        filas = []
        for validacion in self.sudo().search(dominio, order='resuelta_el desc, id desc', limit=MAX_RESUELTOS):
            cuando = H.a_local(validacion.resuelta_el, horario)
            monto = validacion.factura_id.amount_total if validacion.factura_id else (
                validacion._total_a_facturar()[0] if validacion.orden_id else 0.0)
            filas.append({
                'id': validacion.id, 'cliente': validacion._cliente_en_inicio(),
                'orden': validacion.orden_id.name or '', 'monto': monto, 'quien': validacion.resuelta_por.name or '',
                'hora': f"{cuando.hour % 12 or 12}:{cuando.minute:02d} {'a. m.' if cuando.hour < 12 else 'p. m.'}"})
        return {'cantidad': self.sudo().search_count(dominio), 'filas': filas}

    @api.model
    def _del_inicio(self, validacion_id):
        if not self._valida_en_inicio():
            raise AccessError(self.env._('Validar un pago es facturar y cobrar: lo hace Caja o Gerencia.'))
        if not isinstance(validacion_id, int) or isinstance(validacion_id, bool):
            raise UserError(self.env._('Ese comprobante ya no existe.'))
        validacion = self.sudo().browse(validacion_id).exists()
        if not validacion:
            raise UserError(self.env._('Ese comprobante ya no existe.'))
        return validacion.with_env(self.env)

    # ------------------------------------------------------------------
    # Lo que llama la pantalla
    # ------------------------------------------------------------------

    @api.model
    def inicio_pagos(self):
        """La tarjeta otra vez (cada minuto y después de contestar una)."""
        return self._para_inicio()

    @api.model
    def inicio_si_entro(self, validacion_id, monto):
        """«Sí entró»: lo mismo que «✅ Pago correcto», si el total sigue siendo el que la persona vio."""
        validacion = self._del_inicio(validacion_id)
        if not isinstance(monto, (int, float)) or isinstance(monto, bool):
            raise UserError(self.env._('Falta el monto.'))
        validacion._bloquear()
        sudo = validacion.sudo()
        if sudo.estado == 'pendiente':
            freno = sudo._freno_en_inicio()
            if freno:
                raise UserError(self.env._('No se registró nada: %s', freno))
            total, _envio = sudo._total_a_facturar()
            if sudo.orden_id.currency_id.compare_amounts(total, monto):
                raise UserError(self.env._(
                    'El total de %(n)s cambió: ahora son %(total)s. No se registró nada: revise el comprobante y '
                    'conteste otra vez.', n=sudo.orden_id.name, total=f'${total:,.2f}'))
        return self._respuesta_del_inicio(validacion._resolver('pagado', 'inicio'))

    @api.model
    def inicio_no_entro(self, validacion_id):
        """«No entró»: lo mismo que «❌ No llegó» (a la clienta se le pide revisarlo)."""
        return self._respuesta_del_inicio(self._del_inicio(validacion_id)._resolver('no_llego', 'inicio'))

    @api.model
    def inicio_abrir(self, validacion_id):
        """La conversación de ese comprobante o, si no tiene, su venta."""
        validacion = self._del_inicio(validacion_id).sudo()
        if validacion.conversacion_id:
            return validacion.conversacion_id.with_env(self.env)._accion_abrir_en_panel()
        if not validacion.orden_id:
            raise UserError(self.env._('Ese comprobante no tiene conversación ni venta.'))
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': validacion.orden_id.id,
                'views': [(False, 'form')], 'target': 'current'}

    @api.model
    def _respuesta_del_inicio(self, resultado):
        return {'texto': resultado['texto'], 'repetido': bool(resultado.get('repetido')),
                'datos': self._para_inicio()}


class DcasaTableroPagos(models.AbstractModel):
    _inherit = 'dcasa.tablero'

    def _pagos_por_validar(self):
        return self.env['dcasa.pago.validacion']._para_inicio()
