{
    'name': "D'CASA Panamá — Envíos (calculadora)",
    'summary': 'Cuánto cuesta un envío desde la tienda: buscar el lugar como lo dice el cliente, el precio con su '
               'desglose y la tarifa que aprueba Gerencia',
    'description': """
Pedido de la dueña (2026-11-06): poner la calculadora de envíos (el HTML de la propuesta) en el menú «Envíos», con el
scroll que funcione, y dejar el código listo para que, el día que D'CASA tenga su propia flota, el cliente calcule su
envío en la página web.

* **Calculadora** (Envíos › Calculadora, todo el equipo): el buscador grande (sin tildes, abreviaturas, frases, errores
  de dedo, lugares conocidos), filtros por tipo y distrito, el precio con su desglose, «Copiar el precio», la ruta en
  Google Maps desde la tienda, «¿Quisiste decir…?», «Agregar este lugar» (queda el nombre de quien lo agregó) y
  «Calcular por kilómetros» con la tabla por tramos. Mientras la tarifa no esté aprobada: «Tarifa en revisión». Un
  lugar que agrega alguien que no es Gerencia queda «Por revisar»: Juan no da su precio hasta que Gerencia toca
  «Marcar revisado» en la ficha.
* **Lugares** (lista, se exporta a Excel con el precio) y **Tarifa** (Gerencia y administradores: la fórmula, los
  cargos aparte, subir o bajar todo en %, aprobarla con quién y cuándo, el historial y «Cargar lugares y tarifa desde
  el archivo»).
* **Un solo motor** en Python, sin Odoo (``motor/``): la fórmula y el buscador portados con fidelidad del HTML. Lo usan
  la pantalla (por RPC), Brian (``cotizar_envio``) y, mañana, la web y Juan: ``dcasa.envio.lugar.buscar_para_cotizar``
  y ``dcasa.envio.tarifa.cotizar_lugar`` / ``cotizar_km``. La web todavía no cotiza (ver docs/ENVIOS.md).
* **Enlace para choferes** (pedido de la dueña, 2026-11-09; Envíos › Tarifa, Gerencia y administradores): un solo
  enlace secreto, sin usuario de Odoo (``/envios/choferes/<enlace>``), apagado de fábrica. El chofer busca el lugar o
  toca «Usar mi ubicación» (el lugar de la tabla más cercano, a no más de 3 km) y ve solo el nombre, la zona, el
  precio y la ruta en Google Maps; nunca los km, la tabla ni el desglose, y ningún precio mientras la tarifa esté en
  revisión. «Crear un enlace nuevo» deja sin efecto el anterior; queda quién y cuándo en el historial. Límite por IP,
  sin caché ni indexado; la ubicación no se guarda.
* **Promoción de envío** (pedido de la dueña, 2026-11-12; Envíos › Promoción de envío, Gerencia y administradores):
  fechas, mínimo de la compra (con o sin ITBMS), provincias o distritos con envío gratis, abono en el resto y si no
  aplica con colchón; una sola vigente a la vez y con historial. Los precios de envío no cambian: la cuenta la hace el
  motor (``motor/promocion.py``). Juan suma el envío (y la promoción) a la cotización por el mismo camino que «Agregar
  envío» (``sale.order._dcasa_envio_poner``). Viene cargada la de noviembre de 2026.
* **El envío no es venta y se le paga al motorizado** (el dueño, 2026-12-08; Envíos › Pagos al motorizado y Ajustes
  del motorizado, Gerencia y contabilidad): con la cuenta de pasivo de los envíos por pagar puesta (vacía de fábrica:
  la escoge la contadora), el envío de la factura va ahí y no a ventas. Al despachar, queda el envío por pagar; una
  persona lo confirma (botón o «Permitir» en Telegram) y se hacen la factura del proveedor y su pago, una sola vez por
  venta. Por Brian y el MCP: ``envios_por_pagar``, ``pagar_envio_al_motorizado`` y los ajustes.
* **Pagar solo al motorizado** (el dueño, 2026-12-14; Envíos › Ajustes del motorizado, apagado de fábrica): encendido
  por Gerencia o contabilidad, al validar la entrega se le paga solo, a nombre de quien lo encendió y sin tarjetas de
  Telegram; si algo falla, llegan las tarjetas de siempre con el porqué. Si la entrega sale antes de «Pago correcto»,
  lo paga «Pago correcto». Por el MCP: ``ver_ajustes_del_motorizado`` y ``cambiar_ajustes_del_motorizado(pagar_solo)``.
* **Lugares a donde no enviamos** (el dueño, 2026-12-30; Envíos › Lugares a donde no enviamos, Gerencia y
  administradores): se veta una provincia, un distrito, un corregimiento, una barriada o una isla, «de ninguna forma» o
  «a domicilio no, por la agencia sí». Lo exige el servidor: la calculadora, el asistente, el mapa, la tienda y los
  enlaces de pago. Gerencia puede hacer una excepción en una venta, con nota.
* Los datos (los lugares y los precios) **no** van en el repositorio: Gerencia sube el archivo.

Ver docs/ENVIOS.md.
""",
    'version': '19.0.1.6.0',
    'category': 'Inventory/Delivery',
    'author': "D'CASA Panamá",
    'website': 'https://dcasapty.com',
    'license': 'LGPL-3',
    # dcasa_catalogo (colchones y combos, y por él website_dcasa y dcasa_invoice) y delivery: el envío en la cotización.
    'depends': ['dcasa_base', 'dcasa_interfaz', 'dcasa_contabilidad', 'dcasa_brian', 'dcasa_catalogo', 'delivery',
                'mail'],
    'data': [
        'security/ir.model.access.csv',
        'security/motorizado_security.xml',
        'views/lugar_views.xml',
        'views/tarifa_views.xml',
        'views/promocion_views.xml',
        'views/motorizado_views.xml',
        'views/choferes_templates.xml',
        'wizard/importar_views.xml',
        'views/veto_views.xml',
        'views/portal_templates.xml',
        'views/menus.xml',
        'data/promocion_data.xml',
        'data/veto_data.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'dcasa_envios/static/src/scss/*.scss',
            'dcasa_envios/static/src/js/*.js',
            'dcasa_envios/static/src/xml/*.xml',
        ],
    },
    'uninstall_hook': '_dcasa_envios_uninstall',
    'installable': True,
}
