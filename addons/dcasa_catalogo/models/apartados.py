"""Lo apartado no se vende dos veces (pedido del dueño de Baby Caleb, 2026-12-27; la idea es de D'CASA).

Al confirmar un pedido, Odoo aparta su mercancía, pero dejaba confirmar otro encima con esas mismas cajas: la segunda
clienta se quedaba esperando lo que ya era de la primera.

* **La regla**: si un producto tiene algo apartado para otros pedidos, a uno nuevo solo se le vende lo **libre** (en
  existencia menos lo apartado). Sin nada apartado, todo sigue igual que antes: también se puede confirmar sin
  existencias, por ejemplo mientras llega la compra.
* **Avisar**: al armar la cotización en el panel, o al subir la cantidad de una venta ya confirmada, sale un aviso en la
  línea; no bloquea.
* **Frenar**: al confirmar, por el camino que sea (panel, Brian, el portal), se dice qué producto no alcanza.
* **Un pago nunca se frena**: ni el pedido con un pago en línea en marcha o hecho, ni «Pago correcto» (la persona ya
  comprobó el dinero). Esa venta entra y se ve por entregar.

Se cuenta en el almacén de cada línea, en la unidad del producto y sumando todas sus líneas.
"""
from collections import defaultdict

from odoo import api, models
from odoo.exceptions import UserError
from odoo.tools import float_compare

# La marca de «esta venta ya está pagada». Es un objeto y no un ``True``: por RPC solo llegan textos, números y listas,
# así que nadie puede ponerla desde afuera.
CLAVE_YA_PAGADA = 'dcasa_venta_ya_pagada'
YA_PAGADA = object()
PAGO_EN_MARCHA = ('pending', 'authorized', 'done')


