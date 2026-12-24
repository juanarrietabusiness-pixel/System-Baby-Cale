"""El aviso «su pedido va en camino» por correo (así en el origen, 2026-12-12): cuando el pedido pasa a lo que el
cliente ve como «En camino», un correo corto con la marca Baby Caleb —por la capa de correo que ya existe—, solo si el
cliente tiene correo; una sola vez por entrega aunque el chofer toque dos veces; sin nombre ni teléfono del chofer y sin
dinero; y si el correo falla, la acción del chofer sigue como si nada. Nada se manda por WhatsApp. NUNCA se llama a
Resend de
verdad: ``requests.post`` está sustituido."""
import os
import re
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from lxml import html

from odoo.addons.dcasa_correo.models import politica as P
from odoo.addons.dcasa_correo.models.correo import P_A_CLIENTES, P_AL_PAGAR, P_BIENVENIDA
from odoo.addons.dcasa_correo.tests.common import CLAVE, respuesta
from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tools import mute_logger

from ..models.entrega import EntregaNoDisponible
from ..motor import correo_en_camino as motor
from ..motor import entrega_visible as visible
from .common import CELULAR_LUIS, ChoferesComun

CORREO_CLIENTE = 'cliente.envio.prueba@example.com'
MI_CUENTA = 'odoo.addons.dcasa_correo.models.correo.DcasaCorreo._mi_cuenta_instalado'


def estilo(elemento):
    return re.sub(r'\s+', '', (elemento.get('style') or '') + ';bgcolor:' + (elemento.get('bgcolor') or '')).lower()


class CorreoEnCaminoComun(ChoferesComun):
    """Los choferes de siempre más lo que hace falta del correo: producción, sin clave real y ``requests.post``
    sustituido (si algo lo llamara sin que la prueba lo pida, falla)."""

    def setUp(self):
        super().setUp()
        entorno = patch.dict(os.environ, {'DCASA_ENTORNO': 'produccion'})
        entorno.start()
        self.addCleanup(entorno.stop)
        os.environ.pop('RESEND_API_KEY', None)
        self.post = MagicMock(side_effect=AssertionError('requests.post no debe llamarse en esta prueba'))
        parche = patch('requests.post', self.post)
        parche.start()
        self.addCleanup(parche.stop)
        self.ICP = self.env['ir.config_parameter'].sudo()
        # Como quedan al instalar el correo; las del pago y la bienvenida apagadas: aquí solo importa el aviso.
        self.ICP.set_param(P_AL_PAGAR, False)
        self.ICP.set_param(P_BIENVENIDA, False)
        self.ICP.set_param(P_A_CLIENTES, False)
        self.cliente_envio.email = CORREO_CLIENTE
        self.Envio = self.env['dcasa.correo.envio'].sudo()

    # -- interruptores --------------------------------------------------------------------------------------------

    def encender(self):
        """Clave puesta, interruptor general encendido (los de dcasa_correo) y la casilla de los choferes, que viene
        apagada."""
        self.ajustes.avisar_correo_en_camino = True
        parche = patch.dict(os.environ, {'RESEND_API_KEY': CLAVE})
        parche.start()
        self.addCleanup(parche.stop)
        self.ICP.set_param(P_A_CLIENTES, 'True')

    @contextmanager
    def transporte(self, *respuestas):
        """Odoo «envía de verdad» (sin el freno de las pruebas) y Resend contesta lo que se le pida."""
        servidor = type(self.env['ir.mail_server'])
        self.post.side_effect = list(respuestas) if respuestas else None
        if not respuestas:
            self.post.return_value = respuesta()
        with patch.object(servidor, '_disable_send', return_value=False):
            yield self.post
        self.post.side_effect = AssertionError('requests.post no debe llamarse en esta prueba')

    # -- ayudas ---------------------------------------------------------------------------------------------------

    def patch_encolar(self, **argumentos):
        """Sustituye ``_crear_si_no_existe`` (lo único que escribe el aviso en la cola) de la clase del registro."""
        return patch.object(type(self.env['dcasa.correo.envio']), '_crear_si_no_existe', **argumentos)

    def avisos(self, entrega=None):
        dominio = [('tipo', '=', 'camino')]
        if entrega:
            dominio.append(('chofer_entrega_id', '=', entrega.id))
        return self.Envio.search(dominio, order='id')

    def procesar(self):
        return self.Envio._procesar()

    def correos(self, pedido=None):
        return self.env['mail.mail'].sudo().search(
            [('model', '=', 'sale.order'), ('res_id', '=', (pedido or self.pedido_envio).id)], order='id')

    def toma(self, entrega=None, chofer=None):
        entrega = entrega or self.disponible()
        entrega._tomar(chofer or self.luis)
        return entrega


