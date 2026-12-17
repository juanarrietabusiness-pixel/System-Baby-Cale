"""``crear_producto`` sin ITBMS y ``poner_talla_producto`` (pedido del dueño de Baby Caleb, 2026-12-17).

Baby Caleb no cobra ITBMS: el producto que crea Brian nace sin impuesto y la respuesta dice que el precio es el final
(la plantilla de D'CASA sigue sumando el 7 %: test_herramientas). Las tallas quedan como las del catálogo
(dcasa_catalogo/catalogo.py): el atributo «Talla» que crea variantes, cada talla con su código, su caja
(``dcasa_presentacion``) y su precio exacto (``list_price`` = la más barata, ``price_extra`` = lo de más).
"""
from odoo.addons.dcasa_base import aplicar_sin_itbms
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestTallasBrian(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Gerencia de ventas que edita productos, pero SIN ser administradora: lo que Odoo deja solo a los
        # administradores no le hace falta (el atributo y su línea se escriben con sudo tras revisar el permiso).
        cls.gerente = new_test_user(cls.env, login='tallas_gerente', name='Gerente Tallas',
                                    groups='base.group_user,sales_team.group_sale_manager,product.group_product_manager')
        cls.vendedor = new_test_user(cls.env, login='tallas_vendedor', name='Vendedor Tallas',
                                     groups='base.group_user,sales_team.group_sale_salesman')

    def ejecutar(self, nombre, argumentos, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.gerente).ejecutar(nombre, argumentos)

    def ok(self, respuesta):
        self.assertTrue(respuesta.get('ok'), respuesta)
        return respuesta['datos']

    def precios(self, plantilla):
        variantes = plantilla.with_context(active_test=False).product_variant_ids
        return {v.default_code: round(v.lst_price, 2) for v in variantes}

    def crear(self, nombre='Tallazeta Pañal', precio=30.0, categoria='Pañales'):
        self.ok(self.ejecutar('crear_producto', {'nombre': nombre, 'precio': precio, 'categoria': categoria}))
        plantilla = self.env['product.template'].search([('name', '=ilike', nombre)])
        self.assertEqual(len(plantilla), 1)
        return plantilla

    # ------------------------------------------------------------------
    # crear_producto
    # ------------------------------------------------------------------

    def test_sin_itbms_el_precio_es_el_final(self):
        aplicar_sin_itbms(self.env)
        datos = self.ok(self.ejecutar('crear_producto', {'nombre': 'Tallazeta Sin ITBMS', 'precio': 25.5}))
        plantilla = self.env['product.template'].search([('name', '=ilike', 'Tallazeta Sin ITBMS')])
        self.assertEqual(len(plantilla), 1)
        self.assertFalse(plantilla.taxes_id, 'Baby Caleb no cobra ITBMS: nada se suma')
        self.assertEqual(datos['precio'], '$25.50')
        self.assertNotIn('precio_con_itbms', datos)
        self.assertIn('Precio final', datos['itbms'])
        self.assertFalse(datos['publicado_en_web'])
        self.assertFalse(plantilla.allow_out_of_stock_order)

    def test_sin_itbms_aunque_la_empresa_tenga_impuesto(self):
        """El interruptor manda: con ``sin_itbms`` encendido, un impuesto por defecto que quedó no se le pone."""
        impuesto = self.env.company.account_sale_tax_id
        aplicar_sin_itbms(self.env)
        self.env.company.account_sale_tax_id = impuesto
        self.ok(self.ejecutar('crear_producto', {'nombre': 'Tallazeta Interruptor', 'precio': 10}))
        plantilla = self.env['product.template'].search([('name', '=ilike', 'Tallazeta Interruptor')])
        self.assertEqual(len(plantilla), 1)
        self.assertFalse(plantilla.taxes_id)

    def test_con_itbms_lo_dice(self):
        """La plantilla de D'CASA (con ITBMS) sigue igual: se suma y la respuesta lo dice."""
        datos = self.ok(self.ejecutar('crear_producto', {'nombre': 'Tallazeta Con ITBMS', 'precio': 25.5}))
        self.assertIn('se le suma el ITBMS', datos['itbms'])
        self.assertIn('precio_con_itbms', datos)

    def test_descripciones_sin_el_7_fijo(self):
        """La descripción ya no promete «se suma el 7 %»: depende del negocio."""
        todas = self.env['brian.herramientas']._todas()
        crear = todas['crear_producto']
        self.assertNotIn('7 %', crear['descripcion'])
        self.assertNotIn('7 %', crear['parametros']['precio']['description'])
        self.assertIn('poner_talla_producto', crear['descripcion'])

    def test_la_categoria_del_catalogo_lleva_la_de_la_tienda(self):
        plantilla = self.crear(nombre='Tallazeta Web')
        self.assertEqual(plantilla.categ_id, self.env.ref('dcasa_catalogo.product_category_panales'))
        self.assertEqual(plantilla.public_categ_ids, self.env.ref('dcasa_catalogo.public_category_panales'))

    # ------------------------------------------------------------------
    # poner_talla_producto
    # ------------------------------------------------------------------

    def test_tallas_como_el_catalogo(self):
        plantilla = self.crear()
        datos = self.ok(self.ejecutar('poner_talla_producto', {
            'producto': 'Tallazeta Pañal', 'talla': 'M', 'precio': 30, 'caja': 'Tallazeta M — caja de 100',
            'codigo': 'TZ-M'}))
        self.assertIn('pasó a ser la talla «M»', ' '.join(datos['avisos']))
        self.assertEqual(plantilla.product_variant_count, 1, 'la primera talla es su única variante de siempre')
        linea = plantilla.attribute_line_ids
        self.assertEqual(linea.attribute_id.name, 'Talla')
        self.assertEqual((linea.attribute_id.create_variant, linea.attribute_id.display_type), ('always', 'radio'))
        self.assertEqual(plantilla.product_variant_id.dcasa_presentacion, 'Tallazeta M — caja de 100')

        self.ok(self.ejecutar('poner_talla_producto', {
            'producto': 'Tallazeta Pañal', 'talla': 'rn', 'precio': 28, 'caja': 'caja de 160', 'codigo': 'TZ-RN'}))
        self.ok(self.ejecutar('poner_talla_producto', {
            'producto': 'TZ-M', 'talla': 'XL', 'precio': 35.5, 'caja': 'caja de 120', 'codigo': 'TZ-XL'}))
        self.assertEqual(self.precios(plantilla), {'TZ-RN': 28.0, 'TZ-M': 30.0, 'TZ-XL': 35.5})
        self.assertEqual(plantilla.list_price, 28.0, 'el precio del producto es el de la talla más barata')
        self.assertEqual(sorted(linea.value_ids.mapped('name')), ['M', 'RN', 'XL'], 'RN se escribe como la lista')

        # Cambiar solo el precio de una talla: las demás no se mueven, aunque cambie la más barata.
        datos = self.ok(self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'M',
                                                               'precio': 25}))
        self.assertEqual(self.precios(plantilla), {'TZ-RN': 28.0, 'TZ-M': 25.0, 'TZ-XL': 35.5})
        self.assertEqual(plantilla.list_price, 25.0)
        self.assertEqual(datos['talla']['precio'], '$25.00')
        # Solo la caja: el precio sigue.
        self.ok(self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'RN',
                                                       'caja': 'caja de 150'}))
        rn = plantilla.product_variant_ids.filtered(lambda v: v.default_code == 'TZ-RN')
        self.assertEqual((rn.dcasa_presentacion, rn.lst_price), ('caja de 150', 28.0))
        # Lo que ve Brian en la ficha: cada talla con su precio y su caja.
        variantes = {v['codigo']: v for v in datos['variantes']}
        self.assertEqual(variantes['TZ-XL']['precio'], '$35.50')
        self.assertEqual(variantes['TZ-XL']['presentacion'], 'caja de 120')

    def test_una_talla_nueva_pide_precio_y_codigo(self):
        self.crear()
        sin_codigo = self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'S', 'precio': 9})
        self.assertFalse(sin_codigo['ok'])
        self.assertIn('precio y su código', sin_codigo['error'])
        sin_precio = self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'S',
                                                            'codigo': 'TZ-S'})
        self.assertFalse(sin_precio['ok'])
        nada = self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'S'})
        self.assertFalse(nada['ok'])
        negativo = self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'S', 'precio': -1,
                                                          'codigo': 'TZ-S'})
        self.assertFalse(negativo['ok'])
        plantilla = self.env['product.template'].search([('name', '=ilike', 'Tallazeta Pañal')])
        self.assertFalse(plantilla.attribute_line_ids)

    def test_codigo_repetido_no(self):
        self.crear()
        self.env['product.template'].create({'name': 'Tallazeta Otro', 'default_code': 'TZ-OCUPADO'})
        respuesta = self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'M', 'precio': 9,
                                                           'codigo': 'tz-ocupado'})
        self.assertFalse(respuesta['ok'])
        self.assertIn('ya es de otro', respuesta['error'])

    def test_la_archivada_sigue_archivada(self):
        """Al agregar una talla, Odoo vuelve a activar las variantes archivadas de la línea (la Nateen L): no."""
        plantilla = self.crear()
        for talla, codigo, precio in (('RN', 'TZ-RN', 28), ('M', 'TZ-M', 30)):
            self.ok(self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': talla,
                                                           'precio': precio, 'codigo': codigo}))
        archivada = plantilla.product_variant_ids.filtered(lambda v: v.default_code == 'TZ-M')
        archivada.active = False
        self.ok(self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'XL', 'precio': 33,
                                                       'codigo': 'TZ-XL'}))
        self.assertFalse(archivada.active)
        self.assertEqual(sorted(plantilla.product_variant_ids.mapped('default_code')), ['TZ-RN', 'TZ-XL'])
        # Cambiarle algo a la archivada no la reactiva: lo dice.
        datos = self.ok(self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'M',
                                                               'precio': 31}))
        self.assertTrue(datos['talla']['archivada'])
        self.assertIn('archivada', ' '.join(datos['avisos']))
        self.assertFalse(archivada.active)
        self.assertEqual(round(archivada.lst_price, 2), 31.0)

    def test_una_talla_desconocida_va_al_final(self):
        self.crear()
        datos = self.ok(self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'Tallazeta 5',
                                                               'precio': 12, 'codigo': 'TZ-5'}))
        self.assertIn('la agregué al final', ' '.join(datos['avisos']))
        atributo = self.env['brian.herramientas']._b_atributo_talla()
        nuevo = atributo.value_ids.filtered(lambda v: v.name == 'Tallazeta 5')
        self.assertEqual(nuevo.sequence, max(atributo.value_ids.mapped('sequence')))

    def test_otras_opciones_no(self):
        """Un producto con Tamaño o Color se cambia desde su ficha (las combinaciones no caben en una llamada)."""
        color = self.env['product.attribute'].create({'name': 'Tallazeta Color', 'create_variant': 'always'})
        rojo = self.env['product.attribute.value'].create({'name': 'Rojo', 'attribute_id': color.id})
        self.env['product.template'].create({'name': 'Tallazeta Color', 'attribute_line_ids': [
            (0, 0, {'attribute_id': color.id, 'value_ids': [(6, 0, rojo.ids)]})]})
        respuesta = self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Color', 'talla': 'M', 'precio': 9,
                                                           'codigo': 'TZC-M'})
        self.assertFalse(respuesta['ok'])
        self.assertIn('otras opciones', respuesta['error'])

    def test_solo_gerencia_de_ventas(self):
        self.crear()
        nombres = {e['name'] for e in self.env['brian.herramientas'].with_user(self.vendedor).catalogo()}
        self.assertNotIn('poner_talla_producto', nombres)
        respuesta = self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'M', 'precio': 9,
                                                           'codigo': 'TZ-M'}, usuario=self.vendedor)
        self.assertFalse(respuesta['ok'])

    def test_queda_en_la_auditoria(self):
        self.crear()
        self.ok(self.ejecutar('poner_talla_producto', {'producto': 'Tallazeta Pañal', 'talla': 'M', 'precio': 9,
                                                       'codigo': 'TZ-M'}))
        accion = self.env['brian.accion'].sudo().search([('herramienta', '=', 'poner_talla_producto')], limit=1)
        self.assertTrue(accion, 'como toda herramienta de construcción, queda auditada')

    def test_la_ficha_dice_fotos_y_video(self):
        self.crear()
        datos = self.ok(self.ejecutar('ver_producto', {'producto': 'Tallazeta Pañal'}))
        self.assertEqual((datos['fotos_extra'], datos['tiene_video']), (0, False))
