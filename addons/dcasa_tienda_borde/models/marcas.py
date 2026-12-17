"""Qué cambios ensucian una página de la tienda del borde.

Solo se anota el id del producto (``dcasa.tienda.pendiente._dcasa_marcar``); nada se calcula aquí.
Las sobrescrituras de ``create``/``write``/``unlink`` no usan ``sudo()`` sobre el registro del
usuario: la marca se escribe aparte, en la tabla interna, al confirmar la transacción.
"""
from odoo import api, models

# Parámetros cuyo cambio se ve en el sitio: la ventana de Black Weekend (website_dcasa).
PREFIJO_PARAMETROS_SITIO = 'dcasa_black_weekend.'

# Campos de product.template que se ven en el sitio (ficha, tarjetas, JSON-LD, SEO).
CAMPOS_PLANTILLA = frozenset({
    'name', 'list_price', 'compare_list_price', 'is_published', 'website_published', 'website_id',
    'sale_ok', 'active', 'type', 'is_storable', 'allow_out_of_stock_order', 'image_1920',
    'description_ecommerce', 'description_sale', 'public_categ_ids', 'website_sequence',
    'website_meta_title', 'website_meta_description', 'website_meta_keywords', 'seo_name',
    'taxes_id', 'default_code', 'product_template_image_ids', 'attribute_line_ids',
    'optional_product_ids', 'website_ribbon_id', 'combo_ids',
    # Black Weekend (website_dcasa) y el combo del catálogo (dcasa_catalogo), que sale en su tarjeta.
    'dcasa_black_weekend', 'dcasa_bw_orden', 'dcasa_bw_variante_id', 'dcasa_combo',
    # El precio de campaña (website_dcasa, campana.py): su regla de tarifa ya marca, pero el tachado sale de aquí.
    'dcasa_campana_precio',
    # El código público (dcasa_base) sale en la ficha y en el mensaje de WhatsApp: si un administrador lo regenera,
    # la página guardada en el borde se vuelve a armar.
    'dcasa_codigo_publico',
    # La promoción por pares (dcasa_catalogo, precio_par.py) sale en la ficha: «Promoción: 2 cajas por $35.00».
    'dcasa_precio_par',
})
CAMPOS_VARIANTE = frozenset({
    'active', 'default_code', 'image_variant_1920', 'product_template_attribute_value_ids', 'lst_price',
    'website_published', 'is_published', 'dcasa_precio_par',
})
CAMPOS_CATEGORIA = frozenset({'name', 'parent_id', 'sequence', 'website_id', 'seo_name', 'image_1920'})
# Vistas QWeb (plantillas del sitio, ediciones con el constructor de sitios) y páginas/menús: el
# borde guarda el HTML entero de Odoo, cabecera y pie incluidos.
CAMPOS_VISTA = frozenset({'arch', 'arch_db', 'arch_fs', 'active', 'inherit_id', 'mode', 'priority', 'key'})
CAMPOS_SITIO = frozenset({
    'dcasa_whatsapp_number', 'shop_ppg', 'shop_default_sort', 'prevent_zero_price_sale',
    'show_line_subtotals_tax_selection', 'domain', 'name', 'company_id', 'social_instagram',
    'social_tiktok', 'social_facebook', 'homepage_url',
})


def _marcar(env, plantilla_ids, motivo):
    env['dcasa.tienda.pendiente']._dcasa_marcar(plantilla_ids, motivo)


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    def _dcasa_borde_partes_de_combo(self):
        """Las fichas de las opciones de estos combos de Odoo (``type = 'combo'``): su página sugiere el combo que las
        lleva, así que crear, publicar, renombrar o cambiarle las partes o el precio a un combo las ensucia también."""
        combos = self.filtered(lambda producto: producto.type == 'combo')
        return combos.sudo().combo_ids.combo_item_ids.product_id.product_tmpl_id

    @api.model_create_multi
    def create(self, vals_list):
        productos = super().create(vals_list)
        _marcar(self.env, productos.ids + productos._dcasa_borde_partes_de_combo().ids, 'producto nuevo')
        return productos

    def write(self, vals):
        toca = CAMPOS_PLANTILLA.intersection(vals)
        partes_antes = self._dcasa_borde_partes_de_combo() if toca else self.browse()
        resultado = super().write(vals)
        if toca:   # las de antes y las de ahora: si cambian las partes, la que sale del combo deja de sugerirlo
            partes = partes_antes | self._dcasa_borde_partes_de_combo()
            _marcar(self.env, self.ids + partes.ids, 'producto')
        return resultado

    def unlink(self):
        ids = self.ids + self._dcasa_borde_partes_de_combo().ids
        resultado = super().unlink()
        _marcar(self.env, ids, 'producto borrado')
        return resultado


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def write(self, vals):
        resultado = super().write(vals)
        if CAMPOS_VARIANTE.intersection(vals):
            _marcar(self.env, self.product_tmpl_id.ids, 'variante')
        return resultado


