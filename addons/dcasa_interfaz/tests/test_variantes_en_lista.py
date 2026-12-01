"""Productos por variante (pedido del dueño, 2026-12-01; js/variantes_en_lista.js).

El pedido, en corto: la lista de Productos dice cuánto hay de cada producto, pero no de cada variante (talla, color…),
y 100 pueden ser 99 de una talla y 1 de otra. Que se pueda ver lo de cada variante en filas que se abren debajo de su
producto, con un interruptor para seguir viendo la lista como hoy, y que funcione bien en el celular.

* Apagado (como nace), la lista y las tarjetas son las de siempre.
* Encendido, cada producto con dos variantes o más se abre en una subfila por variante (lista) o en su lista de
  variantes (tarjeta, la vista del celular), con lo que hay de cada una.
* En el celular, el interruptor va en su propia fila, entero y con botones de 44 px; nada se sale de la pantalla.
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
                raiz = self.raiz(accion, 'list')
                self.assertEqual(raiz.get('js_class'), 'dcasa_productos_lista')
                # Lo que la pantalla necesita para saber qué fila se abre.
                for campo in ('is_storable', 'product_variant_count'):
                    self.assertTrue(raiz.xpath(f'//field[@name="{campo}"]'), campo)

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
    // Entero en la pantalla y, en el celular, de 44 px de alto como mínimo (para el dedo).
    const aLaVista = (el, que, alto = 0) => {
        const caja = el.getBoundingClientRect();
        if (caja.left < 0 || caja.right > window.innerWidth + 0.5) {
            throw new Error(`${que} queda cortado o fuera de la pantalla: ` + JSON.stringify(caja));
        }
        if (caja.height < alto) { throw new Error(`${que} mide ${caja.height} px de alto (mínimo ${alto})`); }
    };
"""


