"""Brian y el MCP con los combos de Odoo (models/herramientas_combos_tienda.py, plan del dueño del 2026-12-17).

* Solo quien cambia precios (Gerencia, quien administra el catálogo y los administradores) las ve; una vendedora, no.
* ``crear_combo``: el «Combo Cierre» de ejemplo (pañal RN, S o M + wipes) con su foto bajada por el descargador seguro
  (aquí simulado), sin ITBMS si el negocio no lo cobra. Una opción que coincide con varias no se adivina.
* ``ver_combos``: partes, tallas y etiquetas (Disponible, Quedan pocas, Agotado), nunca el número de unidades.
* ``editar_combo``: precio, publicar y partes; las partes no se cambian si el combo está en un pedido abierto, y los
  grupos viejos se borran solo si nada los nombra.
* Crear y editar piden confirmación (el dueño, 2026-12-17): quedan «por confirmar» con una tarjeta que dice el precio y
  las partes; nada cambia ni se baja hasta que una persona confirma, y lo que está mal se dice antes de la tarjeta.
* ``archivar_producto`` con combos: el combo se archiva y la cotización que lo lleva sigue calculando; una opción de un
  combo a la venta no se archiva.
Productos inventados (prefijo ZZ), ninguna cifra del negocio.
"""
import io
from unittest.mock import patch

from PIL import Image

from odoo import Command
from odoo.addons.dcasa_base import PARAMETRO_SIN_ITBMS
from odoo.addons.dcasa_conversaciones.models import adjuntos
from odoo.tests import TransactionCase, new_test_user, tagged

FOTO = 'https://cdn.example.com/combos/combo-cierre.png'
HERRAMIENTAS = ('ver_combos', 'crear_combo', 'editar_combo')
PARTES = 'Pañal: ZZBC-RN, ZZBC-S, ZZBC-M; Wipes: ZZBC-W80'


def imagen():
    salida = io.BytesIO()
    Image.new('RGB', (60, 60), (240, 200, 150)).save(salida, 'PNG')
    return salida.getvalue()


