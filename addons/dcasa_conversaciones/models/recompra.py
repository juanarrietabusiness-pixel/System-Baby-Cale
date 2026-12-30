"""«Volver a pedir»: el asistente le escribe a quien compró, a los 20 días del pago (decisión del dueño, 2026-12-02).

Los datos del dueño: el 31 % de quienes compran vuelve a comprar, a los 24 días (mediana). Las reglas:

* **Compra pagada**, como la cuenta Socios y el aviso a la vendedora: factura de cliente publicada y cobrada
  (``paid`` o ``in_payment``), no histórica, de una venta confirmada. Se cuenta desde el PAGO: ``dcasa_pagada_en`` lo
  anota el mismo gancho de Odoo que usan ellos (``_invoice_paid_hook``). Las facturas pagadas antes de esta versión no
  lo tienen: el recordatorio empieza con las compras que se paguen desde ahora (encenderlo no le escribe de golpe a
  quienes compraron antes).
* **Un mensaje por compra** (``dcasa_recompra_en``), a los ``recompra_dias`` del pago (Ajustes de Juan, 20 de
  fábrica). Si no se pudo en los ``VENTANA_DIAS`` siguientes, ya no sale: no se escribe tarde.
* **Nunca** a quien pidió que no lo contacten, a quien volvió a comprar desde ese pago (otra factura cobrada o una
  venta confirmada después), a quien está en una conversación con una persona ahora mismo o a quien escribió en las
  últimas ``HORAS_SIN_ESCRIBIR`` (ya está en contacto: si quiere, lo pide solo).
* **Solo en horario laboral** (el de Ajustes de Juan) y solo por un canal donde el asistente puede escribir primero:
  WhatsApp por QR. WhatsApp de la API oficial pide una plantilla aprobada de Meta, que este sistema no tiene; Messenger
  e Instagram, una ventana de 24 horas. Por la conversación que la persona ya tiene con la tienda: si nunca escribió
  por WhatsApp, no se le escribe.
* **El texto**: de usted, corto y cálido, con lo que se llevó (los nombres de los productos de su factura; sin
  precios: el precio de hoy lo da el asistente con su catálogo si se lo piden) y la oferta de prepararle lo mismo. Sin
  urgencias ni palabras de presión.
* **El mismo camino de siempre**: el mensaje queda «por enviar» a nombre del asistente (Juan lo ve en su historia y
  sigue la conversación si contestan) y lo manda el mantenimiento de cada 5 minutos, con sus reintentos y su tope por
  vuelta, como los avisos de la entrega. Además, a lo más ``MAX_POR_VUELTA`` por hora.
"""
import logging
import re
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.dcasa_base.disponibilidad import AGOTADO

from . import horario as H
from .ajustes import DIAS_RECOMPRA, MAX_DIAS_RECOMPRA, MIN_DIAS_RECOMPRA  # noqa: F401 — de aquí los leen las pruebas

_logger = logging.getLogger(__name__)

VENTANA_DIAS = 7                    # pasado esto, el recordatorio de esa compra ya no sale
HORAS_SIN_ESCRIBIR = 48             # si escribió hace menos, no se le escribe
MAX_POR_VUELTA = 10                 # mensajes por vuelta del cron (cada hora)
MAX_CANDIDATAS = 200
CANALES_PRIMER_MENSAJE = ('whatsapp_qr',)
COBRADA = ('paid', 'in_payment')
MAX_PRODUCTOS_EN_EL_TEXTO = 2
# El catálogo guarda los nombres en MAYÚSCULAS y al cliente eso le suena a gritos (voz de la marca: «sin mayúsculas
# gritadas»). En el mensaje (no en Odoo) van legibles: las tallas y siglas cortas siguen en mayúsculas, los conectores
# en minúscula y lo demás con mayúscula inicial («PAÑALES VELVEE TALLA M» → «Pañales Velvee Talla M»).
TALLAS = frozenset({'RN', 'NB', 'P', 'M', 'G', 'XG', 'XXG', 'XXXG', 'EG', 'XS', 'S', 'L', 'XL', 'XXL', 'XXXL'})
CONECTORES = frozenset({'a', 'al', 'con', 'de', 'del', 'el', 'en', 'la', 'las', 'los', 'o', 'para', 'por', 'sin', 'y'})
_PALABRA = re.compile(r'[^\W_]+')
_VOCALES = set('AEIOUÁÉÍÓÚÜ')
CRON_DE_ENVIOS = 'dcasa_conversaciones.ir_cron_mantenimiento'


