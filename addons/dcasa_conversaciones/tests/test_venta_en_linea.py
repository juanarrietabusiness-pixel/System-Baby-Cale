"""Lote del jefe (2026-12-04): Caleb vende solo en línea, lee las cajas de la ficha, un solo recordatorio de pago y los
Ajustes de Juan sin restos de D'CASA.

* 3.1 — «¿tienen tienda?»: con el interruptor de la web (``website_dcasa.sin_tienda_fisica``) la herramienta, el
  conocimiento automático, la configuración del Worker y la respuesta rápida /ubicacion dicen la frase oficial del
  dueño, sin dirección, sin «cómo llegar» y sin /visitanos (caso real: la conversación 21). Sin el interruptor, todo
  como antes (D'CASA).
* 3.7 — Lo que trae cada caja sale de la ficha del producto (``dcasa_presentacion``), en ``buscar_productos`` y
  ``ver_producto``; nunca del conocimiento.
* 3.10 — El recordatorio de pago tiene UNA fuente: el campo de Ajustes. Lo que lo describe y lo que lo programa la leen.
* 3.11 — Ajustes de Juan sin D'CASA en ayudas, valores de fábrica ni ejemplos.
"""
import json
from datetime import timedelta

from odoo import fields
from odoo.addons.website_dcasa.models.tienda import PARAMETRO_SIN_TIENDA
from odoo.tests import tagged

from ..models.ajustes import TEXTO_PUBLICO_COMENTARIOS
from ..models.etiquetas import UBICACION_DE_FABRICA, UBICACION_SOLO_EN_LINEA
from .test_herramientas import HerramientasCase

FRASE = ('Baby Caleb Panamá vende únicamente por internet, con entrega a domicilio en Panamá. No tenemos local ni '
         'atención en persona.')
CALLE = 'Calle Inventada 123'


class EnLineaCase(HerramientasCase):

    def setUp(self):
        super().setUp()
        self.ajustes.nombre_publico = 'Baby Caleb Panamá'
        # Una dirección cualquiera en la empresa: sin tienda física nunca se dice.
        self.env.company.write({'street': CALLE, 'city': 'Ciudad Inventada'})

    def sin_tienda(self):
        self.env['ir.config_parameter'].sudo().set_param(PARAMETRO_SIN_TIENDA, '1')


