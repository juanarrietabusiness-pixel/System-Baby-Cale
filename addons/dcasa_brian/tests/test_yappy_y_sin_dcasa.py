"""Lote del jefe (rescate de 6269f41, 2026-12-08).

* 1.9 · El Yappy Comercial de la empresa por Brian y por MCP: ``ver_yappy_comercial`` (lectura, Gerencia) y
  ``cambiar_yappy_comercial`` (sensible: es a dónde le dicen a la clienta que pague; pide Permitir y por MCP nunca
  corre sola). El nombre de prueba es inventado.
* 3.12 · Sin restos de D'CASA en lo que ve Brian: las herramientas de combos cama + colchón no salen si el catálogo no
  tiene camas ni colchones, y los ejemplos que lee el modelo no hablan de muebles.
"""
import json
from datetime import timedelta

from odoo import fields
from odoo.addons.dcasa_brian.models.herramientas_combos import HERRAMIENTAS_DE_COMBOS
from odoo.tests import HttpCase, new_test_user, tagged

from .common import BrianCase

YAPPY = '@tiendadeprueba'


@tagged('post_install', '-at_install')
class TestYappyComercialConBrian(BrianCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gerente = new_test_user(cls.env, login='brian_yappy_gerente', groups='dcasa_base.group_gerencia')
        cls.admin = new_test_user(cls.env, login='brian_yappy_admin',
                                  groups='dcasa_base.group_gerencia,base.group_erp_manager')
        cls.env.company.dcasa_yappy_comercial = '@antesdeprueba'

    def ejecutar(self, nombre, argumentos=None, usuario=None):
        return self.herramientas(usuario or self.admin).ejecutar(nombre, argumentos or {})

    def test_niveles_y_quien_las_ve(self):
        admin = {h['name']: h['nivel'] for h in self.herramientas(self.admin).catalogo()}
        self.assertEqual(admin.get('ver_yappy_comercial'), 'lectura')
        self.assertEqual(admin.get('cambiar_yappy_comercial'), 'sensible')
        gerente = {h['name'] for h in self.herramientas(self.gerente).catalogo()}
        self.assertIn('ver_yappy_comercial', gerente)
        self.assertNotIn('cambiar_yappy_comercial', gerente, 'solo quien puede editar la empresa')
        self.assertNotIn('ver_yappy_comercial', {h['name'] for h in self.herramientas().catalogo()})

    def test_ver_dice_cual_y_donde_sale(self):
        respuesta = self.ejecutar('ver_yappy_comercial', usuario=self.gerente)
        self.assertTrue(respuesta['ok'], respuesta)
        datos = respuesta['datos']
        self.assertEqual(datos['yappy_comercial'], '@antesdeprueba')
        self.assertIn('pie de la factura', datos['donde_sale'])
        self.assertIn('Cómo pagar', datos['donde_se_cambia'])

    def test_cambiar_pide_permitir_y_solo_entonces_cambia(self):
        respuesta = self.ejecutar('cambiar_yappy_comercial', {'yappy': 'tiendadeprueba'})
        self.assertTrue(respuesta.get('requiere_confirmacion'), respuesta)
        self.assertIn('Ahora: @antesdeprueba', respuesta['resumen'])
        self.assertIn(f'Nuevo: {YAPPY}', respuesta['resumen'])
        self.assertEqual(self.env.company.dcasa_yappy_comercial, '@antesdeprueba', 'nada hasta que se permita')
        hecho = self.herramientas(self.admin).confirmar(respuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(hecho['datos']['antes'], '@antesdeprueba')
        self.assertEqual(self.env.company.dcasa_yappy_comercial, YAPPY)
        nota = self.env.company.partner_id.message_ids[:1]
        self.assertIn('Yappy Comercial', nota.body)
        self.assertIn(YAPPY, nota.body)

    def test_vacio_lo_quita(self):
        respuesta = self.ejecutar('cambiar_yappy_comercial', {'yappy': ''})
        self.assertIn('vacío: no se imprime', respuesta['resumen'])
        self.assertTrue(self.herramientas(self.admin).confirmar(respuesta['accion_id'])['ok'])
        self.assertFalse(self.env.company.dcasa_yappy_comercial)

    def test_un_nombre_que_no_sirve_no_llega_a_la_tarjeta(self):
        respuesta = self.ejecutar('cambiar_yappy_comercial', {'yappy': '@x'})
        self.assertFalse(respuesta['ok'], respuesta)
        self.assertFalse(respuesta.get('requiere_confirmacion'))
        self.assertIn('directorio de Yappy', respuesta['error'])
        self.assertEqual(self.env.company.dcasa_yappy_comercial, '@antesdeprueba')

    def test_sin_el_dato_lo_pide_y_no_cambia_nada(self):
        # «yappy» no es requerido (vacío quiere decir «quitarlo»); si no viene, se pide, sin tarjeta ni cambio.
        respuesta = self.ejecutar('cambiar_yappy_comercial', {})
        self.assertFalse(respuesta['ok'], respuesta)
        self.assertFalse(respuesta.get('requiere_confirmacion'))
        self.assertIn('Dime el Yappy Comercial', respuesta['error'])
        self.assertEqual(self.env.company.dcasa_yappy_comercial, '@antesdeprueba')

    def test_descripciones_cortas_y_sin_marca_ajena(self):
        for spec in self.env['brian.herramientas']._todas().values():
            if spec['nombre'] in ('ver_yappy_comercial', 'cambiar_yappy_comercial'):
                self.assertLess(len(spec['descripcion']), 260, spec['nombre'])
                self.assertNotIn('babycaleb', spec['descripcion'].lower())


@tagged('post_install', '-at_install')
class TestYappyComercialPorMCP(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin = new_test_user(cls.env, login='brian_mcp_yappy',
                                  groups='base.group_user,dcasa_base.group_gerencia,base.group_erp_manager')
        cls.clave = cls.env['res.users.apikeys'].with_user(cls.admin).sudo()._generate(
            'brian', 'MCP yappy', fields.Datetime.now() + timedelta(days=1))
        cls.env.company.dcasa_yappy_comercial = '@antesdeprueba'

    def rpc(self, metodo, params):
        cuerpo = {'jsonrpc': '2.0', 'id': 1, 'method': metodo, 'params': params}
        respuesta = self.url_open('/brian/mcp', data=json.dumps(cuerpo), headers={
            'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
            'Authorization': f'Bearer {self.clave}'})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.json()['result']

    def test_salen_por_mcp_y_la_sensible_no_corre_sola(self):
        herramientas = {h['name']: h for h in self.rpc('tools/list', {})['tools']}
        self.assertTrue(herramientas['ver_yappy_comercial']['annotations']['readOnlyHint'])
        self.assertTrue(herramientas['cambiar_yappy_comercial']['annotations']['destructiveHint'])
        leido = self.rpc('tools/call', {'name': 'ver_yappy_comercial', 'arguments': {}})
        self.assertFalse(leido.get('isError'), leido)
        self.assertIn('@antesdeprueba', json.dumps(leido, ensure_ascii=False))
        cambio = self.rpc('tools/call', {'name': 'cambiar_yappy_comercial', 'arguments': {'yappy': YAPPY}})
        self.assertTrue(cambio.get('isError'), cambio)
        self.assertEqual(self.env.company.dcasa_yappy_comercial, '@antesdeprueba')


@tagged('post_install', '-at_install')
class TestBrianSinMuebles(BrianCase):

    def nombres(self, usuario):
        return {h['name'] for h in self.herramientas(usuario).catalogo()}

    def test_sin_camas_ni_colchones_no_salen_los_combos(self):
        gerente = new_test_user(self.env, login='brian_sin_muebles', groups='dcasa_base.group_gerencia')
        Plantilla = self.env['product.template'].sudo()
        Plantilla.search([('dcasa_tipo_combo', 'in', ('cama', 'colchon'))]).write({'sale_ok': False})
        self.assertFalse(HERRAMIENTAS_DE_COMBOS & self.nombres(gerente))
        respuesta = self.herramientas(gerente).ejecutar('colchones_para_cama', {'cama': 'cualquiera'})
        self.assertFalse(respuesta['ok'], 'tampoco se puede llamar por su nombre')
        # En cuanto el catálogo tiene una cama vendible, vuelven solas.
        Plantilla.create({'name': 'Cama de prueba sin muebles', 'sale_ok': True, 'dcasa_tipo_combo': 'cama'})
        self.assertEqual(HERRAMIENTAS_DE_COMBOS & self.nombres(gerente), HERRAMIENTAS_DE_COMBOS)

    def test_los_ejemplos_que_lee_el_modelo_no_hablan_de_muebles(self):
        restos = ('sofá', 'sofa ', 'muebles xyz', 'colchones', 'dcasapty', "d'casa")
        for spec in self.env['brian.herramientas']._todas().values():
            if spec['nombre'] in HERRAMIENTAS_DE_COMBOS:
                continue   # son de mueblería a propósito y solo salen con camas o colchones en el catálogo
            textos = [spec['descripcion'], *spec.get('ejemplos', ())]
            textos += [p.get('description', '') for p in (spec.get('parametros') or {}).values()]
            visto = ' '.join(textos).lower()
            for resto in restos:
                self.assertNotIn(resto, visto, f"{spec['nombre']}: «{resto}»")
