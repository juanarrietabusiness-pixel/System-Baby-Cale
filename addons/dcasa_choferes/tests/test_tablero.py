"""El tablero de entregas (Envíos › Tablero de entregas), «Reprogramar» y «Recibido en bodega» (así en el origen,
2026-12-15). Todo con datos inventados."""
from datetime import date, timedelta
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import BaseCase, HttpCase, new_test_user, tagged

from ..models import tablero as modelo_tablero
from ..models.entrega import EntregaNoDisponible
from ..models.reprogramar import hoy_panama
from ..motor import reglas
from ..motor import tablero as motor
from .common import PIN, ChoferesComun


@tagged('post_install', '-at_install')
class TestMotorDelTablero(BaseCase):

    def test_cada_estado_cae_en_su_columna(self):
        hoy = date(2026, 12, 15)
        manana, ayer = hoy + timedelta(days=1), hoy - timedelta(days=1)
        casos = [
            ((None,), {}, 'por_mandar'),
            (('pendiente',), {}, 'por_mandar'),
            (('pendiente',), {'reprogramada_para': manana}, 'reprogramar'),
            (('pendiente',), {'reprogramada_para': hoy}, 'por_mandar'),
            (('pendiente',), {'reprogramada_para': ayer}, 'por_mandar'),
            (('disponible',), {}, 'sin_tomar'),
            (('disponible',), {'reprogramada_para': manana}, 'sin_tomar'),
            (('tomada',), {}, 'en_camino'),
            (('no_estuvo',), {}, 'reprogramar'),
            (('devuelta',), {}, 'devuelta'),
            (('devuelta',), {'recibida': True}, None),
            (('entregada',), {'cerrada_dia': hoy}, 'entregada_hoy'),
            (('entregada',), {'cerrada_dia': ayer}, None),
            (('cancelada',), {}, None),
        ]
        for (estado,), extra, esperado in casos:
            with self.subTest(estado=estado, **{k: str(v) for k, v in extra.items()}):
                self.assertEqual(motor.etapa(estado, hoy=hoy, **extra), esperado)
        self.assertEqual([clave for clave, _ in motor.ETAPAS],
                         ['por_mandar', 'sin_tomar', 'en_camino', 'reprogramar', 'devuelta', 'entregada_hoy'])

    def test_lo_que_pide_reprogramar(self):
        hoy = date(2026, 12, 15)
        self.assertIsNone(motor.problema_de_reprogramar(hoy, 'no_estara', hoy))
        self.assertIsNone(motor.problema_de_reprogramar(hoy + timedelta(days=3), 'no_contesto', hoy))
        self.assertIn('ya pasó', motor.problema_de_reprogramar(hoy - timedelta(days=1), 'otro_dia', hoy))
        self.assertIn('muy lejos', motor.problema_de_reprogramar(hoy + timedelta(days=400), 'otro_dia', hoy))
        self.assertIn('día', motor.problema_de_reprogramar(None, 'otro_dia', hoy))
        self.assertIn('motivo', motor.problema_de_reprogramar(hoy, 'inventado', hoy))
        self.assertIn('nota', motor.problema_de_reprogramar(hoy, 'otro', hoy, nota=' '))
        self.assertIsNone(motor.problema_de_reprogramar(hoy, 'otro', hoy, nota='Se mudó de casa'))

    def test_textos_de_la_tarjeta(self):
        self.assertEqual(motor.para_txt(date(2026, 12, 18)), 'Para el 18/12/2026')
        self.assertEqual(motor.para_txt(date(2026, 12, 18), '  de 2 a 5\n de la tarde '),
                         'Para el 18/12/2026 · de 2 a 5 de la tarde')
        self.assertEqual(motor.para_txt(None, 'tarde'), '')
        self.assertEqual(motor.tiempo_txt(30), 'hace un momento')
        self.assertEqual(motor.tiempo_txt(25 * 60), 'hace 25 min')
        self.assertEqual(motor.tiempo_txt(130 * 60), 'hace 2 h 10 min')
        self.assertEqual(motor.tiempo_txt(3 * 86400), 'hace 3 días')
        self.assertEqual(motor.tiempo_txt(-50), 'hace un momento')
        self.assertEqual(motor.nombre_de_pila('CLIENTE DE PRUEBA ENVIO'), 'Cliente')
        self.assertEqual(motor.nombre_de_pila('  ana   pérez '), 'Ana')
        self.assertEqual(motor.nombre_de_pila(False), '')

    def test_en_rojo(self):
        self.assertFalse(motor.en_alerta('sin_tomar', 19 * 60, 20))
        self.assertTrue(motor.en_alerta('sin_tomar', 20 * 60, 20))
        self.assertFalse(motor.en_alerta('sin_tomar', 99 * 3600, 0), '0 apaga el aviso: tampoco hay rojo')
        self.assertFalse(motor.en_alerta('en_camino', 99 * 3600, 20))
        self.assertTrue(motor.en_alerta('por_mandar', 0, 20, para_hoy_o_antes=True), 'hoy toca mandarlo')
        self.assertFalse(motor.en_alerta('por_mandar', 99 * 3600, 20))

    def test_el_aviso_al_chofer_no_lleva_nada_del_cliente(self):
        texto = motor.texto_reprogramada_chofer('Luis Inventado', 'ENT-00042', 'Para el 18/12/2026 · tarde')
        self.assertEqual(texto, 'Hola Luis, el pedido ENT-00042 se reprogramó (para el 18/12/2026 · tarde): ya no lo '
                                'lleves por ahora.')

    def test_reprogramar_solo_con_su_tipo(self):
        """Los pasos de reprogramar no se abren para nadie más: la sincronía o un botón cualquiera siguen sin poder
        devolver una entrega tomada a «esperando»."""
        for de in ('pendiente', 'disponible', 'tomada', 'no_estuvo'):
            with self.subTest(de=de):
                self.assertTrue(reglas.puede_pasar(de, 'pendiente', tipo=reglas.TIPO_REPROGRAMA))
        self.assertFalse(reglas.puede_pasar('tomada', 'pendiente'))
        self.assertFalse(reglas.puede_pasar('no_estuvo', 'pendiente', tipo='libera'))
        for de in ('entregada', 'devuelta', 'cancelada'):
            with self.subTest(de=de):
                self.assertFalse(reglas.puede_pasar(de, 'pendiente', tipo=reglas.TIPO_REPROGRAMA))


