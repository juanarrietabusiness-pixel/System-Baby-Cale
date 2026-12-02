"""``archivar_cliente`` y ``unir_clientes`` (2026-12-02): sensibles (se confirman con un botón), solo Gerencia y los
administradores, nunca con la ficha de un usuario del sistema ni de la empresa, y la tarjeta dice lo que la ficha
tiene abierto antes del clic."""
from odoo.tests import TransactionCase, new_test_user, tagged

SIN = {'dcasa_sin_duplicados': True}


@tagged('post_install', '-at_install')
class TestFichasBrian(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gerencia = new_test_user(cls.env, login='fichas_gerencia', name='Gerencia Fichas',
                                     groups='base.group_user,dcasa_base.group_gerencia')
        cls.vendedora = new_test_user(cls.env, login='fichas_vendedora', name='Vendedora Fichas Zz',
                                      groups='base.group_user,dcasa_base.group_vendedora')
        cls.admin = cls.env.ref('base.user_admin')
        cls.Partner = cls.env['res.partner'].with_context(**SIN)
        cls.zuleika = cls.Partner.create({'name': 'Zuleika Archivo', 'phone': '6777-0001',
                                          'email': 'zuleika@ejemplo.com'})
        cls.producto = cls.env['product.product'].create({'name': 'Pañal de prueba fichas', 'list_price': 10.0})

    def ejecutar(self, usuario, nombre, argumentos):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar(nombre, argumentos, canal='mcp')

    def confirmar(self, usuario, propuesta):
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        return self.env['brian.herramientas'].with_user(usuario).confirmar(propuesta['accion_id'])

    def cotizacion(self, ficha):
        return self.env['sale.order'].create({'partner_id': ficha.id, 'order_line': [
            (0, 0, {'product_id': self.producto.id, 'product_uom_qty': 1})]})

    def socio_con_puntos(self, ficha, puntos):
        ficha._dcasa_asegurar_ficha()
        self.env['dcasa.movimiento']._asentar(ficha, 'ajuste', puntos, 'test', motivo='Saldo de prueba')
        ficha.invalidate_recordset()

    # -- Quién ----------------------------------------------------------------------------------------------------

    def test_son_sensibles_y_solo_de_gerencia(self):
        todas = self.env['brian.herramientas']._todas()
        for nombre in ('archivar_cliente', 'unir_clientes'):
            self.assertEqual(todas[nombre]['nivel'], 'sensible', nombre)
        vendedora = {e['name'] for e in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertFalse({'archivar_cliente', 'unir_clientes'} & vendedora)
        self.assertFalse(self.ejecutar(self.vendedora, 'archivar_cliente',
                                       {'cliente': '6777-0001', 'motivo': 'x'})['ok'])
        self.assertTrue(self.zuleika.active)
        for usuario in (self.gerencia, self.admin):
            catalogo = {e['name'] for e in self.env['brian.herramientas'].with_user(usuario).catalogo()}
            self.assertTrue({'archivar_cliente', 'unir_clientes'} <= catalogo, usuario.name)

    # -- Archivar ---------------------------------------------------------------------------------------------------

    def test_archivar_se_confirma_viendo_lo_que_tiene_abierto(self):
        self.cotizacion(self.zuleika)
        factura = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.zuleika.id,
            'invoice_line_ids': [(0, 0, {'name': 'Pañales', 'quantity': 1, 'price_unit': 50.0})]})
        factura.action_post()
        self.socio_con_puntos(self.zuleika, 300)
        if 'dcasa.conversacion' in self.env:
            self.env['dcasa.conversacion'].sudo().create({'canal': 'whatsapp_qr', 'id_externo': '50767770001',
                                                          'partner_id': self.zuleika.id})
        propuesta = self.ejecutar(self.gerencia, 'archivar_cliente',
                                  {'cliente': '6777-0001', 'motivo': 'Se mudó a otro país'})
        self.assertTrue(self.zuleika.active, 'todavía no: espera el botón')
        resumen = propuesta['resumen']
        for esperado in ('Zuleika Archivo', '1 cotización abierta', '1 factura sin pagar (debe $', '300 puntos',
                         'Motivo: Se mudó a otro país', 'Contactos › Archivados'):
            self.assertIn(esperado, resumen)
        if 'dcasa.conversacion' in self.env:
            self.assertIn('1 conversación abierta', resumen)
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.nivel), ('por_confirmar', 'sensible'))
        respuesta = self.confirmar(self.gerencia, propuesta)
        self.assertTrue(respuesta['ok'], respuesta)
        self.assertFalse(self.zuleika.active)
        self.assertEqual(accion.estado, 'hecha')
        self.assertTrue(any('Se mudó a otro país' in m.body for m in self.zuleika.message_ids))
        self.zuleika.action_unarchive()
        self.assertTrue(self.zuleika.active, 'se deshace')

    def test_archivar_sin_nada_abierto_lo_dice(self):
        propuesta = self.ejecutar(self.gerencia, 'archivar_cliente', {'cliente': '6777-0001', 'motivo': 'Repetida'})
        self.assertIn('No tiene nada abierto.', propuesta['resumen'])

    def test_no_se_archiva_la_ficha_de_un_usuario_ni_la_de_la_empresa(self):
        respuesta = self.ejecutar(self.gerencia, 'archivar_cliente',
                                  {'cliente': 'Vendedora Fichas Zz', 'motivo': 'x'})
        self.assertFalse(respuesta['ok'])
        self.assertFalse(respuesta.get('requiere_confirmacion'), 'se dice antes de la tarjeta')
        self.assertIn('usuario del sistema', respuesta['error'])
        # Un usuario archivado también: su ficha sigue siendo la de alguien del sistema.
        exusuaria = new_test_user(self.env, login='fichas_ex', name='Exusuaria Fichas Zz', groups='base.group_user')
        exusuaria.active = False
        exusuaria.partner_id.active = True
        respuesta = self.ejecutar(self.gerencia, 'archivar_cliente', {'cliente': 'Exusuaria Fichas Zz', 'motivo': 'x'})
        self.assertIn('usuario del sistema', respuesta['error'])
        self.env.company.partner_id.phone = '6777-0099'
        respuesta = self.ejecutar(self.gerencia, 'archivar_cliente', {'cliente': '6777-0099', 'motivo': 'x'})
        self.assertIn('empresa', respuesta['error'])
        self.assertTrue(self.env.company.partner_id.active)
        self.assertIn('motivo', self.ejecutar(self.gerencia, 'archivar_cliente',
                                              {'cliente': '6777-0001', 'motivo': '   '})['error'])

    # -- Unir ---------------------------------------------------------------------------------------------------------

    def test_unir_pasa_todo_a_la_que_queda_tras_confirmar(self):
        queda = self.Partner.create({'name': 'Xiomara Queda', 'phone': '6777-0011', 'email': 'xiomara@ejemplo.com'})
        se_va = self.Partner.create({'name': 'Xiomara Repetida', 'phone': '6777-0012',
                                     'email': 'xiomara@ejemplo.com'})
        orden = self.cotizacion(se_va)
        self.socio_con_puntos(se_va, 150)
        asientos = self.env['dcasa.movimiento'].search([('partner_id', '=', se_va.id)])
        propuesta = self.ejecutar(self.gerencia, 'unir_clientes', {'queda': '6777-0011', 'archiva': '6777-0012'})
        self.assertTrue(se_va.exists() and queda.exists(), 'todavía no: espera el botón')
        for esperado in ('Xiomara Repetida', 'Xiomara Queda', 'BORRA', '1 cotización abierta', '150 puntos'):
            self.assertIn(esperado, propuesta['resumen'])
        respuesta = self.confirmar(self.gerencia, propuesta)
        self.assertTrue(respuesta['ok'], respuesta)
        self.assertFalse(se_va.exists())
        self.assertEqual(orden.partner_id, queda)
        self.assertEqual(asientos.partner_id, queda, 'los asientos del libro se movieron, no se editaron ni borraron')
        self.assertEqual(queda.sudo().dcasa_saldo, 150)
        self.assertEqual(queda.name, 'Xiomara Queda')
        self.assertTrue(any('Contactos unidos a esta ficha' in m.body for m in queda.message_ids))
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.nivel, accion.herramienta), ('hecha', 'sensible', 'unir_clientes'))

    def test_unir_se_niega_a_lo_que_no_se_puede(self):
        otra = self.Partner.create({'name': 'Yadira Otra', 'phone': '6777-0021', 'email': 'yadira@ejemplo.com'})

        def error(queda, archiva, usuario=self.gerencia):
            respuesta = self.ejecutar(usuario, 'unir_clientes', {'queda': queda, 'archiva': archiva})
            self.assertFalse(respuesta['ok'])
            self.assertFalse(respuesta.get('requiere_confirmacion'), 'se dice antes de la tarjeta')
            return respuesta['error']

        self.assertIn('misma ficha', error('6777-0001', '6777-0001'))
        self.assertIn('usuario del sistema', error('6777-0001', 'Vendedora Fichas Zz'))
        self.assertIn('correos distintos', error('6777-0001', '6777-0021'))
        otra.email = 'zuleika@ejemplo.com'
        self.zuleika.company_id = self.env.company
        self.assertIn('empresas distintas', error('6777-0001', '6777-0021'))
        self.zuleika.company_id = False
        self.socio_con_puntos(self.zuleika, 10)
        self.socio_con_puntos(otra, 20)
        self.assertIn('código de socios', error('6777-0001', '6777-0021'))
        self.assertTrue(otra.exists() and self.zuleika.exists())

    def test_un_administrador_si_une_fichas_con_correos_distintos(self):
        queda = self.Partner.create({'name': 'Wendy Queda', 'phone': '6777-0031', 'email': 'wendy@ejemplo.com'})
        se_va = self.Partner.create({'name': 'Wendy Sin Correo', 'phone': '6777-0032'})
        propuesta = self.ejecutar(self.admin, 'unir_clientes', {'queda': '6777-0031', 'archiva': '6777-0032'})
        self.assertTrue(self.confirmar(self.admin, propuesta)['ok'])
        self.assertFalse(se_va.exists())
        self.assertEqual(queda.email, 'wendy@ejemplo.com')
