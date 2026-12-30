{
    'name': "Entrar a Mi cuenta con Google",
    'summary': "El cliente entra a Mi cuenta con su cuenta de Google y liga su ficha con su celular y un código de un "
               "solo uso; el celular y el PIN de los socios siguen igual",
    'description': """
Entrar con Google a Mi cuenta
=============================

* Usa el proveedor «Google» que Odoo ya trae (``auth_oauth``), APAGADO y sin ID de cliente de fábrica: el botón
  «Entrar con Google» no aparece hasta que el dueño pone el ID y el secreto (Ajustes › Ajustes generales › Google
  Authentication) y lo enciende. Pasos exactos en docs/MI_CUENTA_GOOGLE.md.
* Flujo de código con PKCE, ``state`` y ``nonce`` en la sesión del servidor; el correo de Google tiene que estar
  verificado; solo vuelve a las rutas permitidas del propio sitio. Las rutas de OAuth de Odoo (que crean usuarios solas)
  quedan cerradas.
* Un cliente o socio liga su Google a SU ficha con su celular y un código de 6 números de un solo uso (10 minutos, 5
  intentos, espera creciente) que le llega al correo de su ficha; sin correo, una vendedora o Gerencia genera un código
  en la ficha («Vincular Google») y se lo manda por WhatsApp a ese mismo celular. Nunca se
  fusionan fichas ni se reasigna el usuario de otra persona.
* Quien es nuevo crea su cuenta con el correo que Google verificó, y se hace socio desde Mi cuenta con los pasos de
  siempre.
* El usuario que se crea es SIEMPRE del portal: un usuario del equipo nunca entra ni se liga por este camino.
* Registro de quién ligó qué, cuándo y desde dónde, y un aviso por correo a la ficha.
""",
    'version': '19.0.1.0.0',
    'category': 'Website/Website',
    'author': 'Equipo de la tienda',
    'license': 'LGPL-3',
    'depends': ['dcasa_mi_cuenta', 'dcasa_socios', 'dcasa_base', 'auth_oauth', 'website_dcasa'],
    'data': [
        'security/ir.model.access.csv',
        'data/ir_cron_data.xml',
        'views/google_templates.xml',
        'views/res_partner_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'installable': True,
}
