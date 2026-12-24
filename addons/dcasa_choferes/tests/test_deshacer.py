"""Deshacer un «Entregado» marcado por error (así en el origen, 20 dic 2026): a qué vuelve, la nota obligatoria,
quién puede, el libro que no se reescribe, lo que se pone al día (tablero y escalera de la venta), la
ventana de 7 días y lo que lo impide. Todo con datos inventados."""
from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import BaseCase, tagged

from ..motor import reglas
from ..motor import tablero as motor
from ..motor import trazabilidad as traza
from .test_tablero_mover import MoverComun

MOTIVO = 'El chofer lo marcó por error: sigue en el camión'


@tagged('post_install', '-at_install')
class TestReglasDeDeshacer(BaseCase):

    def test_solo_tres_columnas_con_su_tipo(self):
        for destino, estado in motor.DESHACER.items():
            with self.subTest(destino=destino):
                self.assertTrue(reglas.puede_pasar('entregada', estado, tipo=reglas.TIPO_DESHACE))
                self.assertFalse(reglas.puede_pasar('entregada', estado), 'sin el tipo «deshace», no')
        for estado in ('pendiente', 'devuelta', 'cancelada'):
            self.assertFalse(reglas.puede_pasar('entregada', estado, tipo=reglas.TIPO_DESHACE))
        self.assertFalse(reglas.puede_pasar('no_estuvo', 'tomada', tipo=reglas.TIPO_DESHACE))

    def test_lo_que_lo_impide(self):
        ahora = datetime(2026, 12, 20, 15, 0)
        base = {'cerrada_el': ahora - timedelta(hours=2), 'ahora': ahora, 'es_admin': False, 'tiene_chofer': True}
        self.assertIsNone(motor.problema_de_deshacer('entregada', 'en_camino', nota=MOTIVO, **base))
        self.assertIsNone(motor.problema_de_deshacer('entregada', 'en_camino', **base), 'sin nota todavía: no mira')
        self.assertEqual(motor.problema_de_deshacer('tomada', 'en_camino', **base), motor.NO_DESHACER_NO_ENTREGADA)
        self.assertEqual(motor.problema_de_deshacer('entregada', 'devuelta', **base), motor.NO_DESHACER_DESTINO)
        self.assertEqual(motor.problema_de_deshacer('entregada', 'en_camino', **{**base, 'tiene_chofer': False}),
                         motor.NO_DESHACER_SIN_CHOFER)
        self.assertIsNone(motor.problema_de_deshacer('entregada', 'sin_tomar', **{**base, 'tiene_chofer': False}))
        self.assertEqual(motor.problema_de_deshacer('entregada', 'reprogramar', nota=' a ', **base),
                         motor.NO_DESHACER_NOTA)
        viejo = {**base, 'cerrada_el': ahora - timedelta(days=7, minutes=1)}
        self.assertIn('administrador', motor.problema_de_deshacer('entregada', 'sin_tomar', **viejo))
        self.assertIsNone(motor.problema_de_deshacer('entregada', 'sin_tomar', **{**viejo, 'es_admin': True}))
        justo = {**base, 'cerrada_el': ahora - timedelta(days=7)}
        self.assertIsNone(motor.problema_de_deshacer('entregada', 'sin_tomar', **justo), 'a los 7 días justos, sí')
        self.assertEqual(motor.problema_de_deshacer('entregada', 'sin_tomar', pagado='Ya se pagó', **base),
                         'Ya se pagó')
        self.assertEqual(motor.problema_de_deshacer('entregada', 'sin_tomar', pagado='Ya se pagó',
                                                    **{**base, 'es_admin': True}), 'Ya se pagó',
                         'ni un administrador deshace lo que ya se le pagó al chofer')


