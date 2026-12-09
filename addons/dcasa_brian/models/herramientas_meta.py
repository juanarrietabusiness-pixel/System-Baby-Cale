"""Brian y Meta (Facebook e Instagram) — 2026-11-06, «Brian al día».

Dos módulos que ``dcasa_brian`` no exige (si uno no está instalado, la respuesta lo dice):

* ``dcasa_meta_catalogo`` (docs/META_CATALOGO.md): el catálogo de la tienda por una dirección secreta que Meta lee para
  los anuncios. Apagado de fábrica. Brian dice si está encendido y cuántos productos entran y cuántos quedan fuera
  (sin foto, sin precio, marcados «No anunciar»), las mismas cuentas de *Sitio web › Configuración › Anuncios en Meta*.
* ``dcasa_meta_eventos`` (docs/META_EVENTOS.md): el píxel con consentimiento y las ventas pagadas por la Conversions
  API. Brian dice qué interruptores están encendidos, si la clave de Meta está cargada (nunca su valor) y cómo va la
  cola: las últimas ventas con su estado y, si no salieron, el motivo (2026-12-09: la dueña vio «No se envía» sin saber
  por qué), y las facturas de la web publicadas pero sin pagar, que todavía no entran en la cola (a Meta se le avisa al
  quedar pagadas).

Solo lectura y como quien pregunta: Gerencia de ventas o administradores (los que ven esas pantallas). Ni la dirección
secreta del catálogo ni la clave salen nunca en la respuesta. Brian no enciende ni apaga nada: eso es de Ajustes.
"""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError

from .herramientas_comun import ZONA_PANAMA, moneda
from .registro import herramienta

GERENCIA_O_ADMIN = (('sales_team.group_sale_manager', 'base.group_system'),)
DIAS_EVENTOS = 30
MAX_ERROR = 200
MAX_ULTIMAS = 10
MAX_SIN_PAGAR = 5
COMO_LEERLO = ('«Enviado» (con rastreo de Meta) = llegó a Meta. «No se envía» = nunca salió: el motivo dice por qué. '
               '«Error» = Meta la rechazó. «Pendiente» = sale en minutos.')