def nombre_legible(nombre):
    """El nombre de un producto para el mensaje: si viene todo en mayúsculas, con mayúscula inicial; las tallas y siglas
    de 1 a 3 letras (RN, P, M, XL, XXG; sin vocales) y lo que lleva números (2XL, 3) quedan en mayúsculas y los
    conectores («de», «y», «con»…) en minúscula. Un nombre que ya tiene minúsculas se deja como está. Los acentos se
    conservan."""
    nombre = ' '.join(str(nombre or '').split())
    if not nombre or nombre != nombre.upper():
        return nombre
    primera = [True]

    def legible(coincidencia):
        palabra = coincidencia.group(0)
        inicio, primera[0] = primera[0], False
        if any(c.isdigit() for c in palabra) or palabra in TALLAS:
            return palabra
        if palabra.lower() in CONECTORES:
            return palabra.capitalize() if inicio else palabra.lower()
        if len(palabra) <= 3 and not _VOCALES & set(palabra):
            return palabra   # una sigla corta sin vocales (PH, XXG): se lee igual
        return palabra.capitalize()
    return _PALABRA.sub(legible, nombre)


def texto_de_recompra(nombre, asistente, tienda, productos):
    """De usted, corto y cálido: qué se llevó y si quiere lo mismo. Sin precios ni presión. ``nombre``: la primera
    palabra del nombre del cliente (se usa solo si son letras: un nombre provisional con números no se dice)."""
    palabra = (nombre[0] if isinstance(nombre, list) and nombre else nombre or '').strip()
    saludo = f'Hola, {palabra.capitalize()}.' if palabra.isalpha() else 'Hola.'
    asistente = ' '.join((asistente or '').split())
    tienda = ' '.join((tienda or '').split())
    if asistente:
        quien, si = f'Le escribe {asistente}, de {tienda}.', 'Si me dice que sí, lo armamos.'
    else:
        quien, si = f'Le escribimos de {tienda}.', 'Si nos dice que sí, lo armamos.'
    productos = [nombre_legible(producto) for producto in productos]
    if len(productos) > MAX_PRODUCTOS_EN_EL_TEXTO:
        lo_que = f"{', '.join(productos[:MAX_PRODUCTOS_EN_EL_TEXTO])} y otros productos"
    else:
        lo_que = ' y '.join(productos)
    return f'{saludo} {quien} La última vez se llevó {lo_que}. ¿Le gustaría que le preparemos el mismo pedido? {si}'


class AccountMoveRecompra(models.Model):
    _inherit = 'account.move'

    dcasa_pagada_en = fields.Datetime(
        'Pagada el', readonly=True, copy=False, index='btree_not_null',
        help='Cuándo quedó cobrada esta factura de cliente (la última vez). Desde aquí se cuentan los días para '
             'recordarle al cliente que puede volver a pedir.')
    dcasa_recompra_en = fields.Datetime(
        'Recordatorio de volver a pedir', readonly=True, copy=False,
        help='Cuándo el asistente le escribió al cliente para volver a pedir lo de esta compra (una sola vez).')

    def _invoice_paid_hook(self):
        """Odoo lo llama al quedar cobrada (``in_payment``) y otra vez al conciliarse con el banco (``paid``): cuenta
        la primera, que es cuando el cliente pagó."""
        res = super()._invoice_paid_hook()
        try:
            with self.env.cr.savepoint():
                cobradas = self.filtered(lambda m: m.move_type == 'out_invoice' and m.payment_state in COBRADA
                                         and not m.dcasa_historica and not m.dcasa_pagada_en)
                if cobradas:
                    cobradas.sudo().write({'dcasa_pagada_en': fields.Datetime.now()})
        except Exception:   # noqa: BLE001 — anotar la fecha nunca hace fallar un cobro
            _logger.exception('Juan: no se pudo anotar la fecha de pago de las facturas %s', self.ids)
        return res

    def button_draft(self):
        """Si la factura vuelve a borrador, su pago ya no cuenta: el día se vuelve a contar cuando se cobre otra vez."""
        res = super().button_draft()
        self.sudo().filtered('dcasa_pagada_en').write({'dcasa_pagada_en': False})
        return res


