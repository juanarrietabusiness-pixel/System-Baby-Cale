"""Lo apartado no se vende dos veces (pedido del dueño de Baby Caleb, 2026-12-27; la idea es de D'CASA).

Al confirmar un pedido, Odoo aparta su mercancía, pero dejaba confirmar otro encima con esas mismas cajas: la segunda
clienta se quedaba esperando lo que ya era de la primera.

* **La regla**: si un producto tiene algo apartado para otros pedidos, a uno nuevo solo se le vende lo **libre** (en
  existencia menos lo apartado). Sin nada apartado, todo sigue igual que antes: también se puede confirmar sin
  existencias, por ejemplo mientras llega la compra.
* **Avisar**: al armar la cotización en el panel sale un aviso en la línea; no bloquea.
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
    def _dcasa_apartado_sin_alcanzar(self):
        """Lo que estos pedidos piden y ya está apartado para otros: ``[(producto, pide, libres, apartado)]``.

        Varios pedidos confirmados juntos se suman: entre ellos tampoco se reparte lo que no hay. Con ``sudo`` porque
        quien vende no siempre lee las existencias."""
        pide = defaultdict(float)
        for linea in self.sudo().order_line:
            producto = linea.product_id
            if linea.display_type or not producto.is_storable or linea.product_uom_qty <= 0:
                continue
            unidad = linea.product_uom_id or producto.uom_id
            pide[linea.warehouse_id or linea.order_id.warehouse_id, producto] += unidad._compute_quantity(
                linea.product_uom_qty, producto.uom_id, round=False)
        por_almacen = defaultdict(self.env['product.product'].sudo().browse)
        for almacen, producto in pide:
            por_almacen[almacen] |= producto
        faltan = []
        for almacen, productos in por_almacen.items():
            for producto in productos.with_company(almacen.company_id).with_context(warehouse_id=almacen.id):
                redondeo = producto.uom_id.rounding
                pedido = pide[almacen, producto]
                libres = max(producto.free_qty, 0.0)
                apartado = producto.qty_available - producto.free_qty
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
        faltan = self.filtered(lambda orden: not orden._dcasa_con_pago())._dcasa_apartado_sin_alcanzar()
        if not faltan:
            return
        if not self.env.user._is_internal():
            # La clienta que acepta su cotización desde el portal: nunca un número de existencias.
            raise UserError(self.env._(
                'Ya no nos queda suficiente de: %s. Escríbenos por WhatsApp y te ayudamos a completar tu pedido.',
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

    @api.onchange('product_id', 'product_uom_qty', 'product_uom_id')
    def _onchange_dcasa_apartado(self):
        """Al cotizar en el panel: avisa, sin bloquear, que lo que se pide ya está apartado para otros."""
        if self.order_id.state not in ('draft', 'sent') or not self.product_id:
            return None
        faltan = [fila for fila in self.order_id._dcasa_apartado_sin_alcanzar() if fila[0].id == self.product_id.id]
        if not faltan:
            return None
        return {'warning': {
            'title': self.env._('Ya está apartado para otros pedidos'),
            'message': self.env._('%s\n\nPuedes seguir cotizando, pero no se va a poder confirmar así.',
                                  self.order_id._dcasa_texto_apartado(*faltan[0])),
            'type': 'notification'}}
