{
    'name': "Baby Caleb Panamá — Mis entregas (choferes)",
    'summary': 'Una pantalla móvil solo para choferes: toman un pedido listo, ven adónde llevarlo y marcan cómo '
               'salió, sin facturas, chats, ventas ni dinero',
    'description': """
Plataforma de choferes, fase 1 (así en el origen, 2026-12-10). Ver docs/CHOFERES.md.

* **El chofer no es usuario de Odoo.** Entra a ``/choferes`` con su celular y un PIN (el mismo patrón de ``/socios``:
  PBKDF2 con la pimienta ``DCASA_PIN_PEPPER``, que no se rota nunca; PIN temporal que dicta Gerencia; candado por
  intentos; el mismo mensaje para «no existe» y «PIN malo»). Suspenderlo corta su sesión al instante.
* **Pedidos disponibles** (el reparto es mixto): aparece uno cuando la salida de bodega está lista, el pedido está
  pagado completo y va a domicilio. El chofer ve la zona, los kilómetros (si Gerencia lo deja) y qué lleva (productos y
  cantidades), **sin dinero**. Al tomarlo (un candado: dos choferes no toman el mismo) ve el nombre de pila, la
  dirección, el teléfono, el WhatsApp y las rutas de Waze y Google Maps; al soltarlo o cerrarlo deja de verlos.
* **Cómo salió**: entregado, no estuvo en casa o se devolvió, con nota y foto (sin EXIF). Cada cambio queda en un libro
  que no se edita ni se borra (quién, cuándo, la nota). «Se devolvió» solo avisa a Bodega y a Gerencia: no mueve
  inventario ni dinero.
* **Gerencia y quien reparte** asignan, sueltan o vuelven a ofrecer un pedido (Envíos › Entregas de
  los choferes); Gerencia da de alta a los choferes y les reinicia el PIN (Envíos › Choferes).
* Lo que el chofer NUNCA ve: facturas, precios, chats, ventas, clientes que no sean de sus entregas tomadas, su saldo.
* Fuera de esta fase (anotado en docs/CHOFERES.md): avisos push con app instalable y viajes por lote.
""",
    # Traído de D'CASA (su 19.0.1.8.0) el 2026-12-24, sin quien reparte: docs/CHOFERES.md.
    'version': '19.0.1.0.0',
    'category': 'Inventory/Delivery',
    'author': "Baby Caleb Panamá",
    'website': 'https://babycaleb.com',
    'license': 'LGPL-3',
    # dcasa_ubicacion: la ficha de la entrega (dirección, referencia, quién recibe, Waze, Google Maps, foto de la
    # casa); dcasa_barras: «salida lista» y «pagada completa» (el mismo criterio del panel de Bodega); dcasa_socios: el
    # PIN y su candado; el rol «Reparte a los choferes» es de este módulo.
    # dcasa_correo: el aviso «su pedido va en camino» a la clienta sale por la misma capa de correo (marco con el logo,
    # cola, política de Resend) que la factura y la cotización; no hay otra.
    'depends': ['dcasa_base', 'dcasa_envios', 'dcasa_ubicacion', 'dcasa_barras', 'dcasa_socios', 'dcasa_correo',
                'mail', 'sale_stock'],
    'data': [
        'security/choferes_grupos.xml',
        'security/ir.model.access.csv',
        'security/choferes_security.xml',
        'data/choferes_data.xml',
        'views/chofer_views.xml',
        'views/entrega_views.xml',
        'views/ajustes_views.xml',
        'wizard/asignar_views.xml',
        'views/menus.xml',
        'views/choferes_templates.xml',
        # Avisos push y app instalable (docs/CHOFERES.md › «Avisos en el celular»): después de las plantillas que
        # heredan.
        'security/push_security.xml',
        'data/push_data.xml',
        'views/push_views.xml',
        'views/push_templates.xml',
        # Cómo va la entrega del último pedido, solo lectura, en la venta (y, para quien reparte, en su caso).
        'views/entrega_visible_views.xml',
        # «Mandar al chofer»: el botón de la venta (el de quien reparte es una función de su pantalla: assets).
        'views/mandar_views.xml',
        # El aviso por correo «su pedido va en camino»: la plantilla y el filtro en «Correos a clientes».
        'data/correo_data.xml',
        'views/correo_en_camino_views.xml',
        # El tablero de entregas (Envíos › Tablero de entregas), «Reprogramar» y «Recibido en bodega».
        'views/tablero_views.xml',
        # «Listo en bodega» y la escalera del envío: la venta, «Entregado» a mano, el ajuste de las vendedoras, la vista
        # partida de «Entregas pendientes» y la dirección completa en la nota de entrega.
        'views/logistica_views.xml',
        'views/nota_entrega_templates.xml',
    ],
    'assets': {
        'web.assets_backend': [
            # El tablero de entregas: las cuentas grandes de cada columna y las tarjetas.
            'dcasa_choferes/static/src/tablero/*.js',
            'dcasa_choferes/static/src/tablero/*.xml',
            'dcasa_choferes/static/src/tablero/*.scss',
            # Inicio › «Entregas pendientes» partido en dos (con el borde que se arrastra) y la escalera de la venta.
            'dcasa_choferes/static/src/logistica/*.js',
            'dcasa_choferes/static/src/logistica/*.xml',
            'dcasa_choferes/static/src/logistica/*.scss',
        ],
    },
    'installable': True,
}