class ProductTemplateAttributeValue(models.Model):
    _inherit = 'product.template.attribute.value'

    def write(self, vals):
        resultado = super().write(vals)
        if {'price_extra', 'ptav_active'}.intersection(vals):
            _marcar(self.env, self.product_tmpl_id.ids, 'precio de variante')
        return resultado


def _paginas_de_grupos(env, grupos):
    """Los combos de Odoo activos que usan estos grupos de opciones y las fichas de sus opciones (vacío si ningún combo
    los usa: un grupo recién creado o que ya no sale en ningún combo no ensucia nada)."""
    grupos = grupos.sudo().exists()
    if not grupos:
        return []
    combos = env['product.template'].sudo().search([('type', '=', 'combo'), ('combo_ids', 'in', grupos.ids)])
    if not combos:
        return []
    return (combos | grupos.combo_item_ids.product_id.product_tmpl_id).ids


class ProductCombo(models.Model):
    """Los grupos de opciones de los combos de Odoo (Ventas › Productos › «Opciones de los combos»): su nombre, sus
    opciones y el precio extra de cada una salen en la página del combo, y las fichas de las opciones sugieren el
    combo. Los cambia el panel o Brian (``crear_combo`` y ``editar_combo``, dcasa_brian_tienda)."""
    _inherit = 'product.combo'

    @api.model_create_multi
    def create(self, vals_list):
        grupos = super().create(vals_list)
        _marcar(self.env, _paginas_de_grupos(self.env, grupos), 'opciones del combo')
        return grupos

    def write(self, vals):
        antes = _paginas_de_grupos(self.env, self)
        resultado = super().write(vals)
        _marcar(self.env, sorted(set(antes) | set(_paginas_de_grupos(self.env, self))), 'opciones del combo')
        return resultado

    def unlink(self):
        ids = _paginas_de_grupos(self.env, self)   # antes: sus opciones se borran en cascada, sin pasar por unlink
        resultado = super().unlink()
        _marcar(self.env, ids, 'opciones del combo')
        return resultado


class ProductComboItem(models.Model):
    """Cada opción de un grupo (la talla y su precio extra): agregarla, cambiarla o quitarla cambia la página del combo
    y la de la opción."""
    _inherit = 'product.combo.item'

    @api.model_create_multi
    def create(self, vals_list):
        opciones = super().create(vals_list)
        _marcar(self.env, _paginas_de_grupos(self.env, opciones.combo_id), 'opciones del combo')
        return opciones

    def write(self, vals):
        antes = _paginas_de_grupos(self.env, self.combo_id)
        resultado = super().write(vals)
        _marcar(self.env, sorted(set(antes) | set(_paginas_de_grupos(self.env, self.combo_id))), 'opciones del combo')
        return resultado

    def unlink(self):
        ids = _paginas_de_grupos(self.env, self.combo_id)
        resultado = super().unlink()
        _marcar(self.env, ids, 'opciones del combo')
        return resultado


class ProductPublicCategory(models.Model):
    _inherit = 'product.public.category'

    @api.model_create_multi
    def create(self, vals_list):
        categorias = super().create(vals_list)
        _marcar(self.env, [0], 'categoría')
        return categorias

    def write(self, vals):
        resultado = super().write(vals)
        if CAMPOS_CATEGORIA.intersection(vals):
            _marcar(self.env, [0], 'categoría')
        return resultado

    def unlink(self):
        resultado = super().unlink()
        _marcar(self.env, [0], 'categoría')
        return resultado


class Website(models.Model):
    _inherit = 'website'

    def write(self, vals):
        resultado = super().write(vals)
        if CAMPOS_SITIO.intersection(vals):
            _marcar(self.env, [0], 'ajustes del sitio')
        return resultado


class DcasaCampana(models.Model):
    """La campaña del sitio (website_dcasa): nombre, frase y fechas salen en la portada, su página y el menú."""
    _inherit = 'dcasa.campana'

    @api.model_create_multi
    def create(self, vals_list):
        registros = super().create(vals_list)
        _marcar(self.env, [0], 'campaña del sitio')
        registros._dcasa_borde_programar()
        return registros

    def _dcasa_borde_programar(self):
        """La vigilancia de la campaña corre justo al empezar y al terminar (no a la hora siguiente)."""
        cron = self.env.ref('dcasa_tienda_borde.cron_vigilar_black_weekend', raise_if_not_found=False)
        if cron:
            for momento in self._dcasa_campana_momentos():
                cron.sudo()._trigger(at=momento)

    def write(self, vals):
        resultado = super().write(vals)
        if {'name', 'frase', 'fecha_inicio', 'fecha_fin', 'website_id'} & set(vals):
            _marcar(self.env, [0], 'campaña del sitio')
        if {'fecha_inicio', 'fecha_fin'} & set(vals):
            self._dcasa_borde_programar()
        return resultado

    def unlink(self):
        resultado = super().unlink()
        _marcar(self.env, [0], 'campaña del sitio')
        return resultado