class BrianHerramientasMeta(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _b_meta_catalogo(self):
        if 'product.feed' not in self.env or 'dcasa_activo' not in self.env['product.feed']._fields:
            return {'instalado': False, 'nota': 'El catálogo para Meta no está instalado (dcasa_meta_catalogo).'}
        feeds = self.env['product.feed'].search([('target', '=', 'meta')])
        if not feeds:
            return {'instalado': True, 'encendido': False,
                    'nota': 'Todavía no hay un catálogo para Meta creado (Sitio web › Configuración › Anuncios en '
                            'Meta › Catálogo para Meta).'}
        filas = []
        for feed in feeds:
            filas.append({
                'nombre': feed.name or '',
                'encendido': feed.dcasa_activo,
                'en_el_catalogo': feed.dcasa_meta_en_catalogo,
                'fuera_sin_foto': feed.dcasa_meta_fuera_sin_foto,
                'fuera_sin_precio': feed.dcasa_meta_fuera_sin_precio,
                'fuera_marcados_no_anunciar': feed.dcasa_meta_fuera_marcados,
            })
        return {'instalado': True, 'encendido': any(f['encendido'] for f in filas), 'catalogos': filas,
                'donde': 'Sitio web › Configuración › Anuncios en Meta › Catálogo para Meta'}

    @api.model
    def _b_meta_eventos(self):
        if 'dcasa.meta.evento' not in self.env:
            return {'instalado': False,
                    'nota': 'El píxel y las ventas a Meta no están instalados (dcasa_meta_eventos).'}
        # Solo si el módulo está instalado.
        from odoo.addons.dcasa_meta_eventos.models import meta_api, meta_evento
        config = meta_evento.leer_config(self.env)
        Evento = self.env['dcasa.meta.evento']
        desde = fields.Datetime.now() - timedelta(days=DIAS_EVENTOS)
        estados = dict(Evento._fields['estado'].selection)
        cuentas = {estados.get(estado, estado): n for estado, n in Evento._read_group(
            [('create_date', '>=', desde), ('es_prueba', '=', False)], ['estado'], ['__count'])}
        ultimo = Evento.search([('estado', '=', 'error')], limit=1)
        rechazada = self.env['ir.config_parameter'].sudo().get_param(meta_evento.PARAM_TOKEN_RECHAZADO)
        clave = 'falta' if not meta_api.token() else ('cargada, pero Meta la rechazó' if rechazada else 'cargada')

        def interruptor(valor):
            return 'encendido' if valor else 'apagado'
        datos = {
            'instalado': True,
            'pixel': interruptor(config['pixel_activo'] and config['pixel_id']),
            'ventas_de_la_web': interruptor(config['capi_web']),
            'ventas_de_la_tienda': interruptor(config['capi_tienda']),
            'clave_de_meta': clave,
            'es_produccion': meta_api.es_produccion(),
            f'eventos_ultimos_{DIAS_EVENTOS}_dias': cuentas,
            'pendientes_ahora': Evento.search_count([('estado', '=', 'pendiente')]),
            'donde': 'Sitio web › eCommerce › Eventos enviados a Meta; los interruptores, en Sitio web › '
                     'Configuración › Meta: píxel y ventas (administradores)',
        }
        if ultimo:
            datos['ultimo_error'] = {'cuando': self._b_meta_cuando(ultimo.create_date),
                                     'motivo': (ultimo.ultimo_error or ultimo.motivo or '')[:MAX_ERROR]}
        de_verdad = [('create_date', '>=', desde), ('es_prueba', '=', False)]
        motivos = Evento._read_group(de_verdad + [('estado', '=', 'omitido')], ['motivo'], ['__count'])
        if motivos:
            datos['por_que_no_se_envian'] = {motivo or 'Sin motivo anotado': n for motivo, n in motivos}
        ultimas = Evento.search(de_verdad, limit=MAX_ULTIMAS)
        if ultimas:
            datos['ultimas_ventas'] = [self._b_meta_fila(fila, estados) for fila in ultimas]
            datos['como_leerlo'] = COMO_LEERLO
        try:
            sin_pagar = self._b_meta_web_sin_pagar(desde)
        except AccessError:
            sin_pagar = {}
        if sin_pagar:
            datos['facturas_web_sin_pagar'] = sin_pagar
        return datos

    @api.model
    def _b_meta_cuando(self, momento):
        return fields.Datetime.context_timestamp(self.with_context(tz=ZONA_PANAMA), momento).strftime('%d/%m/%Y %H:%M')

    @api.model
    def _b_meta_fila(self, fila, estados):
        """Una venta de la cola de Meta: cuándo, de qué factura, en qué quedó y, si no salió, por qué."""
        dato = {
            'cuando': self._b_meta_cuando(fila.create_date),
            'factura': fila.move_id.name or '',
            'pedido_web': fila.order_id.name or '',
            'valor_sin_itbms': moneda(fila.valor),
            'estado': estados.get(fila.estado, fila.estado),
        }
        motivo = fila.ultimo_error if fila.estado == 'error' else fila.motivo
        if motivo:
            dato['motivo'] = motivo[:MAX_ERROR]
        if fila.estado == 'enviado' and fila.fbtrace_id:
            dato['rastreo_de_meta'] = fila.fbtrace_id
        return dato

    @api.model
    def _b_meta_web_sin_pagar(self, desde):
        """Facturas de pedidos de la web publicadas y sin pagar del todo: a Meta se le avisa la compra al quedar
        pagada (``_invoice_paid_hook``), así que estas todavía no están en la cola. Facturar no basta."""
        Factura = self.env['account.move']
        dominio = [('move_type', '=', 'out_invoice'), ('state', '=', 'posted'), ('dcasa_historica', '=', False),
                   ('payment_state', 'in', ('not_paid', 'partial')), ('create_date', '>=', desde),
                   ('invoice_line_ids.sale_line_ids.order_id.website_id', '!=', False)]
        total = Factura.search_count(dominio)
        if not total:
            return {}
        facturas = Factura.search(dominio, limit=MAX_SIN_PAGAR, order='id desc')
        return {
            'cuantas': total,
            'facturas': [{'factura': self._b_numero_factura(f), 'estado': self._b_estado_factura(f),
                          'pendiente': moneda(f.amount_residual)} for f in facturas],
            'nota': 'A Meta se le avisa la compra cuando la factura queda pagada por completo. Estas están '
                    'facturadas pero sin pagar: todavía no entran en los eventos. Registra el pago y entran solas.',
        }

    @api.model
    @herramienta(
        nombre='estado_de_meta',
        descripcion='Cómo va Meta (Facebook e Instagram): si el catálogo para anuncios está encendido y cuántos '
                    'productos entran o quedan fuera; el píxel y las ventas que se reportan a Meta: las últimas, '
                    'si llegaron y, si no se enviaron, el motivo; y las facturas de la web aún sin pagar.',
        nivel='lectura', categoria='catalogo', grupos=GERENCIA_O_ADMIN,
        ejemplos=['¿cómo va Meta?', '¿cuántos productos hay en el catálogo de Facebook?',
                  '¿se están reportando las ventas a Meta?', '¿por qué no le llegó a Meta la última venta?'],
    )
    def _h_estado_de_meta(self):
        def leer(parte):
            try:
                return parte()
            except AccessError:
                return {'nota': 'No tienes permiso para ver esta parte (la ve Gerencia de ventas o un administrador).'}
        return {
            'catalogo': leer(self._b_meta_catalogo),
            'pixel_y_ventas': leer(self._b_meta_eventos),
            'nota': 'Brian no enciende ni apaga nada de Meta: eso lo hace Gerencia o un administrador en Ajustes, con '
                    'el visto bueno del abogado. La clave de Meta nunca se muestra.',
        }
