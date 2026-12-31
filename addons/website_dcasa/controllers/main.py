import json
from urllib.parse import urlencode

from werkzeug.exceptions import Forbidden

from odoo import http
from odoo.addons.account.controllers.terms import TermsController
from odoo.addons.dcasa_base.models.codigo_publico import normalizar_codigo_publico
from odoo.addons.dcasa_contactos.models import claves
from odoo.addons.website.controllers.main import Website
from odoo.addons.website_dcasa.models.black_weekend import RUTA as RUTA_BLACK_WEEKEND
from odoo.addons.website_dcasa.models.black_weekend import RUTA_PROMOCIONES
from odoo.addons.website_dcasa.models.buscador import sin_invalidos
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.fields import Domain
from odoo.http import request
from odoo.tools.json import scriptsafe as json_scriptsafe

# Ajustes › Sitio web › «Clientes que ya conocemos, sin cuenta» ('si' / 'no'; sin parámetro, 'si'). Viene de la rama
# mida/compra-invitado-dato-registrado (41217570); desde el 2026-12-19 con «Sí» la compra va a un contacto de compra
# sin cuenta DENTRO de la ficha (dcasa_contactos, compra_sin_cuenta.py), no a una ficha aparte.
PARAMETRO_INVITADO = 'website_dcasa.invitado_con_dato_registrado'

# Nombre de la tienda en las migas de los datos estructurados (Odoo escribe «All Products»
# en duro, sin traducir). Igual que la miga visible de la ficha.
MIGA_TIENDA = 'Todos los productos'

# Las existencias arrancan «sin confirmar» (dcasa_catalogo vende sin stock y confirma por
# WhatsApp): decirle a Google «InStock» u «OutOfStock» sería inventarlo. Cuando haya conteo
# real de inventario, poner True y la ficha vuelve a publicar la disponibilidad de Odoo.
PUBLICAR_DISPONIBILIDAD = False

# Páginas legales: el cuerpo es una plantilla propia (views/legal_templates.xml); título y
# descripción, aquí.
PAGINAS_LEGALES = {
    '/privacidad': {
        'titulo': 'Política de privacidad',
        'descripcion': 'Qué datos guarda Baby Caleb, para qué los usa, con quién los comparte '
                       '(incluida la inteligencia artificial) y cómo ejercer tus derechos.',
        'actualizado': '30 de diciembre de 2026',  # sección de Entrar con Google (dcasa_google); la fecha solo avanza
        'cuerpo': 'website_dcasa.privacidad_cuerpo',
    },
    '/terminos': {
        'titulo': 'Términos y condiciones',
        'descripcion': 'Cómo funcionan los precios, los pedidos y la atención de Baby Caleb en este sitio.',
        'actualizado': '1 de octubre de 2026',
        'cuerpo': 'website_dcasa.terminos_cuerpo',
    },
}


def _sin_disponibilidad(datos):
    """Quita ``availability`` de cualquier oferta del JSON-LD (también en ``hasVariant``)."""
    if isinstance(datos, list):
        return [_sin_disponibilidad(d) for d in datos]
    if isinstance(datos, dict):
        return {k: _sin_disponibilidad(v) for k, v in datos.items() if k != 'availability'}
    return datos


