"""Lo común de las pruebas de «Mis entregas»: pedidos a domicilio pagados completos y listos (los de Bodega), un
cliente con su casa marcada en el mapa y choferes, personas del panel y un portal, todo inventado (CLIENTE DE
PRUEBA…)."""
import os
import re
from unittest.mock import patch

from odoo.addons.dcasa_barras.tests.bodega_comun import BodegaCommon
from odoo.addons.dcasa_choferes.models import entrega as modelo_entrega
from odoo.addons.dcasa_envios.controllers import choferes as ruta_envios
from odoo.tests import new_test_user

PIN = '482915'
OTRO_PIN = '735190'
CELULAR_LUIS = '6000-1111'
CELULAR_MARIO = '6000-2222'


class ChoferesComun(BodegaCommon):
    """Hereda los pedidos de Bodega: ``entrega_envio`` (a domicilio, método de envío, pagada completa, con la casa
    marcada aquí), ``entrega_flete`` (envío por la línea de flete, pagada completa, sin dirección), ``entrega_retiro``
    (retiro en tienda) y ``entrega_sin`` (ni una cosa ni la otra)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.startClassPatcher(patch.dict(os.environ, {'DCASA_PIN_PEPPER': 'pimienta-de-prueba'}))
        cls.ger = new_test_user(cls.env, login='ger_choferes', name='Gerencia Choferes',
                                groups='base.group_user,dcasa_base.group_gerencia')
        cls.zona = new_test_user(cls.env, login='zona_choferes', name='Persona de quien reparte',
                                 groups='base.group_user,dcasa_choferes.group_reparte')
        cls.vend = new_test_user(cls.env, login='vend_choferes', name='Vendedora Choferes',
                                 groups='base.group_user,dcasa_base.group_vendedora')
        # Vendedora con «solo lo suyo» (sin «ver todos los documentos»): la regla de registro la limita a sus ventas.
        cls.vend_solo_suyo = new_test_user(cls.env, login='vend_suyo_choferes', name='Vendedora Solo Suya',
                                           groups='base.group_user,sales_team.group_sale_salesman,stock.group_stock_user')
        cls.portal = new_test_user(cls.env, login='portal_choferes', name='Portal Choferes', groups='base.group_portal')
        cls.sin_rol = new_test_user(cls.env, login='nada_choferes', name='Sin Rol', groups='base.group_user')
        # De fábrica solo se ofrece lo que manda quien reparte o Gerencia ; casi todas las
        # pruebas de aquí son de lo que pasa DESPUÉS de ofrecer, así que parten del modo «todos» (como era). Las de
        # «Mandar al chofer» (test_mandar.py) vuelven al modo de fábrica.
        cls.ajustes = cls.env['dcasa.chofer.ajustes'].sudo().search([], limit=1)
        cls.ajustes.modo_ofrecer = 'todos'
        Chofer = cls.env['dcasa.chofer']
        cls.luis = Chofer.create({'name': 'Luis Inventado', 'celular': CELULAR_LUIS})
        cls.luis._guardar_pin(PIN)
        cls.mario = Chofer.create({'name': 'Mario Inventado', 'celular': CELULAR_MARIO})
        cls.mario._guardar_pin(PIN)
        # La casa de «CLIENTE DE PRUEBA ENVIO»: marcada en el mapa, con su zona, referencia y quién recibe.
        Tarifa = cls.env['dcasa.envio.tarifa'].sudo()
        (Tarifa._vigente() or Tarifa.create({})).origen = '8.98,-79.52'      # el punto de salida, inventado
        cls.lugar = cls.env['dcasa.envio.lugar'].create({'name': 'Barrio Inventado', 'dist': 'La Chorrera', 'km': 12.5})
        cls.cliente_envio.write({
            'partner_latitude': 8.9011, 'partner_longitude': -79.8011, 'dcasa_ubic_origen': 'pin',
            'dcasa_ubic_confirmada': True, 'dcasa_barriada': 'Barrio Inventado', 'dcasa_distrito': 'La Chorrera',
            'dcasa_referencia': 'Casa verde de portón negro', 'dcasa_recibe': 'Rosa, su mamá',
            'dcasa_ubic_lugar_id': cls.lugar.id, 'dcasa_tel_respaldo': '+507 6000-9999'})

    def setUp(self):
        super().setUp()
        ruta_envios.reiniciar_limite()
        self.addCleanup(ruta_envios.reiniciar_limite)
        modelo_entrega._ULTIMA_SINCRONIA.clear()
        self.addCleanup(modelo_entrega._ULTIMA_SINCRONIA.clear)
        self.Entrega = self.env['dcasa.chofer.entrega']
        self.Evento = self.env['dcasa.chofer.evento']

    # -- ayudas -----------------------------------------------------------------------------------------------------

    def sincronizar(self):
        self.assertTrue(self.Entrega._sincronizar(), 'la sincronía no debe fallar')

    def entrega_de(self, salida):
        return self.Entrega.search([('picking_id', '=', salida.id)])

    def disponible(self, salida=None):
        """La entrega (disponible) de esa salida (la de envío de Bodega, si no se dice)."""
        self.sincronizar()
        entrega = self.entrega_de(salida or self.entrega_envio)
        self.assertEqual(entrega.estado, 'disponible')
        return entrega

    def libro(self, entrega):
        return [(e.tipo, e.de_estado, e.a_estado, e.origen) for e in entrega.evento_ids]

    def sentinelas_de_dinero_y_venta(self):
        """Lo que NUNCA tiene que salir hacia el chofer: precios, totales, factura, venta y vendedora."""
        pedido = self.pedido_envio
        factura = pedido.invoice_ids[:1]
        return {
            'precio de la línea': '50.0', 'precio del catálogo': '349.99',
            'total del pedido': f'{pedido.amount_total:.2f}', 'total con coma': f'{pedido.amount_total:,.2f}',
            'nombre de la venta': pedido.name,
            'nombre de la factura': factura.name or 'FACTURA-SIN-NOMBRE',
            'sin impuesto': f'{pedido.amount_untaxed:.2f}', 'cliente completo': 'CLIENTE DE PRUEBA ENVIO',
        }

    @staticmethod
    def csrf_de(html):
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
