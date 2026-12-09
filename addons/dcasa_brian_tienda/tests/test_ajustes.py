"""Sitio web › Brian de la tienda (contrato §5): quién lo ve y lo cambia, lo que le llega al Worker en /config, el
gasto en su propio renglón de Costos de IA, la burbuja en lugar de la de WhatsApp, la Guía y la privacidad."""
import contextlib
import json
import re
from pathlib import Path
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from ..controllers.main import _fecha
from ..models.juan import tienda_de_costos
from .common import TiendaCase


@tagged('post_install', '-at_install')
class TestAjustes(TiendaCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gerencia = new_test_user(cls.env, login='zzbt_gerencia', name='ZZBT Gerencia',
                                     groups='base.group_user,dcasa_base.group_gerencia')
        cls.vendedora = new_test_user(cls.env, login='zzbt_vendedora', name='ZZBT Vendedora',
                                      groups='base.group_user,dcasa_base.group_vendedora')
        cls.portal = new_test_user(cls.env, login='zzbt_portal_aj', name='ZZBT Portal', groups='base.group_portal')

    def test_de_fabrica_encendido_con_30_usd_y_eso_le_llega_al_worker(self):
        self.assertEqual(self.env.ref('dcasa_brian_tienda.parametro_activo').value, 'True')
        datos = self.env['dcasa.juan.ajustes'].obtener().como_json()['brian_tienda']
        self.assertEqual(datos, {'activo': True, 'avisar_cerrado': False, 'presupuesto_mes_usd': 30,
                                 'tope_sesion_hora': 20, 'tope_red_hora': 60, 'tope_dia': 1000})

    def test_de_fabrica_siempre_activo_y_sin_robot(self):
        """Pedido de la dueña (2026-11-15): fuera del horario no avisa que la tienda está cerrada. El interruptor «de
        noche, el robot de la burbuja duerme» se fue con el robot de D'CASA (marca Baby Caleb, 2026-11-19): la burbuja
        es la misma de día y de noche."""
        self.assertEqual(self.env.ref('dcasa_brian_tienda.parametro_avisar_cerrado').value, 'False')
        self.assertFalse(self.env.ref('dcasa_brian_tienda.parametro_dormir_de_noche', raise_if_not_found=False))
        ajustes = self.env['dcasa.brian.tienda.ajustes'].with_user(self.gerencia).create({})
        self.assertIs(ajustes.avisar_cerrado, False)
        self.assertNotIn('dormir_de_noche', ajustes._fields)
        pase = self.post('pase').json()
        self.assertTrue(pase['ok'])
        self.assertIs(pase['avisar_cerrado'], False, 'el pase dice si hay que avisar; «noche» sigue diciendo la verdad')
        self.assertIsInstance(pase['noche'], bool)
        # Sin parámetro (una base vieja), los mismos de fábrica.
        Parametro = self.env['ir.config_parameter'].sudo()
        Parametro.search([('key', '=', 'dcasa_brian_tienda.avisar_cerrado')]).unlink()
        self.assertIs(self.env['dcasa.brian.tienda']._avisar_cerrado(), False)

    def marcas_del_borde(self):
        """Las marcas para rehacer las páginas guardadas en el borde (si dcasa_tienda_borde está instalado)."""
        if 'dcasa.tienda.pendiente' not in self.env:
            return contextlib.nullcontext(None)
        return patch.object(type(self.env['dcasa.tienda.pendiente']), '_dcasa_marcar')

    def test_los_interruptores_de_la_noche_los_cambian_gerencia_y_administradores(self):
        Parametro = self.env['ir.config_parameter'].sudo()
        for usuario in (self.gerencia, self.env.ref('base.user_admin')):
            with self.subTest(usuario=usuario.login):
                Parametro.set_param('dcasa_brian_tienda.avisar_cerrado', 'False')
                ajustes = self.env['dcasa.brian.tienda.ajustes'].with_user(usuario).create({})
                ajustes.write({'avisar_cerrado': True})
                # Cambiar solo el aviso no rehace las páginas (viaja en el pase, no en el HTML).
                with self.marcas_del_borde() as marcar:
                    ajustes.execute()
                if marcar:
                    marcar.assert_not_called()
                self.assertIs(self.env['dcasa.juan.ajustes'].obtener().como_json()['brian_tienda']['avisar_cerrado'],
                              True, 'le llega al Worker')
                self.assertIs(self.post('pase').json()['avisar_cerrado'], True)
                # Encender o apagar la burbuja sí: va en el HTML de todas las páginas, el borde las rehace.
                ajustes = self.env['dcasa.brian.tienda.ajustes'].with_user(usuario).create({'activo': False})
                with self.marcas_del_borde() as marcar:
                    ajustes.execute()
                if marcar:
                    marcar.assert_called_once()
                self.env['ir.config_parameter'].sudo().set_param('dcasa_brian_tienda.activo', 'True')
                ajustes = self.env['dcasa.brian.tienda.ajustes'].with_user(usuario).create({'avisar_cerrado': False})
                ajustes.execute()
        for usuario in (self.vendedora, self.portal):
            with self.subTest(usuario=usuario.login), self.assertRaises(AccessError):
                self.env['dcasa.brian.tienda.ajustes'].with_user(usuario)._dcasa_exigir()

    def test_gerencia_y_administradores_cambian_y_llega_al_worker(self):
        for usuario in (self.gerencia, self.env.ref('base.user_admin')):
            with self.subTest(usuario=usuario.login):
                self.env['ir.config_parameter'].sudo().set_param('dcasa_brian_tienda.activo', 'True')
                ajustes = self.env['dcasa.brian.tienda.ajustes'].with_user(usuario).create({})
                self.assertTrue(ajustes.activo)
                ajustes.write({'presupuesto_mes_usd': 25, 'tope_dia': 500, 'activo': False})
                self.assertEqual(ajustes.execute()['tag'], 'reload')
                datos = self.env['dcasa.juan.ajustes'].obtener().como_json()['brian_tienda']
                self.assertEqual((datos['activo'], datos['presupuesto_mes_usd'], datos['tope_dia']), (False, 25, 500))
        ajustes = self.env['dcasa.brian.tienda.ajustes'].with_user(self.gerencia).create({'tope_red_hora': 999999})
        with self.assertRaises(UserError):
            ajustes.execute()

    def test_vendedora_portal_y_visitante_no(self):
        for usuario in (self.vendedora, self.portal, self.env.ref('base.public_user')):
            with self.subTest(usuario=usuario.login):
                with self.assertRaises(AccessError):
                    self.env['dcasa.brian.tienda.ajustes'].with_user(usuario).create({})
                with self.assertRaises(AccessError):
                    self.env['dcasa.brian.tienda.ajustes'].with_user(usuario)._dcasa_exigir()
                with self.assertRaises(AccessError):
                    self.env['dcasa.brian.tienda.calificacion'].with_user(usuario).search([])
                with self.assertRaises(AccessError):
                    self.env['dcasa.brian.tienda.cupo'].with_user(usuario).search([])
        menu = self.env.ref('dcasa_brian_tienda.menu_dcasa_brian_tienda')
        self.assertEqual(set(menu.group_ids.mapped(lambda g: g.get_external_id()[g.id])),
                         {'dcasa_base.group_gerencia', 'base.group_system'})

    def test_las_calificaciones_nadie_las_crea_ni_las_cambia_por_la_interfaz(self):
        fila = self.env['dcasa.brian.tienda.calificacion'].sudo().create({'estrellas': 5})
        Calificacion = self.env['dcasa.brian.tienda.calificacion'].with_user(self.gerencia)
        self.assertEqual(Calificacion.search([]), fila.with_user(self.gerencia), 'Gerencia las ve')
        for hacer in (lambda: Calificacion.create({'estrellas': 1}), lambda: fila.with_user(self.gerencia).write(
                {'estrellas': 1}), lambda: fila.with_user(self.gerencia).unlink()):
            with self.assertRaises(AccessError):
                hacer()
        ajustes = self.env['dcasa.brian.tienda.ajustes'].with_user(self.gerencia).create({})
        self.assertEqual((ajustes.calificaciones_mes, ajustes.promedio_mes), (1, '5,0 de 5'))

    def test_el_gasto_en_su_renglon_y_sin_dato_nunca_cero(self):
        self.assertEqual(tienda_de_costos({}), {'sin_dato': True})
        self.assertEqual(tienda_de_costos({'tienda': {'usd': 'mucho'}}), {'sin_dato': True})
        datos = tienda_de_costos({'tienda': {'usd': 1.234, 'turnos': 45, 'presupuesto_usd': 30, 'por_modelo': [
            {'modelo': 'muse-spark-1.3', 'usd': 1.234, 'turnos': 45, 'estimado': False}, 'basura']}})
        self.assertEqual((datos['usd'], datos['turnos'], datos['presupuesto_usd']), (1.23, 45, 30))
        self.assertEqual(len(datos['por_modelo']), 1)
        # En Costos de IA: un renglón aparte; el gasto de Juan no cambia (lo de Meta: TestRevisionPorPagarAMeta).
        Panel = self.env['dcasa.juan.panel']
        self.assertEqual(Panel._costos_extra({'tienda': {'usd': 2.5}})['tienda']['usd'], 2.5)
        self.assertEqual(Panel._costos_extra({})['tienda'], {'sin_dato': True})
        Cliente = type(self.env['dcasa.juan.cliente'])
        con_tienda = {'conectado': True, 'error': None, 'cuerpo': {'tienda': {'usd': 4.5, 'turnos': 12}}}
        with patch.object(Cliente, 'configurado', return_value=True), patch.object(Cliente, 'costos',
                                                                                   return_value=con_tienda):
            ajustes = self.env['dcasa.brian.tienda.ajustes'].with_user(self.gerencia).create({})
            self.assertEqual(ajustes.gasto_mes, '$4.50 en 12 respuestas')
        with patch.object(Cliente, 'configurado', return_value=False):
            ajustes = self.env['dcasa.brian.tienda.ajustes'].with_user(self.gerencia).create({})
            self.assertIn('Sin dato', ajustes.gasto_mes)

    def test_lo_de_meta_de_la_tienda_se_paga_con_juan_y_el_pago_guarda_su_corte(self):
        """Por pagar a Meta = Juan + lo de Brian de la tienda en modelos de Meta (no lo de otros proveedores). «Pagar»
        guarda el corte de los dos; después solo cuenta lo nuevo."""
        Panel = self.env['dcasa.juan.panel'].with_user(self.env.ref('base.user_admin'))
        mes = Panel._ahora_local().strftime('%Y-%m')
        Cliente = type(self.env['dcasa.juan.cliente'])

        def respuestas(meta_usd):
            salud = {'conectado': True, 'error': None, 'cuerpo': {
                'gasto_ia_mes_usd': 10.0, 'tope_usd': 50, 'mes': mes, 'ia': {'proveedor': 'meta'}}}
            costos = {'conectado': True, 'error': None, 'cuerpo': {
                'mes': mes, 'gasto_usd': 10.0, 'turnos': 100, 'por_modelo': [],
                'tienda': {'mes': mes, 'usd': meta_usd + 2.0, 'turnos': 40, 'presupuesto_usd': 30, 'por_modelo': [
                    {'modelo': 'muse-spark-1.3', 'proveedor': 'meta', 'usd': meta_usd - 0.5, 'turnos': 30},
                    # Lo apartado de un turno que se cortó: también lo cobra Meta (por su proveedor, no por el nombre).
                    {'modelo': 'turnos cortados (estimado)', 'proveedor': 'meta', 'usd': 0.5, 'turnos': 0,
                     'estimado': True},
                    {'modelo': 'claude-haiku', 'proveedor': 'anthropic', 'usd': 2.0, 'turnos': 10}]}}}
            return (patch.object(Cliente, 'configurado', return_value=True),
                    patch.object(Cliente, 'informe_de_salud', return_value=salud),
                    patch.object(Cliente, 'costos', return_value=costos))

        a, b, c = respuestas(5.0)
        with a, b, c:
            datos = Panel._datos_de_costos()
            self.assertEqual((datos['tienda']['usd'], datos['tienda']['meta_usd']), (7.0, 5.0))
            self.assertEqual((datos['pagos']['saldo'], datos['pagos']['otros_usd']), (15.0, 5.0),
                             'los 2 USD de Anthropic no son de Meta')
            pagado = Panel.pagar_ia(15.0)
        pago = self.env['dcasa.juan.pago.ia'].browse(pagado['id'])
        self.assertEqual((pago.monto_meta_usd, pago.corte_otros_mes, pago.corte_otros_usd), (15.0, mes, 5.0))
        a, b, c = respuestas(6.5)
        with a, b, c:
            self.assertEqual(Panel._datos_de_costos()['pagos']['saldo'], 1.5, 'solo lo nuevo de la tienda')
        # Con el corte en un mes anterior, lo del mes en curso es un mínimo (el Worker no da los meses pasados).
        viejo = self.env['dcasa.juan.pago.ia'].new({'corte_mes': '2000-01', 'corte_otros_mes': '2000-01',
                                                   'corte_otros_usd': 3.0})
        self.assertEqual(Panel._pendiente_de_otros(viejo, {'mes': mes, 'usd': 4.0}), (4.0, True))

    def test_la_guia_tiene_la_pantalla(self):
        ruta = Path(__file__).resolve().parents[2] / 'dcasa_guia' / 'data' / 'guia.json'
        texto = json.dumps(json.loads(ruta.read_text(encoding='utf-8')), ensure_ascii=False)
        self.assertIn('dcasa_brian_tienda.menu_dcasa_brian_tienda', texto)


@tagged('post_install', '-at_install')
class TestLaPagina(TiendaCase):

    def test_la_burbuja_reemplaza_la_de_whatsapp(self):
        html = self.url_open('/').text
        self.assertIn('id="o_dcasa_brian"', html)
        self.assertNotIn('o_dcasa_wa_float', html)
        self.assertIn('Escríbenos por WhatsApp', html, 'los botones de WhatsApp de la página se quedan')
        self.assertIn('data-whatsapp="', html)
        # El título del chat es el nombre de la empresa del sitio; nada del robot de D'CASA (ni sus imágenes ni su
        # horario para dormir).
        empresa = self.env['website'].browse(self.website.id).company_id.name
        self.assertIn(f'data-marca="{empresa}"', html)
        for de_antes in ('/static/src/img/poses/', 'data-poses=', 'data-dormir=', 'data-horario='):
            self.assertNotIn(de_antes, html)
        self.env['ir.config_parameter'].sudo().set_param('dcasa_brian_tienda.activo', 'False')
        html = self.url_open('/').text
        self.assertNotIn('id="o_dcasa_brian"', html)
        self.assertIn('o_dcasa_wa_float', html, 'apagado, vuelve la de WhatsApp')

    def test_en_el_pago_no_sale_y_en_el_carrito_si(self):
        self.assertIn('id="o_dcasa_brian"', self.url_open('/shop/cart').text)
        self.assertIn('id="o_dcasa_brian"', self.url_open(self.colchon.website_url).text)
        self.assertIn('id="o_dcasa_brian"', self.url_open('/shop').text)
        sitio = self.env['website'].browse(self.website.id)
        for ruta in ('/shop/payment', '/shop/checkout', '/my', '/my/orders', '/mi-cuenta', '/mi-cuenta/compras'):
            self.assertFalse(sitio._dcasa_brian_en_esta_pagina(ruta), ruta)
        for ruta in ('/', '/shop', '/shop/cart', '/socios', '/visitanos'):
            self.assertTrue(sitio._dcasa_brian_en_esta_pagina(ruta), ruta)

    def test_la_pagina_es_la_misma_para_todo_visitante(self):
        """Se guarda en el borde: nada de la sesión (ni el sid, ni el carrito, ni un pase) va en el HTML."""
        antes = self.url_open('/').text
        self.post('pase')
        self.post('carrito/agregar', {'producto_id': self.colchon.product_variant_id.id, 'cantidad': 1})
        despues = self.url_open('/').text
        burbuja = lambda html: html[html.index('id="o_dcasa_brian"'):].split('</aside>')[0]  # noqa: E731
        self.assertEqual(burbuja(antes), burbuja(despues))
        self.assertNotIn('dcasa_brian_sid', despues)

    def test_con_el_editor_del_sitio_las_paginas_abren(self):
        """La trampa del lote 1: con el editor, un t-call metido por xpath en una plantilla de Odoo daba error 500."""
        self.authenticate('admin', 'admin')
        for ruta in ('/', '/shop', self.colchon.website_url, '/shop/cart', '/privacidad', '/visitanos'):
            with self.subTest(ruta=ruta):
                respuesta = self.url_open(ruta)
                self.assertEqual(respuesta.status_code, 200)
                self.assertIn('id="o_dcasa_brian"', respuesta.text)

    def test_privacidad_dice_lo_del_chat_y_su_fecha(self):
        html = ' '.join(self.url_open('/privacidad').text.split())
        self.assertIn('id="brian-de-la-tienda"', html)
        for frase in ('No guardamos la conversación', 'Usar mi ubicación', 'no se guarda',
                      'solo el número de estrellas y la fecha', 'hasta 30 mensajes: los últimos 15 intercambios',
                      # Las notas de voz (2026-11-16): se convierten en texto y el audio no se guarda.
                      'nota de voz de hasta un minuto', 'la convierte en texto', 'el audio no se guarda en ningún lado',
                      'no se usa para imitar tu voz', 'chats, mensajes y notas de voz'):
            self.assertIn(frase, html)
        self.assertIn('Andrés, el chat de la tienda', html)
        # La fecha es la de este módulo o una más nueva (otro cambio a la política, como la sección de Meta del
        # 5 de diciembre, puede haber puesto la suya): nunca una más vieja.
        fecha = re.search(r'Última actualización: ([^<]+)</p>', html).group(1).strip()
        self.assertGreaterEqual(_fecha(fecha), _fecha('16 de noviembre de 2026'), fecha)

    def test_el_js_no_anida_plantillas_de_texto(self):
        """El minificador de Odoo (rjsmin) no entiende `…${`…`}…`: se come los espacios de la de adentro."""
        ruta = Path(__file__).resolve().parents[1] / 'static' / 'src' / 'js' / 'brian_tienda.js'
        codigo = [linea for linea in ruta.read_text(encoding='utf-8').splitlines()
                  if not linea.lstrip().startswith(('*', '/*', '//'))]
        anidadas = [linea.strip() for linea in codigo if re.search(r'\$\{[^}`]*`', linea)]
        self.assertEqual(anidadas, [])

    def test_el_borde_no_guarda_las_rutas_del_chat(self):
        for ruta in ('/dcasa/brian/v1/carrito',):
            respuesta = self.url_open(ruta)
            self.assertEqual(respuesta.headers['Cache-Control'], 'no-store')
            self.assertEqual(respuesta.headers['X-Robots-Tag'], 'noindex')
