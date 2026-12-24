"""Las palabras de la entrega a domicilio viven UNA sola vez (``dcasa_base/entrega_palabras.py``): Mi cuenta (el
cliente) y los choferes (el panel) las usan con su propia lista blanca de claves. Antes eran dos copias; esta prueba
cuida que no vuelvan a separarse y que cada lector reciba solo lo suyo."""
import importlib
import unittest

from odoo.addons.dcasa_base import entrega_palabras as palabras
from odoo.tests import BaseCase, tagged

CLAVES_DEL_CLIENTE = {'estado', 'titulo', 'texto', 'fecha', 'partes', 'hay_que_escribir'}


def parte(estado, intento=1, cerrada_el=None):
    return {'estado': estado, 'intento': intento, 'cerrada_el': cerrada_el}


def _fachada(nombre):
    try:
        return importlib.import_module(nombre)
    except ModuleNotFoundError:
        raise unittest.SkipTest(f'{nombre} no está en esta copia del código') from None


@tagged('post_install', '-at_install')
class TestEntregaPalabras(BaseCase):

    def test_cada_lector_recibe_solo_las_claves_que_pidio(self):
        partes = [parte('no_estuvo'), parte('tomada')]
        todo = palabras.resumir(partes, claves=('estado', 'titulo', 'texto', 'fecha', 'partes', 'como_salio',
                                                'hay_que_escribir'))
        self.assertEqual(todo['como_salio'], 'No estuvo en casa')
        self.assertEqual(set(palabras.resumir(partes, claves=('estado',))), {'estado'})
        self.assertEqual(palabras.resumir(partes), {}, 'sin lista blanca no sale nada')
        self.assertIsNone(palabras.resumir([parte('cancelada')], claves=('estado',)))

    def test_mi_cuenta_y_los_choferes_comparten_la_misma_regla(self):
        mi_cuenta = _fachada('odoo.addons.dcasa_mi_cuenta.motor.envio')
        choferes = _fachada('odoo.addons.dcasa_choferes.motor.entrega_visible')
        for nombre in ('TITULOS', 'TEXTOS', 'DEL_CHOFER', 'TEXTO_OTRA_VEZ', 'TEXTO_VARIAS', 'CLAVES_PARTE',
                       'ESTADOS_QUE_CUENTAN'):
            with self.subTest(nombre):
                self.assertIs(getattr(mi_cuenta, nombre), getattr(palabras, nombre))
                self.assertIs(getattr(choferes, nombre), getattr(palabras, nombre))
        self.assertIs(choferes.COMO_SALIO, palabras.COMO_SALIO)
        self.assertEqual(set(mi_cuenta.CLAVES_ENVIO), CLAVES_DEL_CLIENTE)
        self.assertEqual(set(choferes.CLAVES), CLAVES_DEL_CLIENTE | {'como_salio'})

    def test_al_cliente_nunca_le_sale_como_salio_y_al_panel_si(self):
        mi_cuenta = _fachada('odoo.addons.dcasa_mi_cuenta.motor.envio')
        choferes = _fachada('odoo.addons.dcasa_choferes.motor.entrega_visible')
        for partes in ([parte('no_estuvo')], [parte('devuelta')], [parte('no_estuvo'), parte('devuelta')]):
            with self.subTest(partes=partes):
                self.assertNotIn('como_salio', mi_cuenta.resumir(partes))
                self.assertTrue(choferes.resumir(partes)['como_salio'])