@tagged('post_install', '-at_install')
class TestCorreoEnCamino(CorreoEnCaminoComun):

    # -- con correo ---------------------------------------------------------------------------------------------

    def test_con_correo_sale_un_aviso_corto_con_la_marca_y_solo_lo_que_se_puede_decir(self):
        entrega = self.disponible()
        self.encender()
        self.toma(entrega)
        (aviso,) = self.avisos(entrega)
        self.assertEqual((aviso.estado, aviso.huella, aviso.order_id, aviso.chofer_entrega_id),
                         ('pendiente', f'camino:{entrega.id}', self.pedido_envio, entrega))
        self.assertEqual(aviso.partner_id, self.cliente_envio)
        self.assertEqual(entrega.estado, 'tomada', 'la acción del chofer salió como siempre')
        self.procesar()
        self.assertEqual((aviso.estado, aviso.correo), ('enviado', CORREO_CLIENTE))
        (correo,) = self.correos()
        self.assertEqual(correo.subject, f'Su pedido {self.pedido_envio.name} va en camino')
        self.assertIn("'X-Dcasa-Correo': 'camino'", correo.headers)
        cuerpo = correo.body_html
        arbol = html.fromstring(cuerpo)
        texto = arbol.text_content()
        # La marca de siempre: el logo con la dirección pública, el titular en azul, un solo botón y el pie.
        self.assertIn('/logo', cuerpo)
        (titular,) = arbol.iter('h1')
        self.assertEqual(titular.text_content().strip(), 'SU PEDIDO VA EN CAMINO')
        self.assertIn('color:#1b3246', estilo(titular))
        # Dice la referencia, el estado y la misma frase que Mi cuenta; en la voz de Baby Caleb.
        self.assertIn(f'su pedido {self.pedido_envio.name} va en camino', texto)
        self.assertIn('En camino', texto)
        self.assertIn(visible.TEXTOS['en_camino'], texto)
        self.assertIn('Hola Cliente', texto, 'de usted y el nombre de pila')
        for prohibida in ('¡¡', 'CORRE', 'remate', 'Remate', 'oferta', '$'):
            self.assertNotIn(prohibida, texto)
        for prohibido in ('fed00f', 'gradient', 'box-shadow', 'text-shadow', '<script', '<style', 'javascript:'):
            self.assertNotIn(prohibido, cuerpo.lower())
        # Sin nada del chofer, ni dinero, ni el nombre completo de la clienta.
        for nombre, secreto in self.sentinelas_de_dinero_y_venta().items():
            if nombre != 'nombre de la venta':           # la referencia SÍ va: es lo que dice el correo
                self.assertNotIn(secreto, cuerpo, nombre)
        for secreto in ('Luis Inventado', 'Luis', CELULAR_LUIS, '6000-1111', entrega.name, entrega.codigo,
                        'Calle de prueba'):
            self.assertNotIn(secreto, cuerpo, secreto)
        # Un solo botón naranja con letra navy: «Ver mi pedido»; WhatsApp solo como enlace de texto.
        botones = [td for td in arbol.iter('td') if 'bgcolor:#ee924a' in estilo(td).lower()]
        (celda,) = botones
        self.assertEqual(celda.text_content().strip(), 'Ver mi pedido')
        self.assertIn('color:#1b3246', estilo(next(celda.iter('a'))).lower())
        self.assertEqual(cuerpo.count('¿Dudas? Escríbenos por WhatsApp'), 1)
        for enlace in arbol.iter('a'):
            self.assertNotIn('access_token', enlace.get('href') or '')

    def test_sale_por_resend_al_correo_del_cliente_y_por_nada_mas(self):
        entrega = self.disponible()
        self.encender()
        self.toma(entrega)
        self.procesar()
        (correo,) = self.correos()
        with self.transporte():
            correo.send()
        (llamada,) = self.post.call_args_list
        self.assertEqual(llamada.args[0], 'https://api.resend.com/emails')
        datos = llamada.kwargs['json']
        self.assertEqual(datos['to'], [CORREO_CLIENTE])
        self.assertEqual(datos['subject'], f'Su pedido {self.pedido_envio.name} va en camino')
        self.assertIn(self.pedido_envio.name, datos['html'])
        self.assertNotIn('Luis Inventado', repr(datos))
        self.assertFalse(correo.exists(), 'Enviado: Odoo lo saca de la cola (auto_delete)')
        # Nada por WhatsApp: la única llamada de red es la de Resend, y el aviso no crea ningún mensaje de WhatsApp.
        self.assertEqual({c.args[0] for c in self.post.call_args_list}, {'https://api.resend.com/emails'})

    def test_el_boton_lleva_al_pedido_en_mi_cuenta(self):
        entrega = self.disponible()
        self.encender()
        self.toma(entrega)
        with patch(MI_CUENTA, return_value=True):
            self.procesar()
        (correo,) = self.correos()
        base = self.env['dcasa.correo']._base()
        enlaces = [a.get('href') for a in html.fromstring(correo.body_html).iter('a')]
        self.assertIn(f'{base}/mi-cuenta/compras/{self.pedido_envio.id}', enlaces)

    def test_sin_mi_cuenta_el_boton_lleva_a_la_cuenta_de_socio(self):
        entrega = self.disponible()
        self.encender()
        self.toma(entrega)
        with patch(MI_CUENTA, return_value=False):
            self.procesar()
        (correo,) = self.correos()
        base = self.env['dcasa.correo']._base()
        self.assertIn(f'{base}/socios', [a.get('href') for a in html.fromstring(correo.body_html).iter('a')])

    def test_el_boton_de_pedido_solo_vale_para_una_venta_y_los_demas_correos_siguen_igual(self):
        correo = self.env['dcasa.correo'].sudo()
        con_boton = self.pedido_envio.with_context(dcasa_correo_boton='pedido')
        self.assertEqual(correo.with_context(dcasa_correo_boton='pedido')._boton(con_boton)['texto'], 'Ver mi pedido')
        # Sin el contexto, una venta sigue con su botón de siempre (WhatsApp), y una ficha no cambia con él.
        self.assertEqual(correo._boton(self.pedido_envio)['texto'], 'Escríbenos por WhatsApp')
        self.assertEqual(correo.with_context(dcasa_correo_boton='pedido')._boton(self.cliente_envio)['texto'],
                         'Entrar a Mi cuenta')
        # El contexto solo escoge entre botones que ya existen: nunca trae una dirección.
        raro = correo.with_context(dcasa_correo_boton='https://malo.example.com')._boton(self.pedido_envio)
        self.assertEqual(raro['texto'], 'Escríbenos por WhatsApp')
        self.assertNotIn('malo.example.com', raro['url'])

    def test_si_la_compra_sale_en_dos_entregas_dice_cual_es_esta(self):
        primera = self.disponible()
        # Una segunda entrega de la misma venta (otra salida): se arma a mano porque aquí solo hay un pedido por salida.
        segunda = self.Entrega.sudo().create({
            'picking_id': self.entrega_retiro.id, 'order_id': self.pedido_envio.id,
            'company_id': primera.company_id.id, 'estado': 'disponible'})
        plantilla = self.env.ref('dcasa_choferes.plantilla_en_camino')
        for entrega, parte in ((primera, 'Entrega 1 de 2'), (segunda, 'Entrega 2 de 2')):
            with self.subTest(entrega=entrega.id):
                valores = plantilla.with_context(dcasa_chofer_entrega_id=entrega.id)._generate_template(
                    [self.pedido_envio.id], ('subject', 'body_html'))[self.pedido_envio.id]
                texto = html.fromstring(valores['body_html']).text_content()
                self.assertIn(parte, texto)
                self.assertIn('este aviso es de la ' + parte.lower(), texto)
        # Con una sola, no dice nada de partes.
        segunda.unlink()
        valores = plantilla.with_context(dcasa_chofer_entrega_id=primera.id)._generate_template(
            [self.pedido_envio.id], ('subject', 'body_html'))[self.pedido_envio.id]
        self.assertNotIn('Entrega 1', html.fromstring(valores['body_html']).text_content())

    # -- sin correo, apagado -----------------------------------------------------------------------------------------

    def test_sin_correo_no_pasa_nada_y_no_queda_ruido(self):
        self.encender()
        for malo in (False, '', 'no es un correo', 'dos@@example.com'):
            with self.subTest(correo=malo):
                self.cliente_envio.email = malo
                entrega = self.disponible()
                self.toma(entrega)
                self.assertEqual(entrega.estado, 'tomada')
                self.assertFalse(self.avisos(), 'sin correo bien escrito no se encola nada')
                entrega._soltar()
        self.procesar()
        self.assertFalse(self.correos())

    def test_el_correo_de_la_ficha_comercial_sirve_si_el_contacto_no_tiene(self):
        empresa = self.env['res.partner'].create(
            {'name': 'Zz empresa', 'is_company': True, 'email': 'empresa@example.com'})
        self.cliente_envio.write({'email': False, 'parent_id': empresa.id})
        self.encender()
        entrega = self.toma()
        self.procesar()
        self.assertEqual(self.avisos(entrega).correo, 'empresa@example.com')

    def test_apagado_no_se_encola_ni_sale_nada(self):
        entrega = self.disponible()
        # Sin clave de Resend ni interruptor general (como están hoy): nada.
        self.toma(entrega)
        self.assertFalse(self.avisos())
        entrega._soltar()
        # Con la clave pero el interruptor general apagado: nada.
        parche = patch.dict(os.environ, {'RESEND_API_KEY': CLAVE})
        parche.start()
        self.addCleanup(parche.stop)
        self.toma(entrega)
        self.assertFalse(self.avisos())
        entrega._soltar()
        # Encendido, pero fuera de producción (staging): nada, nunca.
        self.ICP.set_param(P_A_CLIENTES, 'True')
        for entorno in ('staging', '', 'desarrollo'):
            with patch.dict(os.environ, {'DCASA_ENTORNO': entorno}):
                self.toma(entrega)
                self.assertFalse(self.avisos(), f'entorno {entorno!r}')
                entrega._soltar()
        self.assertFalse(self.env['mail.mail'].sudo().search([('model', '=', 'sale.order')]))

    def test_el_interruptor_de_los_ajustes_apaga_el_aviso(self):
        self.encender()
        self.assertTrue(self.ajustes.avisar_correo_en_camino)
        self.assertTrue(self.env['dcasa.chofer.ajustes']._avisar_correo_en_camino_vigente())
        self.ajustes.avisar_correo_en_camino = False
        entrega = self.toma()
        self.assertFalse(self.avisos())
        self.assertEqual(entrega.estado, 'tomada')
        # Sin la ficha, vale lo de fábrica: apagado (un correo a clientas lo enciende una persona).
        self.ajustes.unlink()
        self.assertFalse(self.env['dcasa.chofer.ajustes']._avisar_correo_en_camino_vigente())

    def test_si_se_apaga_despues_de_encolar_el_correo_no_sale(self):
        self.encender()
        entrega = self.toma()
        (aviso,) = self.avisos(entrega)
        self.ajustes.avisar_correo_en_camino = False
        self.procesar()
        self.assertEqual((aviso.estado, aviso.causa), ('omitido', 'apagado'))
        self.assertIn('Avisar por correo cuando el pedido va en camino', aviso.motivo)
        self.assertFalse(self.correos())
        # Y si se apaga el interruptor general, igual.
        self.ajustes.avisar_correo_en_camino = True
        entrega._soltar()
        self.toma(entrega)
        self.assertEqual(aviso.estado, 'pendiente', 'lo que nunca salió se vuelve a armar si la toman otra vez')
        self.ICP.set_param(P_A_CLIENTES, False)
        self.procesar()
        self.assertEqual((aviso.estado, aviso.causa), ('omitido', 'apagado'))

    def test_no_sale_un_aviso_viejo_si_el_pedido_ya_cambio(self):
        self.encender()
        entrega = self.toma()
        (aviso,) = self.avisos(entrega)
        entrega._marcar(self.luis, 'entregada')       # lo entregaron antes de que corriera la cola
        self.procesar()
        self.assertEqual((aviso.estado, aviso.causa), ('omitido', 'cambio'))
        self.assertFalse(self.correos())

    def test_si_lo_sueltan_antes_de_que_salga_y_lo_vuelven_a_tomar_sale_una_vez(self):
        self.encender()
        entrega = self.toma()
        (aviso,) = self.avisos(entrega)
        entrega._soltar()                                # volvió a disponible antes de armar el correo
        self.procesar()
        self.assertEqual((aviso.estado, aviso.causa), ('omitido', 'cambio'))
        entrega._tomar(self.mario)                       # otro chofer lo toma: el correo nunca salió, se rearma
        self.assertEqual((aviso.estado, len(self.avisos())), ('pendiente', 1))
        self.procesar()
        self.assertEqual(aviso.estado, 'enviado')
        self.assertEqual(len(self.correos()), 1)

    def test_el_cliente_borrado_o_sin_correo_antes_de_armarlo_no_rompe_la_cola(self):
        self.encender()
        entrega = self.toma()
        (aviso,) = self.avisos(entrega)
        self.cliente_envio.email = False
        self.procesar()
        self.assertEqual((aviso.estado, aviso.causa), ('omitido', 'sin_correo'))
        self.assertFalse(self.correos())

    # -- un solo correo por entrega ---------------------------------------------------------------------------------

    def test_doble_toque_un_solo_correo(self):
        self.encender()
        entrega = self.disponible()
        entrega._tomar(self.luis)
        with self.assertRaises(EntregaNoDisponible):           # el segundo toque: ya la tomó
            entrega._tomar(self.luis)
        with self.assertRaises(EntregaNoDisponible):           # y desde otro teléfono / otro chofer
            entrega._tomar(self.mario)
        self.assertEqual(len(self.avisos(entrega)), 1)
        # Aunque alguien volviera a pedir el aviso (dos procesos a la vez), la llave única no deja duplicar.
        self.assertFalse(self.Envio._encolar_en_camino(entrega))
        self.assertEqual(len(self.avisos(entrega)), 1)
        self.procesar()
        self.procesar()
        self.assertEqual(len(self.correos()), 1)
        # Ya salió: ni cambiarle el chofer, ni soltarla y que otro la tome, ni «volver a pedirlo» manda otro.
        entrega._asignar(self.mario)
        entrega._soltar()
        entrega._tomar(self.luis)
        self.assertFalse(self.Envio._encolar_en_camino(entrega))
        self.procesar()
        self.assertEqual(len(self.avisos(entrega)), 1)
        self.assertEqual(len(self.correos()), 1, 'una sola vez por entrega')

    def test_gerencia_o_la_zona_asignan_y_tambien_avisa_pero_cambiar_de_chofer_no(self):
        self.encender()
        entrega = self.disponible()
        entrega.with_user(self.ger)._asignar(self.luis)
        self.assertEqual(len(self.avisos(entrega)), 1, 'asignar lo deja «En camino» para la clienta')
        entrega.with_user(self.ger)._asignar(self.mario)       # tomada → tomada: solo cambia de chofer
        self.assertEqual(len(self.avisos(entrega)), 1)

    def test_tomar_varios_da_un_aviso_por_entrega(self):
        otro = self.cliente('CLIENTE DE PRUEBA OTRO', telefono='6000-0005', calle='Calle de prueba 5')
        otro.email = 'otro.cliente.prueba@example.com'
        sofa = self.producto('Zzsofa varios', 'ZZT-SOFA-VAR', unidades=10)
        pedido_otro, salida_otro = self.venta(otro, [(sofa, 1)], metodo=self.metodo_envio)
        self.encender()
        primera, segunda = self.disponible(), self.disponible(salida_otro)
        tomadas, _perdidas = (primera | segunda)._tomar_varias(self.luis)
        self.assertEqual(len(tomadas), 2)
        self.assertEqual(len(self.avisos()), 2)
        self.procesar()
        self.assertEqual({a.correo for a in self.avisos()}, {CORREO_CLIENTE, 'otro.cliente.prueba@example.com'})
        self.assertEqual((len(self.correos()), len(self.correos(pedido_otro))), (1, 1))

    def test_se_ve_en_la_lista_de_correos_a_clientes(self):
        self.encender()
        entrega = self.toma()
        aviso = self.avisos(entrega)
        self.assertEqual(dict(aviso._fields['tipo'].selection)['camino'], 'Pedido en camino')
        busqueda = self.env.ref('dcasa_correo.view_dcasa_correo_envio_search')
        arch = self.env['dcasa.correo.envio'].get_view(busqueda.id, 'search')['arch']
        self.assertIn('tipo_camino', arch, 'el filtro «Pedidos en camino» está en la búsqueda')
        self.assertEqual(aviso.with_user(self.ger).search([('tipo', '=', 'camino')]), aviso)
        with self.assertRaises(AccessError):
            aviso.with_user(self.vend).read(['estado'])    # una vendedora no lo ve: es de Gerencia

    # -- si algo falla, la acción del chofer sigue ------------------------------------------------------------------

    def test_si_falla_al_encolar_el_pedido_sigue_su_curso(self):
        self.encender()
        entrega = self.disponible()
        with self.patch_encolar(side_effect=RuntimeError('se cayó la cola')), \
                self.assertLogs('odoo.addons.dcasa_choferes.models.correo_en_camino', level='WARNING') as registro:
            entrega._tomar(self.luis, nota='sale ya')
        self.assertTrue(any('no se pudo encolar' in linea for linea in registro.output), registro.output)
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
        self.assertIn('toma', [e.tipo for e in entrega.evento_ids], 'el libro quedó igual')
        self.assertFalse(self.avisos())
        entrega._marcar(self.luis, 'entregada')                # y puede seguir con su viaje
        self.assertEqual(entrega.estado, 'entregada')

    def test_si_la_base_dice_no_al_encolar_la_transaccion_sigue_viva(self):
        """Un error de la base en medio de encolar (que aborta la transacción) lo para el savepoint: lo que ya había
        hecho el chofer no se pierde ni se vuelve a romper la siguiente consulta."""
        self.encender()
        entrega = self.disponible()

        def mala_consulta(*_args, **_kwargs):
            self.env.cr.execute('SELECT 1 / 0')
        with self.patch_encolar(side_effect=mala_consulta), mute_logger('odoo.sql_db'), \
                self.assertLogs('odoo.addons.dcasa_choferes.models.correo_en_camino', level='WARNING'):
            entrega._tomar(self.luis)
        self.assertEqual(entrega.estado, 'tomada')
        self.assertEqual(self.Entrega.search_count([('chofer_id', '=', self.luis.id), ('estado', '=', 'tomada')]), 1)

    def test_si_falla_al_armar_el_correo_se_reintenta_y_al_final_queda_como_fallo_sin_tocar_la_entrega(self):
        self.encender()
        entrega = self.toma()
        (aviso,) = self.avisos(entrega)
        correo = type(self.env['dcasa.correo'])
        with patch.object(correo, '_postear', side_effect=RuntimeError('no pude armar el correo')), \
                mute_logger('odoo.addons.dcasa_correo.models.correo_envio'):
            self.procesar()
            self.assertEqual((aviso.estado, aviso.intentos), ('pendiente', 1))
            self.procesar()
            self.procesar()
        self.assertEqual((aviso.estado, aviso.causa, aviso.intentos), ('fallido', 'error', 3))
        self.assertIn('no pude armar el correo', aviso.motivo)
        self.assertFalse(self.correos())
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis), 'la entrega no se enteró')
        entrega._marcar(self.luis, 'entregada')
        self.assertEqual(entrega.estado, 'entregada')

    def test_si_resend_no_responde_el_aviso_se_reintenta_solo_y_la_entrega_sigue_igual(self):
        self.encender()
        entrega = self.toma()
        self.procesar()
        (correo,) = self.correos()
        with self.transporte(respuesta(503)), \
                self.assertLogs('odoo.addons.mail.models.mail_mail', level='ERROR'):
            correo.send()
        self.assertEqual(correo.state, 'exception')
        self.assertIn('DCASA_REINTENTAR', correo.failure_reason or '')
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
        self.assertEqual(self.avisos(entrega).estado, 'enviado', 'ya está en la cola de Odoo, que lo reintenta sola')
        entrega._marcar(self.luis, 'entregada')
        self.assertEqual(entrega.estado, 'entregada')


