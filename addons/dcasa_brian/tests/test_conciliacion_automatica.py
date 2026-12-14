"""«Conciliar solo» por Brian y por MCP (todo lleva MCP, 2026-12-14).

``ver_conciliacion_automatica`` (lectura) y ``cambiar_conciliacion_automatica`` (sensible: pide Permitir y por MCP
nunca corre sola), con los mismos grupos que ``conciliar_movimiento``: quien lleva la contabilidad.
"""
import json
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged

from .common import BrianCase


@tagged('post_install', '-at_install')
class TestConciliarSoloConBrian(BrianCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contador = new_test_user(cls.env, login='brian_cs_contador', name='Contadora Brian CS',
                                     groups='base.group_user,account.group_account_user')
        cls.company = cls.env.company
        cls.efectivo = cls.env['account.journal'].search(
            [('type', '=', 'cash'), ('company_id', '=', cls.company.id)], limit=1)

    def ejecutar(self, nombre, argumentos=None, usuario=None):
        return self.herramientas(usuario or self.contador).ejecutar(nombre, argumentos or {})

    def test_niveles_y_quien_las_ve(self):
        contador = {h['name']: h['nivel'] for h in self.herramientas(self.contador).catalogo()}
        self.assertEqual(contador.get('ver_conciliacion_automatica'), 'lectura')
        self.assertEqual(contador.get('cambiar_conciliacion_automatica'), 'sensible')
        vendedora = {h['name'] for h in self.herramientas(self.usuario).catalogo()}
        self.assertNotIn('ver_conciliacion_automatica', vendedora)
        self.assertNotIn('cambiar_conciliacion_automatica', vendedora)

    def test_ver_dice_como_esta_y_lo_que_quedo(self):
        datos = self.ejecutar('ver_conciliacion_automatica')['datos']
        self.assertEqual(datos['encendida'], 'no')
        self.assertEqual(datos['ultima_vuelta'], 'todavía no ha corrido')
        self.assertIn('Conciliar solo', datos['donde_se_cambia'])
        self.assertIn(self.efectivo.name, datos['otros_diarios'])
        # Encendida y con una vuelta: quién, los diarios y lo que quedó para una persona, con su motivo.
        self.company.with_user(self.contador)._dcasa_conciliar_auto_cambiar(activo=True, cruzar_si=self.efectivo)
        cliente = self.env['res.partner'].create({'name': 'Cliente Brian CS'})
        banco = self.env['account.journal'].search([('type', '=', 'bank'), ('company_id', '=', self.company.id)],
                                                   limit=1)
        self.env['account.bank.statement.line'].create({
            'journal_id': banco.id, 'date': fields.Date.context_today(self.contador), 'amount': 12.34,
            'payment_ref': 'SIN FACTURA', 'partner_id': cliente.id})
        self.env['res.company']._dcasa_conciliar_auto_cron()
        datos = self.ejecutar('ver_conciliacion_automatica')['datos']
        self.assertEqual(datos['encendida'], 'sí')
        self.assertEqual(datos['encendida_por'], self.contador.name)
        self.assertEqual(datos['crea_y_cruza_solo_en'], [self.efectivo.name])
        self.assertGreaterEqual(datos['ultima_vuelta']['quedan_para_una_persona'], 1)
        fila = next(f for f in datos['para_revisar'] if f['tercero'] == cliente.name)
        self.assertIn('Ninguna factura', fila['motivo'])

    def test_cambiar_pide_permitir_y_solo_entonces_cambia(self):
        respuesta = self.ejecutar('cambiar_conciliacion_automatica',
                                  {'encender': True, 'cruzar_solo_en': self.efectivo.name})
        self.assertTrue(respuesta.get('requiere_confirmacion'), respuesta)
        self.assertIn('Ahora: apagada', respuesta['resumen'])
        self.assertIn('Encenderla', respuesta['resumen'])
        self.assertIn(self.efectivo.name, respuesta['resumen'])
        self.assertFalse(self.company.dcasa_conciliar_auto, 'nada hasta que se permita')
        self.assertFalse(self.efectivo.dcasa_cruzar_solo)
        hecho = self.herramientas(self.contador).confirmar(respuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(hecho['datos']['encendida'], 'sí')
        self.assertTrue(self.company.dcasa_conciliar_auto)
        self.assertEqual(self.company.dcasa_conciliar_auto_por, self.contador)
        self.assertTrue(self.efectivo.dcasa_cruzar_solo)
        nota = self.company.partner_id.message_ids[:1]
        self.assertIn('Antes: apagada', nota.body)
        # Y se apaga igual.
        apagar = self.ejecutar('cambiar_conciliacion_automatica',
                               {'encender': False, 'dejar_de_cruzar_en': self.efectivo.name})
        self.assertTrue(self.herramientas(self.contador).confirmar(apagar['accion_id'])['ok'])
        self.assertFalse(self.company.dcasa_conciliar_auto)
        self.assertFalse(self.efectivo.dcasa_cruzar_solo)

    def test_sin_cambios_o_con_un_diario_que_no_existe_no_llega_a_la_tarjeta(self):
        for argumentos, texto in (({}, 'Dime qué cambio'),
                                  ({'cruzar_solo_en': 'Diario que no existe XYZ'}, 'XYZ')):
            respuesta = self.ejecutar('cambiar_conciliacion_automatica', argumentos)
            self.assertFalse(respuesta['ok'], respuesta)
            self.assertFalse(respuesta.get('requiere_confirmacion'))
            self.assertIn(texto, respuesta['error'])
        self.assertFalse(self.company.dcasa_conciliar_auto)

    def test_la_vendedora_no_la_cambia_ni_llamandola_directo(self):
        respuesta = self.ejecutar('cambiar_conciliacion_automatica', {'encender': True}, usuario=self.usuario)
        self.assertFalse(respuesta['ok'], respuesta)
        self.assertFalse(self.company.dcasa_conciliar_auto)

    def test_descripciones_cortas(self):
        for spec in self.env['brian.herramientas']._todas().values():
            if spec['nombre'] in ('ver_conciliacion_automatica', 'cambiar_conciliacion_automatica'):
                self.assertLessEqual(len(spec['descripcion']), 260, spec['nombre'])


@tagged('post_install', '-at_install')
class TestConciliarSoloPorMCP(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contador = new_test_user(cls.env, login='brian_mcp_cs', groups='base.group_user,account.group_account_user')
        cls.clave = cls.env['res.users.apikeys'].with_user(cls.contador).sudo()._generate(
            'brian', 'MCP conciliar solo', fields.Datetime.now() + timedelta(days=1))

    def rpc(self, metodo, params):
        cuerpo = {'jsonrpc': '2.0', 'id': 1, 'method': metodo, 'params': params}
        respuesta = self.url_open('/brian/mcp', data=json.dumps(cuerpo), headers={
            'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
            'Authorization': f'Bearer {self.clave}'})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.json()['result']

    def test_salen_por_mcp_y_la_sensible_no_corre_sola(self):
        herramientas = {h['name']: h for h in self.rpc('tools/list', {})['tools']}
        self.assertTrue(herramientas['ver_conciliacion_automatica']['annotations']['readOnlyHint'])
        self.assertTrue(herramientas['cambiar_conciliacion_automatica']['annotations']['destructiveHint'])
        leido = self.rpc('tools/call', {'name': 'ver_conciliacion_automatica', 'arguments': {}})
        self.assertFalse(leido.get('isError'), leido)
        self.assertIn('Conciliar solo', json.dumps(leido, ensure_ascii=False))
        cambio = self.rpc('tools/call', {'name': 'cambiar_conciliacion_automatica', 'arguments': {'encender': True}})
        self.assertTrue(cambio.get('isError'), cambio)
        self.assertFalse(self.env.company.dcasa_conciliar_auto)