@tagged('post_install', '-at_install')
class TestTienenTienda(EnLineaCase):

    def test_tienen_tienda_contesta_la_frase_oficial(self):
        """Caso real (conversación 21): «Sí, contamos con tienda física… Puede ver cómo llegar aquí: …/visitanos»."""
        self.sin_tienda()
        datos = self.salida('horario_y_tienda')
        self.assertEqual(datos['frase_para_el_cliente'], FRASE)
        self.assertEqual(datos['solo_en_linea'], FRASE)
        self.assertIn('tal cual', datos['instruccion'])
        self.assertIn('a dónde va la entrega', datos['instruccion'], 'y sigue con la compra')
        self.assertEqual((datos['direccion'], datos['como_llegar']), ('', ''))
        texto = json.dumps(datos, ensure_ascii=False)
        for prohibido in ('/visitanos', CALLE, 'Ciudad Inventada', 'cómo llegar', 'Cómo llegar'):
            self.assertNotIn(prohibido, texto)
        self.assertTrue(datos['whatsapp'] or datos['horario'], 'lo demás (WhatsApp, horario del equipo) sigue')

    def test_con_tienda_fisica_todo_como_antes(self):
        datos = self.salida('horario_y_tienda')
        self.assertEqual(datos['solo_en_linea'], '')
        self.assertNotIn('frase_para_el_cliente', datos)
        self.assertIn(CALLE, datos['direccion'])

    def test_el_worker_recibe_la_frase_solo_sin_tienda(self):
        self.assertEqual(self.ajustes.como_json()['venta_solo_en_linea'], '')
        self.sin_tienda()
        self.assertEqual(self.ajustes.como_json()['venta_solo_en_linea'], FRASE)
        # La marca es la del nombre público (sin «el equipo de»).
        self.ajustes.nombre_publico = 'El equipo de Tienda de Prueba'
        self.assertTrue(self.ajustes.como_json()['venta_solo_en_linea'].startswith('Tienda de Prueba vende '))

    def test_el_conocimiento_automatico_de_la_tienda_dice_la_frase(self):
        entrada = self.env['dcasa.conocimiento'].create({'titulo': 'Dónde estamos', 'fuente': 'tienda'})
        self.assertIn(CALLE, entrada.contenido_vigente, 'con tienda, la dirección como siempre')
        self.sin_tienda()
        entrada.invalidate_recordset(['contenido_vigente'])
        entrada._compute_contenido_vigente()
        self.assertIn(FRASE, entrada.contenido_vigente)
        for prohibido in ('/visitanos', CALLE, 'Cómo llegar'):
            self.assertNotIn(prohibido, entrada.contenido_vigente)
        self.assertIn('El equipo atiende por mensaje', entrada.contenido_vigente)

    def test_la_respuesta_rapida_ubicacion(self):
        ubicacion = self.env.ref('dcasa_conversaciones.respuesta_ubicacion')
        ubicacion.texto = UBICACION_DE_FABRICA
        Respuesta = self.env['dcasa.respuesta.rapida'].with_user(self.vendedora)
        self.assertIn(CALLE, Respuesta.texto_para(self.conv.id, '/ubicacion')['texto'])
        # Una que la dueña escribió con {direccion}: sin tienda no queda «estamos en .», va la frase.
        propia = self.env['dcasa.respuesta.rapida'].create({'atajo': '/donde', 'texto': 'Nos ubicamos en {direccion}.'})
        apagados = self.env['website']._dcasa_aplicar_sin_tienda_fisica()
        self.assertIn('Retiro en tienda', apagados)
        self.assertEqual(ubicacion.texto, UBICACION_SOLO_EN_LINEA, 'la de fábrica pasa a «Venta solo en línea»')
        self.assertEqual(ubicacion.descripcion, 'Venta solo en línea')
        texto = Respuesta.texto_para(self.conv.id, '/ubicacion')['texto']
        self.assertEqual(texto, 'Karen, vendemos únicamente por internet, con entrega a domicilio en Panamá. No '
                                'tenemos local ni atención en persona.')
        self.assertEqual(propia.texto, 'Nos ubicamos en {direccion}.', 'lo que escribió la dueña no se toca')
        self.assertEqual(Respuesta.texto_para(self.conv.id, '/donde')['texto'], f'Karen, {FRASE}')
        # Una que la dueña ya cambió no se pisa al volver a aplicar el interruptor.
        ubicacion.texto = 'Hola {nombre}, le escribimos por aquí.'
        self.env['website']._dcasa_aplicar_sin_tienda_fisica()
        self.assertEqual(ubicacion.texto, 'Hola {nombre}, le escribimos por aquí.')

    def test_la_descripcion_de_la_herramienta_no_promete_como_llegar(self):
        spec = self.env['brian.herramientas']._todas()['juan_horario_y_tienda']
        self.assertNotIn('cómo llegar', spec['descripcion'].lower())
        self.assertIn('solo en línea', spec['descripcion'])
        self.assertLess(len(spec['descripcion']), 260)


@tagged('post_install', '-at_install')
class TestLoQueTraeLaCaja(EnLineaCase):
    """3.7: «¿cuántas trae la caja?» se contesta con la ficha (Catálogo › Presentación), no con el conocimiento."""

    def test_buscar_y_ver_producto_traen_la_presentacion_de_la_ficha(self):
        self.sofa.product_variant_id.dcasa_presentacion = 'Caja de 144 (8–19 lbs)'
        datos = self.salida('buscar_productos', {'consulta': 'zzsofa'})
        (producto,) = [p for p in datos['productos'] if p['codigo'] == self.sofa.dcasa_codigo_publico]
        self.assertEqual(producto['presentacion'], 'Caja de 144 (8–19 lbs)')
        ficha = self.salida('ver_producto', {'codigo': self.sofa.dcasa_codigo_publico})
        self.assertIn('Caja de 144 (8–19 lbs)', json.dumps(ficha, ensure_ascii=False))

    def test_con_tallas_cada_una_con_lo_suyo_y_sin_dato_no_se_inventa(self):
        queen, king = self.colchon.product_variant_ids.sorted('id')
        queen.dcasa_presentacion = 'Caja de 40'
        king.dcasa_presentacion = 'Caja de 32'
        herramientas = self.env['brian.herramientas']
        self.assertEqual(sorted(herramientas._j_presentacion(self.colchon)['presentaciones']),
                         ['Caja de 32', 'Caja de 40'])
        self.assertEqual(herramientas._j_presentacion(self.mesa), {}, 'sin presentación en la ficha: nada')
        for nombre in ('juan_buscar_productos', 'juan_ver_producto'):
            spec = herramientas._todas()[nombre]
            self.assertIn('presentacion', spec['descripcion'])
            self.assertLess(len(spec['descripcion']), 260)


