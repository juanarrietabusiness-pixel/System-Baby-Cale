from odoo import api, fields, models
from odoo.addons.dcasa_base.disponibilidad import AGOTADO, DISPONIBLE, POCAS, etiqueta_existencias
from odoo.fields import Domain

# Lo que lee el cliente en la ficha de la tienda (nunca el número de existencias).
TEXTOS_DISPONIBILIDAD = {DISPONIBLE: 'Disponible', POCAS: 'Quedan pocas', AGOTADO: 'Agotado'}
# De peor a mejor: la de un combo es la peor de sus partes; la de una parte, la mejor de sus opciones.
ORDEN_ETIQUETAS = (AGOTADO, POCAS, DISPONIBLE)


def _mejor_etiqueta(etiquetas):
    """La mejor de unas etiquetas (``agotado`` si no hay ninguna)."""
    return max(etiquetas, key=ORDEN_ETIQUETAS.index, default=AGOTADO)


def orden_de_variante(variante):
    """Clave para ordenar las variantes como la tienda ordena sus tallas y colores (RN, P, S, M, L, G, XL, XXL: el orden
    de los atributos y de sus valores), no como Odoo, que las ordena por código (NAT-L, NAT-M, NAT-RN…)."""
    valores = variante.product_template_attribute_value_ids.sorted(
        lambda v: (v.attribute_id.sequence, v.attribute_id.id))
    return tuple(clave for v in valores for clave in (v.product_attribute_value_id.sequence,
                                                       v.product_attribute_value_id.id)) + (variante.id,)


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    dcasa_medidas = fields.Char(
        string='Medidas',
        help='Tal como vienen impresas en la foto del proveedor, p. ej. «Ancho × Fondo × Alto: 80 × 40 × 120 cm». '
             'Se muestran en la ficha de la tienda.')
    dcasa_combo = fields.Char(
        string='Precio en combo o el par',
        help='Texto del Excel de precios, p. ej. «Combo con colchón $349.99» o «El par (-10%) $28.78». '
             'Se muestra en la ficha separado del precio.')
    # El «A la mano» de Odoo se calcula al vuelo y por eso la lista de productos no lo puede ordenar, agrupar ni sumar
    # por categoría. Este es el mismo número guardado en el producto: marketing ordena por mayor o menor stock, y
    # combinado con la categoría y el precio, elige qué empujar en una campaña. Se recalcula solo cuando cambia
    # una existencia (entrada, venta, ajuste) y vale 0 si el producto no controla inventario.
    # La «Presentación» de cada variante (unidades por caja, rango de peso…) vive en ``product.product``; aquí se ve
    # y se edita cuando el producto tiene una sola variante, como la referencia interna de Odoo.
    dcasa_presentacion = fields.Char(
        string='Presentación', compute='_compute_dcasa_presentacion', inverse='_inverse_dcasa_presentacion',
        help='Cómo lo describe la lista del dueño, tal cual: unidades por caja, rango de peso, color. Con varias '
             'tallas o medidas, cada variante tiene la suya.')
    dcasa_stock = fields.Float(
        string='Stock', compute='_compute_dcasa_stock', store=True, digits=(16, 0), aggregator='sum',
        help='Unidades en existencia (bodega y tienda) de todas sus medidas y colores. Se guarda en el producto para '
             'poder ordenar y filtrar la lista. Es el mismo número que «A la mano»; 0 si no controla inventario.')

    # Lista de Productos «por variante» (pedido del dueño, 2026-12-01): el Stock de la fila suma todas las tallas y
    # colores, y 100 pueden ser 99 de una y 1 de otra. Con el interruptor «Por variante» encendido (dcasa_interfaz,
    # js/variantes_en_lista.js), la fila se abre en una subfila por variante con lo suyo. La pantalla lee este campo
    # solo con el interruptor encendido y para toda la página a la vez: unas pocas consultas, no una por producto.
    # Brian lo dice con ``ver_existencias_por_variante`` (dcasa_brian).
    dcasa_existencias_variantes = fields.Json(
        string='Existencias por variante', compute='_compute_dcasa_existencias_variantes',
        help='Una fila por variante (talla, medida o color) de los productos que controlan inventario y tienen más de '
             'una: nombre de la variante, código, precio y unidades en existencia (las mismas que suma «Stock»).')
    # El video del producto (pedido del dueño de Baby Caleb, 2026-12-17): un MP4 corto (hasta 16 MB, el tope de
    # WhatsApp) que Caleb manda por el chat cuando la clienta pide verlo de verdad. Lo pone Brian por el MCP desde un
    # enlace https (``poner_video_producto``, dcasa_conversaciones). Vive en un adjunto (R2 con dcasa_adjuntos_r2) y
    # Odoo lo sirve en ``/web/content/product.template/<id>/dcasa_video`` SOLO si el producto está publicado (website:
    # ``_can_return_content``). Sin ``groups`` a propósito: con grupos, la tienda no lo serviría a nadie de afuera.
    dcasa_video = fields.Binary(
        string='Video del producto', attachment=True, copy=False,
        help='Video MP4 corto del producto (hasta 16 MB). El asistente lo manda por el chat cuando la clienta pide '
             'verlo; solo sale si el producto está publicado en la web. Se pone y se quita con Brian.')

    @api.depends('is_storable', 'product_variant_ids.active', 'product_variant_ids.stock_quant_ids.quantity',
                 'product_variant_ids.stock_quant_ids.location_id.usage')
    def _compute_dcasa_stock(self):
        controlados = self.filtered('is_storable')
        (self - controlados).dcasa_stock = 0.0
        if not controlados:
            return
        # Sin contexto ni usuario: lo que dice la existencia real, no lo que una pantalla filtró (bodega o ubicación).
        por_variante = {
            producto.id: cantidad
            for producto, cantidad in self.env['stock.quant'].sudo()._read_group(
                [('product_id.product_tmpl_id', 'in', controlados.ids), ('location_id.usage', '=', 'internal')],
                ['product_id'], ['quantity:sum'])}
        for plantilla in controlados:
            plantilla.dcasa_stock = sum(
                por_variante.get(variante.id, 0.0) for variante in plantilla.product_variant_ids)

    @api.depends('product_variant_ids.dcasa_presentacion')
    def _compute_dcasa_presentacion(self):
        for plantilla in self:
            unica = plantilla.product_variant_ids if len(plantilla.product_variant_ids) == 1 else None
            plantilla.dcasa_presentacion = unica.dcasa_presentacion if unica else False

    def _inverse_dcasa_presentacion(self):
        for plantilla in self:
            if len(plantilla.product_variant_ids) == 1:
                plantilla.product_variant_ids.dcasa_presentacion = plantilla.dcasa_presentacion

    def _dcasa_video_adjunto(self):
        """El adjunto del video (``dcasa_video``) o un conjunto vacío. Con sudo: los adjuntos de un campo los guarda
        Odoo así, y aquí solo se mira si existe (quien lo lee de verdad pasa por ``/web/content`` y sus permisos)."""
        self.ensure_one()
        return self.env['ir.attachment'].sudo().search([
            ('res_model', '=', 'product.template'), ('res_id', '=', self.id), ('res_field', '=', 'dcasa_video')],
            limit=1)

    def _dcasa_video_url(self, base=''):
        """La dirección del video para quien lo manda (Caleb) o ``None`` si no tiene. Lleva la versión del archivo
        (``unique``): al cambiar el video cambia la dirección, y Meta o el teléfono no se quedan con el de antes. Solo
        abre si el producto está publicado (ver ``dcasa_video``)."""
        adjunto = self._dcasa_video_adjunto()
        if not adjunto:
            return None
        version = (adjunto.checksum or str(adjunto.id))[:16]
        return f'{base}/web/content/product.template/{self.id}/dcasa_video/video.mp4?unique={version}'

    def _dcasa_presentaciones(self):
        """``[(variante, texto)]`` de las variantes activas que tienen su presentación (para la ficha de la tienda).

        En el orden de las tallas de la tienda (RN, P, S, M, L, G, XL, XXL: el orden de los valores del atributo), no
        en el del código (NAT-L, NAT-M, NAT-RN…), que es como Odoo ordena las variantes.
        """
        self.ensure_one()
        variantes = self.sudo().product_variant_ids.sorted(orden_de_variante)
        return [(v, v.dcasa_presentacion) for v in variantes if v.dcasa_presentacion]

    # «A la mano» y «Previsto» cambian con el almacén o la ubicación de la pantalla, como en Odoo.
    @api.depends_context('uid', 'allowed_company_ids', 'warehouse_id', 'location')
    def _compute_dcasa_existencias_variantes(self):
        filas = self._dcasa_existencias_por_variante()
        for plantilla in self:
            plantilla.dcasa_existencias_variantes = filas.get(plantilla.id, False)

    def _dcasa_existencias_por_variante(self):
        """``{id de la plantilla: [fila por variante]}`` de las que controlan inventario y tienen dos variantes o más.

        Cada fila: ``id``, ``nombre`` (solo lo que la distingue: «M», «Rosado, M»), ``codigo``, ``barras``, ``precio``
        (el de la variante, con su extra), ``stock`` (lo mismo que suma ``dcasa_stock``: todas las bodegas, sin filtro
        de pantalla) y, para quien ve inventario, ``a_la_mano`` y ``previsto`` como las columnas de Odoo. Las variantes
        en el orden de la tienda (``orden_de_variante``: RN, P, M, G…), no por código. Todo de una vez para el
        conjunto: una lectura de existencias y una de cantidades de Odoo, sin importar cuántos productos sean.
        """
        con_variantes = self.filtered(lambda p: p.is_storable and p.product_variant_count > 1)
        if not con_variantes:
            return {}
        variantes = con_variantes.product_variant_ids
        stock = {
            producto.id: cantidad
            for producto, cantidad in self.env['stock.quant'].sudo()._read_group(
                [('product_id', 'in', variantes.ids), ('location_id.usage', '=', 'internal')],
                ['product_id'], ['quantity:sum'])}
        # «A la mano» y «Previsto» como los calcula Odoo (con el almacén de la pantalla, si lo hay), de una vez para
        # todas las variantes; solo para quien ve esas columnas (grupo de inventario).
        ve_inventario = self.env.user.has_group('stock.group_stock_user')
        cantidades = {
            fila['id']: fila for fila in variantes.read(['qty_available', 'virtual_available'])
        } if ve_inventario else {}
        resultado = {}
        for plantilla in con_variantes:
            filas = []
            for variante in plantilla.product_variant_ids.sorted(orden_de_variante):
                fila = {
                    'id': variante.id,
                    'nombre': variante.product_template_attribute_value_ids._get_combination_name()
                    or variante.display_name,
                    'codigo': variante.default_code or '',
                    'barras': variante.barcode or '',
                    'precio': variante.lst_price,
                    'stock': stock.get(variante.id, 0.0),
                }
                if variante.id in cantidades:
                    fila['a_la_mano'] = cantidades[variante.id]['qty_available']
                    fila['previsto'] = cantidades[variante.id]['virtual_available']
                filas.append(fila)
            resultado[plantilla.id] = filas
        return resultado

    def _dcasa_disponibilidad(self, variante=None):
        """``disponible`` / ``pocas`` / ``agotado`` de este producto (o de una de sus medidas) para el cliente.

        Lo que dicen Juan y la ficha de la tienda: la regla de ``dcasa_base/disponibilidad.py`` con las unidades
        libres (en existencia menos lo reservado) de la medida elegida o, sin medida, de todas; el umbral de «pocas»
        es el del producto (5 si no se cambió). Nunca el número.
        """
        self.ensure_one()
        plantilla = self.sudo()
        if plantilla.type == 'combo':
            return plantilla._dcasa_disponibilidad_combo()
        if not plantilla.is_storable:
            return etiqueta_existencias(0, controla_inventario=False)
        variantes = variante.sudo() if variante else plantilla.product_variant_ids
        libres = sum(max(v.free_qty, 0.0) for v in variantes)
        return etiqueta_existencias(libres, umbral=plantilla.available_threshold)

    def _dcasa_partes_del_combo(self):
        """Las partes de un producto «Combo» de Odoo (pedido del dueño, 2026-12-17: Caleb, la ficha y Brian dicen lo
        mismo). Una por grupo (``product.combo``, p. ej. «Pañal» y «Wipes»), con sus opciones (las variantes que la
        clienta escoge, p. ej. las tallas, en el orden de la tienda) y la etiqueta de cada una; la de la parte es la
        mejor de sus opciones. Una opción archivada o que no se vende cuenta como agotada. Nunca el número.

        ``[{'nombre': 'Pañal', 'disponibilidad': 'pocas', 'opciones': [{'variante': product.product, 'talla': 'S',
        'extra': 0.0, 'disponibilidad': 'pocas'}, …]}, …]``; ``[]`` si no es un combo."""
        self.ensure_one()
        plantilla = self.sudo()
        if plantilla.type != 'combo':
            return []
        partes = []
        for grupo in plantilla.combo_ids.sorted(lambda g: (g.sequence, g.id)):
            opciones = []
            items = grupo.combo_item_ids.with_context(active_test=False)
            for item in items.sorted(lambda i: orden_de_variante(i.product_id)):
                variante = item.product_id
                if not (variante.active and variante.product_tmpl_id.active and variante.sale_ok):
                    estado = AGOTADO
                else:
                    estado = variante.product_tmpl_id._dcasa_disponibilidad(variante)
                talla = variante.product_template_attribute_value_ids._get_combination_name()
                opciones.append({'variante': variante, 'talla': talla or '', 'extra': item.extra_price,
                                 'disponibilidad': estado})
            partes.append({'nombre': grupo.name, 'opciones': opciones,
                           'disponibilidad': _mejor_etiqueta(o['disponibilidad'] for o in opciones)})
        return partes

    def _dcasa_disponibilidad_combo(self, elegidas=None):
        """La etiqueta de un combo: la peor de sus partes (si a una parte no le queda ninguna opción, el combo está
        agotado). Con ``elegidas`` (las variantes que escogió la clienta, p. ej. la talla S), en cada parte cuenta la
        escogida; en las demás, la mejor. Sin partes, agotado: no se puede vender."""
        partes = self._dcasa_partes_del_combo()
        if not partes:
            return AGOTADO
        elegidas = elegidas or self.env['product.product']
        etiquetas = []
        for parte in partes:
            escogidas = [o['disponibilidad'] for o in parte['opciones'] if o['variante'] in elegidas]
            etiquetas.append(_mejor_etiqueta(escogidas) if escogidas else parte['disponibilidad'])
        return min(etiquetas, key=ORDEN_ETIQUETAS.index)

    def _dcasa_disponibilidad_ficha(self, variante=None):
        """Lo que pinta la ficha de la tienda: ``{'estado': 'pocas', 'texto': 'Quedan pocas'}``."""
        estado = self._dcasa_disponibilidad(variante or None)
        return {'estado': estado, 'texto': TEXTOS_DISPONIBILIDAD[estado]}

    def _get_additionnal_combination_info(self, product_or_template, quantity, uom, date, website):
        """Al cambiar de medida (y al abrir la ficha) el JavaScript de Odoo pide esta información: lleva la etiqueta
        de la medida elegida y ``disponibilidad.js`` la repinta. Solo en ese pedido de la ficha (el que marca
        ``website_sale_stock``): el catálogo de Meta y Black Weekend usan esta misma función por cada variante y no
        necesitan contar existencias."""
        info = super()._get_additionnal_combination_info(product_or_template, quantity, uom, date, website)
        if website and self.env.context.get('website_sale_stock_get_quantity'):
            variante = product_or_template if product_or_template.is_product_variant else None
            plantilla = variante.product_tmpl_id if variante else product_or_template
            ficha = plantilla._dcasa_disponibilidad_ficha(variante)
            info.update(dcasa_disponibilidad=ficha['estado'], dcasa_disponibilidad_texto=ficha['texto'])
        return info


