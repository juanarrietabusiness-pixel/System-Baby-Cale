"""El aviso a Bodega «pedido sin tomar»: si un pedido queda disponible y ningún chofer lo toma en N minutos (20 de
fábrica; 0 lo apaga), se avisa UNA sola vez a Bodega y a Gerencia con un mensaje en la salida. No avisa lo que ya
tomaron, cancelaron o despacharon sin chofer, ni lo repite, ni lleva dirección, teléfono o dinero. Sin depender de la
hora del día: el reloj se mueve escribiendo ``disponible_desde``."""
from datetime import datetime, timedelta

from psycopg2 import IntegrityError

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import BaseCase, tagged
from odoo.tools import mute_logger

from ..motor import reglas
from .common import ChoferesComun


@tagged('post_install', '-at_install')
class TestReglaDelAvisoSinTomar(BaseCase):
    """La regla sola (Python puro): cuándo toca avisar."""

    AHORA = datetime(2026, 12, 11, 15, 0, 0)

    def toca(self, minutos, hace, **extra):
        return reglas.toca_avisar_sin_tomar(minutos, self.AHORA - timedelta(minutes=hace), self.AHORA, **extra)

    def test_de_fabrica_son_veinte_minutos(self):
        self.assertEqual(reglas.MINUTOS_SIN_TOMAR_DE_FABRICA, 20)
        self.assertFalse(self.toca(reglas.MINUTOS_SIN_TOMAR_DE_FABRICA, 19))
        self.assertTrue(self.toca(reglas.MINUTOS_SIN_TOMAR_DE_FABRICA, 20), 'justo a los 20 minutos ya toca')
        self.assertTrue(self.toca(reglas.MINUTOS_SIN_TOMAR_DE_FABRICA, 300))

    def test_cero_lo_apaga_y_un_ajuste_que_no_sirve_cuenta_como_apagado(self):
        self.assertFalse(self.toca(0, 10_000))
        for malo in (-5, None, 'veinte', 20.5, True, False, reglas.MAX_MINUTOS_SIN_TOMAR + 1):
            with self.subTest(malo=malo):
                self.assertFalse(self.toca(malo, 10_000), 'nunca avisa por un ajuste inválido')

    def test_una_sola_vez_y_sin_fecha_no_se_avisa(self):
        self.assertFalse(self.toca(20, 60, ya_avisada=True), 'ya se avisó')
        self.assertFalse(reglas.toca_avisar_sin_tomar(20, None, self.AHORA), 'no se sabe desde cuándo está disponible')
        self.assertFalse(reglas.toca_avisar_sin_tomar(20, self.AHORA + timedelta(minutes=5), self.AHORA),
                         'una fecha del futuro no cuenta')

    def test_los_minutos_validos(self):
        for bueno in (0, 1, 20, reglas.MAX_MINUTOS_SIN_TOMAR):
            self.assertTrue(reglas.minutos_sin_tomar_validos(bueno), bueno)
        for malo in (-1, reglas.MAX_MINUTOS_SIN_TOMAR + 1, 1.5, '20', None, True):
            self.assertFalse(reglas.minutos_sin_tomar_validos(malo), malo)


