import base64
import io
import os
from unittest.mock import MagicMock, patch

import requests
from PIL import Image

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged

TOKEN = 'y' * 40
ENTORNO = {'TIENDA_FEED_TOKEN': TOKEN, 'CANONICAL_HOST': 'staging.dcasapty.com'}


@tagged('post_install', '-at_install')
class TestMarcasDeCambio(TransactionCase):
    """Precio, existencias, ventas y facturas dejan la página «pendiente» para el Worker."""

    def setUp(self):
        super().setUp()
        self.Pendiente = self.env['dcasa.tienda.pendiente'].sudo()
        self.Pendiente.search([]).unlink()
        self.producto = self.env['product.template'].create({
            'name': 'Silla marcas prueba', 'list_price': 25, 'is_published': True, 'is_storable': True,
        })
        self.variante = self.producto.product_variant_id
        self._confirmar()
        self.Pendiente.search([]).unlink()
        self.cliente = self.env['res.partner'].create({'name': 'Cliente marcas prueba'})

    def _confirmar(self):
        """Lo que pasa al confirmar la transacción (precommit)."""
        self.env.flush_all()
        self.env.cr.flush()

    def _marcados(self):
        self._confirmar()
        return set(self.Pendiente.search([]).mapped('producto_id'))

    def test_precio_y_nombre(self):
        self.producto.list_price = 30
        self.assertIn(self.producto.id, self._marcados())

    def test_campo_que_no_se_ve_no_marca(self):
        self.producto.write({'description_purchase': 'nota interna'})
        self.assertNotIn(self.producto.id, self._marcados())

    def test_varios_cambios_una_marca(self):
        self.producto.list_price = 31
        self.producto.name = 'Silla marcas prueba 2'
        self._confirmar()
        self.assertEqual(self.Pendiente.search_count([('producto_id', '=', self.producto.id)]), 1)

    def test_combo_y_sus_opciones(self):
        """Las partes de un combo y sus opciones salen en su ficha, en /combos y en la portada (dcasa_catalogo)."""
        grupo = self.env['product.combo'].create({
            'name': 'Grupo marcas prueba', 'combo_item_ids': [Command.create({'product_id': self.variante.id})]})
        combo = self.env['product.template'].create({
            'name': 'Combo marcas prueba', 'type': 'combo', 'is_published': True,
            'combo_ids': [Command.set(grupo.ids)]})
        self._confirmar()
        self.Pendiente.search([]).unlink()
        grupo.name = 'Grupo marcas prueba 2'
        self.assertIn(combo.id, self._marcados())
        self.Pendiente.search([]).unlink()
        grupo.combo_item_ids.extra_price = 2.0
        self.assertIn(combo.id, self._marcados())
        self.Pendiente.search([]).unlink()
        otra = self.env['product.template'].create({'name': 'Otra opción marcas prueba', 'list_price': 5})
        self._confirmar()
        self.Pendiente.search([]).unlink()
        grupo.combo_item_ids = [Command.create({'product_id': otra.product_variant_id.id})]
        self.assertIn(combo.id, self._marcados())

    def test_categoria_regenera_todo(self):
        self.env['product.public.category'].create({'name': 'Categoría marcas'})
        self.assertIn(0, self._marcados())

    def test_plantilla_menu_pagina_y_tarifa_regeneran_todo(self):
        """El borde guarda el HTML entero (cabecera, pie, menú): editar el sitio lo invalida."""
        vista = self.env['ir.ui.view'].create({
            'name': 'Vista marcas prueba', 'type': 'qweb', 'key': 'dcasa_tienda_borde.vista_marcas_prueba',
            'arch': '<t t-name="dcasa_tienda_borde.vista_marcas_prueba"><p>uno</p></t>'})
        self.assertIn(0, self._marcados())
        self.Pendiente.search([]).unlink()
        vista.arch = '<t t-name="dcasa_tienda_borde.vista_marcas_prueba"><p>dos</p></t>'
        self.assertIn(0, self._marcados())
        self.Pendiente.search([]).unlink()
        sitio = self.env['website'].search([], limit=1)
        self.env['website.menu'].create({'name': 'Menú marcas', 'url': '/shop', 'website_id': sitio.id})
        self.assertIn(0, self._marcados())
        self.Pendiente.search([]).unlink()
        tarifa = self.env['product.pricelist'].create({'name': 'Tarifa marcas'})
        self.env['product.pricelist.item'].create({
            'pricelist_id': tarifa.id, 'compute_price': 'percentage', 'percent_price': 10})
        self.assertIn(0, self._marcados())

    def test_carrusel_de_la_portada_regenera_todo(self):
        """Elegir, reordenar o quitar un producto del carrusel cambia la portada guardada en el borde."""
        sitio = self.env['website'].search([], limit=1)
        Diapositiva = self.env['dcasa.portada.diapositiva']
        diapositiva = Diapositiva.create({'website_id': sitio.id, 'product_tmpl_id': self.producto.id})
        self.assertIn(0, self._marcados())
        self.Pendiente.search([]).unlink()
        diapositiva.sequence = 99
        self.assertIn(0, self._marcados())
        self.Pendiente.search([]).unlink()
        diapositiva.unlink()
        self.assertIn(0, self._marcados())

    def test_los_segundos_del_carrusel_de_la_portada_regeneran_todo(self):
        """Los segundos que dura cada foto del hero van en el HTML de la portada: crear o cambiar los ajustes del
        carrusel (website_dcasa, models/portada.py) la regenera, y también quitarlos o agregar un producto."""
        sitio = self.env['website'].search([], limit=1)
        Ajustes = self.env['dcasa.portada.ajustes']
        ajustes = Ajustes.create({'website_id': sitio.id, 'segundos': 3})
        self.assertIn(0, self._marcados(), 'crear los ajustes')
        self.Pendiente.search([]).unlink()
        ajustes.segundos = 2
        self.assertIn(0, self._marcados(), 'cambiar los segundos')
        self.Pendiente.search([]).unlink()
        ajustes.write({'diapositiva_ids': [(0, 0, {'product_tmpl_id': self.producto.id})]})
        self.assertIn(0, self._marcados(), 'y agregar un producto al carrusel desde la pantalla de los ajustes')
        self.Pendiente.search([]).unlink()
        ajustes.unlink()
        self.assertIn(0, self._marcados(), 'quitar los ajustes')

    def test_los_reels_de_la_portada_regeneran_todo(self):
        """Los reels de Instagram van en el HTML de la portada (website_dcasa, models/reels.py): encender o apagar la
        sección, agregar un reel, cambiarle el texto, el enlace, la portada o el orden, apagarlo o quitarlo la
        regenera en el borde."""
        sitio = self.env['website'].search([], limit=1)
        ajustes = self.env['dcasa.reels.ajustes']._dcasa_del_sitio(sitio, crear=True)
        self.assertIn(0, self._marcados(), 'crear los ajustes')
        self.Pendiente.search([]).unlink()
        ajustes.mostrar = True
        self.assertIn(0, self._marcados(), 'encender la sección')

        def portada(color):
            salida = io.BytesIO()
            Image.new('RGB', (90, 160), color).save(salida, 'PNG')
            return base64.b64encode(salida.getvalue())

        self.Pendiente.search([]).unlink()
        reel = self.env['dcasa.reel'].create({'website_id': sitio.id, 'titulo': 'Video de prueba borde',
                                              'url': 'https://www.instagram.com/reel/ZZBorde1/',
                                              'portada': portada((238, 146, 74))})
        self.assertIn(0, self._marcados(), 'agregar un reel')
        for valores in ({'titulo': 'Otro texto'}, {'url': 'https://www.instagram.com/p/ZZBorde2/'},
                        {'portada': portada((74, 146, 238))}, {'sequence': 99}, {'active': False}):
            with self.subTest(valores=list(valores)):
                self.Pendiente.search([]).unlink()
                reel.write(valores)
                self.assertIn(0, self._marcados())
        self.Pendiente.search([]).unlink()
        reel.unlink()
        self.assertIn(0, self._marcados(), 'quitar un reel')
        self.Pendiente.search([]).unlink()
        ajustes.mostrar = False
        self.assertIn(0, self._marcados(), 'apagar la sección')

    def test_vista_que_no_es_del_sitio_no_marca(self):
        vista = self.env['ir.ui.view'].create({
            'name': 'Vista formulario marcas', 'type': 'form', 'model': 'res.partner',
            'arch': '<form><field name="name"/></form>'})
        self._marcados()
        self.Pendiente.search([]).unlink()
        vista.arch = '<form><field name="name"/><field name="email"/></form>'
        self.assertNotIn(0, self._marcados())

    def test_existencias(self):
        bodega = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.env['stock.quant']._update_available_quantity(self.variante, bodega.lot_stock_id, 5)
        self.assertIn(self.producto.id, self._marcados())

    def test_ajuste_de_inventario_refresca_la_ficha(self):
        """La ficha dice «Disponible», «Quedan pocas» o «Agotado» (dcasa_catalogo): un conteo hecho desde Inventario
        (el camino de la dueña, no el método interno) también deja la ficha guardada en el borde por renovar."""
        bodega = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        quant = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.variante.id, 'location_id': bodega.lot_stock_id.id, 'inventory_quantity': 3})
        self._confirmar()
        self.Pendiente.search([]).unlink()
        quant.action_apply_inventory()
        self.assertIn(self.producto.id, self._marcados())

    def test_venta_confirmada(self):
        orden = self.env['sale.order'].create({
            'partner_id': self.cliente.id,
            'order_line': [(0, 0, {'product_id': self.variante.id, 'product_uom_qty': 1})],
        })
        self._confirmar()
        self.Pendiente.search([]).unlink()
        orden.action_confirm()
        self._confirmar()
        motivos = self.Pendiente.search([('producto_id', '=', self.producto.id)]).mapped('motivo')
        self.assertTrue(motivos)

    def test_factura_publicada(self):
        factura = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.cliente.id,
            'invoice_line_ids': [(0, 0, {'product_id': self.variante.id, 'quantity': 1, 'price_unit': 25})],
        })
        self._confirmar()
        self.Pendiente.search([]).unlink()
        factura.action_post()
        self.assertIn(self.producto.id, self._marcados())

    def test_factura_cargada_del_sistema_anterior_no_marca(self):
        factura = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.cliente.id, 'dcasa_historica': True,
            'invoice_line_ids': [(0, 0, {'product_id': self.variante.id, 'quantity': 1, 'price_unit': 25})],
        })
        self._confirmar()
        self.Pendiente.search([]).unlink()
        factura.action_post()
        self.assertNotIn(self.producto.id, self._marcados())

    def test_aviso_al_worker(self):
        self.producto.list_price = 32
        self._confirmar()
        respuesta = MagicMock(status_code=200)
        with patch.dict(os.environ, ENTORNO), \
                patch('odoo.addons.dcasa_tienda_borde.models.pendiente.requests.post', return_value=respuesta) as post:
            self.assertTrue(self.env['dcasa.tienda.pendiente']._dcasa_avisar_borde())
        url = post.call_args.args[0]
        self.assertEqual(url, 'https://staging.dcasapty.com/__edge/tienda/regenerar')
        self.assertEqual(post.call_args.kwargs['headers']['Authorization'], f'Bearer {TOKEN}')
        self.assertIn(self.producto.id, post.call_args.kwargs['json']['productos'])
        # La ficha del producto va en «rutas»: el borde la vuelve a pedir enseguida.
        self.assertIn(self.producto.website_url, post.call_args.kwargs['json']['rutas'])
        self.assertFalse(self.Pendiente.search_count([]), 'Entregado: se borran las marcas')

    def test_worker_caido_reintenta(self):
        self.producto.list_price = 33
        self._confirmar()
        with patch.dict(os.environ, ENTORNO), \
                patch('odoo.addons.dcasa_tienda_borde.models.pendiente.requests.post',
                      return_value=MagicMock(status_code=503)):
            self.assertFalse(self.env['dcasa.tienda.pendiente']._dcasa_avisar_borde())
        with patch.dict(os.environ, ENTORNO), \
                patch('odoo.addons.dcasa_tienda_borde.models.pendiente.requests.post',
                      side_effect=requests.ConnectionError('sin red')):
            self.assertFalse(self.env['dcasa.tienda.pendiente']._dcasa_avisar_borde())
        self.assertTrue(self.Pendiente.search_count([('producto_id', '=', self.producto.id)]))

    def test_sin_configurar_descarta(self):
        self.producto.list_price = 34
        self._confirmar()
        with patch.dict(os.environ, {'TIENDA_FEED_TOKEN': '', 'TIENDA_AVISO_URL': '', 'CANONICAL_HOST': ''}), \
                patch('odoo.addons.dcasa_tienda_borde.models.pendiente.requests.post') as post:
            self.env['dcasa.tienda.pendiente']._dcasa_avisar_borde()
        post.assert_not_called()
        self.assertFalse(self.Pendiente.search_count([]))

    def test_despliegue_nuevo_regenera_todo(self):
        """Una versión nueva (APP_VERSION) cambia plantillas y estilos sin pasar por el ORM: se avisa
        «todo» una sola vez por versión, aunque no haya ningún otro cambio pendiente."""
        Pendiente = self.env['dcasa.tienda.pendiente']
        respuesta = MagicMock(status_code=200)
        ruta_post = 'odoo.addons.dcasa_tienda_borde.models.pendiente.requests.post'
        with patch.dict(os.environ, dict(ENTORNO, APP_VERSION='v-auditoria-1')), \
                patch(ruta_post, return_value=respuesta) as post:
            self.assertTrue(Pendiente._dcasa_avisar_borde())
            self.assertTrue(post.call_args.kwargs['json']['todo'])
            self.assertIn('despliegue', post.call_args.kwargs['json']['motivos'])
            post.reset_mock()
            self.assertFalse(Pendiente._dcasa_avisar_borde(), 'Misma versión: nada que avisar')
            post.assert_not_called()
        with patch.dict(os.environ, dict(ENTORNO, APP_VERSION='v-auditoria-2')), \
                patch(ruta_post, return_value=respuesta):
            self.assertTrue(Pendiente._dcasa_avisar_borde())
        with patch.dict(os.environ, dict(ENTORNO, APP_VERSION='')), patch(ruta_post) as post:
            self.assertFalse(Pendiente._dcasa_avisar_borde(), 'Sin versión (desarrollo): no marca')
            post.assert_not_called()

    def test_cambio_dispara_el_cron(self):
        cron = self.env.ref('dcasa_tienda_borde.cron_avisar_borde')
        antes = self.env['ir.cron.trigger'].search_count([('cron_id', '=', cron.id)])
        self.producto.list_price = 35
        self._confirmar()
        self.assertGreater(self.env['ir.cron.trigger'].search_count([('cron_id', '=', cron.id)]), antes)

    def test_usuario_sin_acceso_no_lee_marcas(self):
        vendedor = self.env['res.users'].create({
            'name': 'Vendedor marcas', 'login': 'vendedor_marcas_prueba',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        # Una marca hecha con el entorno de un usuario sin acceso a la tabla se escribe igual (sistema)…
        self.env['dcasa.tienda.pendiente'].with_user(vendedor)._dcasa_marcar([self.producto.id], 'prueba')
        self.assertIn(self.producto.id, self._marcados())
        # …pero ese usuario no puede leer ni tocar la tabla interna.
        with self.assertRaises(AccessError):
            self.env['dcasa.tienda.pendiente'].with_user(vendedor).search([])


@tagged('post_install', '-at_install')
class TestMarcasDeCombos(TransactionCase):
    """Los combos de Odoo (plan del dueño del 2026-12-17): el combo, sus grupos de opciones y las fichas de las
    opciones (que sugieren el combo) se marcan cuando el combo o sus opciones cambian, desde el panel o desde Brian."""

    def setUp(self):
        super().setUp()
        self.Pendiente = self.env['dcasa.tienda.pendiente'].sudo()
        Plantilla = self.env['product.template']
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_published': True}
        self.chica = Plantilla.create({**base, 'name': 'ZZBORDE OPCION CHICA', 'list_price': 10})
        self.grande = Plantilla.create({**base, 'name': 'ZZBORDE OPCION GRANDE', 'list_price': 12})
        self.otra = Plantilla.create({**base, 'name': 'ZZBORDE OTRA COSA', 'list_price': 5})
        self.grupo = self.env['product.combo'].create({'name': 'ZZBorde grupo', 'combo_item_ids': [
            (0, 0, {'product_id': self.chica.product_variant_id.id}),
            (0, 0, {'product_id': self.grande.product_variant_id.id})]})
        self.combo = Plantilla.create({'name': 'ZZBORDE COMBO', 'type': 'combo', 'list_price': 20, 'sale_ok': True,
                                       'combo_ids': [(6, 0, self.grupo.ids)]})
        self._confirmar()
        self.Pendiente.search([]).unlink()

    def _confirmar(self):
        self.env.flush_all()
        self.env.cr.flush()

    def _marcados(self):
        self._confirmar()
        marcados = set(self.Pendiente.search([]).mapped('producto_id'))
        self.Pendiente.search([]).unlink()
        return marcados

    def test_crear_un_combo_marca_sus_opciones(self):
        grupo = self.env['product.combo'].create({'name': 'ZZBorde grupo nuevo', 'combo_item_ids': [
            (0, 0, {'product_id': self.otra.product_variant_id.id})]})
        self.assertNotIn(self.otra.id, self._marcados(), 'un grupo que ningún combo usa no ensucia nada')
        nuevo = self.env['product.template'].create({'name': 'ZZBORDE COMBO NUEVO', 'type': 'combo',
                                                     'list_price': 9, 'combo_ids': [(6, 0, grupo.ids)]})
        self.assertLessEqual({nuevo.id, self.otra.id}, self._marcados())

    def test_cambiar_el_precio_o_las_partes_marca_las_de_antes_y_las_de_ahora(self):
        self.combo.list_price = 19
        self.assertLessEqual({self.combo.id, self.chica.id, self.grande.id}, self._marcados())
        grupo = self.env['product.combo'].create({'name': 'ZZBorde grupo dos', 'combo_item_ids': [
            (0, 0, {'product_id': self.otra.product_variant_id.id})]})
        self._marcados()
        self.combo.combo_ids = [(6, 0, grupo.ids)]
        self.assertLessEqual({self.combo.id, self.chica.id, self.grande.id, self.otra.id}, self._marcados(),
                             'la que sale del combo deja de sugerirlo: también se marca')

    def test_cambiar_las_opciones_de_un_grupo_marca_el_combo(self):
        opcion = self.env['product.combo.item'].create({'combo_id': self.grupo.id,
                                                        'product_id': self.otra.product_variant_id.id})
        self.assertLessEqual({self.combo.id, self.otra.id}, self._marcados())
        opcion.extra_price = 1.5
        self.assertIn(self.combo.id, self._marcados())
        opcion.unlink()
        self.assertIn(self.combo.id, self._marcados())
        self.grupo.name = 'ZZBorde grupo renombrado'
        self.assertLessEqual({self.combo.id, self.chica.id}, self._marcados())

    def test_las_existencias_de_una_opcion_marcan_el_combo(self):
        """La etiqueta del combo sale de sus partes: si la talla se agota, la página del combo guardada se renueva."""
        ubicacion = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)],
                                                       limit=1).lot_stock_id
        self.env['stock.quant']._update_available_quantity(self.chica.product_variant_id, ubicacion, 3)
        self.assertLessEqual({self.chica.id, self.combo.id}, self._marcados())
        self.env['stock.quant']._update_available_quantity(self.otra.product_variant_id, ubicacion, 3)
        self.assertNotIn(self.combo.id, self._marcados(), 'lo que no va en el combo no lo ensucia')

    def test_un_campo_que_no_se_ve_no_marca_las_opciones(self):
        self.combo.write({'description_purchase': 'nota interna'})
        self.assertFalse({self.combo.id, self.chica.id} & self._marcados())