@tagged('post_install', '-at_install')
class TestCombosBrian(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gerente = new_test_user(cls.env, login='combos_brian_gerente',
                                    groups='base.group_user,dcasa_base.group_gerencia')
        cls.admin = new_test_user(cls.env, login='combos_brian_admin', groups='base.group_user,base.group_system')
        cls.vendedora = new_test_user(cls.env, login='combos_brian_vendedora',
                                      groups='base.group_user,dcasa_base.group_vendedora')
        Plantilla = cls.env['product.template']
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True}
        talla = cls.env['product.attribute'].create({
            'name': 'ZZTalla combos brian', 'create_variant': 'always',
            'value_ids': [Command.create({'name': n}) for n in ('RN', 'S', 'M')]})
        cls.panal = Plantilla.create({**base, 'name': 'ZZPAÑAL COMBOS BRIAN', 'list_price': 15.0,
                                      'attribute_line_ids': [Command.create({
                                          'attribute_id': talla.id, 'value_ids': [Command.set(talla.value_ids.ids)]})]})
        for variante in cls.panal.product_variant_ids:
            variante.default_code = f'ZZBC-{variante.product_template_attribute_value_ids.name}'
        variantes = {v.product_template_attribute_value_ids.name: v for v in cls.panal.product_variant_ids}
        cls.rn, cls.s, cls.m = variantes['RN'], variantes['S'], variantes['M']
        cls.wipes = Plantilla.create({**base, 'name': 'ZZWIPES COMBOS BRIAN', 'default_code': 'ZZBC-W80',
                                      'list_price': 20.0}).product_variant_id
        cls.toalla_uno = Plantilla.create({**base, 'name': 'ZZTOALLA COMBOS UNO', 'default_code': 'ZZBC-T1',
                                           'list_price': 8.0}).product_variant_id
        cls.toalla_dos = Plantilla.create({**base, 'name': 'ZZTOALLA COMBOS DOS', 'default_code': 'ZZBC-T2',
                                           'list_price': 9.0}).product_variant_id
        ubicacion = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        for variante, cantidad in ((cls.rn, 20), (cls.s, 2), (cls.wipes, 30)):   # M agotada; S, pocas
            cls.env['stock.quant'].with_context(inventory_mode=True).create({
                'product_id': variante.id, 'location_id': ubicacion.id,
                'inventory_quantity': cantidad})._apply_inventory()
        cls.cliente = cls.env['res.partner'].create({'name': 'ZZCLIENTA COMBOS BRIAN', 'phone': '6000-1717'})
        cls.env['ir.config_parameter'].sudo().set_param(PARAMETRO_SIN_ITBMS, '1')

    def setUp(self):
        super().setUp()
        self.bajadas = []

        def descargar(url, max_bytes=adjuntos.MAX_BYTES, origen_confiable=None):
            self.bajadas.append(url)
            return self.contenido

        self.contenido = imagen()
        for parche in (patch.object(adjuntos, 'descargar', side_effect=descargar),
                       patch.object(adjuntos, 'url_permitida', return_value=True)):   # sin DNS: nada sale a internet
            parche.start()
            self.addCleanup(parche.stop)

    def ejecutar(self, usuario, nombre, argumentos=None, confirmar=True):
        """Como desde el MCP. Crear y editar un combo quedan por confirmar: con ``confirmar`` (de fábrica) la misma
        persona la confirma enseguida, como el botón «Confirmar» de Telegram o del panel."""
        Brian = self.env['brian.herramientas'].with_user(usuario)
        respuesta = Brian.ejecutar(nombre, argumentos or {}, canal='mcp')
        if confirmar and respuesta.get('requiere_confirmacion'):
            return Brian.confirmar(respuesta['accion_id'])
        return respuesta

    def ok(self, respuesta):
        self.assertTrue(respuesta['ok'], respuesta)
        return respuesta['datos']

    def error(self, respuesta):
        self.assertFalse(respuesta['ok'], respuesta)
        return respuesta['error']

    def crear(self, nombre='ZZ Combo Cierre', partes=PARTES, **otros):
        return self.ok(self.ejecutar(self.gerente, 'crear_combo', {
            'nombre': nombre, 'precio': 31.5, 'partes': partes, **otros}))

    def combo(self, nombre='ZZ COMBO CIERRE'):
        return self.env['product.template'].with_context(active_test=False).search(
            [('name', '=', nombre), ('type', '=', 'combo')])

    # ------------------------------------------------------------------ quién y cómo

    def test_quien_las_ve_y_el_contrato(self):
        Brian = self.env['brian.herramientas']
        for usuario, las_ve in ((self.gerente, True), (self.admin, True), (self.vendedora, False)):
            nombres = {h['name'] for h in Brian.with_user(usuario).catalogo()}
            for nombre in HERRAMIENTAS:
                with self.subTest(usuario=usuario.login, nombre=nombre):
                    self.assertEqual(nombre in nombres, las_ve)
        for nombre, argumentos in (('ver_combos', {}), ('crear_combo', {
                'nombre': 'ZZ Combo Vendedora', 'precio': 10, 'partes': PARTES, 'url_foto': FOTO}),
                ('editar_combo', {'combo': 'ZZ Combo Cierre', 'precio': 1})):
            with self.subTest(nombre=nombre):
                self.assertIn('no tienes permiso', self.error(self.ejecutar(self.vendedora, nombre, argumentos)))
        self.assertFalse(self.combo('ZZ COMBO VENDEDORA'))
        self.assertEqual(self.bajadas, [], 'a quien no tiene permiso no se le baja nada')
        todas = Brian._todas()
        self.assertEqual(todas['ver_combos']['nivel'], 'lectura')
        self.assertEqual(todas['crear_combo']['nivel'], 'sensible', 'el dueño: crear un combo pide confirmación')
        self.assertEqual(todas['editar_combo']['nivel'], 'sensible', 'el dueño: editar un combo pide confirmación')
        self.assertIn('cambiar_combo', todas, 'el de los combos cama + colchón sigue: el nuevo no lo pisa')
        for nombre in HERRAMIENTAS:
            with self.subTest(nombre=nombre):
                self.assertLessEqual(len(todas[nombre]['parametros']), 5)

    # ------------------------------------------------------------------ crear y ver

    def test_crear_el_combo_cierre(self):
        datos = self.crear(url_foto=FOTO)
        combo = self.combo()
        self.assertEqual(len(combo), 1)
        self.assertEqual((combo.type, combo.list_price, combo.is_published, combo.sale_ok),
                         ('combo', 31.5, False, True))
        self.assertFalse(combo.taxes_id, 'el negocio no cobra ITBMS: nace sin impuesto, como crear_producto')
        self.assertTrue(combo.image_1920)
        self.assertEqual(self.bajadas, [FOTO])
        self.assertEqual(combo.combo_ids.mapped('name'), ['Pañal', 'Wipes'])
        self.assertEqual(combo.combo_ids[0].combo_item_ids.product_id, self.rn | self.s | self.m)
        self.assertEqual(combo.combo_ids[1].combo_item_ids.product_id, self.wipes)
        self.assertIn('creado', datos['mensaje'])
        self.assertIn('no lleva ITBMS', datos['itbms'])
        self.assertEqual((datos['publicado_en_web'], datos['tiene_foto']), (False, True))
        self.assertIn('No está publicado', ' '.join(datos['avisos']))
        self.assertEqual(datos['abrir']['res_id'], combo.id)

    def test_ver_combos_dice_etiquetas_y_nunca_numeros(self):
        self.crear()
        datos = self.ok(self.ejecutar(self.gerente, 'ver_combos', {'combo': 'ZZ Combo Cierre'}))
        self.assertEqual(datos['encontrados'], 1)
        ficha = datos['combos'][0]
        self.assertEqual(ficha['disponibilidad'], 'Disponible')
        panal, wipes = ficha['partes']
        self.assertEqual(panal['parte'], 'Pañal')
        self.assertEqual([(o['talla'], o['codigo'], o['disponibilidad']) for o in panal['opciones']],
                         [('RN', 'ZZBC-RN', 'Disponible'), ('S', 'ZZBC-S', 'Quedan pocas'),
                          ('M', 'ZZBC-M', 'Agotado')])
        self.assertEqual(wipes['opciones'][0]['codigo'], 'ZZBC-W80')
        texto = str(datos)
        for cantidad in ('20', '30'):
            self.assertNotIn(f"'{cantidad}'", texto, 'nunca el número de unidades')
        self.assertNotIn('qty', texto)
        self.assertIn('partes_sueltas_desde', ficha)
        # La lista de todos (y el admin también la lee).
        todos = self.ok(self.ejecutar(self.admin, 'ver_combos'))
        self.assertIn('ZZ COMBO CIERRE', [c['combo'] for c in todos['combos']])

    def test_una_opcion_que_no_deja_dudas_o_la_parte_mal_escrita(self):
        mensaje = self.error(self.ejecutar(self.gerente, 'crear_combo', {
            'nombre': 'ZZ Combo Dudoso', 'precio': 12, 'partes': 'Pañal: ZZBC-RN; Toalla: ZZTOALLA COMBOS'}))
        self.assertIn('No pude armar las partes', mensaje)
        self.assertIn('Hay varios', mensaje)
        self.assertIn('ZZBC-T1', mensaje, 'el error dice cuáles son, con su código')
        self.assertIn('ZZBC-T2', mensaje)
        self.assertFalse(self.combo('ZZ COMBO DUDOSO'))
        casos = [
            ({'partes': 'ZZBC-RN, ZZBC-S'}, 'No entendí la parte'),
            ({'partes': 'Pañal: ZZBC-RN; pañal: ZZBC-S'}, 'está dos veces'),
            ({'partes': 'Pañal: ZZBC-RN, ZZBC-RN'}, 'está dos veces'),
            ({'partes': 'Pañal: NO-EXISTE-ZZ'}, 'No encontré'),
            ({'precio': 0}, 'mayor que cero'),
            ({'precio': 'mucho'}, 'no es un precio'),
        ]
        for cambio, esperado in casos:
            with self.subTest(cambio=cambio):
                argumentos = {'nombre': 'ZZ Combo Malo', 'precio': 12, 'partes': PARTES, **cambio}
                self.assertIn(esperado, self.error(self.ejecutar(self.gerente, 'crear_combo', argumentos)))
        self.assertFalse(self.combo('ZZ COMBO MALO'))
        self.crear()
        self.assertIn('Ya hay un producto', self.error(self.ejecutar(self.gerente, 'crear_combo', {
            'nombre': 'zz combo cierre', 'precio': 12, 'partes': PARTES})))
        self.contenido = b'<html>no es foto</html>'
        self.assertIn('no es una foto', self.error(self.ejecutar(self.gerente, 'crear_combo', {
            'nombre': 'ZZ Combo Sin Foto', 'precio': 12, 'partes': PARTES, 'url_foto': FOTO})))
        self.assertFalse(self.combo('ZZ COMBO SIN FOTO'), 'una foto mala no deja nada a medias')
        self.assertEqual(self.env['product.combo'].search_count([('name', '=', 'Pañal'), ('combo_item_ids.product_id',
                                                                                        'in', self.rn.ids)]), 1)

    # ------------------------------------------------------------------ piden confirmación

    def test_crear_y_editar_piden_confirmacion_con_tarjeta_clara(self):
        Accion = self.env['brian.accion'].sudo()
        Brian = self.env['brian.herramientas'].with_user(self.gerente)
        propuesta = self.ejecutar(self.gerente, 'crear_combo', {
            'nombre': 'ZZ Combo Cierre', 'precio': 31.5, 'partes': PARTES, 'url_foto': FOTO}, confirmar=False)
        self.assertFalse(propuesta['ok'])
        self.assertTrue(propuesta['requiere_confirmacion'])
        resumen = propuesta['resumen']
        self.assertIn('Crear el combo «ZZ Combo Cierre» a $31.50, sin publicar en la web', resumen)
        self.assertIn('• Pañal: ', resumen)
        self.assertIn('ZZBC-RN', resumen)
        self.assertIn('• Wipes: ', resumen)
        self.assertIn('se baja al confirmar', resumen)
        self.assertEqual(Accion.browse(propuesta['accion_id']).estado, 'por_confirmar')
        self.assertFalse(self.combo(), 'nada se crea antes de confirmar')
        self.assertEqual(self.bajadas, [], 'ni se baja la foto')
        Brian.rechazar(propuesta['accion_id'])
        self.assertEqual(Accion.browse(propuesta['accion_id']).estado, 'rechazada')
        self.assertFalse(self.combo())

        # Lo que está mal se dice en el acto, sin tarjeta.
        mal = self.ejecutar(self.gerente, 'crear_combo', {
            'nombre': 'ZZ Combo Malo', 'precio': 12, 'partes': 'Pañal: NO-EXISTE-ZZ'}, confirmar=False)
        self.assertFalse(mal.get('requiere_confirmacion'), mal)
        self.assertIn('No encontré', mal['error'])

        propuesta = self.ejecutar(self.gerente, 'crear_combo', {
            'nombre': 'ZZ Combo Cierre', 'precio': 31.5, 'partes': PARTES, 'publicar': True}, confirmar=False)
        self.assertIn('y publicarlo en la web', propuesta['resumen'])
        datos = self.ok(Brian.confirmar(propuesta['accion_id']))
        self.assertIn('creado', datos['mensaje'])
        combo = self.combo()
        self.assertEqual((combo.list_price, combo.is_published), (31.5, True))
        self.assertEqual(Accion.browse(propuesta['accion_id']).estado, 'hecha')

        propuesta = self.ejecutar(self.gerente, 'editar_combo', {
            'combo': 'ZZ Combo Cierre', 'precio': 29, 'publicar': False,
            'partes': 'Pañal: ZZBC-S; Wipes: ZZBC-W80'}, confirmar=False)
        self.assertTrue(propuesta['requiere_confirmacion'])
        resumen = propuesta['resumen']
        self.assertIn('Cambiar el combo «ZZ COMBO CIERRE»', resumen)
        self.assertIn('• Precio: $31.50 → $29.00', resumen)
        self.assertIn('• Quitarlo de la web', resumen)
        self.assertIn('• Partes nuevas', resumen)
        self.assertIn('ZZBC-S', resumen)
        self.assertEqual((combo.list_price, combo.is_published), (31.5, True), 'nada cambia antes de confirmar')
        self.ok(Brian.confirmar(propuesta['accion_id']))
        self.assertEqual((combo.list_price, combo.is_published), (29.0, False))
        self.assertEqual(combo.combo_ids[0].combo_item_ids.product_id, self.s)
        self.assertIn('Dime qué cambio', self.error(self.ejecutar(self.gerente, 'editar_combo',
                                                                  {'combo': 'ZZ Combo Cierre'}, confirmar=False)))

    # ------------------------------------------------------------------ editar

    def test_editar_precio_publicar_y_partes(self):
        self.crear()
        combo = self.combo()
        viejos = combo.combo_ids
        datos = self.ok(self.ejecutar(self.gerente, 'editar_combo', {
            'combo': 'ZZ Combo Cierre', 'precio': 29.5, 'publicar': True, 'url_foto': FOTO}))
        self.assertEqual((combo.list_price, combo.is_published), (29.5, True))
        self.assertTrue(combo.image_1920)
        self.assertIn('publicado en la web', datos['mensaje'])
        datos = self.ok(self.ejecutar(self.gerente, 'editar_combo', {
            'combo': 'ZZ Combo Cierre', 'partes': 'Pañal: ZZBC-S, ZZBC-M; Wipes: ZZBC-W80; Toalla: ZZBC-T1'}))
        self.assertIn('partes nuevas', datos['mensaje'])
        self.assertEqual(combo.combo_ids.mapped('name'), ['Pañal', 'Wipes', 'Toalla'])
        self.assertEqual(combo.combo_ids[0].combo_item_ids.product_id, self.s | self.m)
        self.assertFalse(viejos.exists(), 'los grupos viejos que nada nombra se borran')
        self.assertIn('Dime qué cambio', self.error(self.ejecutar(self.gerente, 'editar_combo',
                                                                  {'combo': 'ZZ Combo Cierre'})))

    def test_no_cambia_las_partes_con_un_pedido_abierto(self):
        self.crear()
        combo = self.combo()
        viejos = combo.combo_ids
        cotizacion = self.env['sale.order'].create({'partner_id': self.cliente.id})
        cotizacion._dcasa_agregar_producto(combo.product_variant_id, 1,
                                           elecciones={viejos[0].id: self.rn.id})
        mensaje = self.error(self.ejecutar(self.gerente, 'editar_combo', {
            'combo': 'ZZ Combo Cierre', 'partes': 'Pañal: ZZBC-S; Wipes: ZZBC-W80'}))
        self.assertIn(cotizacion.name, mensaje)
        self.assertIn('crear_combo', mensaje)
        self.assertEqual(combo.combo_ids, viejos, 'no cambió nada')
        # El precio sí se cambia: las cotizaciones abiertas se quedan con el suyo hasta que se recalculen.
        self.ok(self.ejecutar(self.gerente, 'editar_combo', {'combo': 'ZZ Combo Cierre', 'precio': 30}))
        cotizacion.order_line.invalidate_recordset()
        self.assertTrue(cotizacion.order_line.filtered('combo_item_id'), 'la cotización sigue entera')
        # Cancelada ya no estorba, pero su línea nombra el grupo viejo: ese grupo se queda.
        cotizacion._action_cancel()
        self.ok(self.ejecutar(self.gerente, 'editar_combo', {
            'combo': 'ZZ Combo Cierre', 'partes': 'Pañal: ZZBC-S; Wipes: ZZBC-W80'}))
        self.assertFalse(viejos & combo.combo_ids)
        self.assertEqual(viejos.exists(), viejos, 'los nombra una venta vieja (cancelada): se quedan sueltos')
        nuevos = combo.combo_ids
        self.ok(self.ejecutar(self.gerente, 'editar_combo', {
            'combo': 'ZZ Combo Cierre', 'partes': 'Pañal: ZZBC-M; Wipes: ZZBC-W80'}))
        self.assertFalse(nuevos.exists(), 'los que no nombra nadie se borran')

    def test_un_combo_archivado_no_se_edita(self):
        self.crear()
        self.combo().active = False
        self.assertIn('archivado', self.error(self.ejecutar(self.gerente, 'editar_combo', {
            'combo': 'ZZ Combo Cierre', 'precio': 10})))

    # ------------------------------------------------------------------ archivar

    def test_archivar_el_combo_y_la_cotizacion_sigue(self):
        self.crear()
        combo = self.combo()
        cotizacion = self.env['sale.order'].create({'partner_id': self.cliente.id})
        cotizacion._dcasa_agregar_producto(combo.product_variant_id, 1, elecciones={combo.combo_ids[0].id: self.s.id})
        total = cotizacion.amount_total
        propuesta = self.ejecutar(self.gerente, 'archivar_producto', {'producto': 'ZZ Combo Cierre',
                                                                      'motivo': 'terminó la temporada'},
                                  confirmar=False)
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        self.assertIn(cotizacion.name, propuesta.get('resumen') or str(propuesta))
        resultado = self.env['brian.herramientas'].with_user(self.gerente).confirmar(propuesta['accion_id'])
        self.assertTrue(resultado.get('ok', True), resultado)
        self.assertFalse(combo.active)
        self.assertTrue(combo.combo_ids, 'sus grupos se quedan')
        cotizacion.order_line._compute_price_unit()   # recalcular no revienta: los grupos siguen en el combo
        self.assertEqual(cotizacion.amount_total, total)
        # Ya archivado, sus opciones dejan de contar como opción de un combo a la venta (y se pueden archivar).
        self.assertFalse(self.s._dcasa_combos_que_lo_llevan())

    def test_una_opcion_de_un_combo_a_la_venta_no_se_archiva(self):
        self.crear(partes='Pañal: ZZBC-RN; Toalla: ZZBC-T1')
        mensaje = self.error(self.ejecutar(self.gerente, 'archivar_producto', {'producto': 'ZZBC-T1', 'motivo': 'x'}))
        self.assertIn('es opción del combo', mensaje)
        self.assertIn('ZZ COMBO CIERRE', mensaje)
        self.assertTrue(self.toalla_uno.active)
