"""El contacto de una compra web sin cuenta (models/compra_sin_cuenta.py): cuelga de la ficha dueña del celular, es su
propia ficha comercial, no hereda ni cambia nada de ella y sus puntos van a la ficha (llave = celular)."""
from odoo.addons.dcasa_socios.tests.common import SociosCommon
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged


@tagged('post_install', '-at_install')
class TestCompraSinCuenta(SociosCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.padrino.write({'vat': '8-777-7777', 'street': 'Calle de la Ficha 1', 'city': 'Arraiján'})
        cls.Partner = cls.env['res.partner']

    def contacto_de(self, ficha, **valores):
        datos = {'name': 'Quien compró en la web', 'phone': ficha.phone, 'email': 'web@example.com',
                 'street': 'Calle Escrita 9', 'city': 'La Chorrera'}
        datos.update(valores)
        datos.update(self.Partner._dcasa_valores_compra_sin_cuenta(ficha))
        return self.Partner.sudo().create(datos)

    # --- Quién es la dueña del dato ----------------------------------------------------------------------------------

    def test_la_duena_del_dato_gana_el_celular_luego_el_correo(self):
        otra = self.Partner.create({'name': 'Otra Persona', 'phone': '6000-0101', 'email': 'otra@example.com'})
        Partner = self.Partner
        self.assertEqual(Partner._dcasa_duena_del_dato('6000-0001', 'otra@example.com'), self.padrino)
        self.assertEqual(Partner._dcasa_duena_del_dato('6000-0909', 'otra@example.com'), otra)
        self.assertFalse(Partner._dcasa_duena_del_dato('6000-0909', 'nadie@example.com'))
        self.assertFalse(Partner._dcasa_duena_del_dato('', ''))

    def test_la_duena_del_dato_nunca_es_del_equipo(self):
        equipo = new_test_user(self.env, login='del_equipo', groups='base.group_user', name='Del Equipo')
        equipo.partner_id.write({'phone': '6000-0102', 'email': 'equipo.x@example.com'})
        self.assertFalse(self.Partner._dcasa_duena_del_dato('6000-0102', 'equipo.x@example.com'))
        portal = new_test_user(self.env, login='de_la_tienda', groups='base.group_portal', name='De la Tienda')
        portal.partner_id.write({'phone': '6000-0103'})
        self.assertEqual(self.Partner._dcasa_duena_del_dato('6000-0103', ''), portal.partner_id)

    # --- Nada de la ficha le llega, nada de él le llega a la ficha ---------------------------------------------------

    def test_es_su_propia_ficha_comercial_con_su_propio_nombre(self):
        contacto = self.contacto_de(self.padrino)
        self.assertEqual(contacto.parent_id, self.padrino)
        self.assertEqual(contacto.commercial_partner_id, contacto)
        self.assertEqual(contacto.display_name, 'Quien compró en la web')
        self.assertFalse(contacto.vat, 'La cédula de la ficha no baja')
        self.padrino.write({'vat': '8-777-7778'})
        self.assertFalse(contacto.vat, 'Ni cuando cambia')
        self.assertEqual(self.padrino.street, 'Calle de la Ficha 1')
        self.assertEqual(self.padrino.email, 'ana.perez@example.com')

    def test_no_es_ficha_y_no_choca_con_el_candado(self):
        contacto = self.contacto_de(self.padrino)
        self.assertFalse(contacto._dcasa_es_ficha())
        self.assertEqual(self.Partner._dcasa_buscar_ficha(celular='6000-0001'), self.padrino)
        self.assertEqual(self.Partner._dcasa_buscar_ficha(celular='6000-0001'), self.padrino,
                         'El celular sigue siendo de UNA ficha')

    def test_el_equipo_sigue_con_el_candado_de_siempre(self):
        vendedora = new_test_user(self.env, login='vendedora_cand', groups='sales_team.group_sale_salesman',
                                  name='Vendedora Candado')
        with self.assertRaisesRegex(ValidationError, 'Ana Pérez'):
            self.Partner.with_user(vendedora).create({'name': 'Repetida', 'phone': '6000-0001',
                                                      'email': 'repetida@example.com'})

    # --- Los puntos van a la ficha del celular -----------------------------------------------------------------------

    def test_los_puntos_de_esa_compra_van_a_la_ficha_del_celular(self):
        contacto = self.contacto_de(self.padrino)
        self.assertEqual(contacto._dcasa_titular(), self.padrino)
        self.assertEqual(self.padrino._dcasa_titular(), self.padrino)
        saldo = self.padrino.dcasa_saldo
        factura = self.factura(partner=contacto)
        self.assertEqual(factura.commercial_partner_id, contacto, 'La factura es de lo escrito')
        compra = self.env['dcasa.compra'].search([('move_id', '=', factura.id)]) \
            or self.env['dcasa.compra']._registrar_desde_factura(factura)
        self.assertEqual(compra.partner_id, self.padrino)
        self.padrino.invalidate_recordset()
        self.assertGreater(self.padrino.dcasa_saldo, saldo)
        self.assertFalse(contacto.dcasa_socio_codigo, 'El contacto no se vuelve socio')

    # --- «Es la misma persona» ---------------------------------------------------------------------------------------

    def test_es_la_misma_persona_lo_vuelve_una_direccion_de_la_ficha(self):
        contacto = self.contacto_de(self.padrino)
        vendedora = new_test_user(self.env, login='vendedora_misma', groups='sales_team.group_sale_salesman',
                                  name='Vendedora Misma')
        contacto.with_user(vendedora).action_dcasa_es_la_misma_persona()
        self.assertFalse(contacto.dcasa_compra_sin_cuenta)
        self.assertEqual(contacto.commercial_partner_id, self.padrino)
        self.assertTrue(self.padrino.message_ids.filtered(lambda m: 'es la misma persona' in (m.body or '')))

    def test_es_la_misma_persona_solo_ventas_y_solo_en_una_compra_sin_cuenta(self):
        contacto = self.contacto_de(self.padrino)
        sin_ventas = new_test_user(self.env, login='sin_ventas', groups='base.group_user', name='Sin Ventas')
        with self.assertRaises(AccessError):
            contacto.with_user(sin_ventas).action_dcasa_es_la_misma_persona()
        self.assertTrue(contacto.dcasa_compra_sin_cuenta)
        vendedora = new_test_user(self.env, login='vendedora_otra', groups='sales_team.group_sale_salesman',
                                  name='Vendedora Otra')
        with self.assertRaisesRegex(UserError, 'no es de una compra web sin cuenta'):
            self.padrino.with_user(vendedora).action_dcasa_es_la_misma_persona()
