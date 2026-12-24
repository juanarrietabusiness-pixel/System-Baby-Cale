"""La ficha del chofer: alta, celular, PIN (el patrón de /socios), candado, suspender y quién puede qué."""
import os
from unittest.mock import patch

from psycopg2 import IntegrityError

from odoo.addons.dcasa_socios.models import reglas as R
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import OTRO_PIN, PIN, ChoferesComun


@tagged('post_install', '-at_install')
class TestFichaDelChofer(ChoferesComun):

    def test_el_celular_se_escribe_como_sea_y_se_guarda_en_ocho_numeros(self):
        chofer = self.env['dcasa.chofer'].with_user(self.ger).create({
            'name': '  Pedro   Inventado ', 'celular': '+507 6000-3333'})
        self.assertEqual((chofer.name, chofer.celular), ('Pedro Inventado', '60003333'))
        self.assertEqual(self.env['dcasa.chofer']._por_celular('6000 3333'), chofer)
        self.assertEqual(self.env['dcasa.chofer']._por_celular('0050760003333'), chofer)
        self.assertFalse(self.env['dcasa.chofer']._por_celular('1234'))
        self.assertFalse(self.env['dcasa.chofer']._por_celular(None))
        self.assertFalse(self.env['dcasa.chofer']._por_celular(['6000-3333']))

    def test_un_celular_un_chofer_y_tiene_que_ser_de_panama(self):
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.env['dcasa.chofer'].create({'name': 'Otro Luis', 'celular': '6000 1111'})
        for malo in ('12345', '1000-0000', 'abcdefgh'):
            with self.subTest(malo), self.assertRaises(ValidationError):
                self.env['dcasa.chofer'].create({'name': 'Malo', 'celular': malo})

    def test_el_pin_no_se_guarda_en_claro_y_lleva_la_pimienta(self):
        guardado = self.luis.sudo().pin_hash
        self.assertTrue(guardado.startswith('$pbkdf2-sha256$'))
        self.assertNotIn(PIN, guardado)
        self.assertTrue(self.luis._pin_correcto(PIN))
        self.assertFalse(self.luis._pin_correcto(OTRO_PIN))
        self.assertFalse(self.luis._pin_correcto(''))
        self.assertFalse(self.luis._pin_correcto(None))
        self.assertFalse(self.luis._pin_correcto([PIN]))
        # Sin la pimienta no hay manera de comprobar ni de guardar un PIN (y nunca se rota: ver DESPLIEGUE.md).
        with patch.dict(os.environ, {'DCASA_PIN_PEPPER': ''}):
            with self.assertRaises(R.FaltaConfigurar):
                self.luis._pin_correcto(PIN)
            with self.assertRaises(R.FaltaConfigurar):
                self.luis._guardar_pin(OTRO_PIN)
        with patch.dict(os.environ, {'DCASA_PIN_PEPPER': 'otra-pimienta'}):
            self.assertFalse(self.luis._pin_correcto(PIN), 'con otra pimienta el PIN de antes no entra')

    def test_el_pin_y_el_candado_solo_los_escribe_el_sistema(self):
        for valores in ({'pin_hash': 'x'}, {'pin_temporal': True}, {'intentos_fallidos': 0}, {'estado': 'suspendido'},
                        {'bloqueado_hasta': '2099-01-01 00:00:00'}):
            with self.subTest(valores), self.assertRaises(AccessError):
                self.luis.with_user(self.ger).write(valores)
        with self.assertRaises(AccessError):
            self.env['dcasa.chofer'].with_user(self.ger).create({
                'name': 'Con PIN', 'celular': '6000-4444', 'pin_hash': 'x'})
        with self.assertRaises(AccessError):
            # El hash del PIN solo lo lee un administrador, aunque seas Gerencia.
            self.luis.with_user(self.ger).read(['pin_hash'])
        self.luis.with_user(self.ger).write({'name': 'Luis Cambiado'})
        self.assertEqual(self.luis.name, 'Luis Cambiado')

    def test_gerencia_da_un_pin_temporal_y_nadie_mas(self):
        accion = self.luis.with_user(self.ger).action_reiniciar_pin()
        temporal = accion['params']['title'].rsplit(': ', 1)[1]
        self.assertRegex(temporal, r'^\d{6}$')
        self.assertTrue(self.luis.pin_temporal)
        self.assertTrue(self.luis._pin_correcto(temporal))
        self.assertFalse(self.luis._pin_correcto(PIN), 'el de antes ya no entra')
        self.assertNotIn(temporal, ' '.join(self.luis.message_ids.mapped('body')), 'el PIN no queda en el rastro')
        self.assertTrue(any('PIN reiniciado' in (m.body or '') for m in self.luis.message_ids))
        for usuario in (self.zona, self.vend, self.portal, self.sin_rol):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                self.luis.with_user(usuario).action_reiniciar_pin()
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                self.luis.with_user(usuario).action_suspender()
        # Elegir el suyo cierra lo temporal.
        self.luis._guardar_pin(PIN)
        self.assertFalse(self.luis.pin_temporal)

    def test_cinco_fallos_bloquean_y_gerencia_desbloquea(self):
        for _ in range(5):
            self.luis._registrar_fallo()
        self.assertTrue(self.luis._bloqueado())
        self.assertEqual(self.luis.intentos_fallidos, 5)
        self.luis.with_user(self.ger).action_desbloquear()
        self.assertFalse(self.luis._bloqueado())
        self.assertEqual(self.luis.intentos_fallidos, 0)
        with self.assertRaises(AccessError):
            self.luis.with_user(self.zona).action_desbloquear()

    def test_suspender_corta_el_acceso_y_suelta_lo_que_lleva(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
        self.assertEqual(self.luis.tomadas, 1)
        self.assertTrue(self.luis._puede_entrar())
        self.luis.with_user(self.ger).action_suspender()
        self.assertEqual(self.luis.estado, 'suspendido')
        self.assertFalse(self.luis._puede_entrar(), 'la sesión deja de valer')
        self.assertEqual((entrega.estado, entrega.chofer_id.id), ('disponible', False), 'el pedido vuelve a la lista')
        self.assertEqual(self.libro(entrega)[-1], ('libera', 'tomada', 'disponible', 'sistema'))
        self.luis.with_user(self.ger).action_activar()
        self.assertTrue(self.luis._puede_entrar())

    def test_quien_puede_ver_las_fichas(self):
        Chofer = self.env['dcasa.chofer']
        for usuario in (self.ger, self.zona):
            self.assertIn(self.luis, Chofer.with_user(usuario).search([]), usuario.login)
        for usuario in (self.vend, self.vend_solo_suyo, self.portal, self.sin_rol, self.bodeguero):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                Chofer.with_user(usuario).search([])
        with self.assertRaises(AccessError):
            self.luis.with_user(self.zona).write({'name': 'Quien reparte no cambia fichas'})
        with self.assertRaises(AccessError):   # borrar: solo administradores (y Odoo lo frena si tiene entregas)
            self.luis.with_user(self.ger).unlink()