class DeshacerComun(MoverComun):

    def entregada(self):
        """Mandada, la toma Luis, sale («Ya voy en camino») y la marca «Entregado» (hoy)."""
        entrega = self.mandada()
        entrega._tomar(self.luis)
        entrega._salir(self.luis)
        entrega._marcar(self.luis, 'entregada')
        self.assertEqual(entrega.estado, 'entregada')
        self.foto()
        self.assertEqual(self.fila().etapa, 'entregada_hoy')
        return entrega

    def deshacer_en_el_tablero(self, destino, nota=MOTIVO, usuario=None):
        ventana = self.ventana(destino, usuario=usuario)
        self.assertEqual(ventana.pide, motor.PIDE_NOTA)
        self.assertTrue(ventana.deshace)
        ventana.nota = nota
        return ventana.action_mover()

    def ventana_de_la_ficha(self, entrega, usuario=None, **valores):
        accion = entrega.with_user(usuario or self.ger).action_deshacer_entregado()
        self.assertEqual(accion['res_model'], 'dcasa.chofer.mover')
        contexto = {clave[len('default_'):]: valor for clave, valor in accion['context'].items()}
        return self.env['dcasa.chofer.mover'].with_user(usuario or self.ger).create({**contexto, **valores})

    def envejecer(self, entrega, dias):
        cuando = fields.Datetime.now() - timedelta(days=dias)
        self.env.cr.execute('UPDATE dcasa_chofer_entrega SET cerrada_el = %s WHERE id = %s', [cuando, entrega.id])
        entrega.invalidate_recordset()