def cifra(cantidad):
    """«3» y no «3.0»; «1.5» se queda igual."""
    return f'{cantidad:.2f}'.rstrip('0').rstrip('.')


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    @api.private
    def _dcasa_lo_que_piden(self):
        """Cuánto piden estos pedidos: ``{(almacén, producto): cantidad}``, en la unidad del producto. Con ``sudo``
        porque quien vende no siempre lee las existencias."""
        pide = defaultdict(float)
        for linea in self.sudo().order_line:
            producto = linea.product_id
            if linea.display_type or not producto.is_storable or linea.product_uom_qty <= 0:
                continue
            pide[linea.warehouse_id or linea.order_id.warehouse_id, producto] += linea._dcasa_en_unidad_del_producto(
                linea.product_uom_qty)
        return pide

    @api.private
    def _dcasa_apartado_sin_alcanzar(self, pagados=None):
        """Lo que estos pedidos piden y ya está apartado para otros: ``[(producto, pide, libres, apartado)]``.

        Varios pedidos confirmados juntos se suman: entre ellos tampoco se reparte lo que no hay. ``pagados``: los que
        entran en la misma confirmación sin frenarse; lo suyo se cuenta como ya apartado."""
        pide = self._dcasa_lo_que_piden()
        de_pagados = pagados._dcasa_lo_que_piden() if pagados else {}
        por_almacen = defaultdict(self.env['product.product'].sudo().browse)
        for almacen, producto in pide:
            por_almacen[almacen] |= producto
        faltan = []
        for almacen, productos in por_almacen.items():
            for producto in productos._dcasa_en_almacen(almacen):
                redondeo = producto.uom_id.rounding
                pedido = pide[almacen, producto]
                libres = max(producto.free_qty, 0.0)
                tomado = min(libres, de_pagados.get((almacen, producto), 0.0))
                libres -= tomado
                apartado = producto.qty_available - producto.free_qty + tomado
                if float_compare(apartado, 0.0, precision_rounding=redondeo) > 0 \
                        and float_compare(pedido, libres, precision_rounding=redondeo) > 0:
                    faltan.append((producto, pedido, libres, apartado))
        return faltan

    @api.private
    def _dcasa_con_pago(self):
        """¿Hay un pago en línea en marcha o hecho? Con ``sudo``: la vendedora no lee los pagos en línea."""
        self.ensure_one()
        return any(pago.state in PAGO_EN_MARCHA for pago in self.sudo().transaction_ids)

    def _dcasa_exigir_libre(self):
        """Frena la confirmación si pide lo que está apartado para otros pedidos."""
        if self.env.context.get(CLAVE_YA_PAGADA) is YA_PAGADA:
            return
        pagados = self.filtered(lambda orden: orden._dcasa_con_pago())
        faltan = (self - pagados)._dcasa_apartado_sin_alcanzar(pagados)
        if not faltan:
            return
        if not self.env.user._is_internal():
            # La clienta que acepta su cotización desde el portal: nunca un número de existencias.
            raise UserError(self.env._(
                'Ya no nos queda suficiente de: %s. Escríbanos por WhatsApp y le ayudamos a completar su pedido.',
                ', '.join(producto.with_context(display_default_code=False).display_name
                          for producto, *_resto in faltan)))
        raise UserError(self.env._(
            'No se puede confirmar: esta mercancía ya está apartada para otros pedidos.\n\n%s\n\n'
            'Baja la cantidad, cambia el producto o espera a que llegue más.',
            '\n'.join(f'• {self._dcasa_texto_apartado(*fila)}' for fila in faltan)))

    @api.model
    def _dcasa_texto_apartado(self, producto, pide, libres, apartado):
        return self.env._('%(producto)s. Este pedido lleva: %(pide)s. Libres: %(libres)s. Apartadas para otros: '
                          '%(apartado)s.', producto=producto.display_name, pide=cifra(pide), libres=cifra(libres),
                          apartado=cifra(apartado))


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    @api.private
    def _dcasa_en_unidad_del_producto(self, cantidad):
        unidad = self.product_uom_id or self.product_id.uom_id
        return unidad._compute_quantity(cantidad, self.product_id.uom_id, round=False)

    @api.onchange('product_id', 'product_uom_qty', 'product_uom_id')
    def _onchange_dcasa_apartado(self):
        """En el panel, avisa sin bloquear que lo que se pide ya está apartado para otros: al cotizar y al subir la
        cantidad de una venta ya confirmada (que no vuelve a pasar por «Confirmar»)."""
        if not self.product_id:
            return None
        if self.order_id.state in ('draft', 'sent'):
            faltan = [fila for fila in self.order_id._dcasa_apartado_sin_alcanzar() if fila[0].id == self.product_id.id]
            cierre = self.env._('Puedes seguir cotizando, pero no se va a poder confirmar así.')
        elif self.order_id.state == 'sale':
            faltan = self._dcasa_aumento_sin_alcanzar()
            cierre = self.env._('Esta venta ya está confirmada: si guardas así, a otra le puede faltar lo suyo.')
        else:
            return None
        if not faltan:
            return None
        return {'warning': {
            'title': self.env._('Ya está apartado para otros pedidos'),
            'message': f'{self.order_id._dcasa_texto_apartado(*faltan[0])}\n\n{cierre}',
            'type': 'notification'}}

    @api.private
    def _dcasa_aumento_sin_alcanzar(self):
        """En una venta confirmada, lo suyo ya está apartado: solo se mira lo que se le agrega."""
        linea = self.sudo()
        if not linea.product_id.is_storable:
            return []
        antes = linea._origin if linea._origin.product_id.id == linea.product_id._origin.id else linea.browse()
        ya_tenia = antes._dcasa_en_unidad_del_producto(antes.product_uom_qty) if antes else 0.0
        pide = linea._dcasa_en_unidad_del_producto(linea.product_uom_qty)
        producto = linea.product_id._dcasa_en_almacen(linea.warehouse_id or linea.order_id.warehouse_id)
        redondeo = producto.uom_id.rounding
        libres = max(producto.free_qty, 0.0)
        de_otros = producto.qty_available - producto.free_qty - ya_tenia
        if float_compare(de_otros, 0.0, precision_rounding=redondeo) > 0 \
                and float_compare(pide - ya_tenia, libres, precision_rounding=redondeo) > 0:
            return [(producto, pide, libres, de_otros)]
        return []


class ProductProduct(models.Model):
    _inherit = 'product.product'

    @api.private
    def _dcasa_en_almacen(self, almacen):
        """Los mismos productos, con las existencias contadas solo en ese almacén."""
        return self.with_company(almacen.company_id).with_context(warehouse_id=almacen.id)
