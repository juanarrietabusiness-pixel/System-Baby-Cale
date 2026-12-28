{
    'name': "D'CASA Panamá — Sitio web",
    'summary': "Sitio web y tienda con la marca de Baby Caleb, mantenido desde el código (sin constructor)",
    'description': """
Sitio web sobre el constructor de sitios y el eCommerce de Odoo (copia de Baby Caleb de la plantilla de D'CASA):

* Marca de Baby Caleb (docs/MARCA_BABY_CALEB.md, 2026-11-19): crema #F9F6ED, navy #1B3246,
  naranja #EE924A y verde #91C9A2, Montserrat y botones en pastilla, cargados como paleta
  del sitio: se pueden ajustar desde el editor sin tocar código.
* Portada en el orden de babycaleb.com: hero crema con la foto del bebé, los cuatro sellos,
  la banda verde de educación, el carril de productos con precio y «Agregar» en un clic, lo
  que dicen las mamás, Socios, la cobertura, la banda verde final y las preguntas frecuentes.
* Ficha de producto con WhatsApp del producto, sellos de confianza y botón fijo en el
  celular; tienda a 4 columnas; datos estructurados y SEO local.
* Pie de página con los datos reales y botón flotante de WhatsApp, sin el crédito de Odoo.
* La pastilla de vidrio crema de babycaleb.com en todas las páginas (la marca escrita, el
  menú, el carrito, la búsqueda y la cuenta) y cabeceras de página crema (legales, cuenta).
* Animaciones de entrada (secciones y titulares) y
  opiniones reales de Google en una cinta en movimiento (data/resenas.json).
* Fotos de producto en WebP (y JPEG de respaldo) al ancho justo: ``/dcasa/img/...``,
  generadas una vez y cacheadas un año en el borde (models/imagen.py).
* Enlaces al programa Socios D'CASA (/socios): puntos, referidos y premios.
* Búsqueda (lote 1 de la web, 2026-11-13): la lupa también a la vista en el celular; la caja de la cabecera
  busca en el catálogo (/shop?search=…, con fotos grandes, «+ ITBMS» y el botón de agregar) y una tilde ya no
  da «no coincidió…»; sin resultados ofrece las categorías y WhatsApp. /catalogo y /tienda llevan al catálogo
  (301). Las páginas para entrar y los resultados de búsqueda no salen en Google (noindex). Carrito vacío en
  tuteo y la foto de la ficha en grande con el dedo (models/buscador.py, views/buscador_templates.xml).
* Visítanos y opiniones (lote 2 de la web, 2026-11-13): el horario de la tienda en una tabla y en el pie, sacado
  de un solo lugar (el gancho ``website._dcasa_horario_tienda``, que llena dcasa_conversaciones con los Ajustes de
  Juan); el mapa de Google solo con las cookies aceptadas o al tocar «Ver el mapa»; opiniones de productos de
  quien los compró y pagó, publicadas solo si Gerencia las aprueba (models/resena.py), con estrellas en la ficha y
  ``aggregateRating`` solo con las publicadas.
* Black Weekend: banda en la portada, página /black-weekend y etiqueta en las tarjetas de los
  productos marcados, solo dentro de la ventana de la campaña (models/black_weekend.py).
* Portada (2026-11-16): las fotos del hero con productos propios que Gerencia elige y ordena en
  Sitio web › Carrusel de la portada (vacío = la foto del bebé) (models/portada.py).
* Reels de Instagram en la portada (2026-12-17): hasta 4 portadas verticales debajo de «Lo más buscado»; cada una
  abre su reel en una pestaña nueva, sin reproductor ni scripts de Instagram. Interruptor (apagado de fábrica) y lista
  en Sitio web › Configuración › Reels de la portada, y por Brian/MCP (models/reels.py).

Todo el contenido de las páginas es editable con el constructor de Odoo
(Sitio web > Editar), sin programador.
""",
    'version': '19.0.1.23.0',
    'category': 'Website/Website',
    'author': "D'CASA Panamá",
    'website': 'https://dcasapty.com',
    'license': 'LGPL-3',
    'depends': ['dcasa_base', 'dcasa_socios', 'dcasa_contactos', 'website_sale'],
    'data': [
        'security/dcasa_roles_website.xml',
        'security/ir.model.access.csv',
        'data/website_data.xml',
        'data/product_public_category_data.xml',
        'views/res_config_settings_views.xml',
        'views/apartados_views.xml',
        'views/resenas_views.xml',
        'views/layout_templates.xml',
        'views/cabecera_templates.xml',
        'views/accesibilidad_templates.xml',
        'views/resenas_templates.xml',
        'views/black_weekend_templates.xml',
        'views/campana_views.xml',
        'views/portada_views.xml',
        'views/reels_views.xml',
        'views/homepage_templates.xml',
        'views/paginas_baby_caleb_templates.xml',
        'views/paginas_templates.xml',
        'views/legal_templates.xml',
        'data/website_menu_data.xml',
        'data/tienda_data.xml',
        'views/tienda_templates.xml',
        'views/opiniones_templates.xml',
        'views/buscador_templates.xml',
        'views/nombres_cliente_templates.xml',
        'views/pago_templates.xml',
        'data/seo_data.xml',
        'data/black_weekend_data.xml',
        'data/ir_cron_data.xml',
        'data/portada_data.xml',
    ],
    'assets': {
        'web._assets_primary_variables': [
            'website_dcasa/static/src/scss/primary_variables.scss',
        ],
        'web.assets_frontend': [
            'website_dcasa/static/src/scss/fuentes.scss',
            'website_dcasa/static/src/scss/tokens.scss',
            'website_dcasa/static/src/scss/dcasa.scss',
            'website_dcasa/static/src/js/animaciones.js',
            'website_dcasa/static/src/js/carrito.js',
            'website_dcasa/static/src/js/carril.js',
            'website_dcasa/static/src/js/foto_grande.js',
            'website_dcasa/static/src/js/mapa.js',
            'website_dcasa/static/src/js/portada.js',
        ],
        # Los estilos que la portada no usa (pagar, Mi cuenta): van aparte y la portada no los baja
        # (views/layout_templates.xml, layout_estilos_internos). Cada módulo suma el suyo a este paquete.
        'website_dcasa.estilos_internos': [
            ('include', 'web._assets_helpers'),
            ('include', 'web._assets_frontend_helpers'),
            'web/static/src/scss/pre_variables.scss',
            'web/static/lib/bootstrap/scss/_variables.scss',
            'web/static/lib/bootstrap/scss/_variables-dark.scss',
            'web/static/lib/bootstrap/scss/_maps.scss',
            'website_dcasa/static/src/scss/tokens.scss',
            'website_dcasa/static/src/scss/pago.scss',
        ],
    },
    'installable': True,
}