class ProductProduct(models.Model):
    _inherit = 'product.product'

    dcasa_presentacion = fields.Char(
        string='Presentación',
        help='Cómo lo describe la lista del dueño, tal cual: unidades por caja, rango de peso, color '
             '(p. ej. «Pañal Nateen Talla M de cierre — caja de 144 (8–19 lbs / 4–9 kg)»).')

    def _dcasa_combos_que_lo_llevan(self):
        """Los productos «Combo» activos y a la venta que llevan alguna de estas variantes como opción (para sugerir el
        combo en la ficha, el carrito y Caleb). Quien llama filtra lo publicado en su sitio y lo agotado."""
        items = self.env['product.combo.item'].sudo().search([('product_id', 'in', self.ids)])
        if not items:
            return self.env['product.template']
        # «active» va escrito: con ``active_test=False`` en el contexto, un combo archivado no se cuela.
        return self.env['product.template'].sudo().search(
            [('type', '=', 'combo'), ('sale_ok', '=', True), ('active', '=', True),
             ('combo_ids', 'in', items.combo_id.ids)])

    @api.model
    def _search_display_name(self, operator, value):
        """«colchón queen» encuentra el colchón en tamaño Queen: cada palabra puede estar en el
        nombre, la referencia o el tamaño (en Odoo, la frase entera tenía que estar en el nombre)."""
        palabras = value.split() if operator == 'ilike' and isinstance(value, str) else []
        if len(palabras) < 2:
            return super()._search_display_name(operator, value)
        buscar = super()._search_display_name
        return Domain.AND([
            Domain.OR([
                buscar('ilike', palabra),
                [('product_template_attribute_value_ids.name', 'ilike', palabra)],
            ])
            for palabra in palabras
        ])