@tagged('post_install', '-at_install')
class TestAvisoSinTomar(ChoferesComun):

    def setUp(self):
        super().setUp()
        self.ajustes = self.env.ref('dcasa_choferes.ajustes_choferes')
        self.ajustes.sudo().write({'minutos_sin_tomar': reglas.MINUTOS_SIN_TOMAR_DE_FABRICA})

    # -- ayudas -----------------------------------------------------------------------------------------------------

    def hace(self, entrega, minutos):
        """Mueve el reloj: la entrega lleva ``minutos`` disponible sin que nadie la tome."""
        entrega.sudo().write({'disponible_desde': fields.Datetime.now() - timedelta(minutes=minutos)})

    def avisos(self, salida):
        return salida.message_ids.filtered(lambda m: 'Nadie ha tomado el pedido' in (m.body or ''))

    def en_el_libro(self, entrega):
        return entrega.evento_ids.filtered(lambda e: e.tipo == 'sin_tomar')

    # -- cuándo avisa -----------------------------------------------------------------------------------------------

    def test_avisa_una_vez_a_gerencia_y_a_la_jefatura_de_bodega_y_no_la_repite(self):
        """Una sola vez en cada oferta: las pasadas del cron que siguen no repiten nada."""
        entrega = self.disponible()
        self.hace(entrega, 30)
        avisadas = self.Entrega._avisar_sin_tomar()
        self.assertEqual(avisadas, entrega)
        aviso = self.avisos(self.entrega_envio)
        self.assertEqual(len(aviso), 1, 'un solo mensaje en la salida')
        self.assertIn(entrega.name, aviso.body)
        self.assertIn('en 20 minutos', aviso.body)
        self.assertIn('despacharlo sin chofer', aviso.body, 'dice que Bodega puede despachar sin chofer')
        self.assertIn(self.ger.partner_id, aviso.partner_ids, 'le llega a Gerencia')
        self.assertNotIn(self.vend.partner_id, aviso.partner_ids, 'una vendedora no es Bodega ni Gerencia')
        self.assertTrue(entrega.sin_tomar_avisada_el)
        libro = self.en_el_libro(entrega)
        self.assertEqual(len(libro), 1)
        self.assertEqual((libro.de_estado, libro.a_estado, libro.origen), ('disponible', 'disponible', 'sistema'))
        self.assertEqual(entrega.estado, 'disponible', 'avisar no cambia nada de la entrega')
        self.assertFalse(entrega.chofer_id)
        # Las siguientes pasadas (el cron cada 5 minutos) no repiten nada, pase el tiempo que pase.
        self.hace(entrega, 600)
        for _vez in range(3):
            self.assertFalse(self.Entrega._avisar_sin_tomar())
            self.Entrega._cron_sincronizar()
        self.assertEqual(len(self.avisos(self.entrega_envio)), 1, 'una sola vez por oferta')
        self.assertEqual(len(self.en_el_libro(entrega)), 1)

    def test_antes_de_tiempo_no_avisa_y_a_los_minutos_si(self):
        entrega = self.disponible()
        self.hace(entrega, 5)
        self.assertFalse(self.Entrega._avisar_sin_tomar())
        self.assertFalse(self.avisos(self.entrega_envio))
        self.assertFalse(entrega.sin_tomar_avisada_el)
        self.hace(entrega, 21)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega)

    def test_una_entrega_nueva_no_avisa_hasta_pasado_el_tiempo(self):
        entrega = self.disponible()
        self.assertTrue(entrega.disponible_desde, 'queda con su hora desde que nace disponible')
        self.assertFalse(self.Entrega._avisar_sin_tomar(), 'recién quedó disponible: nadie ha tenido tiempo')

    def test_el_ajuste_manda_y_cero_lo_apaga(self):
        entrega = self.disponible()
        self.hace(entrega, 8)
        self.ajustes.with_user(self.ger).write({'minutos_sin_tomar': 5})
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega, 'con 5 minutos, a los 8 ya avisa')
        self.assertIn('en 5 minutos', self.avisos(self.entrega_envio).body)
        otra = self.disponible(self.entrega_flete)
        self.hace(otra, 10_000)
        self.ajustes.with_user(self.ger).write({'minutos_sin_tomar': 0})
        self.assertFalse(self.Entrega._avisar_sin_tomar(), 'con 0 está apagado, por viejo que sea el pedido')
        self.assertFalse(otra.sin_tomar_avisada_el)
        self.Entrega._cron_sincronizar()
        self.assertFalse(self.avisos(self.entrega_flete))
        # Se vuelve a encender y ahora sí.
        self.ajustes.with_user(self.ger).write({'minutos_sin_tomar': 20})
        self.assertEqual(self.Entrega._avisar_sin_tomar(), otra)

    def test_sin_la_ficha_de_ajustes_valen_los_veinte_de_fabrica(self):
        self.assertEqual(self.env['dcasa.chofer.ajustes']._minutos_sin_tomar_vigentes(), 20)
        entrega = self.disponible()         # va antes: sin ficha el modo vale el de fábrica (solo lo mandado)
        self.ajustes.sudo().unlink()
        self.assertEqual(self.env['dcasa.chofer.ajustes']._minutos_sin_tomar_vigentes(), 20)
        self.hace(entrega, 30)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega)

    # -- cuándo NO avisa --------------------------------------------------------------------------------------------

    def test_no_avisa_si_ya_la_tomaron(self):
        entrega = self.disponible()
        self.hace(entrega, 60)
        entrega._tomar(self.luis)
        self.assertFalse(self.Entrega._avisar_sin_tomar())
        self.assertFalse(self.avisos(self.entrega_envio))
        self.assertFalse(entrega.sin_tomar_avisada_el)

    def test_no_avisa_si_se_cancelo_o_bodega_despacho_sin_chofer(self):
        self.ajustes.listo_en_bodega = False     # como era antes del 19 dic 2026 (test_logistica.py: lo de ahora)
        cancelada = self.disponible()
        despachada = self.disponible(self.entrega_flete)
        self.hace(cancelada, 60)
        self.hace(despachada, 60)
        self.entrega_envio.action_cancel()
        for movimiento in self.entrega_flete.move_ids:
            movimiento.quantity = movimiento.product_uom_qty
        self.entrega_flete.move_ids.picked = True
        self.entrega_flete.with_context(skip_backorder=True).button_validate()
        # Ni siquiera con la sincronía todavía sin enterarse: el aviso mira la salida antes de avisar.
        self.assertFalse(self.Entrega._avisar_sin_tomar())
        self.assertFalse(self.avisos(self.entrega_envio) | self.avisos(self.entrega_flete))
        self.assertEqual(cancelada.estado, 'cancelada', 'además la deja cerrada («ya no hace falta»)')
        self.Entrega._cron_sincronizar()
        self.assertEqual(despachada.estado, 'cancelada')
        self.assertFalse(self.Entrega._avisar_sin_tomar())
        self.assertFalse(cancelada.sin_tomar_avisada_el or despachada.sin_tomar_avisada_el)

    def test_no_avisa_lo_que_todavia_no_esta_listo(self):
        entrega = self.disponible()
        self.hace(entrega, 60)
        self.entrega_envio.do_unreserve()
        self.sincronizar()
        self.assertEqual(entrega.estado, 'pendiente')
        self.assertFalse(self.Entrega._avisar_sin_tomar(), 'esperando mercancía: nadie puede tomarla todavía')
        # Al volver a estar lista el reloj arranca de nuevo: no avisa de golpe por el tiempo que esperó.
        self.entrega_envio.action_assign()
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible')
        self.assertFalse(self.Entrega._avisar_sin_tomar())
        self.hace(entrega, 21)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega)

    def test_si_la_toman_y_la_sueltan_el_reloj_arranca_de_nuevo(self):
        entrega = self.disponible()
        self.hace(entrega, 60)
        entrega._tomar(self.luis)
        entrega._soltar('Se bajó del viaje', origen='sistema')
        self.assertEqual(entrega.estado, 'disponible')
        self.assertFalse(self.Entrega._avisar_sin_tomar(), 'acaba de volver a quedar disponible')
        self.hace(entrega, 30)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega)

    def test_si_la_suelta_alguien_cuenta_de_nuevo_y_avisa_otra_vez_una_sola_vez(self):
        """Un aviso por CADA oferta (así en el origen): soltarla vuelve a «disponible» y cuenta de cero."""
        entrega = self.disponible()
        self.hace(entrega, 60)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega, 'primera oferta')
        self.assertEqual(len(self.avisos(self.entrega_envio)), 1)
        entrega._tomar(self.luis)
        entrega._soltar('Se bajó del viaje', origen='sistema')         # segunda oferta
        self.assertEqual(entrega.estado, 'disponible')
        self.assertFalse(entrega.sin_tomar_avisada_el, 'la oferta nueva empieza sin aviso')
        self.assertFalse(self.Entrega._avisar_sin_tomar(), 'acaba de volver a quedar disponible')
        self.hace(entrega, 60)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega, 'pasados los minutos, avisa otra vez')
        self.assertEqual(len(self.avisos(self.entrega_envio)), 2)
        self.assertTrue(entrega.sin_tomar_avisada_el)
        # Pero una sola vez por oferta, pase el tiempo que pase y corra el cron cuantas veces corra.
        self.hace(entrega, 600)
        for _vez in range(3):
            self.assertFalse(self.Entrega._avisar_sin_tomar())
            self.Entrega._cron_sincronizar()
        self.assertEqual(len(self.avisos(self.entrega_envio)), 2)
        self.assertEqual(len(self.en_el_libro(entrega)), 2, 'cada aviso deja su línea en el libro')

    def test_si_gerencia_la_vuelve_a_ofrecer_tras_un_no_estuvo_avisa_otra_vez_una_sola_vez(self):
        entrega = self.disponible()
        self.hace(entrega, 60)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega)
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'no_estuvo', nota='Nadie abrió')
        self.assertFalse(self.Entrega._avisar_sin_tomar(), 'cerrada como «no estuvo»: nadie la ofrece todavía')
        entrega.with_user(self.ger)._reofrecer('Gerencia la volvió a ofrecer')
        self.env.invalidate_all()
        self.assertEqual((entrega.estado, entrega.intento), ('disponible', 2))
        self.assertFalse(entrega.sin_tomar_avisada_el)
        self.assertFalse(self.Entrega._avisar_sin_tomar(), 'recién la volvieron a ofrecer')
        self.hace(entrega, 25)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega)
        self.assertEqual(len(self.avisos(self.entrega_envio)), 2)
        self.assertFalse(self.Entrega._avisar_sin_tomar(), 'una sola vez por oferta')
        self.assertEqual(len(self.avisos(self.entrega_envio)), 2)

    def test_si_vuelve_a_quedar_lista_tras_esperar_mercancia_es_otra_oferta(self):
        entrega = self.disponible()
        self.hace(entrega, 60)
        self.Entrega._avisar_sin_tomar()
        self.entrega_envio.do_unreserve()
        self.sincronizar()
        self.assertEqual(entrega.estado, 'pendiente')
        self.entrega_envio.action_assign()
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible')
        self.assertFalse(entrega.sin_tomar_avisada_el, 'oferta nueva')
        self.hace(entrega, 25)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega)
        self.assertEqual(len(self.avisos(self.entrega_envio)), 2)

    def test_en_la_segunda_oferta_tomada_cancelada_o_despachada_tampoco_avisa(self):
        tomada = self.disponible()
        cancelada = self.disponible(self.entrega_flete)
        for entrega in (tomada, cancelada):
            self.hace(entrega, 60)
        self.Entrega._avisar_sin_tomar()
        self.assertEqual(len(self.avisos(self.entrega_envio)) + len(self.avisos(self.entrega_flete)), 2)
        for entrega in (tomada, cancelada):
            entrega._tomar(self.luis)
            entrega._soltar('Segunda oferta', origen='sistema')
            self.hace(entrega, 60)
        tomada._tomar(self.mario)                    # la segunda oferta sí se toma
        self.entrega_flete.action_cancel()           # y a la otra se le cancela la salida
        self.assertFalse(self.Entrega._avisar_sin_tomar())
        self.assertEqual(len(self.avisos(self.entrega_envio)), 1)
        self.assertEqual(len(self.avisos(self.entrega_flete)), 1)
        self.assertEqual(cancelada.estado, 'cancelada')

    def test_si_la_toman_justo_entre_mirar_y_avisar_no_avisa(self):
        """El aviso se «reclama» con un UPDATE que compara el estado: quien llega tarde no avisa."""
        entrega = self.disponible()
        self.hace(entrega, 60)
        entrega._tomar(self.luis)
        self.assertFalse(entrega._reclamar_aviso_sin_tomar())
        self.assertFalse(entrega.sin_tomar_avisada_el)
        entrega._soltar('Otra vez', origen='sistema')
        self.assertTrue(entrega._reclamar_aviso_sin_tomar(), 'disponible y sin aviso: gana')
        self.assertFalse(entrega._reclamar_aviso_sin_tomar(), 'la segunda ya no')

    # -- el cron y lo que dice el aviso ------------------------------------------------------------------------------

    def test_el_cron_pone_al_dia_y_avisa(self):
        cron = self.env.ref('dcasa_choferes.cron_choferes_sincronizar')
        self.assertEqual((cron.interval_number, cron.interval_type), (5, 'minutes'))
        self.assertIn('_cron_sincronizar', cron.code)
        self.Entrega._cron_sincronizar()
        entrega = self.entrega_de(self.entrega_envio)
        self.assertEqual(entrega.estado, 'disponible', 'el cron la dejó disponible')
        self.assertFalse(self.avisos(self.entrega_envio), 'recién disponible: todavía no')
        self.hace(entrega, 25)
        self.Entrega._cron_sincronizar()
        self.assertEqual(len(self.avisos(self.entrega_envio)), 1, 'el cron avisó')
        self.Entrega._cron_sincronizar()
        self.assertEqual(len(self.avisos(self.entrega_envio)), 1, 'y no repite')

    def test_el_aviso_no_lleva_direccion_telefono_nombre_ni_dinero(self):
        entrega = self.disponible()
        self.hace(entrega, 30)
        self.Entrega._avisar_sin_tomar()
        aviso = self.avisos(self.entrega_envio)
        texto = (aviso.body or '') + ' ' + (self.en_el_libro(entrega).nota or '')
        self.assertIn('Barrio Inventado', texto, 'dice la zona')
        for prohibido in ('Calle de prueba 1', '6000-0001', '60000001', '6000-9999', 'CLIENTE DE PRUEBA', 'Rosa',
                          'Casa verde', self.pedido_envio.name, f'{self.pedido_envio.amount_total:.2f}', '349.99',
                          '50.0'):
            self.assertNotIn(prohibido, texto, prohibido)
        # Y el chofer jamás ve nada de esto: su lista no trae el aviso.
        self.assertNotIn('sin_tomar', reglas.CLAVES_DISPONIBLE + reglas.CLAVES_TOMADA + reglas.CLAVES_HISTORIAL)
        self.assertNotIn('sin_tomar_avisada_el', reglas.CLAVES_DISPONIBLE + reglas.CLAVES_TOMADA)

    def test_avisar_no_mueve_inventario_ni_dinero_ni_deja_tareas_pendientes(self):
        entrega = self.disponible()
        self.hace(entrega, 30)
        factura = self.pedido_envio.invoice_ids
        antes = (self.env['stock.move'].search_count([]), self.env['account.move'].search_count([]),
                 self.env['account.payment'].search_count([]), factura.amount_residual, self.entrega_envio.state,
                 self.entrega_envio.activity_ids.ids)
        self.Entrega._avisar_sin_tomar()
        despues = (self.env['stock.move'].search_count([]), self.env['account.move'].search_count([]),
                   self.env['account.payment'].search_count([]), factura.amount_residual, self.entrega_envio.state,
                   self.entrega_envio.activity_ids.ids)
        self.assertEqual(despues, antes)

    def test_bodega_puede_despachar_sin_chofer_despues_del_aviso(self):
        self.ajustes.listo_en_bodega = False     # como era antes del 19 dic 2026 (test_logistica.py: lo de ahora)
        entrega = self.disponible()
        self.hace(entrega, 30)
        self.Entrega._avisar_sin_tomar()
        for movimiento in self.entrega_envio.move_ids:
            movimiento.quantity = movimiento.product_uom_qty
        self.entrega_envio.move_ids.picked = True
        self.entrega_envio.with_context(skip_backorder=True).button_validate()
        self.assertEqual(self.entrega_envio.state, 'done')
        self.sincronizar()
        self.assertEqual(entrega.estado, 'cancelada')
        self.assertIn('Bodega la despachó sin chofer', entrega.evento_ids[-1].nota)

    def test_un_aviso_que_falla_no_frena_a_los_demas_ni_se_da_por_hecho(self):
        mala = self.disponible()
        buena = self.disponible(self.entrega_flete)
        self.hace(mala, 40)
        self.hace(buena, 30)
        original = type(self.Entrega)._avisar_sin_tomar_a_bodega

        def a_veces_falla(entrega, minutos):
            if entrega == mala:
                raise ValueError('falla de prueba')
            return original(entrega, minutos)

        type(self.Entrega)._avisar_sin_tomar_a_bodega = a_veces_falla
        try:
            with mute_logger('odoo.addons.dcasa_choferes.models.entrega'):
                avisadas = self.Entrega._avisar_sin_tomar()
        finally:
            type(self.Entrega)._avisar_sin_tomar_a_bodega = original
        self.assertEqual(avisadas, buena, 'la que falló no cuenta; la otra sí')
        self.assertFalse(mala.sin_tomar_avisada_el, 'el aviso fallido se revirtió entero: se reintenta después')
        self.assertFalse(self.avisos(self.entrega_envio))
        self.assertTrue(buena.sin_tomar_avisada_el)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), mala, 'en la siguiente pasada sale')

    def test_sin_destinatarios_igual_deja_el_mensaje_en_la_salida(self):
        entrega = self.disponible()
        self.hace(entrega, 30)
        sin = self.env['res.users']
        original = type(self.Entrega)._quienes_reciben_la_devolucion
        type(self.Entrega)._quienes_reciben_la_devolucion = lambda _self: sin
        try:
            self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega)
        finally:
            type(self.Entrega)._quienes_reciben_la_devolucion = original
        self.assertEqual(len(self.avisos(self.entrega_envio)), 1)