class DcasaConversacionRecompra(models.Model):
    _inherit = 'dcasa.conversacion'

    @api.model
    def _cron_recompra(self):
        """Cada hora: le escribe a quien le toca «volver a pedir». Devuelve cuántos mensajes dejó por enviar."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        if not ajustes.recompra_activa or not ajustes.bot_activo_global \
                or not self.env['dcasa.juan.cliente'].configurado() \
                or not H.dentro_de_horario(ahora, ajustes.horario()):
            return 0
        escritos, personas = 0, set()
        for factura in self._recompra_candidatas(ahora, ajustes):
            if escritos >= MAX_POR_VUELTA:
                break
            try:
                with self.env.cr.savepoint():
                    conv, _motivo = self._recompra_revisar(factura, ahora, ajustes)
                    comercial = factura.commercial_partner_id.id
                    if not conv or comercial in personas:
                        continue
                    conv._recompra_escribir(factura, ajustes, ahora)
                    personas.add(comercial)
                    escritos += 1
            except Exception:   # noqa: BLE001 — una factura rara no frena a las demás
                _logger.exception('Juan: falló el recordatorio de volver a pedir de la factura %s', factura.id)
        if escritos:
            cron = self.env.ref(CRON_DE_ENVIOS, raise_if_not_found=False)
            if cron:
                cron.sudo()._trigger()   # sale con el mantenimiento, como todo lo que está por enviar
        return escritos

    @api.model
    def _recompra_candidatas(self, ahora, ajustes):
        """Las facturas pagadas hace ``recompra_dias`` (y hasta ``VENTANA_DIAS`` más) que no tienen su recordatorio."""
        hasta = ahora - timedelta(days=ajustes.recompra_dias)
        return self.env['account.move'].sudo().search([
            ('move_type', '=', 'out_invoice'), ('state', '=', 'posted'), ('payment_state', 'in', COBRADA),
            ('dcasa_historica', '=', False), ('dcasa_recompra_en', '=', False),
            ('dcasa_pagada_en', '<=', hasta), ('dcasa_pagada_en', '>', hasta - timedelta(days=VENTANA_DIAS)),
        ], order='dcasa_pagada_en, id', limit=MAX_CANDIDATAS)

    @api.model
    def _recompra_productos(self, factura, solo_lo_que_hay=False):
        """Los nombres de lo que se llevó (sin servicios, envío ni anticipos), como están en Odoo; con
        ``solo_lo_que_hay``, sin lo que hoy está agotado o ya no se vende."""
        nombres = []
        for linea in factura.sudo().invoice_line_ids.filtered(lambda linea: linea.display_type == 'product'):
            # El producto de la línea o, si se facturó sin él, el de su línea de la venta. El envío y los anticipos son
            # servicios: no son «lo que se llevó».
            for producto in linea.product_id or linea.sale_line_ids.product_id:
                if producto.type == 'service':
                    continue
                nombre = producto.with_context(display_default_code=False).display_name
                if solo_lo_que_hay and not self._recompra_hay(producto, linea):
                    continue
                if nombre and nombre not in nombres:
                    nombres.append(nombre)
        return nombres

    @api.model
    def _recompra_hay(self, producto, linea):
        """¿Se le puede ofrecer hoy lo mismo? (2026-12-30: ofreció una talla agotada.) Está a la venta y hay,
        o se vende sin ellas (``allow_out_of_stock_order``, la regla de la tienda). Un combo, solo si hay de cada parte
        que se llevó (la talla de su pedido)."""
        plantilla = producto.product_tmpl_id.sudo()
        if not (producto.active and plantilla.active and plantilla.sale_ok):
            return False
        if plantilla.type != 'combo':
            return plantilla.allow_out_of_stock_order or plantilla._dcasa_disponibilidad(producto) != AGOTADO
        partes = linea.sudo().sale_line_ids.linked_line_ids.product_id
        return plantilla._dcasa_disponibilidad_combo(partes) != AGOTADO

    @api.model
    def _recompra_revisar(self, factura, ahora, ajustes):
        """``(conversación, '')`` si a esta compra le toca su mensaje ahora, o ``(vacía, motivo)``."""
        vacia = self.browse()
        factura = factura.sudo()
        if factura.dcasa_recompra_en:
            return vacia, 'ya se le escribió por esta compra'
        if factura.payment_state not in COBRADA or factura.state != 'posted' or not factura.dcasa_pagada_en:
            return vacia, 'la factura no está cobrada'
        ventas = factura.invoice_line_ids.sale_line_ids.order_id
        if not ventas.filtered(lambda v: v.state == 'sale'):
            return vacia, 'no viene de una venta confirmada'
        if not self._recompra_productos(factura):
            return vacia, 'no tiene productos que nombrar'
        # «El mismo pedido» se ofrece completo o no se ofrece: si algo se agotó, se mira otra vez en la vuelta
        # siguiente (cada hora, hasta que pasen los ``VENTANA_DIAS``).
        if self._recompra_productos(factura) != self._recompra_productos(factura, solo_lo_que_hay=True):
            return vacia, 'algo de lo que se llevó está agotado hoy'
        comercial = factura.commercial_partner_id
        personas = (comercial | factura.partner_id | comercial.with_context(active_test=False).child_ids).exists()
        if any(p.dcasa_no_contactar for p in personas):
            return vacia, 'pidió que no lo contacten'
        if self.env['account.move'].sudo().search_count([
                ('commercial_partner_id', '=', comercial.id), ('id', '!=', factura.id),
                ('move_type', '=', 'out_invoice'), ('payment_state', 'in', COBRADA),
                ('dcasa_pagada_en', '>', factura.dcasa_pagada_en)], limit=1) \
                or self.env['sale.order'].sudo().search_count([
                    ('partner_id', 'child_of', comercial.id), ('state', '=', 'sale'),
                    ('date_order', '>', factura.dcasa_pagada_en), ('id', 'not in', ventas.ids)], limit=1):
            return vacia, 'volvió a comprar'
        conversaciones = self.sudo().search([('partner_id', 'in', personas.ids)],
                                            order='ultimo_mensaje_cliente desc nulls last, id desc')
        if any(c.estado == 'humano' or c.traspaso_sin_atender_desde for c in conversaciones if c.estado != 'cerrada'):
            return vacia, 'está en una conversación con una persona'
        if any(c.ultimo_mensaje_cliente and c.ultimo_mensaje_cliente >= ahora - timedelta(hours=HORAS_SIN_ESCRIBIR)
               for c in conversaciones):
            return vacia, f'escribió en las últimas {HORAS_SIN_ESCRIBIR} horas'
        for conv in conversaciones:
            if conv.canal in CANALES_PRIMER_MENSAJE and conv.id_externo and ajustes.canal_activo(conv.canal):
                return conv, ''
        return vacia, 'no tiene un chat de WhatsApp (QR) con la tienda'

    def _recompra_texto(self, factura, ajustes):
        """El mensaje para esta compra (ver ``texto_de_recompra``)."""
        self.ensure_one()
        nombre = factura.sudo().commercial_partner_id.name or ''
        # Un nombre provisional («WhatsApp +507 6123-4567», «CRM viejo +507 …») lleva números: no se dice.
        palabras = [] if any(letra.isdigit() for letra in nombre) else nombre.split()[:1]
        return texto_de_recompra(palabras, ajustes.nombre_asistente, ajustes.nombre_publico,
                                 self._recompra_productos(factura))

    def _recompra_escribir(self, factura, ajustes, ahora):
        """El mensaje queda «por enviar» a nombre del asistente, como los avisos de la entrega, y la compra queda
        marcada (una sola vez)."""
        self.ensure_one()
        conv = self.sudo()
        Mensaje = self.env['dcasa.mensaje']
        mensaje, _creado = Mensaje._crear_si_no_existe({
            'conversacion_id': conv.id, 'id_mensaje': Mensaje._id_local(), 'direccion': 'saliente', 'autor': 'bot',
            'texto': self._recompra_texto(factura, ajustes), 'ts': ahora, 'origen': 'odoo',
            'estado_envio': 'por_enviar'})
        factura.sudo().write({'dcasa_recompra_en': ahora})
        conv._aviso(self.env._('%(asistente)s le escribió para volver a pedir lo de su compra %(factura)s.',
                               asistente=conv._asistente(inicio=True), factura=factura.name))
        conv._notificar_panel('mensaje', mensaje)
        return mensaje
