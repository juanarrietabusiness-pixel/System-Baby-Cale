"""Los combos en la tienda en línea (models/combo_web.py): la página ``/combos`` y el carrito que los arma solo.

El carrito pasa las piezas sueltas a un combo cuando eso le baja el total a la clienta, en las rutas de la propia tienda
y después de que la tienda terminó lo suyo: al agregar (``/shop/cart/add``, también desde el carrito), al cambiar una
cantidad (``/shop/cart/update``) y al abrir el carrito (``/shop/cart``, así entra también lo agregado de un clic desde
la portada o por el chat de la tienda). No se hace dentro de la revisión del carrito de los modelos: ahí la tienda
todavía usa la línea que se acaba de agregar, y el combo se la puede llevar.
"""
from odoo import fields
from odoo.addons.payment import utils as payment_utils
from odoo.addons.website_sale.controllers.cart import Cart
from odoo.http import Controller, request, route


def _sitemap_combos(env, rule, qs):
    """/combos entra al sitemap solo si hay combos en el sitio."""
    website = env['website'].get_current_website()
    if (not qs or qs.lower() in '/combos') and website._dcasa_combos_hay():
        yield {'loc': '/combos'}


class CombosTienda(Controller):

    @route('/combos', type='http', auth='public', website=True, sitemap=_sitemap_combos)
    def combos(self, **_kwargs):
        """Los combos publicados en este sitio, a la venta (los agotados al final, con su etiqueta). Sin combos, no
        existe (404): el menú y la portada tampoco la enlazan."""
        website = request.website
        items = website._dcasa_combos_web()
        if not items:
            raise request.not_found()
        return request.render('dcasa_catalogo.pagina_combos', {
            'items': items,
            'combos_descripcion': f'Combos de {website.name}: varios productos juntos a un solo precio. Escoge las '
                                  f'tallas en la página de cada combo y pídelo en línea.',
        })


class CarritoCombos(Cart):

    @route()
    def add_to_cart(self, *args, **kwargs):
        valores = super().add_to_cart(*args, **kwargs)
        orden = request.cart
        armadas = orden._dcasa_combos_web_al_dia() if orden else None
        if armadas:
            # El aviso de «agregado» enseña el combo que quedó (el combo y sus piezas, como al agregar un combo).
            cantidades = {linea.id: linea.product_uom_qty for combo in armadas
                          for linea in combo | combo.linked_line_ids}
            aviso = valores.get('notification_info') or {}
            valores['notification_info'] = {
                **self._get_cart_notification_information(orden, cantidades),
                'warning': aviso.get('warning', ''),
            }
            valores['cart_quantity'] = orden.cart_quantity
        return valores

    @route()
    def update_cart(self, line_id, quantity, product_id=None, **kwargs):
        valores = super().update_cart(line_id, quantity, product_id=product_id, **kwargs)
        orden = request.cart
        if orden and orden._dcasa_combos_web_al_dia():
            # Se vuelve a pintar el carrito ya con el combo (y su aviso), como lo pinta la tienda.
            vista = request.env['ir.ui.view']
            valores.update({
                'cart_quantity': orden.cart_quantity,
                'cart_ready': orden._is_cart_ready(),
                'amount': orden.amount_total,
                'website_sale.cart_lines': vista._render_template('website_sale.cart_lines', {
                    'website_sale_order': orden,
                    'date': fields.Date.today(),
                    'suggested_products': orden._cart_accessories(),
                }),
                'website_sale.total': vista._render_template('website_sale.total', {'website_sale_order': orden}),
            })
            if 'minor_amount' in valores:
                valores['minor_amount'] = payment_utils.to_minor_currency_units(orden.amount_total, orden.currency_id)
        return valores

    def _cart_values(self, **post):
        orden = request.cart
        armado = bool(orden) and bool(orden._dcasa_combos_web_al_dia())
        valores = super()._cart_values(**post)
        if armado:
            # Lo que la página del carrito ya había calculado con las piezas sueltas (pago exprés y sugerencias).
            valores.update(self._get_express_shop_payment_values(orden))
            valores['suggested_products'] = orden._cart_accessories()
        return valores

