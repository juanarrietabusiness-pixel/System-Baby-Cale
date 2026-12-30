"""El asistente y Ajustes de Juan con los vetos de Envíos (el dueño, 2026-12-30): una sola lista, y a donde no enviamos
Caleb lo dice con amabilidad, sin montos, sin con qué pagar y sin pasar a una persona. Lugares inventados."""
import json

from odoo.tests import tagged

from ..models import envio_regiones as ER
from .test_cierre_envio import CierreEnvioCase
from .test_pago_yappy import ENLACE

AGENCIA = 'Transportes Inventados'


@tagged('post_install', '-at_install')
class TestEnvioVetado(CierreEnvioCase):

    def setUp(self):
        super().setUp()
        self.ajustes.write({'envio_agencia_nombre': AGENCIA, 'envio_agencia_monto': 3.0,
                            'envio_agencia_lugares': 'Pueblo Seguro, Colón', 'envio_ambas_lugares': 'La Chorrera'})
        self.Veto = self.env['dcasa.envio.veto']
        self.villa = self.env['dcasa.envio.lugar'].search([('name', '=', 'Villa Prueba')])

    def vetar(self, nombre, nivel='lugar', alcance='todo', **zona):
        return self.Veto.create({'name': nombre, 'nivel': nivel, 'alcance': alcance, **zona})

    def assertNoEnviamos(self, datos, nombre):
        self.assertEqual(datos['estado'], 'no_enviamos', datos)
        self.assertEqual(datos['frase_para_el_cliente'], f'Por el momento no enviamos a {nombre}.')
        self.assertNotIn('$', json.dumps(datos))
        self.assertNotIn('pasar_a_vendedora', json.dumps(datos))
        self.assertNotIn(ENLACE, json.dumps(datos))

    # --- Una sola lista -------------------------------------------------------------------------------------------

    def test_ajustes_y_envios_son_la_misma_lista(self):
        self.assertFalse(self.ajustes.envio_sin_envio_lugares)
        costa = self.vetar('Costa Inventada')
        self.vetar('San Ensayito', alcance='domicilio')
        self.assertEqual(self.ajustes._envio_regiones()[ER.SIN_ENVIO], ['Costa Inventada'])
        self.ajustes.invalidate_recordset()         # otra petición
        self.assertEqual(self.ajustes.envio_sin_envio_lugares, 'Costa Inventada', 'solo los de «ninguna forma»')
        self.ajustes.envio_sin_envio_lugares = 'Villa Prueba II, Isla de la Nada'
        self.assertEqual(self.ajustes.envio_sin_envio_lugares, 'Villa Prueba II, Isla de la Nada')
        self.assertFalse(costa.active, 'se apaga, no se borra')
        self.assertEqual(set(self.Veto.search([('alcance', '=', 'todo')]).mapped('name')),
                         {'Villa Prueba II', 'Isla de la Nada'})
        self.assertTrue(self.Veto.search([('name', '=', 'San Ensayito'), ('alcance', '=', 'domicilio')]))
        self.ajustes.envio_sin_envio_lugares = 'costa inventada, San Ensayito'
        self.assertTrue(costa.active, 'es el mismo registro, encendido')
        self.assertEqual(self.Veto.with_context(active_test=False).search_count([('name', '=', 'Costa Inventada')]), 1)
        self.assertEqual(self.Veto.search([('name', '=', 'San Ensayito')]).alcance, 'todo')

    def test_guardar_otra_cosa_en_ajustes_no_toca_los_vetos(self):
        costa = self.vetar('Costa Inventada')
        self.ajustes.envio_agencia_monto = 4.0
        self.assertTrue(costa.active)

    def test_un_veto_manda_sobre_las_listas_de_la_agencia(self):
        """Vetar algo que está en otra lista no choca: gana el veto, y al quitarlo vuelve como estaba."""
        self.assertEqual(self.una(lugar='Pueblo Seguro')['estado'], 'agencia')
        veto = self.vetar('Pueblo Seguro')
        self.assertNoEnviamos(self.una(lugar='es para pueblo seguro'), 'Pueblo Seguro')
        veto.action_quitar()
        self.assertEqual(self.una(lugar='Pueblo Seguro')['estado'], 'agencia')

    # --- Lo que dice Caleb ----------------------------------------------------------------------------------------

    def test_un_lugar_de_la_tabla_vetado(self):
        self.vetar('Costa Inventada', motivo='un motivo interno')
        datos = self.una(lugar='Costa Inventada')
        self.assertNoEnviamos(datos, 'Costa Inventada')
        self.assertNotIn('motivo interno', json.dumps(datos))
        tienda = self.env['brian.herramientas'].with_user(self.juan)._j_cotizar_envio(lugar_id=self.costa.id)
        self.assertNoEnviamos(tienda, 'Costa Inventada')
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.assertEqual(self.agregar(self.costa)['estado'], 'no_enviamos')
        self.assertFalse(self.envio_de(self.ordenes()))

    def test_el_distrito_vetado_no_pregunta_la_barriada(self):
        self.vetar('San Miguelito', 'distrito')
        self.assertNoEnviamos(self.una(lugar='San Miguelito'), 'San Miguelito')
        self.assertNoEnviamos(self.una(lugar='San Ensayito'), 'San Miguelito')

    def test_a_domicilio_no_pero_por_la_agencia_si(self):
        self.vetar('Costa Inventada', alcance='domicilio')
        datos = self.una(lugar='Costa Inventada')
        self.assertEqual((datos['estado'], datos['agencia']['nombre']), ('agencia', AGENCIA), datos)
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.assertEqual(self.agregar(self.costa)['sumado'], False)
        self.assertTrue(self.agencia(destino='Costa Inventada')['sumado'])
        self.assertEqual(self.pedir_pago()['enlace'], ENLACE)
        # Con la agencia apagada no queda ninguna forma.
        self.ajustes.envio_agencia_monto = 0
        self.assertNoEnviamos(self.una(lugar='Costa Inventada'), 'Costa Inventada')

    def test_la_agencia_tampoco_si_es_de_ninguna_forma(self):
        self.vetar('Pueblo Seguro')
        self.cotizar({'codigo': 'ZZ-SOFA'})
        datos = self.agencia(destino='Pueblo Seguro')
        self.assertNoEnviamos(datos, 'Pueblo Seguro')
        self.assertFalse(datos['sumado'])

    def test_si_se_veta_despues_no_se_le_da_con_que_pagar(self):
        self.envio_a(self.costa)
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.assertEqual(self.envio_de(orden).dcasa_envio_lugar_id, self.costa)
        self.ajustes.datos_transferencia = 'Banco de Prueba\nCuenta 0000-1111'
        self.vetar('Costa Inventada')
        for nombre in ('enlace_de_pago', 'pagar_con_tarjeta', 'datos_de_transferencia'):
            with self.subTest(herramienta=nombre):
                datos = self.salida(nombre, {})
                self.assertNoEnviamos(datos, 'Costa Inventada')
                self.assertNotIn('0000-1111', json.dumps(datos))
        self.assertEqual(self.anotar(dias=5)['estado'], 'no_enviamos')

    def test_al_cotizar_primero_se_le_dice(self):
        self.envio_a(self.costa)
        self.vetar('Costa Inventada')
        datos = self.cotizar({'codigo': 'ZZ-SOFA'})
        self.assertEqual(datos['no_enviamos'], 'Por el momento no enviamos a Costa Inventada.')
        self.assertIn('no_enviamos', datos['instruccion'])
        self.assertFalse(self.envio_de(self.ordenes()))
        self.assertNotIn(ENLACE, json.dumps(datos))

    def test_una_persona_tampoco_lo_pone_sin_la_excepcion(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.vetar('Isla de la Nada')
        argumentos = {'cotizacion': orden.name, 'lugar': 'Isla de la Nada', 'monto': 9}
        resultado = self.brian(self.gerente, 'poner_envio_en_cotizacion', argumentos)
        self.assertFalse(resultado['ok'], resultado)
        self.assertIn('Isla de la Nada', json.dumps(resultado, ensure_ascii=False))
        self.assertFalse(resultado.get('requiere_confirmacion'))
        self.assertFalse(self.envio_de(orden))