@tagged('post_install', '-at_install')
class TestVariantesEnElNavegador(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vendedora = crear_usuario(cls.env, 'vend_variantes_nav', 'dcasa_base.group_vendedora')
        talla = cls.env['product.attribute'].create({'name': 'Zztalla nav', 'create_variant': 'always', 'value_ids': [
            Command.create({'name': 'RN', 'sequence': 1}), Command.create({'name': 'M', 'sequence': 2}),
            Command.create({'name': 'G', 'sequence': 3})]})
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_favorite': True}  # favorito: sale primero
        cls.panal = cls.env['product.template'].create({
            **base, 'name': 'ZZ PAÑAL VARIANTES NAV', 'list_price': 45.0,
            'attribute_line_ids': [Command.create({'attribute_id': talla.id,
                                                   'value_ids': [Command.set(talla.value_ids.ids)]})]})
        cls.toallitas = cls.env['product.template'].create({
            **base, 'name': 'ZZ TOALLITAS UNA VARIANTE NAV', 'list_price': 20.0})
        ubicacion = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        variantes = {v.product_template_attribute_value_ids.name: v for v in cls.panal.product_variant_ids}
        cls.env['stock.quant']._update_available_quantity(variantes['M'], ubicacion, 99)
        cls.env['stock.quant']._update_available_quantity(variantes['G'], ubicacion, 1)
        cls.env['stock.quant']._update_available_quantity(cls.toallitas.product_variant_id, ubicacion, 7)

    def ajuste(self):
        self.env.invalidate_all()
        return self.env['res.users.settings']._find_or_create_for_user(self.vendedora)[AJUSTE]

    def poner_ajuste(self, valor):
        self.env['res.users.settings']._find_or_create_for_user(self.vendedora)[AJUSTE] = valor

    def probar(self, cuerpo, url='/odoo/action-product.product_template_action?view_type=list'):
        codigo = ('(async () => {' + COMUN + cuerpo.replace('ID_PANAL', str(self.panal.id))
                  .replace('ID_TOALLITAS', str(self.toallitas.id)) + "console.log('test successful'); })();")
        self.browser_js(url, codigo, login='vend_variantes_nav', timeout=180)

    def celular(self):
        self.browser_size = '390x844'
        self.touch_enabled = True

    def test_en_la_computadora_la_lista_se_abre_en_subfilas(self):
        self.assertEqual(self.ajuste(), 'no')
        self.probar("""
            await esperar(() => fila('ZZ PAÑAL VARIANTES NAV'), 'la fila del pañal');
            // Apagado: la lista de siempre.
            if (document.querySelector('.o_dcasa_var_boton, tr.o_dcasa_variante')) {
                throw new Error('Apagado no debía haber botones ni subfilas');
            }
            igual(interruptor().getAttribute('aria-checked'), 'false', 'el interruptor nace apagado');
            if (!interruptor().closest('.o_dcasa_filtros_rapidos')) {
                throw new Error('en la computadora va con los filtros, junto a «Ordenar»');
            }
            if (todas()) { throw new Error('«Abrir todas» solo con el interruptor encendido'); }

            // Encendido: el pañal se abre en sus tres tallas, en su orden, con lo que hay de cada una.
            interruptor().click();
            await esperar(() => subfilas(ID_PANAL).length === 3, 'las tres subfilas del pañal');
            igual(interruptor().getAttribute('aria-checked'), 'true', 'el interruptor encendido');
            const nombres = subfilas(ID_PANAL).map((f) => f.querySelector('td[name="name"]').textContent.trim());
            igual(nombres, ['RN', 'M', 'G'], 'las tallas en su orden');
            const stock = subfilas(ID_PANAL).map((f) => f.querySelector('td[name="dcasa_stock"]').textContent.trim());
            igual(stock, ['0', '99', '1'], 'lo que hay de cada talla, bajo la columna Stock');
            igual(fila('ZZ PAÑAL VARIANTES NAV').querySelector('td[name="dcasa_stock"]').textContent.trim(), '100',
                  'la fila del producto sigue con su total');
            if (!subfilas(ID_PANAL)[0].querySelector('td[name="dcasa_stock"]').classList.contains('text-warning')) {
                throw new Error('la talla sin existencias va en naranja, como en la columna Stock');
            }
            // El nombre se queda en su renglón, al lado del botón (con su ícono de copiar, sin bajar a otro).
            const celda = fila('ZZ PAÑAL VARIANTES NAV').querySelector('td[name="name"]');
            const boton = () => fila('ZZ PAÑAL VARIANTES NAV').querySelector('.o_dcasa_var_boton');
            const nombre = celda.querySelector('.o_field_widget') || celda;
            if (nombre.getBoundingClientRect().height > boton().getBoundingClientRect().height + 8) {
                throw new Error('el nombre del producto se partió en dos renglones junto al botón');
            }
            // Una sola variante: igual que siempre.
            const toallitas = fila('ZZ TOALLITAS UNA VARIANTE NAV');
            if (toallitas.querySelector('.o_dcasa_var_boton') || subfilas(ID_TOALLITAS).length) {
                throw new Error('un producto de una sola variante no lleva botón ni subfilas');
            }

            // Una por una: el botón del producto la cierra y la abre, sin abrir el producto.
            igual(boton().getAttribute('aria-expanded'), 'true', 'nace abierto');
            boton().click();
            await esperar(() => subfilas(ID_PANAL).length === 0, 'que se cierre');
            igual(boton().getAttribute('aria-expanded'), 'false', 'el botón dice que está cerrado');
            if (document.querySelector('.o_form_view')) { throw new Error('tocar el botón abrió el producto'); }
            boton().click();
            await esperar(() => subfilas(ID_PANAL).length === 3, 'que se vuelva a abrir');

            // Todas de una vez.
            igual(todas().textContent.trim(), 'Cerrar todas', 'el botón para cerrarlas');
            todas().click();
            await esperar(() => !document.querySelector('tr.o_dcasa_variante'), 'que se cierren todas');
            await esperar(() => todas().textContent.trim() === 'Abrir todas', 'el botón para abrirlas');
            todas().click();
            await esperar(() => subfilas(ID_PANAL).length === 3, 'que se abran todas');

            // Apagado otra vez: la lista de siempre.
            interruptor().click();
            await esperar(() => !document.querySelector('.o_dcasa_var_boton, tr.o_dcasa_variante'),
                          'la lista de siempre');

            // Y una subfila se toca como su fila: abre el producto.
            interruptor().click();
            await esperar(() => subfilas(ID_PANAL).length === 3, 'las subfilas de nuevo');
            subfilas(ID_PANAL)[1].querySelector('td[name="dcasa_stock"]').click();
            await esperar(() => {
                const nombre = document.querySelector('.o_form_view div[name="name"] :is(input, textarea)');
                return nombre && nombre.value.includes('ZZ PAÑAL VARIANTES NAV');
            }, 'la ficha del pañal');
        """)
        self.assertEqual(self.ajuste(), 'abiertas', 'quedó guardado en los ajustes de la persona')

    def test_en_el_celular_la_tarjeta_se_abre_en_sus_variantes(self):
        """En el celular Productos se ve en tarjetas. Entra con lo que dejó guardado (encendido y cerradas)."""
        self.poner_ajuste('cerradas')
        self.celular()
        self.probar("""
            const tarjeta = (nombre) => [...document.querySelectorAll('.o_kanban_record')]
                .find((t) => t.textContent.includes(nombre));
            await esperar(() => tarjeta('ZZ PAÑAL VARIANTES NAV'), 'la tarjeta del pañal');
            // El interruptor, en su propia fila (no en la de los filtros, que se desliza de lado), entero y de 44 px.
            if (!interruptor().closest('.o_dcasa_variantes_fila')
                    || document.querySelector('.o_dcasa_filtros_rapidos .o_dcasa_interruptor_variantes')) {
                throw new Error('en el celular el interruptor va en su propia fila');
            }
            aLaVista(interruptor(), 'el interruptor', 44);
            aLaVista(todas(), '«Abrir todas»', 44);
            igual(todas().textContent.trim(), 'Abrir todas', 'cerradas, como lo dejó');
            igual(interruptor().getAttribute('aria-checked'), 'true', 'encendido, como lo dejó');
            const boton = () => tarjeta('ZZ PAÑAL VARIANTES NAV').querySelector('.o_dcasa_var_boton');
            igual(boton().getAttribute('aria-expanded'), 'false', 'cerrada, como lo dejó');
            igual(boton().textContent.trim().replace(/\\s+/g, ' '), '3 Variantes', 'cuántas tiene');
            aLaVista(boton(), 'el botón de la tarjeta', 44);
            boton().click();
            const lista = await esperar(() => tarjeta('ZZ PAÑAL VARIANTES NAV')
                .querySelector('.o_dcasa_variantes_tarjeta'), 'las variantes en la tarjeta');
            igual([...lista.querySelectorAll('li')].map((li) => [...li.children]
                      .map((parte) => parte.textContent.trim().replace(/\\s+/g, ' '))),
                  [['RN', '0 en stock'], ['M', '99 en stock'], ['G', '1 en stock']],
                  'lo que hay de cada talla');
            for (const li of lista.querySelectorAll('li')) { aLaVista(li, 'una talla de la tarjeta'); }
            if (document.querySelector('.o_form_view')) { throw new Error('tocar el botón abrió el producto'); }
            if (tarjeta('ZZ TOALLITAS UNA VARIANTE NAV').querySelector('.o_dcasa_var_boton')) {
                throw new Error('una sola variante: sin botón');
            }
            sinScrollDeLado();

            // Apagado: la tarjeta de siempre, con «3 Variantes» en negrita.
            interruptor().click();
            await esperar(() => !document.querySelector('.o_dcasa_var_boton'), 'las tarjetas de siempre');
            igual(tarjeta('ZZ PAÑAL VARIANTES NAV').querySelector('.o_widget_dcasa_variantes_tarjeta strong')
                ?.textContent.trim().replace(/\\s+/g, ' '), '3 Variantes', '«3 Variantes» como siempre');
            if (todas()) { throw new Error('apagado, sin «Abrir todas»'); }
            sinScrollDeLado();
        """, url='/odoo/action-product.product_template_action')
        self.assertEqual(self.ajuste(), 'no')

    def test_en_el_celular_tambien_la_lista(self):
        """Quien elige la lista en el celular ve las subfilas con lo que hay junto al nombre (sin deslizar la tabla)."""
        self.poner_ajuste('abiertas')
        self.celular()
        self.probar("""
            await esperar(() => document.querySelector('.o_kanban_record'), 'las tarjetas');
            document.querySelector('.o_cp_switch_buttons button').click();
            const lista = await esperar(() => [...document.querySelectorAll('.o_cp_switch_buttons .dropdown-item')]
                .find((item) => item.querySelector('.oi-view-list')), 'la opción de lista');
            lista.click();
            await esperar(() => subfilas(ID_PANAL).length === 3, 'las subfilas del pañal en la lista');
            igual(subfilas(ID_PANAL).map((f) => [...f.querySelector('td[name="name"]').children]
                      .map((parte) => parte.textContent.trim().replace(/\\s+/g, ' '))),
                  [['RN', '0 en stock'], ['M', '99 en stock'], ['G', '1 en stock']],
                  'lo que hay, junto al nombre de la talla');
            const boton = fila('ZZ PAÑAL VARIANTES NAV').querySelector('.o_dcasa_var_boton');
            const caja = boton.getBoundingClientRect();
            if (caja.height < 44 || caja.width < 44) { throw new Error('el botón del producto mide menos de 44 px'); }
            aLaVista(interruptor(), 'el interruptor', 44);
            sinScrollDeLado();
        """)
