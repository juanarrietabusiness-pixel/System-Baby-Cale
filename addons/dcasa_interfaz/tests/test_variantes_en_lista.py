"""Productos por variante (pedido de la dueña, 2026-12-01; js/variantes_en_lista.js).

«La lista de productos muestra lo que hay de cada producto, pero no de cada variante: 100 de un producto con dos
variantes pueden ser 99 + 1 y nos estaríamos engañando. Que no se rompa nada, con un interruptor para ver las cantidades
por variante o como hoy; no otra columna ni otro filtro, sino subfilas: como una categoría que se abre en sus
variantes, una por una o todas, en cualquier aparato, también el celular.»

* Apagado (como nace), la lista y las tarjetas son las de siempre.
* Encendido, cada producto con dos variantes o más se abre en una subfila por variante (lista) o en su lista de
  variantes (tarjeta, la vista del celular), con lo que hay de cada una.
* Es de cada persona y queda guardado en sus ajustes de usuario de Odoo.
"""
from lxml import etree

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, TransactionCase, tagged

from .test_inicio_por_rol import ESPERAR_JS, crear_usuario

AJUSTE = 'dcasa_productos_variantes'


@tagged('post_install', '-at_install')
class TestVariantesEnLasVistas(TransactionCase):

    def raiz(self, accion, tipo):
        """La vista que abre de verdad esa acción (la suya o, si no trae, la de Odoo por defecto)."""
        propia = self.env.ref(accion).view_ids.filtered(lambda v: v.view_mode == tipo).view_id[:1]
        arch = self.env['product.template'].get_view(propia.id or None, tipo)['arch']
        return etree.fromstring(arch)

    def test_las_listas_de_productos_de_ventas_inventario_y_compras_traen_las_subfilas(self):
        for accion in ('sale.product_template_action', 'stock.product_template_action_product',
                       'purchase.product_normal_action_puchased'):
            with self.subTest(accion):
                self.assertEqual(self.raiz(accion, 'list').get('js_class'), 'dcasa_productos_lista')

    def test_las_tarjetas_de_productos_abren_sus_variantes(self):
        raiz = self.raiz('sale.product_template_action', 'kanban')
        self.assertEqual(raiz.get('js_class'), 'dcasa_productos_kanban')
        self.assertTrue(raiz.xpath('//widget[@name="dcasa_variantes_tarjeta"]'))
        self.assertFalse(raiz.xpath('//strong[field[@name="product_variant_count"]]'),
                         '«3 Variantes» lo escribe el widget (igual que antes si está apagado)')

    def test_las_demas_listas_no_cambian(self):
        for modelo in ('sale.order', 'res.partner', 'product.product'):
            with self.subTest(modelo):
                raiz = etree.fromstring(self.env[modelo].get_view(None, 'list')['arch'])
                self.assertFalse((raiz.get('js_class') or '').startswith('dcasa_productos'))