class IrConfigParameter(models.Model):
    _inherit = 'ir.config_parameter'

    def _dcasa_toca_el_sitio(self, claves):
        return any((clave or '').startswith(PREFIJO_PARAMETROS_SITIO) for clave in claves)

    @api.model_create_multi
    def create(self, vals_list):
        parametros = super().create(vals_list)
        if self._dcasa_toca_el_sitio(parametros.mapped('key')):
            _marcar(self.env, [0], 'black weekend')
        return parametros

    def write(self, vals):
        claves = self.mapped('key') + [vals.get('key')]
        resultado = super().write(vals)
        if self._dcasa_toca_el_sitio(claves):
            _marcar(self.env, [0], 'black weekend')
        return resultado

    def unlink(self):
        toca = self._dcasa_toca_el_sitio(self.mapped('key'))
        resultado = super().unlink()
        if toca:
            _marcar(self.env, [0], 'black weekend')
        return resultado


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    # Todo movimiento validado (recepción, entrega, ajuste de inventario) y toda reserva pasan
    # por estos dos métodos privados: la disponibilidad pública sale de ahí.
    @api.model
    def _update_available_quantity(self, product_id, location_id, *args, **kwargs):
        resultado = super()._update_available_quantity(product_id, location_id, *args, **kwargs)
        _marcar(self.env, _con_sus_combos(self.env, product_id), 'existencias')
        return resultado

    @api.model
    def _update_reserved_quantity(self, product_id, location_id, *args, **kwargs):
        resultado = super()._update_reserved_quantity(product_id, location_id, *args, **kwargs)
        _marcar(self.env, _con_sus_combos(self.env, product_id), 'reserva')
        return resultado


def _con_sus_combos(env, variante):
    """La ficha de la variante y la de los combos activos que la llevan como opción: la etiqueta de un combo («Quedan
    pocas», «Agotado») sale de las existencias de sus partes, así que se ensucia cuando ellas cambian."""
    ids = variante.product_tmpl_id.ids
    opciones = env['product.combo.item'].sudo().search([('product_id', 'in', variante.ids)])
    if opciones:
        ids += env['product.template'].sudo().search(
            [('type', '=', 'combo'), ('combo_ids', 'in', opciones.combo_id.ids)]).ids
    return ids


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _action_confirm(self):
        resultado = super()._action_confirm()
        _marcar(self.env, self.order_line.product_id.product_tmpl_id.ids, 'venta confirmada')
        return resultado

    def _action_cancel(self):
        resultado = super()._action_cancel()
        _marcar(self.env, self.order_line.product_id.product_tmpl_id.ids, 'venta cancelada')
        return resultado


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _post(self, soft=True):
        publicados = super()._post(soft=soft)
        # Las facturas cargadas del sistema anterior no cambian lo que se ve en la tienda.
        plantillas = publicados.filtered(lambda m: m.is_invoice(include_receipts=True) and not m.dcasa_historica) \
            .invoice_line_ids.product_id.product_tmpl_id
        _marcar(self.env, plantillas.ids, 'factura')
        return publicados


class IrUiView(models.Model):
    _inherit = 'ir.ui.view'

    @api.model_create_multi
    def create(self, vals_list):
        vistas = super().create(vals_list)
        if vistas.filtered(lambda v: v.type == 'qweb'):
            _marcar(self.env, [0], 'plantilla')
        return vistas

    def write(self, vals):
        qweb = bool(self.filtered(lambda v: v.type == 'qweb'))
        resultado = super().write(vals)
        if qweb and CAMPOS_VISTA.intersection(vals):
            _marcar(self.env, [0], 'plantilla')
        return resultado

    def unlink(self):
        qweb = bool(self.filtered(lambda v: v.type == 'qweb'))
        resultado = super().unlink()
        if qweb:
            _marcar(self.env, [0], 'plantilla')
        return resultado