class TableroComun(ChoferesComun):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.jefe_bodega = new_test_user(cls.env, login='jefe_bodega_tablero', name='Jefatura Bodega',
                                        groups='base.group_user,stock.group_stock_manager')

    def setUp(self):
        super().setUp()
        modelo_tablero._ULTIMA_FOTO.clear()
        self.addCleanup(modelo_tablero._ULTIMA_FOTO.clear)
        self.Tablero = self.env['dcasa.chofer.tablero']
        self.hoy = hoy_panama(self.env)

    def fila(self, salida=None):
        return self.Tablero.search([('picking_id', '=', (salida or self.entrega_envio).id)])

    def foto(self):
        self.assertTrue(self.Tablero._refrescar(), 'la foto no debe fallar')


@tagged('post_install', '-at_install')
class TestTableroDeEntregas(TableroComun):

    def test_por_mandar_trae_lo_pagado_a_domicilio_que_nadie_mando(self):
        self.ajustes.modo_ofrecer = reglas.MODO_ZONA
        sin_pagar, salida_sin_pagar = self.venta(self.cliente_envio, [(self.mesa, 1)], metodo=self.metodo_envio,
                                                 pago=0)
        self.foto()
        fila = self.fila()
        self.assertEqual(fila.etapa, 'por_mandar')
        self.assertFalse(fila.entrega_id, 'todavía no tiene entrega del chofer')
        self.assertEqual(fila.falta, 'Listo para mandar')
        self.assertEqual((fila.pedido, fila.cliente, fila.metodo), (self.pedido_envio.name, 'Cliente',
                                                                     self.metodo_envio.name))
        self.assertFalse(fila.web, 'es de la tienda')
        self.assertEqual(fila.monto, self.pedido_envio.amount_total)
        self.assertEqual(self.fila(self.entrega_flete).etapa, 'por_mandar', 'el envío por la línea de flete también')
        for salida in (self.entrega_retiro, self.entrega_sin, salida_sin_pagar):
            with self.subTest(salida.name):
                self.assertFalse(self.fila(salida), 'retiro, sin método o sin pagar no van con el chofer')

    def test_un_pedido_de_la_web_sale_marcado(self):
        if 'website_id' not in self.env['sale.order']._fields:
            self.skipTest('sin tienda web')
        sitio = self.env['website'].search([], limit=1)
        self.pedido_envio.website_id = sitio
        self.foto()
        self.assertTrue(self.fila().web)
        dominio = [('web', '=', True)]
        self.assertEqual(self.Tablero.search(dominio), self.fila(), 'el filtro «Solo web»')

    def test_las_columnas_siguen_al_libro_al_momento(self):
        """Cada cambio de la entrega mueve su tarjeta en ese mismo momento (el gancho del libro), sin esperar al
        cron."""
        entrega = self.disponible()
        self.assertEqual((self.fila().etapa, self.fila().entrega_id), ('sin_tomar', entrega))
        entrega._tomar(self.luis)
        self.assertEqual((self.fila().etapa, self.fila().chofer, self.fila().chofer_id),
                         ('en_camino', self.luis.name, self.luis))
        entrega._marcar(self.luis, 'entregada')
        self.assertEqual(self.fila().etapa, 'entregada_hoy')
        # Al día siguiente ya no sale en el tablero (sigue en «Entregas de los choferes»).
        entrega.sudo().cerrada_el = entrega.cerrada_el - timedelta(days=1)
        self.foto()
        self.assertFalse(self.fila())

    def test_no_estuvo_va_a_reprogramar(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'no_estuvo', 'No contestaron')
        fila = self.fila()
        self.assertEqual((fila.etapa, fila.falta), ('reprogramar', 'Llama a la clienta y reprograma'))

    def test_sin_tomar_en_rojo_despues_de_los_minutos_del_aviso(self):
        entrega = self.disponible()
        self.assertFalse(self.fila().alerta)
        minutos = self.env['dcasa.chofer.ajustes']._minutos_sin_tomar_vigentes()
        entrega.sudo().disponible_desde = entrega.disponible_desde - timedelta(minutes=minutos + 1)
        self.foto()
        self.Tablero.invalidate_model()
        self.assertTrue(self.fila().alerta)
        self.assertIn('min', self.fila().tiempo_txt)

    def test_las_cuentas_de_cada_columna_salen_de_un_solo_group_by(self):
        self.disponible()
        self.disponible(self.entrega_flete).with_user(self.zona)._asignar(self.mario)
        grupos = dict(self.Tablero.with_user(self.zona)._read_group([], ['etapa'], ['__count']))
        self.assertEqual(grupos.get('sin_tomar'), 1)
        self.assertEqual(grupos.get('en_camino'), 1)

    def test_un_fallo_del_tablero_nunca_frena_la_entrega(self):
        entrega = self.disponible()
        with patch.object(type(self.Tablero), '_refrescar_entregas', side_effect=RuntimeError('tablero roto')), \
                self.assertLogs('odoo.addons.dcasa_choferes.models.tablero_ganchos', level='WARNING'):
            entrega._tomar(self.luis)
        self.assertEqual(entrega.estado, 'tomada')
        with patch.object(type(self.Tablero), '_valores_sin_entrega', side_effect=RuntimeError('roto')), \
                self.assertLogs('odoo.addons.dcasa_choferes.models.tablero', level='ERROR'):
            self.assertFalse(self.Tablero._refrescar())

    def test_mandar_desde_la_tarjeta(self):
        self.ajustes.modo_ofrecer = reglas.MODO_ZONA
        self.foto()
        accion = self.fila().with_user(self.zona).action_mandar()
        self.assertEqual(accion['params']['next']['tag'], 'soft_reload')
        entrega = self.entrega_de(self.entrega_envio)
        self.assertEqual(entrega.estado, 'disponible', 'con dos choferes con PIN queda ofrecida a los dos')
        self.assertEqual(self.fila().etapa, 'sin_tomar')
        self.assertEqual(len(accion['params']['links']), 2, 'un enlace de WhatsApp por chofer')
        with self.assertRaises(AccessError):
            self.fila(self.entrega_flete).with_user(self.jefe_bodega).action_mandar()

    def test_tocar_la_tarjeta_abre_la_entrega_o_la_venta(self):
        self.ajustes.modo_ofrecer = reglas.MODO_ZONA
        self.foto()
        accion = self.fila().with_user(self.ger).action_abrir()
        self.assertEqual((accion['res_model'], accion['res_id']), ('sale.order', self.pedido_envio.id))
        for usuario in (self.zona, self.jefe_bodega):
            # Quien no puede abrir esa venta abre la salida de bodega.
            accion = self.fila().with_user(usuario).action_abrir()
            esperado = self.pedido_envio if accion['res_model'] == 'sale.order' else self.entrega_envio
            self.assertEqual(accion['res_id'], esperado.id)
        self.fila().with_user(self.zona).action_mandar()
        accion = self.fila().with_user(self.zona).action_abrir()
        self.assertEqual((accion['res_model'], accion['res_id']),
                         ('dcasa.chofer.entrega', self.entrega_de(self.entrega_envio).id))