@tagged('post_install', '-at_install')
class TestInterruptorDeCadaPersona(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vendedora = crear_usuario(cls.env, 'vend_interruptor_var', 'dcasa_base.group_vendedora')
        cls.otra = crear_usuario(cls.env, 'otra_interruptor_var', 'dcasa_base.group_vendedora')
        cls.Ajustes = cls.env['res.users.settings']

    def test_nace_apagado(self):
        ajustes = self.Ajustes._find_or_create_for_user(self.vendedora)
        self.assertEqual(ajustes[AJUSTE], 'no')
        self.assertEqual(ajustes._res_users_settings_format()[AJUSTE], 'no',
                         'la pantalla lo recibe con los demás ajustes de la persona al entrar')

    def test_cada_quien_guarda_el_suyo_y_no_el_de_otra(self):
        mios = self.Ajustes._find_or_create_for_user(self.vendedora).with_user(self.vendedora)
        mios.set_res_users_settings({AJUSTE: 'abiertas'})
        self.assertEqual(mios[AJUSTE], 'abiertas')
        mios.set_res_users_settings({AJUSTE: 'cerradas'})
        self.assertEqual(mios[AJUSTE], 'cerradas')
        ajenos = self.Ajustes._find_or_create_for_user(self.otra)
        self.assertEqual(ajenos[AJUSTE], 'no', 'encenderlo no se lo cambia a nadie más')
        with self.assertRaises(AccessError):
            ajenos.with_user(self.vendedora).set_res_users_settings({AJUSTE: 'abiertas'})

    def test_solo_acepta_sus_tres_valores(self):
        mios = self.Ajustes._find_or_create_for_user(self.vendedora).with_user(self.vendedora)
        with self.assertRaises(ValueError):
            mios.set_res_users_settings({AJUSTE: 'todo'})


COMUN = ESPERAR_JS + """
    const fila = (nombre) => [...document.querySelectorAll('.o_data_row')]
        .find((f) => f.querySelector('td[name="name"]')?.textContent.includes(nombre));
    const subfilas = (id) => [...document.querySelectorAll(`tr.o_dcasa_variante[data-producto="${id}"]`)];
    const interruptor = () => document.querySelector('.o_dcasa_interruptor_variantes');
    const todas = () => document.querySelector('.o_dcasa_variantes_todas');
    const sinScrollDeLado = () => {
        if (document.documentElement.scrollWidth > window.innerWidth + 1) { throw new Error('Hay scroll de lado'); }
    };
"""


@tagged('post_install', '-at_install')
class TestVariantesEnElNavegador(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vendedora = crear_usuario(cls.env, 'vend_variantes_nav', 'dcasa_base.group_vendedora')
        tamano = cls.env['product.attribute'].create({'name': 'Zzmedida nav', 'create_variant': 'always', 'value_ids': [
            Command.create({'name': 'Zztwin', 'sequence': 1}), Command.create({'name': 'Zzqueen', 'sequence': 2}),
            Command.create({'name': 'Zzking', 'sequence': 3})]})
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_favorite': True}  # favorito: sale primero
        cls.colchon = cls.env['product.template'].create({
            **base, 'name': 'ZZ COLCHÓN VARIANTES NAV', 'list_price': 100.0,
            'attribute_line_ids': [Command.create({'attribute_id': tamano.id,
                                                   'value_ids': [Command.set(tamano.value_ids.ids)]})]})
        cls.mesa = cls.env['product.template'].create({**base, 'name': 'ZZ MESA UNA VARIANTE NAV', 'list_price': 50.0})
        ubicacion = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        variantes = {v.product_template_attribute_value_ids.name: v for v in cls.colchon.product_variant_ids}
        cls.env['stock.quant']._update_available_quantity(variantes['Zzqueen'], ubicacion, 99)
        cls.env['stock.quant']._update_available_quantity(variantes['Zzking'], ubicacion, 1)
        cls.env['stock.quant']._update_available_quantity(cls.mesa.product_variant_id, ubicacion, 7)

    def ajuste(self):
        self.env.invalidate_all()
        return self.env['res.users.settings']._find_or_create_for_user(self.vendedora)[AJUSTE]

    def probar(self, cuerpo, url='/odoo/action-product.product_template_action?view_type=list'):
        codigo = ('(async () => {' + COMUN + cuerpo.replace('ID_COLCHON', str(self.colchon.id))
                  .replace('ID_MESA', str(self.mesa.id)) + "console.log('test successful'); })();")
        self.browser_js(url, codigo, login='vend_variantes_nav', timeout=180)

    def test_en_la_computadora_la_lista_se_abre_en_subfilas(self):
        self.assertEqual(self.ajuste(), 'no')
        self.probar("""
            await esperar(() => fila('ZZ COLCHÓN VARIANTES NAV'), 'la fila del colchón');
            // Apagado: la lista de siempre.
            if (document.querySelector('.o_dcasa_var_boton, tr.o_dcasa_variante')) {
                throw new Error('Apagado no debía haber botones ni subfilas');
            }
            igual(interruptor().getAttribute('aria-checked'), 'false', 'el interruptor nace apagado');
            if (todas()) { throw new Error('«Abrir todas» solo con el interruptor encendido'); }

            // Encendido: el colchón se abre en sus tres medidas, en su orden, con lo que hay de cada una.
            interruptor().click();
            await esperar(() => subfilas(ID_COLCHON).length === 3, 'las tres subfilas del colchón');
            igual(interruptor().getAttribute('aria-checked'), 'true', 'el interruptor encendido');
            const nombres = subfilas(ID_COLCHON).map((f) => f.querySelector('td[name="name"]').textContent.trim());
            igual(nombres, ['Zztwin', 'Zzqueen', 'Zzking'], 'las medidas en su orden');
            const stock = subfilas(ID_COLCHON).map((f) => f.querySelector('td[name="dcasa_stock"]').textContent.trim());
            igual(stock, ['0', '99', '1'], 'lo que hay de cada medida, bajo la columna Stock');
            igual(fila('ZZ COLCHÓN VARIANTES NAV').querySelector('td[name="dcasa_stock"]').textContent.trim(), '100',
                  'la fila del producto sigue con su total');
            if (!subfilas(ID_COLCHON)[0].querySelector('td[name="dcasa_stock"]').classList.contains('text-warning')) {
                throw new Error('la medida sin existencias va en naranja, como en la columna Stock');
            }
            // Una sola variante: igual que siempre.
            if (fila('ZZ MESA UNA VARIANTE NAV').querySelector('.o_dcasa_var_boton') || subfilas(ID_MESA).length) {
                throw new Error('un producto de una sola variante no lleva botón ni subfilas');
            }

            // Una por una: el botón del producto la cierra y la abre, sin abrir el producto.
            const boton = () => fila('ZZ COLCHÓN VARIANTES NAV').querySelector('.o_dcasa_var_boton');
            igual(boton().getAttribute('aria-expanded'), 'true', 'nace abierto');
            boton().click();
            await esperar(() => subfilas(ID_COLCHON).length === 0, 'que se cierre');
            igual(boton().getAttribute('aria-expanded'), 'false', 'el botón dice que está cerrado');
            if (document.querySelector('.o_form_view')) { throw new Error('tocar el botón abrió el producto'); }
            boton().click();
            await esperar(() => subfilas(ID_COLCHON).length === 3, 'que se vuelva a abrir');

            // Todas de una vez.
            igual(todas().textContent.trim(), 'Cerrar todas', 'el botón para cerrarlas');
            todas().click();
            await esperar(() => !document.querySelector('tr.o_dcasa_variante'), 'que se cierren todas');
            await esperar(() => todas().textContent.trim() === 'Abrir todas', 'el botón para abrirlas');
            todas().click();
            await esperar(() => subfilas(ID_COLCHON).length === 3, 'que se abran todas');

            // Apagado otra vez: la lista de siempre.
            interruptor().click();
            await esperar(() => !document.querySelector('.o_dcasa_var_boton, tr.o_dcasa_variante'),
                          'la lista de siempre');

            // Y una subfila se toca como su fila: abre el producto.
            interruptor().click();
            await esperar(() => subfilas(ID_COLCHON).length === 3, 'las subfilas de nuevo');
            subfilas(ID_COLCHON)[1].querySelector('td[name="dcasa_stock"]').click();
            await esperar(() => {
                const nombre = document.querySelector('.o_form_view div[name="name"] :is(input, textarea)');
                return nombre && nombre.value.includes('ZZ COLCHÓN VARIANTES NAV');
            }, 'la ficha del colchón');
        """)
        self.assertEqual(self.ajuste(), 'abiertas', 'quedó guardado en los ajustes de la persona')

    def test_en_el_celular_la_tarjeta_se_abre_en_sus_variantes(self):
        """En el celular Productos se ve en tarjetas. Entra con lo que dejó guardado (encendido y cerradas)."""
        self.env['res.users.settings']._find_or_create_for_user(self.vendedora)[AJUSTE] = 'cerradas'
        self.browser_size = '390x844'
        self.touch_enabled = True
        self.probar("""
            const tarjeta = (nombre) => [...document.querySelectorAll('.o_kanban_record')]
                .find((t) => t.textContent.includes(nombre));
            await esperar(() => tarjeta('ZZ COLCHÓN VARIANTES NAV'), 'la tarjeta del colchón');
            // El interruptor se ve sin deslizar la fila de botones.
            const caja = interruptor().getBoundingClientRect();
            if (caja.left < 0 || caja.right > window.innerWidth) {
                throw new Error('el interruptor queda fuera de la pantalla: ' + JSON.stringify(caja));
            }
            igual(interruptor().getAttribute('aria-checked'), 'true', 'encendido, como lo dejó');
            const boton = () => tarjeta('ZZ COLCHÓN VARIANTES NAV').querySelector('.o_dcasa_var_boton');
            igual(boton().getAttribute('aria-expanded'), 'false', 'cerrada, como lo dejó');
            igual(boton().textContent.trim().replace(/\\s+/g, ' '), '3 Variantes', 'cuántas tiene');
            boton().click();
            const lista = await esperar(() => tarjeta('ZZ COLCHÓN VARIANTES NAV')
                .querySelector('.o_dcasa_variantes_tarjeta'), 'las variantes en la tarjeta');
            igual([...lista.querySelectorAll('li')].map((li) => [...li.children]
                      .map((parte) => parte.textContent.trim().replace(/\\s+/g, ' '))),
                  [['Zztwin', '0 en stock'], ['Zzqueen', '99 en stock'], ['Zzking', '1 en stock']],
                  'lo que hay de cada medida');
            if (document.querySelector('.o_form_view')) { throw new Error('tocar el botón abrió el producto'); }
            if (tarjeta('ZZ MESA UNA VARIANTE NAV').querySelector('.o_dcasa_var_boton')) {
                throw new Error('una sola variante: sin botón');
            }
            sinScrollDeLado();

            // Apagado: la tarjeta de siempre, con «3 Variantes» en negrita.
            interruptor().click();
            await esperar(() => !document.querySelector('.o_dcasa_var_boton'), 'las tarjetas de siempre');
            igual(tarjeta('ZZ COLCHÓN VARIANTES NAV').querySelector('.o_widget_dcasa_variantes_tarjeta strong')
                ?.textContent.trim().replace(/\\s+/g, ' '), '3 Variantes', '«3 Variantes» como siempre');
            sinScrollDeLado();
        """, url='/odoo/action-product.product_template_action')
        self.assertEqual(self.ajuste(), 'no')
