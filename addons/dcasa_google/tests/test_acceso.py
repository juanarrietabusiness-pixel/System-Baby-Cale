"""Lo propio de esta tienda: el correo verificado, los correos con la marca, el módulo apagado de fábrica y que un
cliente se haga socio sin haber comprado."""
import re

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, TransactionCase, tagged

from ..models.acceso import celular_escrito
from .common import CELULAR, RUTA, GoogleComun, GoogleHttp

AJENOS = re.compile(r"d['’]?casa|mida\s?pty|tommalo|anton,|poppins|#1340B1|#FED00F|#C9A227", re.I)


@tagged('post_install', '-at_install')
class TestAcceso(GoogleComun, TransactionCase):

    def setUp(self):
        super().setUp()
        self.preparar()

    def test_el_correo_verificado_no_se_escribe_a_mano(self):
        vendedora = self.usuario_de(self.nueva_ficha('VENDEDORA', '6100-8801'), 'vendedora_acceso', 'base.group_user')
        for grupo in ('sales_team.group_sale_manager', 'base.group_partner_manager'):
            vendedora.group_ids += self.env.ref(grupo)
        ficha = self.nueva_ficha('SIN VERIFICAR', '6100-8802', 'otra@example.com')
        with self.assertRaises(AccessError):
            ficha.with_user(vendedora).write({'dcasa_correo_verificado': 'otra@example.com'})
        with self.assertRaises(AccessError):
            self.env['res.partner'].with_user(vendedora).create({
                'name': 'NUEVA', 'dcasa_correo_verificado': 'x@example.com'})
        self.assertFalse(ficha._dcasa_correo_esta_verificado())

    def test_al_cambiar_el_correo_deja_de_estar_verificado(self):
        self.assertTrue(self.ana._dcasa_correo_esta_verificado())
        self.ana.write({'email': 'nuevo@example.com'})
        self.assertFalse(self.ana._dcasa_correo_esta_verificado())
        self.assertFalse(self.ana.dcasa_correo_verificado)

    def test_el_celular_como_lo_teclea_la_persona(self):
        for escrito in ('6123-4567', '+507 6123-4567', '0050761234567', '61234567'):
            self.assertEqual(celular_escrito(escrito), '61234567', escrito)
        for malo in ('', None, '123', '+1 305 555 0101', ['61234567']):
            self.assertEqual(celular_escrito(malo), '', malo)

    def test_los_correos_llevan_la_marca_de_esta_empresa_y_nada_ajeno(self):
        self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', 'Chrome')
        aviso = self.correos_a(self.ana, 'Google')
        self.assertTrue(aviso)
        for correo in aviso:
            self.assertIn(self.env.company.name, correo.body_html)
            self.assertIn('#EE924A', correo.body_html)
            # La carpeta del módulo que sirve el logo es un nombre técnico: no se lee en el correo.
            cuerpo = correo.body_html.replace('/dcasa_base/static/img/logo.png', '')
            self.assertFalse(AJENOS.search(cuerpo), 'Nada de otros negocios')

    def test_la_casilla_de_solo_gerencia_guarda_el_parametro(self):
        self.env['res.config.settings'].create({'dcasa_google_solo_gerencia': True}).execute()
        self.assertEqual(self.env['ir.config_parameter'].sudo().get_param('dcasa_google.solo_gerencia'), 'True')

    def test_una_ficha_con_google_no_se_reclama_solo_con_el_celular(self):
        libre = self.nueva_ficha('SIN GOOGLE', '6100-8803')
        self.assertFalse(libre._dcasa_reclamar_exige_codigo())
        self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', '')
        self.assertTrue(self.ana._dcasa_reclamar_exige_codigo())


@tagged('post_install', '-at_install')
class TestAccesoWeb(GoogleHttp, HttpCase):

    def setUp(self):
        super().setUp()
        self.preparar()

    def test_sin_id_o_sin_secreto_la_pagina_es_la_de_siempre(self):
        for falta in ({'enabled': False}, {'client_id': False}, {'dcasa_client_secret': False}):
            with self.subTest(falta=falta):
                antes = {campo: self.proveedor[campo] for campo in falta}
                self.proveedor.write(falta)
                pagina = self.url_open('/mi-cuenta').text
                self.assertNotIn(RUTA, pagina)
                self.assertNotIn('Ingresa con Google', pagina)
                self.assertIn('/socios/entrar', pagina)
                self.proveedor.write(antes)
        self.assertIn('Ingresa con Google', self.url_open('/mi-cuenta').text)

    def test_se_hace_socio_sin_haber_comprado(self):
        self.llegar_a_vincular(sub='sub-sin-compras', correo='sin.compras@example.com')
        self.post(f'{RUTA}/crear', acepta='on')
        ficha = self.env['res.users'].search([('oauth_uid', '=', 'sub-sin-compras')]).partner_id
        self.assertFalse(ficha._dcasa_tiene_compras())
        self.assertEqual(self.ruta(self.post(f'{RUTA}/celular', celular='6100-8804')), '/socios')
        self.post('/socios/activar', pin='739164', pin2='739164', acepta='on')
        self.env.invalidate_all()
        self.assertTrue(ficha.dcasa_reclamada, 'Ya es socia, con la misma ficha y sin compras')
        self.assertEqual(self.url_open('/mi-cuenta/compras').status_code, 200)

    def test_las_paginas_no_nombran_otros_negocios(self):
        self.url_open('/web/session/logout')
        paginas = [self.url_open('/mi-cuenta').text]
        self.llegar_a_vincular(sub='sub-paginas', correo='paginas@example.com')
        paginas.append(self.url_open(f'{RUTA}/vincular').text)
        paginas.append(self.post(f'{RUTA}/codigo', celular=CELULAR, allow_redirects=True).text)
        for pagina in paginas:
            cuerpo = re.search(r'<main.*?</main>', pagina, re.S).group(0)
            texto = re.sub(r'<[^>]+>', ' ', cuerpo)   # solo lo que se lee
            self.assertFalse(AJENOS.search(texto), AJENOS.search(texto))
            self.assertNotIn('en la tienda o por', texto)
            self.assertNotIn('en persona', texto)
