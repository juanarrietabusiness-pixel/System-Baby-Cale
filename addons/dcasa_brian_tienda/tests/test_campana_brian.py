"""Brian y el MCP con la campaña del sitio (models/herramientas_campana.py, plan del dueño del 2026-12-17).

* Solo Gerencia y los administradores (como la pantalla *Campaña del sitio*); una vendedora, no.
* ``ver_campana``: nombre, fechas, frase, estado, si sale ahora y sus productos con el precio normal y el de campaña.
* ``cambiar_campana``: nombre, fechas (días de Panamá; «hasta» no antes de «desde»; «sin fecha» la quita) y frase.
* ``poner_en_campana``: meter o sacar un producto y su precio de campaña (menor que el normal; un combo, sin precio).
* Por el MCP de verdad (``/brian/mcp``): las seis herramientas nuevas (combos y campaña) salen y se leen.
Productos inventados (prefijo ZZ), ninguna cifra del negocio.
"""
import json
from datetime import timedelta

from odoo import Command, fields
from odoo.addons.dcasa_brian.models import herramientas_comun as c
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

HERRAMIENTAS = ('ver_campana', 'cambiar_campana', 'poner_en_campana')


def dia(fecha):
    return fecha.strftime('%d/%m/%Y')


@tagged('post_install', '-at_install')
class TestCampanaBrian(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sitio = cls.env['website'].get_current_website()
        cls.gerente = new_test_user(cls.env, login='campana_brian_gerente',
                                    groups='base.group_user,dcasa_base.group_gerencia')
        cls.admin = new_test_user(cls.env, login='campana_brian_admin', groups='base.group_user,base.group_system')
        cls.vendedora = new_test_user(cls.env, login='campana_brian_vendedora',
                                      groups='base.group_user,dcasa_base.group_vendedora')
        Plantilla = cls.env['product.template']
        # Cada prueba arranca sin productos en la campaña y con la campaña apagada.
        Plantilla.search([('dcasa_black_weekend', '=', True)]).write({'dcasa_black_weekend': False,
                                                                      'dcasa_campana_precio': False})
        Plantilla.search([('dcasa_campana_precio', '>', 0)]).write({'dcasa_campana_precio': False})
        cls.campana = cls.env['dcasa.campana'].search([('website_id', '=', cls.sitio.id)], limit=1) or \
            cls.env['dcasa.campana'].create({'website_id': cls.sitio.id})
        cls.campana.write({'name': 'ZZ Campaña de prueba', 'fecha_inicio': False, 'fecha_fin': False,
                           'frase': False})
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_published': True}
        cls.panal = Plantilla.create({**base, 'name': 'ZZPAÑAL CAMPAÑA BRIAN', 'default_code': 'ZZCB-P',
                                      'list_price': 20.0})
        cls.wipes = Plantilla.create({**base, 'name': 'ZZWIPES CAMPAÑA BRIAN', 'default_code': 'ZZCB-W',
                                      'list_price': 10.0, 'is_published': False})
        grupo = cls.env['product.combo'].create({'name': 'Pañal', 'combo_item_ids': [
            Command.create({'product_id': cls.panal.product_variant_id.id})]})
        cls.combo = Plantilla.create({'name': 'ZZCOMBO CAMPAÑA BRIAN', 'type': 'combo', 'list_price': 18.0,
                                      'sale_ok': True, 'combo_ids': [Command.set(grupo.ids)]})
        cls.hoy = c.hoy_en_panama()

    def ejecutar(self, usuario, nombre, argumentos=None):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar(nombre, argumentos or {}, canal='mcp')

    def ok(self, respuesta):
        self.assertTrue(respuesta['ok'], respuesta)
        return respuesta['datos']

    def error(self, respuesta):
        self.assertFalse(respuesta['ok'], respuesta)
        return respuesta['error']

    def test_quien_las_ve_y_el_contrato(self):
        Brian = self.env['brian.herramientas']
        for usuario, las_ve in ((self.gerente, True), (self.admin, True), (self.vendedora, False)):
            nombres = {h['name'] for h in Brian.with_user(usuario).catalogo()}
            for nombre in HERRAMIENTAS:
                with self.subTest(usuario=usuario.login, nombre=nombre):
                    self.assertEqual(nombre in nombres, las_ve)
        for nombre, argumentos in (('ver_campana', {}), ('cambiar_campana', {'nombre': 'ZZ Vendedora'}),
                                   ('poner_en_campana', {'producto': 'ZZCB-P', 'en_campana': True})):
            with self.subTest(nombre=nombre):
                self.assertIn('no tienes permiso', self.error(self.ejecutar(self.vendedora, nombre, argumentos)))
        self.assertEqual(self.campana.name, 'ZZ Campaña de prueba')
        self.assertFalse(self.panal.dcasa_black_weekend)
        todas = Brian._todas()
        self.assertEqual([todas[n]['nivel'] for n in HERRAMIENTAS], ['lectura', 'construccion', 'construccion'])
        for nombre in HERRAMIENTAS:
            self.assertLessEqual(len(todas[nombre]['parametros']), 5)
        self.ok(self.ejecutar(self.admin, 'ver_campana'))

    def test_ver_y_cambiar_nombre_fechas_y_frase(self):
        datos = self.ok(self.ejecutar(self.gerente, 'ver_campana'))
        self.assertEqual((datos['nombre'], datos['desde'], datos['estado']), ('ZZ Campaña de prueba', '', 'Apagada'))
        self.assertFalse(datos['sale_en_el_sitio_ahora'])
        self.assertIn('no tiene fechas', ' '.join(datos['avisos']))
        self.assertFalse(datos['la_campana_tambien_rebaja_combos_armados'])

        hasta = self.hoy + timedelta(days=3)
        datos = self.ok(self.ejecutar(self.gerente, 'cambiar_campana', {
            'nombre': 'ZZ Navidad', 'desde': dia(self.hoy), 'hasta': dia(hasta), 'frase': 'Para la pañalera'}))
        self.assertEqual((self.campana.name, self.campana.fecha_inicio, self.campana.fecha_fin, self.campana.frase),
                         ('ZZ Navidad', self.hoy, hasta, 'Para la pañalera'))
        self.assertIn('Cambié la campaña «ZZ Navidad»', datos['mensaje'])
        self.assertEqual((datos['desde'], datos['hasta'], datos['estado']), (dia(self.hoy), dia(hasta), 'Activa ahora'))
        self.assertTrue(datos['sale_en_el_sitio_ahora'])

        # Lo malo no cambia nada.
        casos = [
            ({}, 'Dime qué cambio'),
            ({'hasta': dia(self.hoy - timedelta(days=1))}, 'no puede ser antes'),
            ({'desde': 'el lunes temprano'}, 'No entendí'),
            ({'nombre': 'Z' * 61}, 'hasta 60 letras'),
            ({'frase': 'Z' * 161}, 'hasta 160 letras'),
        ]
        for argumentos, esperado in casos:
            with self.subTest(argumentos=argumentos):
                mensaje = self.error(self.ejecutar(self.gerente, 'cambiar_campana', argumentos))
                self.assertIn(esperado, mensaje)
                self.assertIn('No cambié nada', mensaje)
        self.assertEqual((self.campana.fecha_inicio, self.campana.fecha_fin), (self.hoy, hasta))

        datos = self.ok(self.ejecutar(self.gerente, 'cambiar_campana', {
            'desde': 'sin fecha', 'hasta': 'sin fecha', 'frase': 'sin frase'}))
        self.assertEqual((self.campana.fecha_inicio, self.campana.fecha_fin, self.campana.frase), (False, False, False))
        self.assertEqual(datos['estado'], 'Apagada')

    def test_poner_y_sacar_productos(self):
        datos = self.ok(self.ejecutar(self.gerente, 'poner_en_campana', {
            'producto': 'ZZCB-P', 'en_campana': True, 'precio_campana': 15.5}))
        self.assertTrue(self.panal.dcasa_black_weekend)
        self.assertEqual(self.panal.dcasa_campana_precio, 15.5)
        self.assertIn('con precio de campaña', datos['mensaje'])
        self.assertEqual(datos['producto']['precio_de_campana'], '$15.50')

        mensaje = self.error(self.ejecutar(self.gerente, 'poner_en_campana', {
            'producto': 'ZZCB-W', 'en_campana': True, 'precio_campana': 10}))
        self.assertIn('menor que el normal', mensaje)
        self.assertFalse(self.wipes.dcasa_black_weekend, 'no cambió nada')

        mensaje = self.error(self.ejecutar(self.gerente, 'poner_en_campana', {
            'producto': 'ZZCOMBO CAMPAÑA BRIAN', 'en_campana': True, 'precio_campana': 12}))
        self.assertIn('es un combo', mensaje)
        self.assertIn('editar_combo', mensaje)
        datos = self.ok(self.ejecutar(self.gerente, 'poner_en_campana', {
            'producto': 'ZZCOMBO CAMPAÑA BRIAN', 'en_campana': True}))
        self.assertTrue(self.combo.dcasa_black_weekend)
        self.assertFalse(self.combo.dcasa_campana_precio)
        self.assertIn('con su precio normal', datos['mensaje'])

        datos = self.ok(self.ejecutar(self.gerente, 'poner_en_campana', {'producto': 'ZZCB-W', 'en_campana': 'si'}))
        self.assertTrue(self.wipes.dcasa_black_weekend)
        self.assertIn('sin publicar', ' '.join(datos['avisos']), 'avisa que no sale hasta publicarlo')

        vista = self.ok(self.ejecutar(self.gerente, 'ver_campana'))
        filas = {fila['codigo'] or fila['producto']: fila for fila in vista['productos']}
        self.assertEqual(filas['ZZCB-P']['precio_de_campana'], '$15.50')
        self.assertEqual(filas['ZZCB-P']['precio_normal'], '$20.00')
        self.assertEqual(filas['ZZCB-W']['precio_de_campana'], '—')
        self.assertTrue(filas['ZZCOMBO CAMPAÑA BRIAN']['es_combo'])
        self.assertEqual((vista['productos_en_la_campana'], vista['con_precio_de_campana']), (3, 1))

        self.ok(self.ejecutar(self.gerente, 'poner_en_campana', {
            'producto': 'ZZCB-P', 'en_campana': True, 'precio_campana': 0}))
        self.assertTrue(self.panal.dcasa_black_weekend)
        self.assertFalse(self.panal.dcasa_campana_precio, '0 quita el precio de campaña')
        self.ok(self.ejecutar(self.gerente, 'poner_en_campana', {
            'producto': 'ZZCB-P', 'en_campana': True, 'precio_campana': 14}))
        self.assertIn('en_campana=true', self.error(self.ejecutar(self.gerente, 'poner_en_campana', {
            'producto': 'ZZCB-P', 'en_campana': False, 'precio_campana': 12})))
        datos = self.ok(self.ejecutar(self.gerente, 'poner_en_campana', {'producto': 'ZZCB-P', 'en_campana': False}))
        self.assertFalse(self.panal.dcasa_black_weekend)
        self.assertFalse(self.panal.dcasa_campana_precio, 'sacarlo le quita el precio de campaña')
        self.assertIn('Saqué', datos['mensaje'])


@tagged('post_install', '-at_install')
class TestCombosYCampanaPorMCP(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gerente = new_test_user(cls.env, login='combos_campana_mcp_gerente',
                                    groups='base.group_user,dcasa_base.group_gerencia')
        cls.clave = cls.env['res.users.apikeys'].with_user(cls.gerente).sudo()._generate(
            'brian', 'MCP combos y campaña', fields.Datetime.now() + timedelta(days=1))
        cls.env['product.template'].create({'name': 'ZZPIEZA COMBO MCP', 'default_code': 'ZZCB-MCP', 'type': 'consu',
                                            'sale_ok': True, 'list_price': 5.0})

    def rpc(self, metodo, params):
        cuerpo = {'jsonrpc': '2.0', 'id': 1, 'method': metodo, 'params': params}
        respuesta = self.url_open('/brian/mcp', data=json.dumps(cuerpo), headers={
            'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
            'Authorization': f'Bearer {self.clave}'})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.json()['result']

    def test_salen_por_mcp(self):
        herramientas = {h['name']: h for h in self.rpc('tools/list', {})['tools']}
        for nombre in ('ver_combos', 'ver_campana'):
            self.assertTrue(herramientas[nombre]['annotations']['readOnlyHint'], nombre)
        for nombre in ('crear_combo', 'editar_combo', 'cambiar_campana', 'poner_en_campana'):
            self.assertFalse(herramientas[nombre]['annotations']['readOnlyHint'], nombre)
        self.assertEqual(set(herramientas['crear_combo']['inputSchema']['properties']),
                         {'nombre', 'precio', 'partes', 'publicar', 'url_foto'})
        self.assertEqual(set(herramientas['poner_en_campana']['inputSchema']['required']), {'producto', 'en_campana'})
        # Crear un combo desde el MCP no lo crea: queda por confirmar (en el panel o en Telegram), como los precios.
        propuesta = self.rpc('tools/call', {'name': 'crear_combo', 'arguments': {
            'nombre': 'ZZ Combo MCP', 'precio': 10, 'partes': 'Parte: NO-EXISTE-ZZ'}})
        self.assertTrue(propuesta.get('isError'), 'una parte que no existe se dice en el acto')
        self.assertFalse(self.env['product.template'].search_count([('name', '=ilike', 'ZZ Combo MCP')]))
        propuesta = self.rpc('tools/call', {'name': 'crear_combo', 'arguments': {
            'nombre': 'ZZ Combo MCP', 'precio': 10, 'partes': 'Parte: ZZCB-MCP'}})
        self.assertTrue(propuesta['structuredContent']['requiere_confirmacion'], propuesta)
        self.assertIn('Crear el combo «ZZ Combo MCP» a $10.00', propuesta['structuredContent']['resumen'])
        self.assertFalse(self.env['product.template'].search_count([('name', '=ilike', 'ZZ Combo MCP')]))
        for nombre in ('ver_combos', 'ver_campana'):
            leido = self.rpc('tools/call', {'name': nombre, 'arguments': {}})
            self.assertFalse(leido.get('isError'), leido)
            self.assertIn('donde_se_cambia', leido['structuredContent'])