class DcasaCheckout(WebsiteSale):
    """Tienda para un cliente de Panamá.

    Dirección sin empresa ni VAT y con Panamá ya elegido; datos estructurados de la ficha sin
    disponibilidad inventada y con las migas en español.
    """

    def _get_shop_domain(self, search, *args, **kwargs):
        """El catálogo busca por su lado los precios del filtro: tampoco lleva lo que la base no acepta."""
        return super()._get_shop_domain(sin_invalidos(search), *args, **kwargs)

    def _check_cart(self, order_sudo):
        """Antes de pagar, el carrito toma el precio que rige ahora en los productos de la campaña del sitio (Odoo no
        vuelve a calcular líneas que ya estaban: una cama puesta antes del inicio o una corrección de precio de
        Gerencia se cobraría vieja hasta el cron horario)."""
        if order_sudo and order_sudo.state == 'draft':
            order_sudo._dcasa_campana_al_dia_si_hay()
        return super()._check_cart(order_sudo)

    def _prepare_product_values(self, product, category, **kwargs):
        valores = super()._prepare_product_values(product, category, **kwargs)
        if not PUBLICAR_DISPONIBILIDAD and valores.get('product_markup_data'):
            datos = json.loads(valores['product_markup_data'])
            valores['product_markup_data'] = json_scriptsafe.dumps(_sin_disponibilidad(datos), indent=2)
        return valores

    def _prepare_breadcrumb_markup_data(self, base_url, category, product_name):
        datos = super()._prepare_breadcrumb_markup_data(base_url, category, product_name)
        for miga in datos.get('itemListElement', []):
            if miga.get('position') == 1:
                miga['name'] = MIGA_TIENDA
        return datos

    def _prepare_address_form_values(self, *args, **kwargs):
        valores = super()._prepare_address_form_values(*args, **kwargs)
        valores['display_b2b_fields'] = False
        return valores

    def _get_default_country(self, order_sudo=False, **kwargs):
        pais = super()._get_default_country(order_sudo=order_sudo, **kwargs)
        return pais or request.website.company_id.country_id

    def _validate_address_values(self, address_values, partner_sudo, address_type, use_delivery_as_billing,
                                 required_fields, **kwargs):
        """Además de lo de Odoo: el celular bien escrito y el correo sin errores de dedo («¿quisiste decir…?»). Ahí le
        llegan su factura y cómo ver sus puntos (dcasa_contactos, 2026-10-16)."""
        invalidos, faltantes, mensajes = super()._validate_address_values(
            address_values, partner_sudo, address_type, use_delivery_as_billing, required_fields, **kwargs)
        Partner = request.env['res.partner'].sudo()
        errores = Partner._dcasa_errores_de_contacto(address_values.get('phone'), address_values.get('email'))
        for campo, mensaje in errores.items():
            if campo not in invalidos:
                invalidos.add(campo)
                mensajes.append(mensaje)
        # Sin cuenta, un celular o un correo que ya es de una ficha NO frena la compra (pedido del dueño, 2026-12-19:
        # una clienta de WhatsApp no pudo comprar). La dirección nueva queda en un contacto de compra sin cuenta que
        # cuelga de esa ficha (``_complete_address_values``): no ve ni cambia nada de ella. Solo queda el aviso de
        # siempre si el visitante EDITA la ficha suelta que ya creó y le pone el dato de otra (no se adivina).
        # Con el ajuste en «No», como antes del 2026-12-19: sin cuenta, un dato que ya es de una ficha se avisa en el
        # formulario (sin decir de quién es) y la compra no sigue.
        cart = request.cart
        if not partner_sudo and cart and cart._is_anonymous_cart() and not _invitado_con_dato_registrado():
            for campo, etiqueta in (('phone', 'celular'), ('email', 'correo'), ('vat', 'ruc')):
                valor = address_values.get(campo)
                if not valor or campo in invalidos:
                    continue
                ficha = Partner._dcasa_buscar_ficha(**{etiqueta: valor})
                if ficha:
                    invalidos.add(campo)
                    mensajes.append(Partner._dcasa_mensaje_duplicado(etiqueta, valor, ficha))
        if (partner_sudo and cart and request.env.user._is_public() and partner_sudo == cart.partner_id
                and partner_sudo._dcasa_es_ficha()):
            for campo, etiqueta in (('phone', 'celular'), ('email', 'correo'), ('vat', 'ruc')):
                valor = address_values.get(campo)
                if not valor or campo in invalidos:
                    continue
                clave = {'celular': claves.llave_telefono, 'correo': claves.llave_correo,
                         'ruc': claves.llave_vat}[etiqueta](valor)
                otra = clave and partner_sudo._dcasa_otra_ficha(etiqueta, clave)
                if otra:
                    invalidos.add(campo)
                    mensajes.append(Partner._dcasa_mensaje_duplicado(etiqueta, valor, otra))
        return invalidos, faltantes, mensajes

    def _complete_address_values(self, address_values, *args, order_sudo=False, **kwargs):
        """La primera dirección de quien compra sin cuenta: si su celular (o, si no, su correo) ya es de una ficha, la
        dirección se crea como contacto de compra sin cuenta de esa ficha (dcasa_contactos, compra_sin_cuenta.py). Lo
        que escribió es lo único que ve y lo que lleva su factura."""
        super()._complete_address_values(address_values, *args, order_sudo=order_sudo, **kwargs)
        # Un carrito anónimo es siempre de quien no entró (al entrar, el carrito pasa a su ficha).
        if not (order_sudo and order_sudo._is_anonymous_cart() and _invitado_con_dato_registrado()):
            return
        Partner = request.env['res.partner'].sudo()
        duena = Partner._dcasa_duena_del_dato(address_values.get('phone'), address_values.get('email'),
                                              address_values.get('vat'))
        if duena:
            address_values.update(Partner._dcasa_valores_compra_sin_cuenta(duena))

    def _create_or_update_address(self, partner_sudo, *args, **kwargs):
        nueva = not partner_sudo
        partner_sudo, respuesta = super()._create_or_update_address(partner_sudo, *args, **kwargs)
        if nueva and partner_sudo and partner_sudo.dcasa_compra_sin_cuenta:
            self._dcasa_anotar_compra_sin_cuenta(kwargs.get('order_sudo'), partner_sudo)
        return partner_sudo, respuesta

    def _create_new_address(self, address_values, address_type, use_delivery_as_billing, order_sudo):
        """El pago exprés crea la dirección por aquí: la misma regla (y la misma nota)."""
        partner_sudo = super()._create_new_address(address_values, address_type, use_delivery_as_billing, order_sudo)
        if partner_sudo.dcasa_compra_sin_cuenta:
            self._dcasa_anotar_compra_sin_cuenta(order_sudo, partner_sudo)
        return partner_sudo

    @staticmethod
    def _dcasa_anotar_compra_sin_cuenta(order_sudo, contacto):
        """Notas internas para el equipo (nunca las ve el cliente): en el pedido y en la ficha de la que cuelga."""
        ficha = contacto.parent_id
        if order_sudo:
            order_sudo.message_post(
                body=request.env._(
                    'Compra web sin cuenta: el celular o el correo que escribió ya era de un cliente («%(ficha)s»). '
                    'Lo que escribió quedó en su propio contacto, «%(contacto)s», dentro de esa ficha: el pedido y la '
                    'factura usan esos datos. No se le enseñó nada de la ficha ni se cambió. Si es la misma persona, '
                    'en ese contacto toca «Es la misma persona».', ficha=ficha.display_name, contacto=contacto.name),
                message_type='comment', subtype_xmlid='mail.mt_note')
        if ficha:
            ficha._dcasa_dejar_rastro(request.env._(
                'Compra web sin cuenta con su celular o su correo%(pedido)s: los datos de esa compra quedaron en el '
                'contacto «%(contacto)s».', pedido=f' ({order_sudo.name})' if order_sudo else '',
                contacto=contacto.name))

    @staticmethod
    def _dcasa_es_de_otra_compra(direccion, comercial):
        """¿Esa dirección es de una compra web sin cuenta que cuelga de la ficha ``comercial``? Hasta que el equipo diga
        que es la misma persona, puede ser de otra."""
        raiz = direccion.commercial_partner_id
        return raiz != comercial and raiz.dcasa_compra_sin_cuenta

    @http.route()
    def shop_update_address(self, partner_id, address_type='billing', **kw):
        """Odoo busca la dirección con ``sudo()`` entre todo lo que cuelga de la ficha: las reglas del portal
        (dcasa_contactos, portal_compra_sin_cuenta.xml) no alcanzan aquí. Con el número de una compra ajena, la cuenta
        de la ficha la ponía en su carrito y leía el nombre y la dirección en /shop/payment (aviso de D'CASA,
        2026-12-31)."""
        carrito = request.cart
        if carrito:
            direccion = request.env['res.partner'].sudo().browse(int(partner_id)).exists()
            if direccion and self._dcasa_es_de_otra_compra(direccion, carrito.partner_id.commercial_partner_id):
                raise Forbidden()
        return super().shop_update_address(partner_id, address_type=address_type, **kw)

    def _find_child_partner(self, commercial_partner_id, address):
        """El pago exprés reusa un contacto con la misma dirección: nunca el de una compra sin cuenta ajena. Si el
        primero que calza es de esos, se crea la dirección nueva (lo que hace Odoo cuando no encuentra ninguno)."""
        encontrado = super()._find_child_partner(commercial_partner_id, address)
        Partner = request.env['res.partner'].sudo()
        if encontrado and self._dcasa_es_de_otra_compra(Partner.browse(encontrado),
                                                        Partner.browse(commercial_partner_id)):
            return False
        return encontrado

    def _prepare_address_data(self, partner_sudo, **kwargs):
        """Sin las direcciones de una compra web sin cuenta que cuelgan de la ficha: son de otra compra (quizá de otra
        persona) hasta que el equipo confirme que es la misma persona."""
        datos = super()._prepare_address_data(partner_sudo, **kwargs)
        comercial = partner_sudo.commercial_partner_id

        for clave in ('billing_addresses', 'delivery_addresses'):
            if clave in datos:
                datos[clave] = datos[clave].filtered(
                    lambda direccion: not self._dcasa_es_de_otra_compra(direccion, comercial))
        return datos

    # Sin colgar al visitante de la ficha misma (revisión adversarial, 2026-10-17): si el pedido fuera de la ficha, Odoo
    # le enseñaría en el checkout las direcciones, los teléfonos y los correos de ESA persona, le dejaría editarlas y le
    # pondría la compra en su «Mi cuenta». Por eso el contacto de compra sin cuenta es su propia ficha comercial. Un
    # dato escrito en la tienda no prueba quién es la persona. Ver tests/test_privacidad_checkout.py.


