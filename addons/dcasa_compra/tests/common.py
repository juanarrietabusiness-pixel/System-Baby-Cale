"""Lo común de las pruebas del enlace único: una clienta con su chat y su cotización por pagar. Datos inventados."""
import json
from datetime import datetime
from unittest.mock import patch

from odoo.addons.dcasa_enlace_pago.tests.test_cobro_asistente import CobroAsistenteCase
from odoo.addons.dcasa_ubicacion.tests.common import CERCA

VETADO = 'odoo.addons.dcasa_envios.models.venta_veto.SaleOrder._dcasa_lugar_vetado'
AHORA_EN_PANAMA = 'odoo.addons.dcasa_compra.models.sale_order.en_panama'


class CompraCase(CobroAsistenteCase):

    def setUp(self):
        super().setUp()
        self.ajustes.write({'un_solo_enlace': True, 'aviso_hora_corte': True, 'hora_corte': 13.0,
                            'hora_corte_sabado': 12.0, 'dias_sin_envios': False,
                            'ubicacion_antes_de_pagar': True})
        self.cliente = self.conv.partner_id
        self.orden = self.pedido()
        self.vaciar()

    def un_lunes_por_la_manana(self):
        """El aviso de la hora de corte cambia los sábados (otra hora) y los domingos (no hay envíos): una prueba que
        mira su texto en la página no puede depender del día en que corre (el sábado 2027-01-02 fallaron dos)."""
        self.startPatcher(patch(AHORA_EN_PANAMA, return_value=datetime(2026, 12, 21, 10, 0)))

    def vaciar(self, **extra):
        self.cliente.write({'name': 'Rosa', 'vat': False, 'email': False, 'dcasa_referencia': False, **extra})

    def llenar(self, punto=True):
        """La clienta que ya compró: sus datos y su casa están en su ficha."""
        self.cliente.write({'name': 'Rosa María Prueba', 'vat': '8-765-1234', 'email': 'rosa.prueba@gmail.com'})
        if punto:
            self.cliente._dcasa_poner_ubicacion(*CERCA, 'enlace', confirmada=True)
            self.cliente.dcasa_referencia = 'Casa 24, portón negro'

    def sacar(self, orden=None):
        return self.env['dcasa.enlace.pago']._url(orden or self.orden)

    def compra(self):
        """El enlace, como lo usa quien lo abre sin sesión."""
        self.assertIn('/mi-compra/', self.sacar())
        registro = self.env['dcasa.compra.enlace']._vigente(self.orden)
        return registro.with_user(self.env.ref('base.public_user')).sudo()

    def escribe(self, compra, **cuerpo):
        return compra._guardar_datos({'version': compra.version, **cuerpo})

    def sus_datos(self, compra):
        r = self.escribe(compra, nombre='Rosa María Prueba', cedula='8 765 1234', correo='Rosa.Prueba@Gmail.com')
        self.assertTrue(r['ok'], r['errores'])
        return r['estado']

    def marcar(self, compra, punto=CERCA, referencia='Casa 24, portón negro', **extra):
        r = compra._poner_entrega({'version': compra.version, 'opcion': 'mapa', **extra})
        self.assertTrue(r['ok'], r)
        mapa = self.env['dcasa.ubicacion.enlace']._del_secreto(r['ir'].rsplit('/', 1)[1])
        mapa._confirmar(*punto, 'pin', referencia=referencia)
        self.env.invalidate_all()
        return mapa

    def confirmar(self, compra):
        return compra._confirmar_direccion({'casa': compra._como_lo_ve()['entrega']['huella']})

    def compra_lista(self):
        compra = self.compra()
        self.sus_datos(compra)
        self.marcar(compra)
        return compra

    def tareas(self, texto=''):
        return self.orden.sudo().activity_ids.filtered(lambda t: texto in (t.summary or ''))

    def notas(self):
        return ' '.join(str(m.body) for m in self.orden.sudo().message_ids)

    @staticmethod
    def crudo(dato):
        return json.dumps(dato, ensure_ascii=False)
