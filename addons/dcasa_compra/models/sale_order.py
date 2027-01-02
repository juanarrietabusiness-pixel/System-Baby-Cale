"""Lo que la venta sabe del enlace único: qué le falta para pagarse, si la dirección ya se confirmó y qué se avisa antes
de pagar. LA puerta vive aquí: la página de la compra, la del pedido (``/my/orders/<id>``) y el pago que nace preguntan
lo mismo (``_dcasa_compra_por_que_no_paga``). Solo decide si se abre un pago nuevo: uno que ya empezó no se toca."""
import hashlib
import json
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.dcasa_enlace_pago.models.sale_order import COTIZACION, en_panama
from odoo.addons.dcasa_envios.motor.texto import dinero
from odoo.addons.dcasa_socios.models import bien_escrito as B
from odoo.addons.dcasa_sofia.models import reglas as RS
from odoo.exceptions import UserError, ValidationError
from odoo.http import request

from . import identificacion as I

DOMICILIO, AGENCIA, RETIRO, SIN_ENTREGA = 'domicilio', 'agencia', 'retiro', 'nada'
# Lo de la entrega que se resuelve antes de aceptar un total nuevo.
ENTREGA_POR_DECIR = frozenset({'entrega', 'vetado', 'casa', 'envio', 'confirmar'})
# Yappy cierra su orden a los 5 minutos si la clienta no la aprueba, y no siempre avisa: la transacción se queda en
# «pendiente» para siempre. Los 2 de más son para lo aprobado en el último segundo, que avisa un poco después.
VIDA_DE_UNA_ORDEN_DE_YAPPY = timedelta(minutes=5 + 2)


def hora_de_corte(corte):
    """13.0 → «la 1:00 p. m.» · 14.5 → «las 2:30 p. m.»"""
    minutos = round((corte or 0) * 60)
    horas, minutos = divmod(minutos, 60)
    doce = horas % 12 or 12
    return f"{'la' if doce == 1 else 'las'} {doce}:{minutos:02d} {'a. m.' if horas < 12 else 'p. m.'}"


SABADO, DOMINGO = 5, 6
DIAS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre')


def hay_envios(dia, feriados):
    return dia.weekday() != DOMINGO and dia not in feriados


def siguiente_dia_de_envios(hoy, feriados):
    """El próximo día en que se entrega, sin contar hoy (a los 60 días deja de buscar)."""
    dia = hoy + timedelta(days=1)
    for _intento in range(60):
        if hay_envios(dia, feriados):
            break
        dia += timedelta(days=1)
    return dia