@tagged('post_install', '-at_install')
class TestDeshacerEntregado(DeshacerComun):

    def test_la_ventana_avisa_que_le_quita_el_viaje_y_el_pago_al_chofer(self):
        """El dueño, 23 dic 2026: al mover una entrega ya entregada, se avisa a quién se le quita el viaje (y su pago)
        y queda escrito quién lo hizo."""
        entrega = self.entregada()
        ventana = self.ventana('sin_tomar')
        # Sin los envíos por pagar encendidos no se habla de ningún pago.
        self.assertEqual(ventana.aviso_quita,
                         'Esto le quita el viaje a Luis Inventado. Queda escrito que lo hiciste tú.')
        self.assertEqual(self.ventana('reprogramar').aviso_quita, ventana.aviso_quita)
        # A «En camino» sigue con el mismo chofer: no pierde el viaje, no se avisa.
        self.assertFalse(self.ventana('en_camino').aviso_quita)
        self.assertFalse(self.ventana_de_la_ficha(entrega, deshacer_a='en_camino').aviso_quita)
        cuenta = self.env['account.account'].create({
            'code': 'ZZ2198', 'name': 'Envíos por pagar (prueba)', 'account_type': 'liability_current'})
        self.env.company.sudo().dcasa_envio_cuenta_pasivo_id = cuenta
        ventana = self.ventana('sin_tomar')
        self.assertEqual(ventana.aviso_quita,
                         'Esto le quita el viaje (y el pago) a Luis Inventado. Queda escrito que lo hiciste tú.')
        self.assertIn('aviso_quita', self.env['dcasa.chofer.mover'].with_user(self.ger).get_view(
            view_type='form')['arch'])
        self.assertEqual(self.ventana_de_la_ficha(entrega, deshacer_a='sin_tomar').aviso_quita, ventana.aviso_quita)
        ventana.nota = MOTIVO
        ventana.action_mover()
        ultima = entrega.evento_ids.sorted('id')[-1]
        self.assertEqual((ultima.tipo, ultima.origen, ultima.usuario_id), ('deshace', 'gerencia', self.ger))
        self.assertIn('Le quita el viaje (y el pago) a Luis Inventado.', ultima.nota)
        self.assertIn(self.ger.name, ultima.nota)

    def test_a_en_camino_el_libro_no_dice_que_le_quita_el_viaje(self):
        entrega = self.entregada()
        self.deshacer_en_el_tablero('en_camino')
        self.assertNotIn('Le quita', entrega.evento_ids.sorted('id')[-1].nota)

    def test_un_error_al_calcular_el_pago_no_tumba_lo_que_ve_el_chofer(self):
        entrega = self.entregada()

        def falla(_self):
            raise ValueError('pago roto')
        Entrega, Chofer = type(self.env['dcasa.chofer.entrega']), type(self.env['dcasa.chofer'])
        with patch.object(Entrega, '_pago_del_viaje', falla), self.assertLogs(
                'odoo.addons.dcasa_choferes.models.entrega', level='ERROR'):
            vista = entrega._vista_historial()
            self.assertNotIn('pago', vista)
            self.assertEqual(vista['numero'], entrega.name)
            self.assertNotIn('pago', entrega._vista_disponible())
        with patch.object(Chofer, '_pago_de_la_semana', falla), self.assertLogs(
                'odoo.addons.dcasa_choferes.models.chofer', level='ERROR'):
            self.assertEqual(self.luis._pago_de_la_semana_seguro(), {})

    def test_mover_lo_que_no_esta_entregado_no_avisa_de_ningun_pago(self):
        entrega = self.mandada()
        entrega._tomar(self.luis)
        self.foto()
        self.assertFalse(self.ventana('devuelta').aviso_quita)

    def test_a_en_camino_con_el_mismo_chofer(self):
        entrega = self.entregada()
        tomada_el, en_camino_el = entrega.tomada_el, entrega.en_camino_el
        correos = self.env['dcasa.correo.envio'].sudo().search_count([('chofer_entrega_id', '=', entrega.id)])
        aviso = self.deshacer_en_el_tablero('en_camino')
        self.assertEqual(aviso['tag'], 'display_notification')
        self.assertIn('Luis Inventado', aviso['params']['message'])
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
        self.assertFalse(entrega.cerrada_el)
        self.assertEqual((entrega.tomada_el, entrega.en_camino_el), (tomada_el, en_camino_el),
                         'sigue con su chofer como iba (ya había salido)')
        self.assertEqual(self.fila().etapa, 'en_camino', 'sale de «Entregado hoy» en el mismo momento')
        self.assertEqual(self.pedido_envio._dcasa_logistica()['clave'], traza.EN_CAMINO)
        self.assertEqual(self.env['dcasa.correo.envio'].sudo().search_count(
            [('chofer_entrega_id', '=', entrega.id)]), correos, 'no se le avisa otra vez a la clienta que va en camino')

    def test_a_sin_tomar(self):
        entrega = self.entregada()
        self.deshacer_en_el_tablero('sin_tomar')
        self.assertEqual((entrega.estado, entrega.chofer_id.id), ('disponible', False))
        self.assertFalse(entrega.cerrada_el or entrega.tomada_el or entrega.en_camino_el)
        self.assertEqual(entrega.mandada_por_id, self.ger, 'mandada por quien lo deshizo')
        self.assertEqual(self.fila().etapa, 'sin_tomar')
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible', 'la sincronía no lo quita (modo «solo lo mandado»)')
        self.assertEqual(self.pedido_envio._dcasa_logistica()['clave'], traza.MANDADO)
        # Y desde ahí sigue como cualquier otro: lo toma un chofer.
        entrega._tomar(self.mario)
        self.assertEqual(entrega.chofer_id, self.mario)

    def test_a_cliente_no_estaba(self):
        entrega = self.entregada()
        self.deshacer_en_el_tablero('reprogramar')
        self.assertEqual((entrega.estado, entrega.chofer_id), ('no_estuvo', self.luis))
        self.assertEqual(self.fila().etapa, 'reprogramar')
        self.assertEqual(self.pedido_envio._dcasa_logistica()['clave'], traza.NO_ESTUVO)
        # Desde ahí, lo de siempre: volver a ofrecer.
        self.assertTrue(self.mover('sin_tomar')['hecho'])
        self.assertEqual((entrega.estado, entrega.intento), ('disponible', 2))

    def test_el_libro_no_se_reescribe(self):
        entrega = self.entregada()
        antes = [(e.id, e.tipo, e.nota) for e in entrega.evento_ids]
        self.deshacer_en_el_tablero('en_camino')
        despues = entrega.evento_ids.sorted('id')
        self.assertEqual([(e.id, e.tipo, e.nota) for e in despues[:-1]], antes, 'lo de antes, intacto')
        self.assertIn(('entrega', 'tomada', 'entregada', 'chofer'), self.libro(entrega))
        ultimo = despues[-1]
        self.assertEqual((ultimo.tipo, ultimo.de_estado, ultimo.a_estado, ultimo.origen, ultimo.usuario_id,
                          ultimo.chofer_id), ('deshace', 'entregada', 'tomada', 'gerencia', self.ger, self.luis))
        self.assertIn(MOTIVO, ultimo.nota)
        self.assertIn('Gerencia Choferes', ultimo.nota)
        self.assertEqual(dict(self.Evento._fields['tipo'].selection)['deshace'], 'Se deshizo la entrega')
        with self.assertRaises(UserError):
            ultimo.write({'nota': 'otra cosa'})
        nota = self.pedido_envio.message_ids.filtered(lambda m: 'deshecho' in (m.body or ''))
        self.assertTrue(nota, 'una nota interna en la venta')

    def test_la_nota_es_obligatoria(self):
        entrega = self.entregada()
        for nota in ('', '  ', 'ab'):
            with self.subTest(nota=nota), self.assertRaises(UserError):
                self.deshacer_en_el_tablero('en_camino', nota=nota)
        with self.assertRaisesRegex(UserError, 'por qué se deshace'):
            entrega.with_user(self.ger)._deshacer_entregado('en_camino', '')
        self.assertEqual(entrega.estado, 'entregada', 'no cambió nada')

    def test_solo_gerencia_y_administradores(self):
        entrega = self.entregada()
        for usuario in (self.zona, self.jefe_bodega, self.vend):
            with self.subTest(usuario=usuario.login):
                with self.assertRaises(AccessError):
                    entrega.with_user(usuario)._deshacer_entregado('en_camino', MOTIVO)
                with self.assertRaises(AccessError):
                    entrega.with_user(usuario).action_deshacer_entregado()
                with self.assertRaises(AccessError):
                    self.env['dcasa.chofer.mover'].with_user(usuario).create(
                        {'entrega_id': entrega.id, 'deshacer_a': 'en_camino', 'nota': MOTIVO})
        self.assertFalse(entrega.with_user(self.zona).puede_deshacer)
        self.assertTrue(entrega.with_user(self.ger).puede_deshacer)
        self.assertEqual(entrega.estado, 'entregada')
        admin = self.env.ref('base.user_admin')
        entrega.with_user(admin)._deshacer_entregado('sin_tomar', MOTIVO)
        self.assertEqual(entrega.estado, 'disponible')

    def test_desde_la_ficha_y_el_historial(self):
        entrega = self.entregada()
        ventana = self.ventana_de_la_ficha(entrega)
        self.assertEqual((ventana.deshacer_a, ventana.pide, ventana.deshace), ('en_camino', motor.PIDE_NOTA, True))
        self.assertEqual(ventana.pedido, self.pedido_envio.name)
        with self.assertRaisesRegex(UserError, 'por qué se deshace'):
            ventana.action_mover()
        ventana.write({'deshacer_a': 'reprogramar', 'nota': MOTIVO})
        aviso = ventana.action_mover()
        self.assertEqual(aviso['params']['next'], {'type': 'ir.actions.act_window_close'})
        self.assertEqual(entrega.estado, 'no_estuvo')
        with self.assertRaisesRegex(UserError, 'ya no está «Entregado»'):
            entrega.with_user(self.ger).action_deshacer_entregado()

    def test_lo_marcado_a_mano_sin_chofer_no_vuelve_a_en_camino(self):
        self.despachar()
        self.foto()
        self.ventana('entregada_hoy').action_mover()
        entrega = self.entrega_de(self.entrega_envio)
        self.assertEqual((entrega.estado, entrega.entregada_a_mano_por_id), ('entregada', self.ger))
        self.foto()
        resultado = self.mover('en_camino')
        self.assertEqual((resultado['hecho'], resultado['tipo']), (False, 'warning'), 'lo dice antes de la ventana')
        self.assertIn('ningún chofer', resultado['mensaje'])
        with self.assertRaisesRegex(UserError, 'ningún chofer'):
            entrega.with_user(self.ger)._deshacer_entregado('en_camino', MOTIVO)
        self.deshacer_en_el_tablero('sin_tomar')
        self.assertEqual(entrega.estado, 'disponible')
        self.assertFalse(entrega.entregada_a_mano_por_id, '«marcada a mano por» se limpia')
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible', '«Listo en bodega»: la salida validada no la cierra')

    def test_nunca_toca_inventario_facturas_ni_pagos(self):
        pedido = self.pedido_envio

        def foto_del_dinero():
            return (self.entrega_envio.state, sorted(self.entrega_envio.move_ids.mapped('state')),
                    [(f.state, f.payment_state, f.amount_residual) for f in pedido.invoice_ids],
                    sorted(pedido.order_line.mapped('qty_delivered')),
                    self.env['account.payment'].sudo().search_count([]))
        self.entregada()
        antes = foto_del_dinero()
        self.deshacer_en_el_tablero('en_camino')
        self.assertEqual(foto_del_dinero(), antes)