@tagged('post_install', '-at_install')
class TestLoQueDiceElCorreo(CorreoEnCaminoComun):
    """Las palabras (Python puro) y la política."""

    def test_las_palabras_son_las_de_mi_cuenta(self):
        datos = motor.contenido('Ana', 'S00042')
        self.assertEqual((datos['estado'], datos['texto']), (visible.TITULOS['en_camino'], visible.TEXTOS['en_camino']))
        self.assertEqual((datos['nombre'], datos['numero'], datos['parte']), ('Ana', 'S00042', ''))
        self.assertEqual(motor.contenido('Ana', 'S00042', 2, 3)['parte'], 'Entrega 2 de 3')
        for raro in ((0, 2), (3, 2), (1, 1), (True, 2), (1, True), (None, None), ('1', '2'), (1, 0)):
            self.assertEqual(motor.parte_txt(*raro), '', raro)

    def test_la_lista_blanca_no_deja_pasar_nada_del_chofer_ni_dinero(self):
        self.assertEqual(set(motor.CLAVES), {'nombre', 'numero', 'estado', 'texto', 'consejo', 'parte'})
        for prohibida in ('chofer', 'telefono', 'celular', 'foto', 'nota', 'codigo', 'entrega', 'total', 'saldo',
                          'precio', 'monto', 'direccion'):
            self.assertFalse([clave for clave in motor.CLAVES if prohibida in clave], prohibida)
        sucio = {**motor.contenido('Ana', 'S1'), 'chofer': 'Luis', 'telefono': '6000', 'total': '$99'}
        self.assertEqual(set(motor.recortar(sucio, motor.CLAVES)), set(motor.CLAVES))
        # Lo que llega a la plantilla es lo mismo: nada del chofer ni de la venta aparte de la referencia.
        valores = self.pedido_envio._dcasa_correo_en_camino_valores()
        self.assertEqual(set(valores), set(motor.CLAVES))
        self.assertEqual(valores['numero'], self.pedido_envio.name)
        self.assertEqual(valores['nombre'], 'Cliente')
        self.assertNotIn('$', repr(valores))

    def test_lo_raro_no_revienta(self):
        for nombre, numero in ((None, None), (5, b'x'), ('', ''), ('  Ana  ', ' S1 ')):
            datos = motor.contenido(nombre, numero)
            self.assertEqual(set(datos), set(motor.CLAVES))
            self.assertIsInstance(datos['nombre'], str)
        self.assertEqual(motor.contenido('  Ana  ', ' S1 ')['numero'], 'S1')

    def test_la_politica_deja_salir_la_clase_camino_con_el_mismo_interruptor_de_los_demas(self):
        self.assertEqual(P.clase_de_correo('sale.order', 'comment', False, 'camino'), 'camino')
        self.assertIn('camino', P.CLASES_A_CLIENTES)
        cliente = ['cliente@example.com']
        self.assertEqual(P.puede_salir('camino', True, 'produccion', cliente, []), (True, ''))
        self.assertEqual(P.puede_salir('camino', False, 'produccion', cliente, []), (False, P.MOTIVO_APAGADO))
        self.assertEqual(P.puede_salir('camino', True, 'staging', cliente, []), (False, P.MOTIVO_STAGING))
        self.assertEqual(P.puede_salir('camino', True, '', cliente, []), (False, P.MOTIVO_NO_PRODUCCION))
        # Y lo que no es de Baby Caleb (una clase inventada) sigue contando como un correo automático de Odoo.
        self.assertEqual(P.clase_de_correo('sale.order', 'comment', False, 'inventada'), 'odoo')