class SaleOrderCompra(models.Model):
    _inherit = 'sale.order'

    dcasa_compra_enlace = fields.Boolean(
        'Con enlace para completar y pagar', readonly=True, copy=False,
        help='Se le sacó a la clienta el enlace único: solo se paga con sus datos completos y la dirección confirmada.')
    dcasa_compra_donde = fields.Char(
        'Dirección confirmada para este pedido', readonly=True, copy=False, groups='base.group_system',
        help='La huella de la dirección que la clienta confirmó. Si la dirección cambia, se confirma otra vez.')
    dcasa_compra_cedula = fields.Char(
        'Documento que dio la clienta (por revisar)', readonly=True, copy=False, groups='base.group_user',
        help='Ya está en la ficha de otro cliente: no se guardó en esta ni se unieron. Revise si es la misma persona '
             'antes de facturar con él.')
    dcasa_compra_sin_tarifa = fields.Boolean(
        'Falta el costo del envío', readonly=True, copy=False,
        help='La clienta marcó su casa y la tabla no tiene precio para ese lugar: no puede pagar hasta que se ponga el '
             'envío o se toque «Cobrar sin envío».')
    # El recuadro del envío (pedido del dueño, 2027-01-02): lo que pagaba por el envío cuando se le dijo su total y el
    # que ya aceptó. Si su casa lo sube, no paga hasta aceptarlo.
    dcasa_compra_con_envio_dicho = fields.Boolean('Se le dijo un envío', readonly=True, copy=False)
    dcasa_compra_envio_dicho = fields.Float(
        'Envío que se le dijo', readonly=True, copy=False, digits=(10, 2),
        help='Lo que pagaba por el envío cuando se le dio el total con su enlace. Si al marcar su casa cambia, la '
             'página le enseña el de antes, el de ahora y el total nuevo.')
    dcasa_compra_envio_aceptado = fields.Float(
        'Envío que aceptó', readonly=True, copy=False, digits=(10, 2),
        help='El envío más caro que la clienta ya aceptó en la página. Si vuelve a subir, lo acepta otra vez.')

    # ------------------------------------------------------------------
    # La entrega y la dirección
    # ------------------------------------------------------------------

    @api.private
    def _dcasa_compra_como(self):
        """``domicilio``, ``agencia``, ``retiro``, ``nada`` (no lleva nada que entregar) o ``''`` (falta decirlo)."""
        self.ensure_one()
        orden = self.sudo()
        envios = orden._dcasa_envio_lineas()
        if orden._dcasa_envio_agencia_de():
            return AGENCIA
        metodo = orden.carrier_id
        if metodo.dcasa_es_retiro and (not envios or any(linea._dcasa_es_retiro() for linea in envios)):
            return RETIRO
        if orden._dcasa_va_a_domicilio() or envios:
            return DOMICILIO
        lleva = orden.order_line.filtered(lambda ln: not ln.display_type and ln.product_id.type != 'service'
                                          and ln.product_uom_qty > 0)
        return '' if lleva else SIN_ENTREGA

    @api.private
    def _dcasa_compra_destino(self):
        self.ensure_one()
        return (self.sudo().partner_shipping_id or self.sudo().partner_id).sudo()

    @api.private
    def _dcasa_compra_huella_de_la_casa(self):
        """Cambia si cambia la dirección del pedido: otra ficha, otro punto u otras indicaciones."""
        destino = self._dcasa_compra_destino()
        crudo = json.dumps([
            destino.id, f'{destino.partner_latitude:.6f}', f'{destino.partner_longitude:.6f}',
            destino.dcasa_ubic_origen or '', destino.dcasa_referencia or ''])
        return hashlib.sha256(crudo.encode()).hexdigest()[:20]

    @api.private
    def _dcasa_compra_confirmada(self):
        """¿La clienta ya confirmó que este pedido va a la dirección que tiene AHORA?"""
        self.ensure_one()
        return self.sudo().dcasa_compra_donde == self._dcasa_compra_huella_de_la_casa()

    @api.private
    def _dcasa_compra_confirmar_casa(self):
        self.ensure_one()
        self.sudo().dcasa_compra_donde = self._dcasa_compra_huella_de_la_casa()

    # ------------------------------------------------------------------
    # Qué falta
    # ------------------------------------------------------------------

    @api.private
    def _dcasa_compra_ficha_del_documento(self):
        cliente = self.sudo().partner_id
        return cliente if cliente.vat or not cliente.parent_id else cliente.commercial_partner_id

    @api.private
    def _dcasa_compra_correo(self):
        """El correo al que va la factura de este pedido."""
        orden = self.sudo()
        contacto = orden.partner_invoice_id
        return ((contacto.email if contacto.dcasa_correo_de_compra else orden.partner_id.email) or '').strip()

    @api.private
    def _dcasa_compra_faltan(self):
        """Los códigos de lo que falta para pagar, en el orden de la página: ``nombre``, ``cedula``, ``correo``,
        ``entrega`` (cómo se entrega), ``vetado`` (no enviamos ahí), ``casa`` (el punto en el mapa), ``envio`` (sin
        costo todavía), ``confirmar`` (que diga que va para esa dirección) y ``aceptar`` (el envío subió con su casa:
        que acepte el total nuevo)."""
        self.ensure_one()
        orden = self.sudo()
        cliente, ficha = orden.partner_id, orden._dcasa_compra_ficha_del_documento()
        faltan = []
        if not cliente.is_company and RS.falta_el_nombre(cliente.name):
            faltan.append('nombre')
        if not orden.dcasa_compra_cedula and not I.revisar(ficha.vat)['ok']:
            faltan.append('cedula')
        correo = orden._dcasa_compra_correo()
        # «dedo»: un dominio poco común que ella dijo que está bien.
        if not correo or B.problema_del_correo(correo)[0] not in (None, 'dedo'):
            faltan.append('correo')
        como = orden._dcasa_compra_como()
        if not como:
            faltan.append('entrega')
        if como in (DOMICILIO, AGENCIA) and orden._dcasa_lugar_vetado():
            faltan.append('vetado')
        elif como == DOMICILIO:
            if not orden._dcasa_compra_destino()._dcasa_ubic_confiable():
                faltan.append('casa')
            elif orden._dcasa_compra_sin_costo():
                faltan.append('envio')
            elif not orden._dcasa_compra_confirmada():
                faltan.append('confirmar')
        # Una cosa a la vez: primero dice a dónde va; después, si el envío subió, acepta el total nuevo.
        if not ENTREGA_POR_DECIR & set(faltan) and (orden._dcasa_compra_cambio_de_envio() or {}).get('por_aceptar'):
            faltan.append('aceptar')
        return faltan

    # ------------------------------------------------------------------
    # El envío que se le dijo y el de ahora
    # ------------------------------------------------------------------

    @api.private
    def _dcasa_compra_decir_envio(self):
        """Se le acaba de decir el total (con su enlace): el envío de ahora es «el que se le dijo» y no hay nada por
        aceptar."""
        self.ensure_one()
        orden = self.sudo()
        valores = {'dcasa_compra_con_envio_dicho': True, 'dcasa_compra_envio_dicho': orden._dcasa_ubic_monto_envio(),
                   'dcasa_compra_envio_aceptado': 0}
        if any(orden[campo] != valor for campo, valor in valores.items()):
            orden.write(valores)

    @api.private
    def _dcasa_compra_envio_dicho_si_falta(self):
        """Antes de que la clienta cambie su entrega en la página: si nadie anotó el envío que se le dijo (el enlace
        se lo mandó una persona, o es de antes de este recuadro), es el que tiene el pedido ahora."""
        self.ensure_one()
        if not self.sudo().dcasa_compra_con_envio_dicho:
            self._dcasa_compra_decir_envio()

    @api.private
    def _dcasa_compra_cambio_de_envio(self):
        """``None`` si paga por el envío lo mismo que se le dijo; si no, ``{sube, antes, ahora, total, por_aceptar}``
        con los montos en número. Solo mira el envío: si el equipo cambió los productos, eso lo frena la huella del
        pedido al pagar."""
        self.ensure_one()
        orden = self.sudo()
        if not orden.dcasa_compra_con_envio_dicho or orden._dcasa_compra_sin_costo():
            return None
        moneda = orden.currency_id or orden.company_id.currency_id
        antes, ahora = orden.dcasa_compra_envio_dicho, orden._dcasa_ubic_monto_envio()
        sentido = moneda.compare_amounts(ahora, antes)
        if not sentido:
            return None
        return {'sube': sentido > 0, 'antes': antes, 'ahora': ahora, 'total': orden.amount_total,
                'por_aceptar': sentido > 0 and bool(moneda.compare_amounts(ahora, orden.dcasa_compra_envio_aceptado))}

    @api.private
    def _dcasa_compra_aceptar_envio(self):
        """La clienta aceptó el total con el envío de ahora."""
        self.ensure_one()
        orden = self.sudo()
        orden.dcasa_compra_envio_aceptado = orden._dcasa_ubic_monto_envio()

    @api.private
    def _dcasa_compra_sin_costo(self):
        """¿Marcó un lugar sin tarifa y todavía nadie puso el envío? El que se cotizó para otro lugar no cuenta."""
        orden = self.sudo()
        return orden.dcasa_compra_sin_tarifa and bool(
            not any(linea.price_unit > 0 for linea in orden._dcasa_envio_lineas())
            or orden._dcasa_ubic_envio_de_otro_lugar())

    def action_dcasa_cobrar_sin_envio(self):
        """El equipo decide que ese pedido se cobra sin envío: la clienta ya puede pagar."""
        for orden in self:
            orden.check_access('write')
            if not self.env.user.has_group('sales_team.group_sale_salesman'):
                raise UserError(self.env._('Solo el equipo de ventas puede cobrar un pedido sin envío.'))
            if orden._dcasa_ubic_envio_de_otro_lugar():     # el que se cotizó para otro lugar tampoco se cobra
                orden._dcasa_envio_lineas().filtered('dcasa_envio_lugar_id').write({'price_unit': 0})
            orden.sudo().dcasa_compra_sin_tarifa = False
            orden.message_post(body=self.env._('%s decidió cobrar este pedido sin envío.', self.env.user.name),
                               subtype_xmlid='mail.mt_note')
        return True

    # ------------------------------------------------------------------
    # La puerta
    # ------------------------------------------------------------------

    @api.private
    def _dcasa_compra_unica(self):
        """¿Es una cotización que se paga con el enlace único? (con el interruptor encendido)"""
        self.ensure_one()
        orden = self.sudo()
        return bool(orden.dcasa_compra_enlace and orden.state in COTIZACION
                    and self.env['dcasa.juan.ajustes'].obtener().un_solo_enlace)

    @api.private
    def _dcasa_compra_por_que_no_paga(self):
        """``None`` si se puede abrir un pago, o lo que lee la clienta. Solo para las ventas con enlace único."""
        self.ensure_one()
        if not self._dcasa_compra_unica():
            return None
        faltan = self._dcasa_compra_faltan()
        if not faltan:
            return None
        if 'vetado' in faltan:
            return self.env._('Por ahora no enviamos a %s. Abra el enlace que le mandamos y ponga otra dirección. No '
                              'se le cobró nada.', self._dcasa_lugar_vetado())
        if faltan == ['envio']:
            return self.env._('Todavía nos falta confirmarle el costo de su envío. Le escribimos por el chat. No se le '
                              'cobró nada.')
        if faltan == ['aceptar']:
            return self.env._('El total de su pedido cambió con el envío a su dirección. Abra el enlace que le '
                              'mandamos, revíselo y acéptelo para pagar. No se le cobró nada.')
        return self.env._('Antes de pagar, abra el enlace que le mandamos, complete sus datos y confirme a dónde va su '
                          'pedido. No se le cobró nada.')

    @api.private
    def _dcasa_compra_pago_en_camino(self, menos=None):
        """Lo que lee la clienta si ya hay un pago que salió hacia el banco (``pending``): mientras se sabe si entró, no
        se abre otro. ``menos``: el que está naciendo. Una orden de Yappy que ya se cerró no frena."""
        self.ensure_one()
        en_camino = self.sudo().transaction_ids.filtered(
            lambda tx: tx.state == 'pending' and tx != menos and not tx._dcasa_compra_se_quedo())
        if not en_camino or not self._dcasa_compra_unica():
            return None
        texto = self.env._('Su pago del pedido %s está en camino: lo estamos confirmando. No tiene que pagar otra vez.',
                           self.sudo().name)
        if all(tx._dcasa_compra_iniciada() for tx in en_camino):
            texto += ' ' + self.env._('Si no lo aprobó en Yappy, en unos minutos podrá intentarlo aquí mismo.')
        return texto

    @api.private
    def _dcasa_compra_aviso_de_reintento(self):
        """Lo que se le avisa a quien no aprobó Yappy a tiempo y puede pagar otra vez, o ``''``. El aviso del primero
        todavía puede llegar: por eso se le dice que, si ya le descontaron, no pague."""
        self.ensure_one()
        if not self._dcasa_compra_unica() or self._dcasa_compra_pago_en_camino() \
                or not self.sudo().transaction_ids.filtered(lambda tx: tx._dcasa_compra_se_quedo()):
            return ''
        return self.env._('No nos llegó la confirmación de su pago con Yappy. Si ya le descontaron, no pague otra vez '
                          'y escríbanos por el chat. Si no le descontaron, puede pagar de nuevo.')

    @api.private
    def _dcasa_compra_pago_en_revision(self):
        """Lo que se le avisa si un pago suyo entró y no se pudo tomar solo (el total cambió, llegó tarde…), o ``''``.
        No frena: nada dice con certeza cuándo se devolvió, y un freno sin salida perdería la venta."""
        self.ensure_one()
        orden = self.sudo()
        if not orden.dcasa_compra_enlace or orden._dcasa_cobro_en_marcha() == 'pagada' \
                or not orden.transaction_ids.filtered(lambda tx: tx._dcasa_compra_en_revision()):
            return ''
        return self.env._('Ya nos llegó un pago de este pedido y lo estamos revisando: no pague otra vez, escríbanos '
                          'por el chat.')

    @api.private
    def _dcasa_compra_aviso_de_pago(self):
        """Lo que tiene que leer sobre un pago anterior antes de abrir otro, o ``''``."""
        return self._dcasa_compra_pago_en_revision() or self._dcasa_compra_aviso_de_reintento()

    @api.private
    def _dcasa_compra_pago_a_medias(self):
        """¿Abrió un pago hace poco y todavía no salió hacia el banco (``draft``), o su orden de Yappy se cerró sin
        aprobarse? Se puede retomar, pero el total no se toca: pagaría el viejo."""
        self.ensure_one()
        return self._dcasa_ubic_no_recalcular() == 'pago' and not self.sudo().transaction_ids.filtered(
            lambda tx: tx.state in ('pending', 'authorized', 'done') and not tx._dcasa_compra_se_quedo())

    def _has_to_be_paid(self):
        """Override de ``sale``: la página del pedido no ofrece pagar mientras falte algo (lleva a completar) ni con un
        pago en camino."""
        return super()._has_to_be_paid() and not (
            self._dcasa_compra_pago_en_camino() or self._dcasa_compra_por_que_no_paga())

    def _has_to_be_signed(self):
        """Override de ``sale``: con firma pedida y sin nada «por pagar», firmar confirma la venta sin cobrar. Mientras
        falte algo tampoco se firma."""
        return super()._has_to_be_signed() and not self._dcasa_compra_por_que_no_paga()

    @api.private
    def _dcasa_enlace_puede_abrir_pago(self, monto=None):
        if self.sudo().state != 'cancel' and not self._dcasa_enlace_ya_cobrada() and not self._dcasa_enlace_vencido():
            porque = self._dcasa_compra_pago_en_camino() or self._dcasa_compra_por_que_no_paga()
            if porque:
                return porque
        return super()._dcasa_enlace_puede_abrir_pago(monto)

    @api.private
    def _dcasa_compra_ruta(self):
        """La página para completar y pagar esta venta, o ``''``. Si el enlace de la clienta venció y el equipo le dio
        más tiempo a la venta (el «Generar un enlace de pago» de Odoo), sale uno nuevo que vence con ella."""
        self.ensure_one()
        if not self._dcasa_compra_unica():
            return ''
        Enlace, vence = self.env['dcasa.compra.enlace'], self.sudo().dcasa_enlace_vence
        enlace = Enlace._vigente(self)
        if not enlace and vence and vence > fields.Datetime.now():
            enlace = Enlace._para(self)
        return enlace._ruta() if enlace else ''

    @api.private
    def _dcasa_compra_oculta_datos(self):
        """¿La página del pedido se abre sin sesión y con un enlace que la clienta pudo reenviar?"""
        self.ensure_one()
        # La página del portal abre el pedido con el superusuario: quien la mira es el de la petición.
        quien = request.env.user if request else self.env.user
        return bool(self.sudo().dcasa_compra_enlace and quien._is_public())

    # ------------------------------------------------------------------
    # El aviso de la hora de corte
    # ------------------------------------------------------------------

    @api.private
    def _dcasa_aviso_de_salida(self, ahora=None):
        """Lo que se avisa ANTES de pagar (pedido del dueño, 2026-12-30): si paga después de la hora de corte, lo más
        probable es que salga el siguiente día de envíos (ni domingos ni los feriados de los ajustes; los sábados el
        corte es otro). ``''`` si se retira, si no hay nada que entregar o si está apagado."""
        self.ensure_one()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        como = self._dcasa_compra_como()
        if not ajustes.aviso_hora_corte or como in (RETIRO, SIN_ENTREGA):
            return ''
        local = en_panama(ahora or fields.Datetime.now())
        feriados = ajustes._dcasa_dias_sin_envios()
        hoy = local.date()
        sale = siguiente_dia_de_envios(hoy, feriados)
        cuando = self.env._('al día siguiente') if sale == hoy + timedelta(days=1) else self.env._(
            'el %(dia)s %(numero)s de %(mes)s', dia=DIAS[sale.weekday()], numero=sale.day, mes=MESES[sale.month - 1])
        hora = ajustes.hora_corte_sabado if hoy.weekday() == SABADO else ajustes.hora_corte
        if not hay_envios(hoy, feriados):
            inicio = self.env._('Hoy no hay envíos:')
        elif local.hour + local.minute / 60 >= hora:
            corte = hora_de_corte(hora)
            inicio = (self.env._('Ya pasaron %s:', corte) if corte.startswith('las') else
                      self.env._('Ya pasó %s:', corte))
        else:
            inicio = self.env._('Si paga después de %s,', hora_de_corte(hora))
        if como == AGENCIA:
            return self.env._(
                '%(inicio)s lo más probable es que su pedido salga hacia %(agencia)s %(cuando)s. Desde ahí, el tiempo '
                'de llegada depende de la agencia.', inicio=inicio, agencia=self._dcasa_envio_agencia_de(),
                cuando=cuando)
        aviso = self.env._('%(inicio)s lo más probable es que su pedido salga %(cuando)s.', inicio=inicio,
                           cuando=cuando)
        if sale == hoy + timedelta(days=1):
            aviso += ' ' + self.env._('Según la logística, la entrega puede tomar unas 24 horas.')
        return aviso