def _invitado_con_dato_registrado():
    """¿Puede comprar sin cuenta quien escribe un celular o un correo que ya es de una ficha? De fábrica, sí."""
    return request.env['ir.config_parameter'].sudo().get_param(PARAMETRO_INVITADO, 'si') != 'no'


def _sitemap_black_weekend(env, rule, qs):
    """/promociones entra al sitemap solo mientras la campaña está activa y tiene productos."""
    website = env['website'].get_current_website()
    if (not qs or qs.lower() in RUTA_PROMOCIONES) and website._dcasa_black_weekend_activo() \
            and env['product.template'].search_count(website._dcasa_bw_dominio(), limit=1):
        yield {'loc': RUTA_PROMOCIONES}


class DcasaTienda(http.Controller):

    @http.route('/dcasa/carrito/agregar', type='http', auth='public', website=True, methods=['POST'],
                sitemap=False)
    def agregar_al_carrito(self, product_template_id=None, product_id=None, **kwargs):
        """«Agregar» de un clic desde la portada.

        Es un formulario normal (sin JavaScript), así funciona en cualquier teléfono.
        Productos con variantes van a su ficha para elegir, salvo que el formulario ya traiga la
        variante (``product_id``, p. ej. el color destacado de Black Weekend) y lo único que se
        elige en ese producto sea esa variante.
        """
        website = request.website
        try:
            producto_id = int(product_template_id or 0)
            variante_id = int(product_id or 0)
        except ValueError:
            return request.redirect('/shop')
        if not 0 < producto_id < 2**31 or not 0 <= variante_id < 2**31:  # fuera del rango de un id
            return request.redirect('/shop')
        # Buscar (no leer) respeta las reglas de acceso: un visitante solo encuentra lo publicado.
        producto = request.env['product.template'].search(Domain.AND([
            website._dcasa_dominio_publicado(), [('id', '=', producto_id)],
        ]), limit=1)
        if not producto:
            return request.redirect('/shop')
        if variante_id:
            variante = request.env['product.product'].search(
                [('id', '=', variante_id), ('product_tmpl_id', '=', producto.id)], limit=1)
            directa = bool(variante) and website._dcasa_variante_directa(producto, variante)
        else:
            variante = producto.product_variant_id
            directa = website._dcasa_compra_directa(producto)
        permitido = bool(variante) and variante._is_add_to_cart_allowed()  # precio cero, acceso a la tienda
        if not (permitido and directa):
            # Hay que elegir algo (variante, combo...) o la tienda no lo deja comprar así: a la ficha.
            return request.redirect(producto.website_url)
        carrito = request.cart or website._create_cart()
        carrito._cart_add(product_id=variante.id, quantity=1)
        return request.redirect('/shop/cart')

    @http.route(['/catalogo', '/tienda'], type='http', auth='public', website=True, sitemap=False)
    def catalogo(self, **kwargs):
        """Direcciones que la gente escribe o comparte («dcasapty.com/catalogo»): llevan al catálogo para siempre (301).
        Lo que traiga después del «?» (una búsqueda, una campaña) se conserva. Solo a /shop: no es una redirección
        abierta."""
        consulta = request.httprequest.query_string.decode('utf-8', 'replace')
        return request.redirect(f'/shop?{consulta}' if consulta else '/shop', code=301, local=True)

    @http.route('/codigo/<string:codigo>', type='http', auth='public', website=True, sitemap=False)
    def producto_por_codigo(self, codigo, **kwargs):
        """Lo que abre el QR de un producto: ``/codigo/DC-K7M4PX`` lleva a su ficha en la tienda.

        Solo productos publicados. Un código que no existe, que se regeneró o de un producto que no está en la
        tienda lleva a la tienda, sin decir cuál de los tres es. Solo redirige a una dirección propia."""
        normal = normalizar_codigo_publico(codigo)
        producto = request.env['product.template'].search(Domain.AND([
            request.website._dcasa_dominio_publicado(), [('dcasa_codigo_publico', '=', normal)],
        ]), limit=1) if normal else None
        return request.redirect(producto.website_url if producto else '/shop', code=302)

    @http.route(RUTA_BLACK_WEEKEND, type='http', auth='public', website=True, sitemap=False)
    def black_weekend_antes(self, **kwargs):
        """La dirección del Black Weekend de octubre (compartida en redes): lleva a la de la campaña."""
        return request.redirect(RUTA_PROMOCIONES, code=301)

    @http.route(RUTA_PROMOCIONES, type='http', auth='public', website=True, sitemap=_sitemap_black_weekend)
    def black_weekend(self, **kwargs):
        """Productos de la campaña del sitio (Black Friday, Black Weekend…). Fuera de sus fechas (o sin productos),
        no existe: 404."""
        website = request.website
        if not website._dcasa_black_weekend_activo():
            raise request.not_found()
        items = website._dcasa_bw_productos()
        if not items:
            raise request.not_found()
        return request.render('website_dcasa.pagina_black_weekend', {
            'items': items,
            'fechas': website._dcasa_bw_fechas(),
            'bw_descripcion': website._dcasa_bw_descripcion(items),
            'bw_json_ld': website._dcasa_bw_json_ld(items),
        })

    @http.route('/visitanos', type='http', auth='public', website=True, sitemap=True)
    def visitanos(self, **kwargs):
        """Contacto: Baby Caleb vende 100% en línea (sin tienda ni mapa): cobertura, horario y cómo escribirnos."""
        return request.render('website_dcasa.pagina_visitanos')

    # Las páginas de babycaleb.com (src/pages/*.tsx), con su contenido (content.json) y sus títulos (src/seo/rutas.ts).
    # Cada una es una plantilla de views/paginas_baby_caleb_templates.xml; nada de datos: lo que cambia (precios,
    # productos) vive en la tienda.
    @http.route('/beneficios', type='http', auth='public', website=True, sitemap=True)
    def beneficios(self, **kwargs):
        return request.render('website_dcasa.pagina_beneficios')

    @http.route('/historia', type='http', auth='public', website=True, sitemap=True)
    def historia(self, **kwargs):
        return request.render('website_dcasa.pagina_historia')

    @http.route('/tips', type='http', auth='public', website=True, sitemap=True)
    def tips(self, **kwargs):
        return request.render('website_dcasa.pagina_tips')

    @http.route('/como-comprar', type='http', auth='public', website=True, sitemap=True)
    def como_comprar(self, **kwargs):
        return request.render('website_dcasa.pagina_como_comprar')

    @http.route('/faq', type='http', auth='public', website=True, sitemap=True)
    def faq(self, **kwargs):
        return request.render('website_dcasa.pagina_faq')

    @http.route('/privacidad', type='http', auth='public', website=True, sitemap=True)
    def privacidad(self, **kwargs):
        """Política de privacidad (Ley 81 de 2019), con el uso de inteligencia artificial."""
        return request.render('website_dcasa.pagina_legal', dict(PAGINAS_LEGALES['/privacidad']))

    @http.route('/terminos', type='http', auth='public', website=True, sitemap=True)
    def terminos(self, **kwargs):
        return request.render('website_dcasa.pagina_legal', dict(PAGINAS_LEGALES['/terminos']))

    @http.route('/whatsapp', type='http', auth='public', website=True, sitemap=False)
    def whatsapp(self, texto=None, **kwargs):
        """Enlace estable a WhatsApp para los bloques editables del sitio.

        El editor guarda el HTML tal cual: un ``wa.me/<número>`` escrito en un bloque quedaría
        congelado. ``/whatsapp`` usa siempre el número configurado en el sitio. Solo redirige a
        WhatsApp (``api.whatsapp.com/send``) o a /contactus si no hay número: no es una redirección abierta.
        """
        url = request.website._dcasa_whatsapp_url((texto or '')[:300])
        return request.redirect(url, code=302, local=url.startswith('/'))


class BuscadorDcasa(Website):
    """La búsqueda general de Odoo (``/website/search``: una lista con fotos chiquitas y «Especifique un término de
    búsqueda») lleva al catálogo, que se ve como la tienda: fotos grandes, precio con «+ ITBMS» y el mismo botón de
    agregar. La cabecera ya busca ahí (views/buscador_templates.xml); esto cubre los enlaces viejos. Lo que busca otra
    cosa que productos (``/website/search/<tipo>``) sigue como en Odoo."""

    @http.route()
    def hybrid_list(self, page=1, search='', search_type='all', **kw):
        if search_type in ('all', 'products'):
            termino = (search or '').strip()[:100]
            return request.redirect('/shop?' + urlencode({'search': termino}) if termino else '/shop', code=302)
        return super().hybrid_list(page=page, search=search, search_type=search_type, **kw)


class TerminosDcasa(TermsController):
    """/terms de Odoo es una plantilla con términos inventados (en inglés: «payable within 21 days… interest») y la
    factura y el portal la enlazan. Lleva a los términos reales de D'CASA (/terminos)."""

    @http.route('/terms', type='http', auth='public', website=True, sitemap=False)
    def terms_conditions(self, **kwargs):
        return request.redirect('/terminos', code=301, local=True)
