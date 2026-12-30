"""La casa en el mapa antes de pagar (el dueño, 2026-12-30): el enlace del mapa va antes que el de pago, lo exige el
servidor. Sin su casa no se cobra: si no puede marcarla, la ayuda una persona."""
import json
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_conversaciones.tests.test_envios_juan import EnviosJuanCase
from odoo.tests import tagged

from .common import CERCA

ENLACE = 'https://link.yappy.com.pa/stc/PruebaInventada123'


@tagged('post_install', '-at_install')
class TestLaCasaAntesDePagar(EnviosJuanCase):

    def setUp(self):
        super().setUp()
        self.ajustes.write({'enlace_pago_yappy': ENLACE, 'ubicacion_antes_de_pagar': True})
        if 'enlace_linea_asistente' in self.ajustes._fields:
            self.ajustes.enlace_linea_asistente = False
        self.ficha = self.conv.partner_id
        self.villa = self.env['dcasa.envio.lugar'].search([('name', '=', 'Villa Prueba II')], limit=1)

    def pedido(self, lugar=None):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.sumar(lugar or self.villa)
        self.confirma()
        return self.env['sale.order'].search([('dcasa_conversacion_id', '=', self.conv.id)], order='id desc', limit=1) \
            if 'dcasa_conversacion_id' in self.env['sale.order']._fields else \
            self.env['brian.herramientas'].sudo()._j_cotizaciones_de_la_conversacion(self.conv.sudo())[:1]

    def pagar(self, herramienta='enlace_de_pago', **argumentos):
        return self.salida(herramienta, argumentos)

    def marca(self, punto=CERCA, origen='whatsapp'):
        self.ficha._dcasa_poner_ubicacion(*punto, origen, confirmada=True)

    def test_viene_encendido_y_esta_en_ajustes(self):
        campo = self.ajustes._fields['ubicacion_antes_de_pagar']
        self.assertTrue(campo.default(self.ajustes) if callable(campo.default) else campo.default)
        arch = self.env['dcasa.juan.ajustes'].get_view(view_type='form')['arch']
        self.assertIn('ubicacion_antes_de_pagar', arch)

    def test_confirmado_el_pedido_primero_va_el_mapa_y_nada_con_que_pagar(self):
        orden = self.pedido()
        for herramienta in ('enlace_de_pago', 'enlace_de_pago'):     # dos veces en el mismo turno: lo mismo
            datos = self.pagar(herramienta)
            self.assertEqual(datos['estado'], 'falta_ubicacion')
            self.assertIn('/u/', datos['frase_para_el_cliente'])
            self.assertIn('Antes del pago', datos['frase_para_el_cliente'])
            self.assertNotIn('enlace', datos, 'el Worker toma «enlace» como el de pago')
            self.assertNotIn(ENLACE, json.dumps(datos))
        self.assertEqual(orden.dcasa_ubic_pago_veces, 1)

    def test_al_compartirla_se_cobra_sin_confirmar_otra_vez(self):
        orden = self.pedido()
        self.assertEqual(self.pagar()['estado'], 'falta_ubicacion')
        self.confirma('(ubicación)')
        self.marca()
        datos = self.pagar()
        self.assertEqual((datos['estado'], datos['enlace']), ('listo', ENLACE))
        self.assertFalse(orden.dcasa_ubic_pago_ayuda)

    def test_si_solo_cambia_el_nombre_del_lugar_no_se_confirma_otra_vez(self):
        orden = self.pedido()
        self.pagar()
        self.confirma('(ubicación)')
        self.marca()
        envio = orden.order_line.filtered('is_delivery')[:1]
        envio.name = 'Envío a domicilio: PH de al lado'
        self.assertEqual(self.pagar()['estado'], 'listo')

    def test_si_cambia_el_total_si_se_confirma(self):
        orden = self.pedido()
        self.pagar()
        self.confirma('(ubicación)')
        self.marca()
        envio = orden.order_line.filtered('is_delivery')[:1]
        envio.price_unit += 3
        self.assertEqual(self.pagar()['estado'], 'falta_confirmar')

    def test_si_no_puede_la_ayuda_una_persona_y_no_se_le_cobra(self):
        orden = self.pedido()
        # La primera vez no se salta aunque el modelo lo pida.
        self.assertEqual(self.pagar(sin_ubicacion=True)['estado'], 'falta_ubicacion')
        self.confirma('no sé cómo se hace')
        for _vez in range(2):
            datos = self.pagar(sin_ubicacion=True)
            self.assertEqual(datos['estado'], 'ayuda_con_la_ubicacion')
            self.assertIn('pasar_a_vendedora', datos['instruccion'])
            self.assertNotIn(ENLACE, json.dumps(datos))
        self.assertTrue(orden.dcasa_ubic_pago_ayuda)
        avisos = self.conv.mensaje_ids.filtered(lambda m: 'Ayúdenle a poner el punto' in (m.texto or ''))
        self.assertEqual(len(avisos), 1)
        # El equipo le pone el punto: ahora sí.
        self.marca(origen='enlace')
        self.assertEqual(self.pagar()['estado'], 'listo')

    def test_nunca_se_cobra_por_insistir(self):
        self.pedido()
        estados = []
        for _vez in range(5):
            datos = self.pagar()
            estados.append(datos['estado'])
            self.assertNotIn(ENLACE, json.dumps(datos))
            self.confirma('¿y el pago?')
        self.assertEqual(estados, ['falta_ubicacion'] * 3 + ['ayuda_con_la_ubicacion'] * 2)

    def test_la_cuenta_para_transferir_tampoco_sale_antes(self):
        self.ajustes.datos_transferencia = 'Banco de Prueba\nCuenta 0000-1111'
        self.assertNotIn('0000-1111', json.dumps(self.pagar('datos_de_transferencia')), 'sin pedido')
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.assertNotIn('0000-1111', json.dumps(self.pagar('datos_de_transferencia')), 'sin envío')
        self.sumar(self.villa)
        self.confirma()
        datos = self.pagar('datos_de_transferencia')
        self.assertEqual(datos['estado'], 'falta_ubicacion')
        self.assertNotIn('0000-1111', json.dumps(datos))
        self.marca()
        self.assertIn('0000-1111', json.dumps(self.pagar('datos_de_transferencia')))

    def test_el_ultimo_aviso_no_lleva_el_enlace_sin_su_casa(self):
        orden = self.pedido()
        escrito = []
        with patch.object(type(orden), '_dcasa_aviso_de_cierre_motivo', return_value=('', '')), \
                patch.object(type(orden), '_dcasa_quizas_pagada', return_value=False), \
                patch.object(type(self.conv), '_dcasa_escribir_como_asistente',
                             side_effect=lambda texto, *a, **k: escrito.append(texto)):
            self.assertTrue(orden._dcasa_intentar_aviso_de_cierre(fields.Datetime.now(), self.ajustes))
            self.assertNotIn('http', escrito[0])
            self.assertIn('marcar su casa en el mapa', escrito[0])
            self.assertEqual(orden.dcasa_aviso_cierre, 'enviado')
            self.marca()
            orden._dcasa_intentar_aviso_de_cierre(fields.Datetime.now(), self.ajustes)
            self.assertIn(ENLACE, escrito[1])

    def test_marcada_para_este_pedido_sirve_dias_despues(self):
        orden = self.pedido()
        self.marca()
        self.env.cr.execute("UPDATE sale_order SET create_date = create_date - interval '4 days' WHERE id = %s",
                            [orden.id])
        orden.invalidate_recordset(['create_date'])
        self.ficha.sudo().dcasa_ubic_fecha = fields.Datetime.subtract(fields.Datetime.now(), days=3)
        self.assertEqual(self.pagar()['estado'], 'listo')

    def test_por_la_agencia_no_se_pide(self):
        self.ajustes.write({'envio_agencia_nombre': 'Ferguson', 'envio_agencia_monto': 2.5})
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.salida('envio_por_agencia', {'destino': 'Chitré'})
        datos = self.pedir_pago()
        self.assertEqual(datos['estado'], 'listo')

    def test_si_ya_la_dio_en_este_chat_no_se_pide(self):
        self.marca()
        self.pedido()
        self.assertEqual(self.pagar()['estado'], 'listo')

    def test_la_de_otra_compra_se_confirma(self):
        self.marca()
        self.ficha.sudo().dcasa_ubic_fecha = '2026-01-01 10:00:00'
        self.pedido()
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'confirmar_ubicacion')
        self.assertNotIn(ENLACE, json.dumps(datos))
        self.confirma('sí, ahí mismo')
        self.assertEqual(self.salida('cotizar_envio', {'confirmada': True})['estado'], 'precio')
        self.assertEqual(self.pagar()['estado'], 'listo')

    def test_apagado_cobra_como_antes(self):
        self.ajustes.ubicacion_antes_de_pagar = False
        self.pedido()
        self.assertEqual(self.pagar()['estado'], 'listo')

    # -- la página del enlace (/u/…) -------------------------------------

    def marca_en_la_pagina(self, punto=CERCA):
        enlace = self.env['dcasa.ubicacion.enlace'].search([('conversacion_id', '=', self.conv.id)],
                                                          order='id desc', limit=1)
        enlace._confirmar(*punto, 'pin', referencia='Casa 24')
        return self.conv.mensaje_ids.filtered(lambda m: m.autor == 'bot').sorted('id')[-1].texto

    def test_al_marcarla_en_la_pagina_le_sale_el_pago(self):
        orden = self.pedido()
        self.pagar()
        texto = self.marca_en_la_pagina()
        self.assertIn('Ya tenemos su casa', texto)
        self.assertIn('Casa 24', texto)
        self.assertIn(ENLACE, texto)
        self.assertIn(orden.name, texto)
        self.assertNotIn('¿Se lo sumamos', texto)

    def test_si_en_la_pagina_cambia_el_envio_pregunta_con_el_total_nuevo(self):
        self.env['dcasa.envio.promocion'].search([]).active = False    # sin envío gratis: cada lugar, su precio
        orden = self.pedido(self.costa)       # cotizó otro lugar, más caro que donde vive
        antes = orden.amount_total
        self.pagar()
        texto = self.marca_en_la_pagina()
        self.assertNotEqual(orden.amount_total, antes)
        self.assertNotIn(ENLACE, texto)
        self.assertIn('¿Está bien para pasarle el pago?', texto)
        self.confirma('sí')
        datos = self.pagar()
        self.assertEqual((datos['estado'], datos['total']), ('listo', round(orden.amount_total, 2)))

    def test_si_el_cobro_falla_el_punto_queda(self):
        self.pedido()
        self.pagar()
        with patch.object(type(self.env['brian.herramientas']), '_j_dar_cobro', side_effect=ValueError('x')), \
                self.assertLogs('odoo.addons.dcasa_ubicacion.models.antes_de_pagar', 'ERROR'):
            texto = self.marca_en_la_pagina()
        self.assertIn('Recibimos su ubicación', texto)
        self.assertTrue(self.ficha._dcasa_ubic_confiable())
        self.assertLessEqual(self.ficha.dcasa_ubic_fecha, fields.Datetime.now())