class PaymentTransactionCompra(models.Model):
    _inherit = 'payment.transaction'

    @api.private
    def _dcasa_compra_iniciada(self):
        """Cuándo salió la orden hacia Yappy, o ``False`` si no es de Yappy (``dcasa_pago_yappy`` puede no estar)."""
        self.ensure_one()
        return 'dcasa_yappy_iniciada' in self._fields and self.sudo().dcasa_yappy_iniciada

    @api.private
    def _dcasa_compra_se_quedo(self):
        """¿Es una orden de Yappy que ya se cerró sin que nadie avisara? No se cancela: si su aviso llega tarde, todavía
        paga. De otra pasarela no se sabe cuánto vive un ``pending``: esa espera a que la suya lo resuelva."""
        iniciada = self.state == 'pending' and self._dcasa_compra_iniciada()
        return bool(iniciada and iniciada < fields.Datetime.now() - VIDA_DE_UNA_ORDEN_DE_YAPPY)

    @api.private
    def _dcasa_compra_en_revision(self):
        """¿El dinero de este intento entró y una persona todavía no lo resuelve? La marca de la pasarela no se quita
        nunca, así que vale la tarea que le dejó a Gerencia: hecha por uno, resuelto. Sin tarea, sigue en revisión."""
        self.ensure_one()
        tx = self.sudo()
        if tx.state in ('authorized', 'done'):
            return False
        if 'dcasa_yappy_revision' in tx._fields and tx.dcasa_yappy_revision:
            clave, tarea = tx.dcasa_yappy_orden, [('summary', '=like', 'Yappy:%'),
                                                  ('summary', 'not like', 'Yappy: sin aviso')]
        elif 'dcasa_tilopay_revision' in tx._fields and tx.dcasa_tilopay_revision:
            clave, tarea = tx.reference, [('summary', '=like', 'Tilopay: cobro que no cuadra%')]
        else:
            return False
        return not self.env['mail.activity'].sudo().with_context(active_test=False).search_count([
            ('res_model', '=', 'sale.order'), ('res_id', 'in', tx.sale_order_ids.ids), ('active', '=', False),
            ('note', 'like', clave), *tarea], limit=1)

    @api.model_create_multi
    def create(self, vals_list):
        """La última puerta: ningún camino abre un pago en línea de una venta con enlace único sin su dirección
        confirmada, ni por un total que ya cambió. Solo mira pagos que NACEN; los que ya existen no se tocan."""
        transacciones = super().create(vals_list)
        for tx in transacciones.filtered(
                lambda t: t.state == 'draft' and (t.operation or '').startswith('online_')):
            for orden in tx.sudo().sale_order_ids.filtered(lambda o: o._dcasa_compra_unica()):
                porque = orden._dcasa_compra_pago_en_camino(menos=tx) or orden._dcasa_compra_por_que_no_paga()
                if porque:
                    raise ValidationError(porque)
                if orden.currency_id.compare_amounts(tx.amount, orden.amount_total):
                    raise ValidationError(self.env._(
                        'El total de su pedido cambió: ahora es %s. Abra otra vez el enlace para revisarlo y pagar.',
                        dinero(orden.amount_total)))
        return transacciones
