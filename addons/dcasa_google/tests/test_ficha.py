"""Lo que el equipo ve y hace con el Google de un cliente (la ficha), los permisos de lo que se guarda y que no
haya ningún
ID ni secreto real escrito en el código."""
import re
from pathlib import Path

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools import file_open

from ..models import reglas as R
from .common import CORREO_GOOGLE, SUB, GoogleComun

RAIZ = Path(__file__).resolve().parents[1]
SOLO_GERENCIA = 'dcasa_google.solo_gerencia'


@tagged('post_install', '-at_install')
class TestFichaGoogle(GoogleComun, TransactionCase):

    def setUp(self):
        super().setUp()
        self.preparar()
        grupos = self.env.ref
        self.vendedora = self.env['res.users'].create({
            'name': 'VENDEDORA FICHA', 'login': 'vendedora_ficha', 'group_ids': [Command.set(
                [grupos('base.group_user').id, grupos('sales_team.group_sale_salesman').id])]})
        self.gerente = self.env['res.users'].create({
            'name': 'GERENTE FICHA', 'login': 'gerente_ficha', 'group_ids': [Command.set(
                [grupos('base.group_user').id, grupos('sales_team.group_sale_manager').id])]})
        self.sin_ventas = self.env['res.users'].create({
            'name': 'SIN VENTAS', 'login': 'sin_ventas', 'group_ids': [Command.set([grupos('base.group_user').id])]})
        self.cliente_portal = self.env['res.users'].create({
            'name': 'CLIENTE PORTAL', 'login': 'cliente_portal_google', 'group_ids': [Command.set(
                [grupos('base.group_portal').id])]})

    # --- La cuenta que se puede dejar ---------------------------------------------------------------------------------

    def test_solo_se_deja_una_ficha_vacia_y_nunca_la_de_un_proveedor_ni_la_que_tiene_facturas(self):
        def cuenta(numero):
            ficha = self.env['res.partner'].create({'name': f'CUENTA {numero}'})   # sin código de socio
            return self.usuario_de(ficha, f'cuenta{numero}@ejemplo.com')

        vacia, proveedor, con_factura = cuenta(1), cuenta(2), cuenta(3)
        self.assertTrue(self.google._cuenta_que_se_puede_dejar(vacia))
        proveedor.partner_id.supplier_rank = 1
        self.assertFalse(self.google._cuenta_que_se_puede_dejar(proveedor))
        diario = self.env['account.journal'].create({'name': 'Ventas Google', 'code': 'VGOO', 'type': 'sale'})
        self.env['account.move'].create({'move_type': 'out_invoice', 'journal_id': diario.id,
                                         'partner_id': con_factura.partner_id.id})
        self.assertFalse(self.google._cuenta_que_se_puede_dejar(con_factura))

    # --- «Vincular Google» --------------------------------------------------------------------------------------------

    def test_la_vendedora_genera_el_codigo_y_sale_una_sola_vez_en_pantalla(self):
        accion = self.ana.with_user(self.vendedora).action_dcasa_google_codigo()
        self.assertEqual((accion['type'], accion['tag']), ('ir.actions.client', 'display_notification'))
        self.assertTrue(accion['params']['sticky'])
        titulo = accion['params']['title']
        hallado = re.search(r'(\d{3}) (\d{3})', titulo)
        self.assertTrue(hallado, titulo)
        codigo = hallado.group(1) + hallado.group(2)
        self.assertIn('solo al celular de su ficha (6100-3001)', accion['params']['message'])
        self.assertIn('ligar su Google', titulo)
        registro = self.env['dcasa.google.codigo'].search([('partner_id', '=', self.ana.id)])
        self.assertEqual((registro.canal, registro.creado_por_id), ('mostrador', self.vendedora))
        self.assertNotIn(codigo, repr(registro.read()), 'Solo el sello')
        notas = ' '.join(self.ana.message_ids.mapped('body'))
        self.assertIn('VENDEDORA FICHA', notas)
        self.assertNotIn(codigo, notas)
        self.assertFalse(self.env['dcasa.google.vinculo'].search([('partner_id', '=', self.ana.id)]),
                         'El registro de «ligó» es de cuando se liga, no de cuando se genera el código')

    def test_quien_no_es_de_ventas_ni_el_portal_pueden_generarlo(self):
        for usuario in (self.sin_ventas, self.cliente_portal):
            with self.subTest(usuario=usuario.login), self.assertRaises(UserError):
                self.ana.with_user(usuario).action_dcasa_google_codigo()
        self.assertFalse(self.env['dcasa.google.codigo'].search([('partner_id', '=', self.ana.id)]))

    def test_con_el_interruptor_de_solo_gerencia_la_vendedora_no_puede(self):
        self.env['ir.config_parameter'].sudo().set_param(SOLO_GERENCIA, 'True')
        with self.assertRaises(AccessError):
            self.ana.with_user(self.vendedora).action_dcasa_google_codigo()
        self.assertTrue(self.ana.with_user(self.gerente).action_dcasa_google_codigo())

    def test_quitar_google_es_solo_de_gerencia_y_queda_anotado(self):
        self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', '')
        with self.assertRaises(AccessError):
            self.ana.with_user(self.vendedora).action_dcasa_google_quitar()
        self.assertTrue(self.google._google_de(self.ana)[1])
        self.ana.with_user(self.gerente).action_dcasa_google_quitar()
        self.assertFalse(self.google._google_de(self.ana)[1])
        quitado = self.env['dcasa.google.vinculo'].search([('partner_id', '=', self.ana.id), ('accion', '=', 'quitar')])
        self.assertEqual(quitado.actor_id, self.gerente)

    def test_el_estado_de_la_ficha_y_el_registro_los_ve_la_vendedora(self):
        self.assertEqual(self.ana.with_user(self.vendedora).dcasa_google_estado, 'Sin Google')
        self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', 'Chrome')
        ficha = self.ana.with_user(self.vendedora)
        self.assertTrue(ficha.dcasa_google_ligado)
        self.assertIn('Ligado a an•••@example.com', ficha.dcasa_google_estado)
        self.assertNotIn(CORREO_GOOGLE, ficha.dcasa_google_estado, 'Tapado')
        self.assertEqual(len(ficha.dcasa_google_vinculo_ids), 1)

    def test_la_ficha_se_abre_con_la_pestana_google_solo_para_ventas(self):
        vista = self.env['res.partner'].with_user(self.vendedora).get_view(view_type='form')['arch']
        self.assertIn('action_dcasa_google_codigo', vista)
        self.assertIn('Vincular Google', vista)
        sin = self.env['res.partner'].with_user(self.sin_ventas).get_view(view_type='form')['arch']
        self.assertNotIn('action_dcasa_google_codigo', sin)

    # --- Lo que se guarda no lo ve cualquiera
    # --------------------------------------------------------------------------------

    def test_el_portal_no_lee_frenos_codigos_registro_ni_el_secreto(self):
        self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', '')
        for modelo in ('dcasa.google.freno', 'dcasa.google.codigo', 'dcasa.google.vinculo'):
            for usuario in (self.cliente_portal, self.sin_ventas):
                with self.subTest(modelo=modelo, usuario=usuario.login), self.assertRaises(AccessError):
                    self.env[modelo].with_user(usuario).search([])
        with self.assertRaises(AccessError):
            self.env['auth.oauth.provider'].with_user(self.vendedora).search([])
        with self.assertRaises(AccessError):
            self.env['res.users'].with_user(self.cliente_portal).browse(self.vendedora.id).oauth_access_token  # noqa: B018

    def test_la_vendedora_lee_el_registro_pero_no_lo_escribe(self):
        self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', '')
        registro = self.env['dcasa.google.vinculo'].with_user(self.vendedora).search([('partner_id', '=', self.ana.id)])
        self.assertEqual(len(registro), 1)
        with self.assertRaises(UserError):
            registro.write({'ip': '9.9.9.9'})
        with self.assertRaises(AccessError):
            self.env['dcasa.google.vinculo'].with_user(self.vendedora).create({
                'partner_id': self.ana.id, 'accion': 'ligar'})

    def test_un_portal_no_puede_escribirse_un_oauth_uid_para_entrar_como_otro(self):
        """Ni por la ficha ni por su propio usuario: ``oauth_uid`` no está entre los campos que el usuario se puede
        cambiar."""
        usuario = self.usuario_de(self.ana, 'ana.portal@example.com')
        with self.assertRaises(UserError):
            usuario.with_user(usuario).write({'oauth_uid': SUB, 'oauth_provider_id': self.proveedor.id})

    # --- Sin ID ni secreto escritos en el código
    # ----------------------------------------------------------------------------

    def test_no_hay_ningun_id_de_cliente_ni_secreto_real_en_el_codigo_ni_en_los_datos(self):
        patrones = (re.compile(r'\d{6,}-[a-z0-9]{8,}\.apps\.googleusercontent\.com'), re.compile(r'GOCSPX-[\w-]{10,}'),
                    re.compile(r'AIza[\w-]{30,}'))
        for archivo in sorted(RAIZ.rglob('*')):
            if not archivo.is_file() or archivo.suffix not in ('.py', '.xml', '.csv', '.js', '.scss', '.json'):
                continue
            if 'tests' in archivo.relative_to(RAIZ).parts:
                continue
            texto = archivo.read_text(encoding='utf-8')
            for patron in patrones:
                self.assertFalse(patron.search(texto), f'{archivo}: parece un ID o un secreto real de Google')
        datos = (RAIZ / 'data' / 'ir_cron_data.xml').read_text(encoding='utf-8')
        self.assertNotIn('provider_google', datos.replace('el de Google nunca se toca', '').replace(
            'El proveedor «Google»', ''), 'El módulo no escribe nada del proveedor de Google')
        self.assertNotIn('client_id', datos)

    def test_el_proveedor_de_odoo_viene_apagado_y_sin_id(self):
        """Lo que trae ``auth_oauth`` (que este módulo no cambia): Google apagado y sin ID de cliente."""
        with file_open('auth_oauth/data/auth_oauth_data.xml') as archivo:
            texto = archivo.read()
        google = texto[texto.index('id="provider_google"'):]
        google = google[:google.index('</record>')]
        self.assertNotIn('client_id', google)
        self.assertNotIn('name="enabled"', google)

    def test_las_reglas_dicen_diez_minutos_seis_numeros_y_cinco_intentos(self):
        self.assertEqual((R.MINUTOS_CODIGO, R.LARGO_CODIGO, R.INTENTOS_POR_CODIGO), (10, 6, 5))
