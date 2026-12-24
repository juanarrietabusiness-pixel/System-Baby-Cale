from datetime import datetime, timedelta

from odoo.addons.dcasa_conversaciones.models.crm_reglas import CALIENTE, TIBIO
from odoo.tests import TransactionCase, tagged

from ..models import reglas as R

AHORA = datetime(2026, 12, 24, 15, 0)   # 10:00 a. m. en Panamá


@tagged('post_install', '-at_install', 'dcasa_zona')
class TestReglasZona(TransactionCase):

    def test_quien_espera_o_contesto_va_primero(self):
        self.assertEqual(R.grupo(R.ESPERA, AHORA), R.HOY_SIN_FALTA)
        self.assertEqual(R.grupo(R.INTERES, AHORA, contesto=True, ultimo_contacto=AHORA), R.HOY_SIN_FALTA)
        self.assertEqual(R.grupo(R.INTERES, AHORA, toca_volver=True), R.HOY_SIN_FALTA)

    def test_a_quien_se_le_escribio_se_le_da_su_tiempo(self):
        ayer = AHORA - timedelta(days=1)
        self.assertEqual(R.grupo(R.COTIZACION, AHORA, ultimo_contacto=ayer), R.YA_ESCRITAS)
        self.assertEqual(R.grupo(R.COTIZACION, AHORA, ultimo_contacto=AHORA - timedelta(days=3)), R.HOY)
        # Vence hoy: se insiste, pero no dos veces el mismo día.
        self.assertEqual(R.grupo(R.COTIZACION, AHORA, ultimo_contacto=ayer, vence_en=0), R.HOY_SIN_FALTA)
        self.assertEqual(R.grupo(R.COTIZACION, AHORA, ultimo_contacto=AHORA - timedelta(hours=1), vence_en=0),
                         R.YA_ESCRITAS)

    def test_el_resto_segun_lo_cerca_que_este_de_comprar(self):
        self.assertEqual(R.grupo(R.COTIZACION, AHORA), R.HOY)
        self.assertEqual(R.grupo(R.INTERES, AHORA, temperatura=CALIENTE), R.HOY)
        self.assertEqual(R.grupo(R.INTERES, AHORA, temperatura=TIBIO), R.CON_CALMA)
        self.assertEqual(R.grupo(R.CARRITO, AHORA), R.CON_CALMA)
        self.assertEqual(R.grupo(R.COTIZACION, AHORA, vence_en=-3), R.HOY)

    def test_dentro_del_grupo_primero_la_venta_mas_grande(self):
        chica = R.orden(R.HOY, False, R.COTIZACION, 20.0, AHORA)
        grande = R.orden(R.HOY, False, R.COTIZACION, 90.0, AHORA)
        self.assertLess(grande, chica)
        self.assertLess(R.orden(R.HOY_SIN_FALTA, False, R.INTERES, 0, AHORA), grande)

    def test_leer_dia(self):
        momento, error = R.leer_dia('2027-01-05', AHORA)
        self.assertEqual((momento, error), (datetime(2027, 1, 5, 13, 0), None))
        for malo in ('', None, 'mañana', '2026-12-24', '2026-12-01', '2029-01-01'):
            momento, error = R.leer_dia(malo, AHORA)
            self.assertIsNone(momento, malo)
            self.assertTrue(error, malo)

    def test_el_mensaje_es_de_usted_y_sin_inventar_nada(self):
        texto = R.mensaje(R.COTIZACION, 'Ana', 'Yuli', 'S00042')
        self.assertIn('Buenas, Ana. Le escribe Yuli, de Baby Caleb. Su cotización S00042', texto)
        self.assertNotIn('$', texto)
        self.assertEqual(R.mensaje(R.ESPERA, 'Ana', 'Yuli'), '')
        self.assertTrue(R.mensaje(R.INTERES, '', '').startswith('Buenas. Le escribimos de Baby Caleb.'))
