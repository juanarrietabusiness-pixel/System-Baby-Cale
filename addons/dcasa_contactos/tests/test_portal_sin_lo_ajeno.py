"""La compra web sin cuenta cuelga de la ficha dueña del celular, pero puede ser de OTRA persona: el usuario de la
tienda de esa ficha no la ve en /my (security/portal_compra_sin_cuenta.xml), y no pierde nada de lo suyo."""
from odoo.addons.dcasa_socios.tests.common import SociosCommon
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged


@tagged('post_install', '-at_install')
class TestPortalSinLoAjeno(SociosCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Partner = cls.env['res.partner'].sudo()
        cls.ficha = Partner.create({'name': 'Portal Dueña', 'phone': '6000-0701', 'email': 'portal.duena@example.com'})
        cls.portal = cls.env['res.users'].with_context(no_reset_password=True).create({
            'partner_id': cls.ficha.id, 'login': 'portal.duena',
            'group_ids': [(6, 0, cls.env.ref('base.group_portal').ids)]})
        cls.hija = Partner.create({'name': 'Casa de la playa', 'parent_id': cls.ficha.id, 'type': 'delivery'})
        cls.ajena = Partner.create(dict(Partner._dcasa_valores_compra_sin_cuenta(cls.ficha), name='Otra Persona',
                                        phone='6000-0701', email='otra.persona@example.com', street='Calle Ajena 5'))
        cls.entrega_ajena = Partner.create({'name': 'Entrega Ajena', 'parent_id': cls.ajena.id, 'type': 'delivery'})
        cls.producto = cls.env['product.product'].create({'name': 'CUNA PORTAL', 'type': 'consu', 'list_price': 10.0})

    def pedido(self, partner):
        pedido = self.env['sale.order'].create({
            'partner_id': partner.id, 'order_line': [(0, 0, {'product_id': self.producto.id})]})
        pedido.action_confirm()
        return pedido

    def ve(self, registros, usuario=None):
        """¿Los ve? Buscando (las listas de /my) y abriendo (la página del documento): lo mismo por los dos caminos."""
        como = registros.with_user(usuario or self.portal)
        hallados = como.search([('id', 'in', registros.ids)])
        self.assertEqual(hallados, como._filtered_access('read'))
        return len(hallados) == len(registros) if hallados else False

    def test_no_ve_el_pedido_ni_la_factura_ni_el_contacto_de_la_compra_sin_cuenta(self):
        pedido, factura = self.pedido(self.ajena), self.factura(partner=self.ajena)
        for registros in (pedido, pedido.order_line, factura, factura.line_ids, self.ajena, self.entrega_ajena):
            with self.subTest(modelo=registros._name):
                self.assertFalse(self.ve(registros))
                with self.assertRaises(AccessError):
                    registros.with_user(self.portal).check_access('read')
        self.assertFalse(self.env['sale.order'].with_user(self.portal).search_count(
            [('partner_id', 'child_of', [self.ficha.id])]), 'El dominio de /my/orders')

    def test_sigue_viendo_todo_lo_suyo_y_lo_de_sus_direcciones(self):
        for partner in (self.ficha, self.hija):
            pedido, factura = self.pedido(partner), self.factura(partner=partner)
            for registros in (partner, pedido, pedido.order_line, factura, factura.line_ids):
                with self.subTest(modelo=registros._name, de=partner.name):
                    self.assertTrue(self.ve(registros))

    def test_cuando_el_equipo_confirma_que_es_la_misma_persona_la_ve(self):
        pedido, factura = self.pedido(self.ajena), self.factura(partner=self.ajena)
        vendedora = new_test_user(self.env, login='vend_portal', groups='sales_team.group_sale_salesman', name='Vende')
        self.ajena.with_user(vendedora).action_dcasa_es_la_misma_persona()
        for registros in (pedido, pedido.order_line, factura, self.ajena):
            with self.subTest(modelo=registros._name):
                self.assertTrue(self.ve(registros))

    def test_quien_compro_sin_cuenta_y_despues_tiene_usuario_ve_su_compra(self):
        pedido, factura = self.pedido(self.ajena), self.factura(partner=self.ajena)
        usuario = self.env['res.users'].with_context(no_reset_password=True).create({
            'partner_id': self.ajena.id, 'login': 'la.otra', 'group_ids': [(6, 0, self.portal.group_ids.ids)]})
        for registros in (pedido, pedido.order_line, factura, self.ajena, self.entrega_ajena):
            with self.subTest(modelo=registros._name):
                self.assertTrue(self.ve(registros, usuario))
        self.assertFalse(self.ve(self.ficha, usuario), 'Y nada de la ficha de la que cuelga')

    def test_el_equipo_la_ve_igual_que_siempre(self):
        pedido = self.pedido(self.ajena)
        gerente = new_test_user(self.env, login='ger_portal', groups='sales_team.group_sale_manager', name='Gerente')
        for registros in (pedido, pedido.order_line, self.ajena):
            with self.subTest(modelo=registros._name):
                self.assertTrue(self.ve(registros, gerente))