@tagged('post_install', '-at_install')
class TestReprogramar(TableroComun):

    def reprogramar(self, entrega, dias=2, motivo='no_estara', franja='de 2 a 5 de la tarde', nota='', usuario=None):
        return entrega.with_user(usuario or self.zona)._reprogramar(
            self.hoy + timedelta(days=dias), motivo, franja, nota)

    def test_reprogramar_lo_que_lleva_un_chofer_lo_suelta_sin_ofrecerlo(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        chofer = self.reprogramar(entrega)
        self.assertEqual(chofer, self.luis)
        self.assertEqual(entrega.estado, 'pendiente')
        self.assertFalse(entrega.chofer_id, 'el chofer deja de verla (dirección y teléfono)')
        self.assertFalse(entrega.tomada_el)
        self.assertEqual(entrega.reprogramada_para, self.hoy + timedelta(days=2))
        self.assertEqual(entrega.reprogramada_motivo, 'no_estara')
        evento = entrega.evento_ids[-1]
        self.assertEqual((evento.tipo, evento.de_estado, evento.a_estado, evento.origen, evento.usuario_id),
                         ('reprograma', 'tomada', 'pendiente', 'zona', self.zona))
        self.assertIn('La clienta no estará en casa', evento.nota)
        self.assertIn('Luis Inventado', evento.nota)
        fila = self.fila()
        self.assertEqual(fila.etapa, 'reprogramar')
        self.assertEqual(fila.para_txt, motor.para_txt(entrega.reprogramada_para, 'de 2 a 5 de la tarde'))
        # No se le ofrece a nadie (ni push ni lista): sigue esperando aunque esté listo y el modo sea «todos».
        self.sincronizar()
        self.assertEqual(entrega.estado, 'pendiente')
        # La venta lo dice.
        self.assertIn('se reprogramó', self.pedido_envio.message_ids[0].body)

    def test_ese_dia_vuelve_a_por_mandar_y_se_manda(self):
        self.ajustes.modo_ofrecer = reglas.MODO_ZONA
        self.foto()
        self.fila().with_user(self.zona).action_mandar()
        entrega = self.entrega_de(self.entrega_envio)
        self.reprogramar(entrega, dias=1)
        self.assertEqual(self.fila().etapa, 'reprogramar')
        self.assertFalse(entrega.mandada_el, 'lo que se mande de nuevo queda marcado otra vez')
        # Llega el día (se simula moviendo el día acordado a hoy).
        entrega.sudo().reprogramada_para = self.hoy
        self.foto()
        self.Tablero.invalidate_model()
        fila = self.fila()
        self.assertEqual((fila.etapa, fila.falta), ('por_mandar', 'Hoy toca: mándalo al chofer'))
        self.assertTrue(fila.alerta)
        self.sincronizar()
        self.assertEqual(entrega.estado, 'pendiente', 'en «solo lo que manda quien reparte» no se ofrece solo')
        fila.with_user(self.zona).action_mandar()
        self.assertEqual(entrega.estado, 'disponible')
        self.assertTrue(entrega.mandada_el)
        self.assertEqual(self.fila().etapa, 'sin_tomar')
        self.assertEqual(self.fila().para_txt, motor.para_txt(self.hoy, 'de 2 a 5 de la tarde'),
                         'el día acordado se sigue viendo')

    def test_en_modo_todos_se_ofrece_solo_el_dia_acordado(self):
        entrega = self.disponible()
        self.reprogramar(entrega, dias=1)
        self.sincronizar()
        self.assertEqual(entrega.estado, 'pendiente')
        entrega.sudo().reprogramada_para = self.hoy
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible')

    def test_desde_no_estuvo_cuenta_otro_intento(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'no_estuvo', 'No abrieron')
        self.reprogramar(entrega, motivo='no_contesto', franja='')
        self.assertEqual((entrega.estado, entrega.intento, entrega.cerrada_el), ('pendiente', 2, False))
        self.assertEqual(self.libro(entrega)[-1], ('reprograma', 'no_estuvo', 'pendiente', 'zona'))

    def test_otra_vez_cambia_el_dia(self):
        entrega = self.disponible()
        self.reprogramar(entrega, dias=1)
        self.reprogramar(entrega, dias=3, motivo='otro_dia', usuario=self.ger)
        self.assertEqual(entrega.reprogramada_para, self.hoy + timedelta(days=3))
        self.assertEqual(self.libro(entrega)[-1], ('reprograma', 'pendiente', 'pendiente', 'gerencia'))
        self.assertEqual(len([e for e in self.libro(entrega) if e[0] == 'reprograma']), 2)

    def test_lo_que_no_se_puede(self):
        entrega = self.disponible()
        with self.assertRaisesRegex(UserError, 'ya pasó'):
            self.reprogramar(entrega, dias=-1)
        with self.assertRaisesRegex(UserError, 'nota'):
            self.reprogramar(entrega, motivo='otro')
        for usuario in (self.vend, self.bodeguero, self.jefe_bodega):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                self.reprogramar(entrega, usuario=usuario)
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'entregada')
        with self.assertRaisesRegex(UserError, 'ya cerró'):
            self.reprogramar(entrega)
        self.assertEqual(entrega.estado, 'entregada')

    def test_lo_que_ya_salio_de_bodega_no_se_cancela_solo(self):
        """Bodega valida la salida al dársela al chofer: si después se reprograma (o se vuelve a ofrecer tras un «no
        estuvo»), la sincronía ya no la cierra como «Bodega la despachó sin chofer»."""
        entrega = self.disponible()
        entrega._tomar(self.luis)
        salida = self.entrega_envio
        for movimiento in salida.move_ids:
            movimiento.quantity = movimiento.product_uom_qty
        salida.button_validate()
        self.assertEqual(salida.state, 'done')
        self.reprogramar(entrega, dias=1)
        self.sincronizar()
        self.assertEqual(entrega.estado, 'pendiente')
        # (En modo «Todos…», con «Listo en bodega» la sincronía la ofrecería sola el día acordado; aquí se prueba
        # «Mandar al chofer», el de fábrica.)
        self.ajustes.modo_ofrecer = reglas.MODO_ZONA
        entrega.sudo().reprogramada_para = self.hoy
        self.sincronizar()
        self.foto()
        self.assertEqual(self.fila().etapa, 'por_mandar')
        resultado = entrega.with_user(self.zona)._mandar_entrega()
        self.assertEqual(entrega.estado, 'disponible')
        self.assertIn(entrega.name, resultado['mensaje'])
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible', 'sigue ofrecida aunque la salida ya esté hecha')
        # Lo mismo con «Volver a ofrecer» tras un «no estuvo».
        entrega._tomar(self.mario)
        entrega._marcar(self.mario, 'no_estuvo', 'No había nadie')
        entrega.with_user(self.ger)._reofrecer()
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible')

    def test_bodega_despacha_sin_chofer_lo_reprogramado_se_cierra_como_antes(self):
        self.ajustes.listo_en_bodega = False     # como era antes del 19 dic 2026 (test_logistica.py: lo de ahora)
        entrega = self.disponible()
        self.reprogramar(entrega, dias=1)
        salida = self.entrega_envio
        for movimiento in salida.move_ids:
            movimiento.quantity = movimiento.product_uom_qty
        salida.button_validate()
        self.sincronizar()
        self.assertEqual(entrega.estado, 'cancelada')
        self.foto()
        self.assertFalse(self.fila())

    def test_reprogramar_un_pedido_que_nadie_ha_mandado(self):
        self.ajustes.modo_ofrecer = reglas.MODO_ZONA
        self.foto()
        accion = self.fila().with_user(self.zona).action_reprogramar()
        self.assertEqual(accion['res_model'], 'dcasa.chofer.reprogramar')
        asistente = self.env['dcasa.chofer.reprogramar'].with_user(self.zona).with_context(accion['context']).create(
            {'fecha': self.hoy + timedelta(days=2), 'motivo': 'otro_dia', 'franja': 'en la mañana'})
        resultado = asistente.action_reprogramar()
        self.assertIn('Para el', resultado['params']['message'])
        entrega = self.entrega_de(self.entrega_envio)
        self.assertEqual((entrega.estado, entrega.reprogramada_motivo), ('pendiente', 'otro_dia'))
        self.assertEqual(self.libro(entrega), [('reprograma', False, 'pendiente', 'zona')])
        self.assertEqual(self.fila().etapa, 'reprogramar')

    def test_el_asistente_avisa_al_chofer_que_lo_llevaba(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        accion = entrega.with_user(self.zona).action_reprogramar()
        asistente = self.env['dcasa.chofer.reprogramar'].with_user(self.zona).with_context(accion['context']).create(
            {'fecha': self.hoy + timedelta(days=1), 'motivo': 'no_estara'})
        self.assertEqual(asistente.chofer_id, self.luis)
        resultado = asistente.action_reprogramar()
        enlace = resultado['params']['links'][0]['url']
        self.assertIn('api.whatsapp.com', enlace)
        for prohibido in ('CLIENTE', 'Calle', '6000-0001', self.pedido_envio.name):
            self.assertNotIn(prohibido, enlace)
        self.assertIn('ya no lo ve', resultado['params']['message'])


@tagged('post_install', '-at_install')
class TestRecibidoEnBodega(TableroComun):

    def devuelta(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'devuelta', 'La clienta no lo quiso')
        return entrega

    def test_recibido_vacia_la_columna_y_queda_en_el_libro_sin_mover_nada(self):
        entrega = self.devuelta()
        self.assertEqual((self.fila().etapa, self.fila().falta), ('devuelta', 'Bodega: confirma que lo recibiste'))
        movimientos = self.env['stock.move'].search_count([])
        asientos = self.env['account.move'].search_count([])
        pagos = self.env['account.payment'].search_count([])
        cantidades = {q.id: q.quantity for q in self.env['stock.quant'].search([])}
        self.fila().with_user(self.jefe_bodega).action_recibido_en_bodega()
        self.assertEqual((entrega.estado, entrega.recibida_por_id), ('devuelta', self.jefe_bodega))
        self.assertTrue(entrega.recibida_en_bodega_el)
        evento = entrega.evento_ids[-1]
        self.assertEqual((evento.tipo, evento.de_estado, evento.a_estado, evento.origen, evento.usuario_id),
                         ('recibe_bodega', 'devuelta', 'devuelta', 'bodega', self.jefe_bodega))
        self.assertIn('No se movió inventario ni dinero', evento.nota)
        self.assertFalse(self.fila(), 'la columna se vacía')
        self.assertEqual(self.env['stock.move'].search_count([]), movimientos)
        self.assertEqual(self.env['account.move'].search_count([]), asientos)
        self.assertEqual(self.env['account.payment'].search_count([]), pagos)
        self.assertEqual({q.id: q.quantity for q in self.env['stock.quant'].search([])}, cantidades)
        with self.assertRaises(EntregaNoDisponible):
            entrega.with_user(self.ger)._recibir_en_bodega()
        self.assertEqual(len([e for e in self.libro(entrega) if e[0] == 'recibe_bodega']), 1, 'dos toques, una fila')

    def test_quien_puede_recibir(self):
        entrega = self.devuelta()
        for usuario in (self.zona, self.vend, self.bodeguero, self.sin_rol):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                entrega.with_user(usuario)._recibir_en_bodega()
        entrega.with_user(self.ger).action_recibido_en_bodega()
        self.assertEqual(entrega.evento_ids[-1].origen, 'gerencia')

    def test_solo_lo_devuelto(self):
        entrega = self.disponible()
        with self.assertRaisesRegex(UserError, 'se devolvió'):
            entrega.with_user(self.ger)._recibir_en_bodega()


@tagged('post_install', '-at_install')
class TestPermisosDelTablero(TableroComun):

    def menus_de(self, usuario):
        menus = self.env['ir.ui.menu'].with_user(usuario).load_menus(False)
        return {m['xmlid'] for m in menus.values() if isinstance(m, dict) and m.get('xmlid')}

    def test_quien_ve_el_tablero(self):
        menu = 'dcasa_choferes.menu_envios_tablero_entregas'
        self.foto()
        for usuario in (self.ger, self.zona, self.jefe_bodega):
            with self.subTest(usuario.login):
                self.assertIn(menu, self.menus_de(usuario))
                self.assertTrue(self.Tablero.with_user(usuario).search_count([]))
                vista = self.Tablero.with_user(usuario).get_view(view_type='kanban')['arch']
                self.assertIn('dcasa_tablero_entregas', vista)
        for usuario in (self.vend, self.bodeguero, self.sin_rol, self.vend_solo_suyo):
            with self.subTest(usuario.login):
                self.assertNotIn(menu, self.menus_de(usuario))
                with self.assertRaises(AccessError):
                    self.Tablero.with_user(usuario).search([])
        with self.assertRaises(AccessError):
            self.Tablero.with_user(self.portal).search([])

    def test_los_botones_de_la_tarjeta_por_quien_mira(self):
        de_zona = self.Tablero.with_user(self.zona).get_view(view_type='kanban')['arch']
        self.assertIn('action_mandar', de_zona)
        self.assertIn('action_reprogramar', de_zona)
        self.assertNotIn('action_recibido_en_bodega', de_zona)
        de_bodega = self.Tablero.with_user(self.jefe_bodega).get_view(view_type='kanban')['arch']
        self.assertNotIn('action_mandar', de_bodega)
        self.assertNotIn('action_reprogramar', de_bodega)
        self.assertIn('action_recibido_en_bodega', de_bodega)

    def test_nadie_escribe_el_tablero_ni_el_estado_por_rpc(self):
        self.foto()
        fila = self.fila()
        for usuario in (self.ger, self.zona, self.jefe_bodega):
            with self.subTest(usuario.login):
                with self.assertRaises(AccessError):
                    fila.with_user(usuario).write({'etapa': 'entregada_hoy'})
                with self.assertRaises(AccessError):
                    fila.with_user(usuario).unlink()
                with self.assertRaises(AccessError):
                    self.Tablero.with_user(usuario).create({'picking_id': self.entrega_sin.id, 'etapa': 'en_camino'})
        entrega = self.disponible()
        with self.assertRaises(AccessError):
            entrega.with_user(self.zona).write({'reprogramada_para': self.hoy, 'estado': 'pendiente'})

    def test_abrir_el_menu_pone_al_dia_y_abre_el_kanban(self):
        self.ajustes.modo_ofrecer = reglas.MODO_ZONA
        accion = self.Tablero.with_user(self.zona)._accion_tablero()
        self.assertEqual((accion['res_model'], accion['view_mode']), ('dcasa.chofer.tablero', 'kanban'))
        self.assertEqual(self.fila().etapa, 'por_mandar')
        with self.assertRaises(AccessError):
            self.Tablero.with_user(self.bodeguero)._accion_tablero()


@tagged('post_install', '-at_install')
class TestElChoferNoVeElTablero(TableroComun, HttpCase):

    def test_con_la_sesion_del_chofer_no_se_llega_al_tablero(self):
        self.foto()
        self.opener.cookies.clear()
        token = self.csrf_de(self.url_open('/choferes').text)
        self.url_open('/choferes/entrar', data={'csrf_token': token, 'celular': self.luis.celular, 'pin': PIN},
                      allow_redirects=False)
        carga = {'jsonrpc': '2.0', 'method': 'call', 'params': {
            'model': 'dcasa.chofer.tablero', 'method': 'web_search_read', 'args': [[]],
            'kwargs': {'specification': {'pedido': {}, 'cliente': {}, 'monto': {}}}}}
        respuesta = self.url_open('/web/dataset/call_kw/dcasa.chofer.tablero/web_search_read', json=carga,
                                  allow_redirects=False)
        datos = respuesta.json()
        self.assertIn('error', datos)
        self.assertNotIn(self.pedido_envio.name, respuesta.text)
        respuesta = self.url_open('/odoo/action-dcasa_choferes.accion_tablero_entregas', allow_redirects=False)
        self.assertNotEqual(respuesta.status_code, 200)


@tagged('post_install', '-at_install')
class TestGuiaDelTablero(TableroComun):

    def test_la_guia_lleva_al_tablero_en_palabras_sencillas(self):
        from odoo.addons.dcasa_guia.models import guia as G
        tarea = next(t for t in G.cargar_catalogo()['tareas'] if t['id'] == 'choferes-tablero-entregas')
        self.assertEqual(tarea['titulo'], 'Ver en un solo lugar cómo van las entregas')
        self.assertEqual(tarea['destino'], {'menu': 'dcasa_choferes.menu_envios_tablero_entregas'})
        texto = ' '.join((tarea['titulo'], tarea['logras'], tarea['nota']))
        self.assertNotIn('$', texto)
        self.assertNotRegex(texto, r'\d', 'sin cifras ni fechas inventadas')
        self.assertIn('No mueve inventario ni dinero', tarea['nota'])
        if 'dcasa.guia' not in self.env:
            self.skipTest('dcasa_guia no está instalado en esta base')
        Guia = self.env['dcasa.guia']
        for usuario in (self.ger, self.zona, self.jefe_bodega):
            with self.subTest(usuario.login):
                self.assertIn('choferes-tablero-entregas',
                              {t['id'] for t in Guia.with_user(usuario).buscar('tablero de entregas')})
        for usuario in (self.vend, self.bodeguero):
            with self.subTest(usuario.login):
                self.assertNotIn('choferes-tablero-entregas',
                                 {t['id'] for t in Guia.with_user(usuario).buscar('tablero de entregas')})