@tagged('post_install', '-at_install')
class TestDeshacerPoneAlDia(DeshacerComun):

    def test_lo_que_ve_la_clienta_vuelve_atras_y_se_puede_entregar_otra_vez(self):
        pedido = self.pedido_envio
        entrega = self.entregada()
        self.assertEqual(pedido._dcasa_logistica_cliente()['clave'], traza.ENTREGADO)
        self.deshacer_en_el_tablero('en_camino')
        self.assertEqual(entrega.estado, 'tomada')
        cliente = pedido._dcasa_logistica_cliente()
        self.assertEqual(cliente['clave'], traza.EN_CAMINO, 'ya no dice «Entregada»')
        self.assertFalse(cliente['cerrada_el'])
        entrega._marcar(self.luis, 'entregada')
        self.assertEqual(pedido._dcasa_logistica_cliente()['clave'], traza.ENTREGADO)


@tagged('post_install', '-at_install')
class TestLoQueImpideDeshacer(DeshacerComun):

    def test_siete_dias_para_gerencia_y_siempre_para_un_administrador(self):
        entrega = self.entregada()
        self.envejecer(entrega, 6)
        self.assertTrue(entrega.with_user(self.ger).puede_deshacer)
        self.envejecer(entrega, 8)
        self.assertFalse(entrega.with_user(self.ger).puede_deshacer)
        with self.assertRaisesRegex(UserError, 'pídeselo a un administrador|Pídeselo a un administrador'):
            entrega.with_user(self.ger).action_deshacer_entregado()
        with self.assertRaisesRegex(UserError, 'administrador'):
            entrega.with_user(self.ger)._deshacer_entregado('sin_tomar', MOTIVO)
        self.assertEqual(entrega.estado, 'entregada')
        admin = self.env.ref('base.user_admin')
        self.assertTrue(entrega.with_user(admin).puede_deshacer)
        ventana = self.ventana_de_la_ficha(entrega, usuario=admin, nota=MOTIVO)
        ventana.action_mover()
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
        self.assertEqual(entrega.evento_ids.sorted('id')[-1].usuario_id, admin)

    def test_venta_cancelada_no_se_deshace(self):
        entrega = self.entregada()
        self.env.cr.execute("UPDATE sale_order SET state = 'cancel' WHERE id = %s", [self.pedido_envio.id])
        self.pedido_envio.invalidate_recordset()
        with self.assertRaisesRegex(UserError, 'cancelaron'):
            entrega.with_user(self.ger)._deshacer_entregado('en_camino', MOTIVO)
        self.assertEqual(entrega.estado, 'entregada')