@tagged('post_install', '-at_install')
class TestAjustesDeLosChoferes(ChoferesComun):

    def setUp(self):
        super().setUp()
        self.ajustes = self.env.ref('dcasa_choferes.ajustes_choferes')

    def test_de_fabrica_son_veinte_y_es_una_sola_ficha(self):
        self.assertEqual(self.ajustes.minutos_sin_tomar, 20)
        self.assertEqual(self.env['dcasa.chofer.ajustes'].sudo().search_count([]), 1)

    def test_gerencia_y_administradores_lo_cambian_y_queda_su_rastro(self):
        self.ajustes.with_user(self.ger).write({'minutos_sin_tomar': 30})
        self.assertEqual(self.ajustes.minutos_sin_tomar, 30)
        self.assertEqual(self.env['dcasa.chofer.ajustes']._minutos_sin_tomar_vigentes(), 30)
        self.env.flush_all()
        self.env.cr.precommit.run()          # el rastro de los cambios se escribe justo antes del commit
        rastro = self.ajustes.message_ids.tracking_value_ids
        self.assertIn('minutos_sin_tomar', rastro.field_id.mapped('name'), 'quién y cuándo lo cambió')
        admin = self.env.ref('base.user_admin')
        self.ajustes.with_user(admin).write({'minutos_sin_tomar': 0})
        self.assertEqual(self.ajustes.minutos_sin_tomar, 0)

    def test_nadie_mas_lo_cambia_ni_lo_borra_ni_hace_otra_ficha(self):
        for usuario in (self.zona, self.vend, self.bodeguero, self.sin_rol, self.portal):
            with self.subTest(usuario.login):
                with self.assertRaises(AccessError):
                    self.ajustes.with_user(usuario).write({'minutos_sin_tomar': 1})
                with self.assertRaises(AccessError):
                    self.ajustes.with_user(usuario).unlink()
        for usuario in (self.ger, self.env.ref('base.user_admin')):
            with self.subTest(usuario.login):
                with self.assertRaises(AccessError):
                    self.ajustes.with_user(usuario).unlink()
                with self.assertRaises(AccessError):
                    self.env['dcasa.chofer.ajustes'].with_user(usuario).create({'minutos_sin_tomar': 7})
        self.assertEqual(self.ajustes.minutos_sin_tomar, 20)

    def test_los_minutos_van_de_cero_a_un_dia(self):
        for malo in (-1, reglas.MAX_MINUTOS_SIN_TOMAR + 1):
            with self.subTest(malo=malo), mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError), \
                    self.env.cr.savepoint():
                self.ajustes.sudo().write({'minutos_sin_tomar': malo})
        for bueno in (0, reglas.MAX_MINUTOS_SIN_TOMAR):
            self.ajustes.sudo().write({'minutos_sin_tomar': bueno})
            self.assertEqual(self.ajustes.minutos_sin_tomar, bueno)

    def test_la_pantalla_la_abre_gerencia_y_nadie_mas_ve_el_menu(self):
        menu = self.env.ref('dcasa_choferes.menu_envios_choferes_ajustes')
        for usuario, ve in ((self.ger, True), (self.env.ref('base.user_admin'), True), (self.zona, False),
                            (self.vend, False), (self.bodeguero, False)):
            with self.subTest(usuario.login):
                menus = self.env['ir.ui.menu'].with_user(usuario).load_menus(False)
                xmlids = {m['xmlid'] for m in menus.values() if isinstance(m, dict) and m.get('xmlid')}
                self.assertEqual(menu.get_external_id()[menu.id] in xmlids, ve)
        accion = self.env.ref('dcasa_choferes.accion_choferes_ajustes')
        self.assertEqual(accion.res_id, self.ajustes.id)
        vista = self.env['dcasa.chofer.ajustes'].with_user(self.ger).get_view(view_type='form')
        self.assertIn('minutos_sin_tomar', vista['arch'])

    def test_la_guia_lo_explica_para_gerencia(self):
        from odoo.addons.dcasa_guia.models import guia as G
        tareas = {t['id']: t for t in G.cargar_catalogo()['tareas']}
        tarea = tareas['choferes-aviso-sin-tomar']
        self.assertEqual(tarea['destino'], {'menu': 'dcasa_choferes.menu_envios_choferes_ajustes'})
        self.assertNotIn('$', ' '.join((tarea['titulo'], tarea['logras'], tarea.get('nota', ''))))
        if 'dcasa.guia' not in self.env:
            self.skipTest('dcasa_guia no está instalado en esta base')
        Guia = self.env['dcasa.guia']
        self.assertIn('choferes-aviso-sin-tomar',
                      {t['id'] for t in Guia.with_user(self.ger).buscar('pedido sin tomar')})
        self.assertNotIn('choferes-aviso-sin-tomar',
                         {t['id'] for t in Guia.with_user(self.vend).buscar('pedido sin tomar')},
                         'el ajuste es de Gerencia')