# Menú, páginas y tarifas: cualquier cambio puede verse en todo el sitio (cabecera, precios).
class WebsiteMenu(models.Model):
    _inherit = 'website.menu'

    @api.model_create_multi
    def create(self, vals_list):
        registros = super().create(vals_list)
        _marcar(self.env, [0], 'menú')
        return registros

    def write(self, vals):
        resultado = super().write(vals)
        _marcar(self.env, [0], 'menú')
        return resultado

    def unlink(self):
        resultado = super().unlink()
        _marcar(self.env, [0], 'menú')
        return resultado


class WebsitePage(models.Model):
    _inherit = 'website.page'

    @api.model_create_multi
    def create(self, vals_list):
        registros = super().create(vals_list)
        _marcar(self.env, [0], 'página')
        return registros

    def write(self, vals):
        resultado = super().write(vals)
        _marcar(self.env, [0], 'página')
        return resultado

    def unlink(self):
        resultado = super().unlink()
        _marcar(self.env, [0], 'página')
        return resultado


class ProductPricelistItem(models.Model):
    _inherit = 'product.pricelist.item'

    @api.model_create_multi
    def create(self, vals_list):
        registros = super().create(vals_list)
        _marcar(self.env, [0], 'tarifa')
        return registros

    def write(self, vals):
        resultado = super().write(vals)
        _marcar(self.env, [0], 'tarifa')
        return resultado

    def unlink(self):
        resultado = super().unlink()
        _marcar(self.env, [0], 'tarifa')
        return resultado


class DcasaPortadaDiapositiva(models.Model):
    """El carrusel de la portada (website_dcasa, models/portada.py): elegir, quitar o reordenar sus productos cambia el
    HTML de la portada que guarda el borde."""
    _inherit = 'dcasa.portada.diapositiva'

    @api.model_create_multi
    def create(self, vals_list):
        registros = super().create(vals_list)
        _marcar(self.env, [0], 'carrusel de la portada')
        return registros

    def write(self, vals):
        resultado = super().write(vals)
        if {'product_tmpl_id', 'sequence', 'website_id'} & set(vals):
            _marcar(self.env, [0], 'carrusel de la portada')
        return resultado

    def unlink(self):
        resultado = super().unlink()
        _marcar(self.env, [0], 'carrusel de la portada')
        return resultado


class DcasaPortadaAjustes(models.Model):
    """Los segundos que dura cada foto del hero (website_dcasa, models/portada.py): van en el HTML de la portada que
    guarda el borde, así que cambiarlos la regenera (como elegir o reordenar sus productos)."""
    _inherit = 'dcasa.portada.ajustes'

    @api.model_create_multi
    def create(self, vals_list):
        registros = super().create(vals_list)
        _marcar(self.env, [0], 'carrusel de la portada')
        return registros

    def write(self, vals):
        resultado = super().write(vals)
        if {'segundos', 'website_id'} & set(vals):
            _marcar(self.env, [0], 'carrusel de la portada')
        return resultado

    def unlink(self):
        resultado = super().unlink()
        _marcar(self.env, [0], 'carrusel de la portada')
        return resultado


# Lo que se ve de un reel en la portada (website_dcasa, models/reels.py): su orden, su texto, su enlace, su portada y
# si está activo. ``portada_chica`` se calcula de ``portada`` y no pasa por ``write``.
CAMPOS_REEL = frozenset({'sequence', 'website_id', 'titulo', 'url', 'portada', 'active'})


class DcasaReelsAjustes(models.Model):
    """El interruptor de los reels de Instagram de la portada (website_dcasa, models/reels.py): encender o apagar la
    sección cambia el HTML de la portada que guarda el borde, así que la regenera (como el carrusel)."""
    _inherit = 'dcasa.reels.ajustes'

    @api.model_create_multi
    def create(self, vals_list):
        registros = super().create(vals_list)
        _marcar(self.env, [0], 'reels de la portada')
        return registros

    def write(self, vals):
        resultado = super().write(vals)
        if {'mostrar', 'website_id', 'reel_ids'} & set(vals):
            _marcar(self.env, [0], 'reels de la portada')
        return resultado

    def unlink(self):
        resultado = super().unlink()
        _marcar(self.env, [0], 'reels de la portada')
        return resultado


class DcasaReel(models.Model):
    """Cada reel de la portada: agregarlo, cambiarle la portada, el enlace, el texto o el orden, apagarlo o quitarlo
    cambia la portada guardada en el borde."""
    _inherit = 'dcasa.reel'

    @api.model_create_multi
    def create(self, vals_list):
        registros = super().create(vals_list)
        _marcar(self.env, [0], 'reels de la portada')
        return registros

    def write(self, vals):
        resultado = super().write(vals)
        if CAMPOS_REEL & set(vals):
            _marcar(self.env, [0], 'reels de la portada')
        return resultado

    def unlink(self):
        resultado = super().unlink()
        _marcar(self.env, [0], 'reels de la portada')
        return resultado