@tagged('post_install', '-at_install')
class TestRecordatorioDePagoUnaFuente(EnLineaCase):
    """3.10: los minutos salen de Ajustes de Juan y nada más (en producción había 15 y la decisión del dueño es 75)."""

    def test_todo_lee_los_minutos_de_ajustes(self):
        gerente = self.gerente
        for minutos in (15, 75, 40):
            with self.subTest(minutos=minutos):
                self.ajustes.recordatorio_pago_minutos = minutos
                datos = self.env['brian.herramientas'].with_user(gerente).ejecutar('ver_enlace_de_pago', {})
                self.assertTrue(datos['ok'], datos)
                recordatorio = datos['datos']['recordatorio']
                self.assertEqual(recordatorio['minutos'], minutos)
                self.assertIn(f'a los {minutos} minutos', recordatorio['nota'])
                orden = self.env['sale.order'].create({'partner_id': self.conv.partner_id.id})
                antes = fields.Datetime.now()
                self.conv._recordatorio_pago_programar(orden, '$10.00', 'https://link.yappy.com.pa/stc/prueba')
                programado = self.conv.recordatorio_pago_en
                self.assertTrue(antes + timedelta(minutes=minutos) <= programado
                                <= fields.Datetime.now() + timedelta(minutes=minutos))

    def test_la_ayuda_no_escribe_minutos_sueltos(self):
        campo = self.env['dcasa.juan.ajustes']._fields['recordatorio_pago_activo']
        self.assertNotRegex(campo.help, r'\d', 'dice «a los minutos de abajo»: el número es el del campo')


@tagged('post_install', '-at_install')
class TestAjustesDeJuanSinDCasa(EnLineaCase):
    """3.11: ayudas, valores de fábrica y ejemplos de Ajustes de Juan sin D'CASA ni tienda física."""

    def test_ayudas_y_vista_sin_restos(self):
        campos = self.env['dcasa.juan.ajustes']._fields
        textos = ' '.join(f'{c.string} {c.help or ""}' for c in campos.values())
        for resto in ("D'CASA", 'dcasapty', 'medidas, colores', 'habla solo como la tienda', 'Yappy comercial de la '
                      'tienda', 'cuenta de la tienda', 'horario de la tienda', '+ ITBMS, sin descuentos'):
            self.assertNotIn(resto, textos)
        self.assertIn('del negocio', campos['nombre_publico'].help)
        self.assertIn('la confirma siempre el equipo', campos['cotizar_envios'].help)
        vista = self.env.ref('dcasa_conversaciones.view_dcasa_juan_ajustes_form').arch
        for resto in ('habla como la tienda', 'garantía, di que una vendedora', 'medidas, colores',
                      'Horario laboral (hora de Panamá)'):
            self.assertNotIn(resto, vista)
        self.assertIn('Horario del equipo', vista)
        self.assertIn('si preguntan si tenemos local', vista)

    def test_la_respuesta_publica_de_fabrica_es_de_usted(self):
        self.assertEqual(TEXTO_PUBLICO_COMENTARIOS, '¡Hola! Le escribimos por mensaje directo con los detalles.')
        de_fabrica = self.env['dcasa.juan.ajustes'].default_get(['comentarios_texto_publico'])
        self.assertEqual(de_fabrica['comentarios_texto_publico'], TEXTO_PUBLICO_COMENTARIOS)
