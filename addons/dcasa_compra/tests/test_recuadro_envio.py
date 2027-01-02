"""El recuadro del envío, el recordatorio y el aviso de la frase (pedido del dueño, 2027-01-02).

* Cuando la clienta dice en la página a dónde va y el envío cambia, ve el de antes, el de ahora y el total nuevo. Si
  SUBE, no paga hasta aceptarlo (lo exige el servidor, no la página); si BAJA, solo se entera; si no cambia, no sale
  nada.
* El recordatorio de pago sale igual, con el total de hoy.
* «Si su casa queda más lejos o más cerca…» va dentro de la frase que arma Odoo con el enlace, y solo si el envío de
  verdad puede cambiar (no por agencia, ni con precio de una persona, ni con la casa ya confirmada).

Precios de juguete del fixture: $10 de salida + $1 por km, de $5 en $5. «Villa Prueba II» $15 · «Costa Inventada» $45.
Datos inventados."""
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_conversaciones.models.ajustes import RECORDATORIO_PAGO_MINUTOS
from odoo.addons.dcasa_ubicacion.models.zona import UbicacionInvalida
from odoo.addons.dcasa_ubicacion.tests.common import CERCA, LEJOS
from odoo.addons.dcasa_ubicacion.tests.test_vetados import COSTA
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..models.compra_enlace import AVISO_DEL_ENVIO
from .common import VETADO, CompraCase


class RecuadroCase(CompraCase):

    def a_la_villa(self):
        """La cotización con el envío barato ($15): la clienta dijo por el chat que vive en «Villa Prueba II»."""
        self.sumar(self.villa)
        self.dice()
        self.assertEqual(self.envio_de(self.orden), 15.0)

    def lo_dice_caleb(self):
        """El asistente le da el total con su enlace (``enlace_de_pago``). Si el pedido cambió desde su último «sí»,
        primero le pregunta y ella dice que sí, como en el chat."""
        datos = self.pedir_enlace()
        if datos['estado'] == 'falta_confirmar':
            self.dice()
            datos = self.pedir_enlace()
        self.assertEqual(datos['estado'], 'listo', datos)
        return datos

    def abre(self):
        """Abre su enlace y llena sus datos."""
        compra = self.compra()
        self.sus_datos(compra)
        return compra

    def avisos_del_chat(self):
        return ' '.join(m.texto or '' for m in self.conv.mensaje_ids if m.tipo == 'aviso')


@tagged('post_install', '-at_install')
class TestElRecuadroDelEnvio(RecuadroCase):

    def test_si_el_envio_no_cambia_no_sale_nada(self):
        self.a_la_villa()
        self.lo_dice_caleb()
        compra = self.abre()
        self.marcar(compra, CERCA)
        estado = compra._como_lo_ve()
        self.assertIsNone(estado['cambio'])
        self.assertEqual(estado['faltan'], [])
        self.assertTrue(estado['puede_pagar'])

    def test_si_sube_ve_el_de_antes_el_de_ahora_y_lo_acepta_antes_de_pagar(self):
        self.a_la_villa()
        total_dicho = self.orden.amount_total
        self.lo_dice_caleb()
        compra = self.abre()
        self.marcar(compra, COSTA)
        estado = compra._como_lo_ve()
        self.assertEqual(self.envio_de(self.orden), 45.0)
        self.assertEqual(self.orden.amount_total, total_dicho + 30.0)
        self.assertEqual(estado['faltan'], ['aceptar'])
        self.assertEqual(estado['cambio'], {'sube': True, 'por_aceptar': True, 'antes': '$15', 'ahora': '$45',
                                            'total': estado['pedido']['total']})
        self.assertFalse(estado['puede_pagar'])
        # Ninguna puerta la deja pagar sin aceptar: ni la página, ni la del pedido, ni un pago que nazca por fuera.
        self.assertFalse(compra._pagar({'huella': estado['huella']})['ok'])
        self.assertFalse(self.orden._has_to_be_paid())
        self.assertIn('acéptelo', self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
        with self.assertRaisesRegex(ValidationError, 'acéptelo'), self.env.cr.savepoint():
            self.pagar(self.orden, 'draft')
        # Acepta lo que está viendo, no otra cosa.
        r = compra._aceptar_total({'huella': 'otra'})
        self.assertFalse(r['ok'])
        self.assertIn(estado['pedido']['total'], r['aviso'])
        self.assertEqual(compra._como_lo_ve()['faltan'], ['aceptar'])
        r = compra._aceptar_total({'huella': estado['huella']})
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['estado']['faltan'], [])
        self.assertEqual((r['estado']['cambio']['sube'], r['estado']['cambio']['por_aceptar']), (True, False),
                         'el recuadro se queda, ya sin botón')
        self.assertTrue(r['estado']['puede_pagar'])
        self.assertTrue(compra._pagar({'huella': r['estado']['huella']})['ok'])
        self.assertEqual(self.pagar(self.orden, 'draft').amount, total_dicho + 30.0)
        # El equipo se entera de las dos cosas, sin datos de ella.
        self.assertIn('(antes $30)', self.avisos_del_chat())
        self.assertIn('aceptó el total nuevo', self.avisos_del_chat())
        self.assertIn('antes $15, ahora $45', self.avisos_del_chat())

    def test_aceptar_dos_veces_no_hace_nada_mas(self):
        self.a_la_villa()
        self.lo_dice_caleb()
        compra = self.abre()
        self.marcar(compra, COSTA)
        huella = compra._como_lo_ve()['huella']
        self.assertTrue(compra._aceptar_total({'huella': huella})['ok'])
        version = compra.version
        self.assertTrue(compra._aceptar_total({'huella': huella})['ok'])
        self.assertEqual(compra.version, version)
        self.assertEqual(self.avisos_del_chat().count('aceptó el total nuevo'), 1)

    def test_si_baja_solo_se_le_avisa(self):
        """De fábrica el pedido va a «Costa Inventada» ($45); su casa queda en «Villa Prueba II» ($15)."""
        self.lo_dice_caleb()
        compra = self.abre()
        self.marcar(compra, CERCA)
        estado = compra._como_lo_ve()
        self.assertEqual(estado['faltan'], [], 'sin un paso más')
        self.assertEqual(estado['cambio'], {'sube': False, 'por_aceptar': False, 'antes': '$45', 'ahora': '$15',
                                            'total': '$30'})
        self.assertTrue(estado['puede_pagar'])
        self.assertTrue(compra._pagar({'huella': estado['huella']})['ok'])

    def test_si_vuelve_a_la_casa_del_precio_que_se_le_dijo_no_sale_nada(self):
        self.a_la_villa()
        self.lo_dice_caleb()
        compra = self.abre()
        self.marcar(compra, COSTA)
        self.assertEqual(compra._como_lo_ve()['faltan'], ['aceptar'])
        self.marcar(compra, CERCA, otra=True)
        estado = compra._como_lo_ve()
        self.assertIsNone(estado['cambio'])
        self.assertTrue(estado['puede_pagar'])

    def test_si_sube_otra_vez_lo_acepta_otra_vez(self):
        """Aceptó $45 y después pone una casa todavía más cara: lo aceptado no vale para el precio nuevo."""
        self.a_la_villa()
        self.lo_dice_caleb()
        compra = self.abre()
        self.marcar(compra, COSTA)
        self.assertTrue(compra._aceptar_total({'huella': compra._como_lo_ve()['huella']})['ok'])
        self.orden._dcasa_envio_lineas().filtered(lambda ln: ln.price_unit > 0)[:1].price_unit = 50.0
        estado = compra._como_lo_ve()
        self.assertEqual((estado['faltan'], estado['cambio']['antes'], estado['cambio']['ahora']),
                         (['aceptar'], '$15', '$50'))

    def test_con_su_casa_guardada_el_si_tambien_saca_el_recuadro(self):
        """«Sí, a esta dirección»: el envío se pone con su casa guardada y, si sube, lo acepta. Ya no sale el aviso
        suelto del total: el recuadro dice lo mismo con el envío de antes y el de ahora. (El enlace se lo mandó una
        persona: el asistente, con su casa ya guardada, pone ese envío ANTES de darle el enlace.)"""
        self.a_la_villa()
        self.llenar(punto=False)
        self.cliente._dcasa_poner_ubicacion(*COSTA, 'enlace', confirmada=True)
        compra = self.compra()
        self.assertEqual(compra._como_lo_ve()['faltan'], ['confirmar'])
        self.assertIsNone(compra._como_lo_ve()['cambio'], 'primero dice a dónde va')
        r = self.confirmar(compra)
        self.assertTrue(r['ok'], r)
        self.assertNotIn('aviso', r)
        self.assertEqual(r['estado']['faltan'], ['aceptar'])
        self.assertEqual((r['estado']['cambio']['antes'], r['estado']['cambio']['ahora']), ('$15', '$45'))
        self.assertFalse(r['estado']['puede_pagar'])

    def test_el_enlace_que_mando_una_persona_tambien_compara(self):
        """Nadie anotó el envío que se le dijo (el enlace no lo dio el asistente): vale el que tenía el pedido justo
        antes de que ella marcara su casa."""
        self.a_la_villa()
        self.assertFalse(self.orden.dcasa_compra_con_envio_dicho)
        compra = self.abre()
        self.marcar(compra, COSTA)
        estado = compra._como_lo_ve()
        self.assertEqual((estado['faltan'], estado['cambio']['antes'], estado['cambio']['ahora']),
                         (['aceptar'], '$15', '$45'))

    def test_si_caleb_le_dice_el_total_nuevo_ya_no_hay_nada_que_aceptar(self):
        """Marcó, subió, no aceptó y volvió al chat: el asistente le da el enlace otra vez con el total de ahora. Ese
        es el que se le dijo: la página ya no le pide aceptar nada."""
        self.a_la_villa()
        self.lo_dice_caleb()
        compra = self.abre()
        self.marcar(compra, COSTA)
        self.assertEqual(compra._como_lo_ve()['faltan'], ['aceptar'])
        datos = self.lo_dice_caleb()
        self.assertIn('$60', datos['frase_para_el_cliente'])
        estado = compra._como_lo_ve()
        self.assertIsNone(estado['cambio'])
        self.assertTrue(estado['puede_pagar'])

    def test_sin_tarifa_no_sale_el_recuadro_ni_se_paga(self):
        """Fuera de la tabla no hay «envío de ahora» que enseñar: falta el costo y no se paga."""
        self.lo_dice_caleb()
        compra = self.abre()
        self.marcar(compra, CERCA)
        with patch.object(type(self.orden), '_dcasa_envio_por_ubicacion', return_value=None):
            self.orden.sudo().dcasa_compra_sin_tarifa = True
            self.orden._dcasa_envio_lineas().write({'price_unit': 0})
            estado = compra._como_lo_ve()
        self.assertIn('envio', estado['faltan'])
        self.assertIsNone(estado['cambio'])
        self.assertFalse(estado['puede_pagar'])


@tagged('post_install', '-at_install')
class TestLoQueNoDebePoderPagar(RecuadroCase):
    """Las dos preguntas del dueño (2027-01-02), contestadas con pruebas."""

    def test_una_casa_fuera_de_la_tabla_no_se_acepta_y_el_pedido_no_cambia(self):
        """Marca un punto lejos de todo lugar de la tabla: el mapa no lo toma, el pedido queda como estaba y sigue
        sin poder pagar, porque todavía no dijo a dónde va."""
        self.lo_dice_caleb()
        compra = self.abre()
        total = self.orden.amount_total
        r = compra._poner_entrega({'version': compra.version, 'opcion': 'mapa'})
        mapa = self.env['dcasa.ubicacion.enlace']._del_secreto(r['ir'].rsplit('/', 1)[1])
        with self.assertRaises(UbicacionInvalida), self.env.cr.savepoint():
            mapa._confirmar(*LEJOS, 'pin', referencia='Casa 1')
        self.env.invalidate_all()
        estado = compra._como_lo_ve()
        self.assertEqual(self.orden.amount_total, total)
        self.assertIn('casa', estado['faltan'])
        self.assertFalse(estado['puede_pagar'])
        self.assertIn('confirme a dónde va', self.orden._dcasa_enlace_puede_abrir_pago(total))

    def test_una_casa_sin_tarifa_no_paga_con_el_envio_de_otro_lugar(self):
        """El punto se acepta pero la tabla no da precio para ahí: el envío que traía (de otro lugar) no se cobra.
        No paga hasta que el equipo ponga el envío, y el equipo recibe la tarea."""
        self.lo_dice_caleb()
        compra = self.abre()
        with patch.object(type(self.orden), '_dcasa_envio_por_ubicacion', return_value=None):
            self.marcar(compra, CERCA)
            estado = compra._como_lo_ve()
            self.assertIn('envio', estado['faltan'])
            self.assertFalse(estado['puede_pagar'])
            self.assertEqual((estado['entrega']['precio'], estado['entrega']['sin_envio']), ('Por confirmar', '$15'),
                             'el envío de otro lugar no se le enseña como suyo')
            self.assertFalse(compra._pagar({'huella': estado['huella']})['ok'])
            self.assertIn('costo de su envío', self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
            with self.assertRaisesRegex(ValidationError, 'costo de su envío'), self.env.cr.savepoint():
                self.pagar(self.orden, 'draft')
        self.assertEqual(len(self.tareas('Poner el precio del envío')), 1)

    def test_donde_no_entregamos_no_se_paga(self):
        self.lo_dice_caleb()
        compra = self.abre()
        self.marcar(compra, CERCA)
        with patch(VETADO, return_value='Isla Inventada'):
            estado = compra._como_lo_ve()
            self.assertEqual(estado['entrega']['vetado'], 'Isla Inventada')
            self.assertFalse(estado['puede_pagar'])
            self.assertFalse(compra._pagar({'huella': estado['huella']})['ok'])
            self.assertIn('no enviamos a Isla Inventada',
                          self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
            with self.assertRaisesRegex(ValidationError, 'Isla Inventada'), self.env.cr.savepoint():
                self.pagar(self.orden, 'draft')

    def test_con_el_pago_empezado_no_cambia_la_ubicacion_ni_el_total(self):
        """Pasó a pagar (el pago está abierto) y vuelve atrás a poner otra casa: ni la página ni el mapa la dejan, y
        el total no se mueve."""
        self.lo_dice_caleb()
        compra = self.abre()
        mapa = self.marcar(compra, CERCA)
        total, destino = self.orden.amount_total, self.orden.partner_shipping_id
        self.pagar(self.orden, 'draft')
        self.env.invalidate_all()
        self.assertEqual(compra._situacion(), 'pago')
        r = compra._poner_entrega({'version': compra.version, 'opcion': 'mapa', 'otra': True})
        self.assertFalse(r['ok'])
        self.assertTrue(r['cerrado'])
        with self.assertRaisesRegex(UbicacionInvalida, 'ya no se puede cambiar'), self.env.cr.savepoint():
            mapa._confirmar(*COSTA, 'pin', referencia='Casa 2')
        self.env.invalidate_all()
        self.assertEqual((self.orden.amount_total, self.orden.partner_shipping_id), (total, destino))

    def test_ya_pagado_no_cambia_la_ubicacion_ni_el_total(self):
        """Pagó y después abre el enlace o el mapa que le quedó abierto: el pedido ya no se toca."""
        self.lo_dice_caleb()
        compra = self.abre()
        mapa = self.marcar(compra, CERCA)
        total, destino = self.orden.amount_total, self.orden.partner_shipping_id
        self.pagar(self.orden)
        self.env.invalidate_all()
        self.assertEqual(compra._como_lo_ve(), {'situacion': 'pagada'})
        self.assertFalse(compra._poner_entrega({'version': compra.version, 'opcion': 'mapa', 'otra': True})['ok'])
        with self.assertRaises(UbicacionInvalida), self.env.cr.savepoint():
            mapa._confirmar(*COSTA, 'pin', referencia='Casa 2')
        self.env.invalidate_all()
        self.assertEqual((self.orden.amount_total, self.orden.partner_shipping_id), (total, destino))


@tagged('post_install', '-at_install')
class TestElRecordatorioConElTotalNuevo(RecuadroCase):

    def recordar(self):
        conv, atras = self.conv.sudo(), timedelta(minutes=RECORDATORIO_PAGO_MINUTOS + 5)
        conv.write({'pago_enlace_dado_el': conv.pago_enlace_dado_el - atras,
                    'recordatorio_pago_en': conv.recordatorio_pago_en - atras,
                    'ultimo_mensaje_cliente': fields.Datetime.now() - timedelta(hours=1)})
        return self.env['dcasa.conversacion']._cron_recordatorios_de_pago()

    def recordatorios(self):
        return self.conv.mensaje_ids.filtered(lambda m: m.autor == 'bot' and m.origen == 'odoo'
                                              and '/mi-compra/' in (m.texto or ''))

    def test_si_el_total_cambio_sale_igual_con_el_total_nuevo(self):
        self.a_la_villa()
        datos = self.lo_dice_caleb()
        self.assertEqual(self.conv.pago_enlace_total, '$30')
        compra = self.abre()
        self.marcar(compra, COSTA)
        self.assertEqual(self.orden.amount_total, 60.0)
        self.assertEqual(self.recordar(), 1)
        (mensaje,) = self.recordatorios()
        self.assertIn('el total es $60.', mensaje.texto)
        self.assertNotIn('$30', mensaje.texto)
        self.assertIn(datos['enlace'], mensaje.texto)
        self.assertEqual(self.conv.pago_enlace_total, '$60')
        # Recordárselo no es aceptarlo: la página se lo sigue pidiendo.
        self.assertEqual(compra._como_lo_ve()['faltan'], ['aceptar'])

    def test_si_bajo_tambien_sale_con_el_de_ahora(self):
        self.lo_dice_caleb()
        self.assertEqual(self.conv.pago_enlace_total, '$60')
        self.marcar(self.abre(), CERCA)
        self.assertEqual(self.recordar(), 1)
        (mensaje,) = self.recordatorios()
        self.assertIn('el total es $30.', mensaje.texto)
        self.assertNotIn('$60', mensaje.texto)

    def test_sin_cambio_sale_como_siempre(self):
        self.a_la_villa()
        self.lo_dice_caleb()
        self.marcar(self.abre(), CERCA)
        self.assertEqual(self.recordar(), 1)
        (mensaje,) = self.recordatorios()
        self.assertIn('el total es $30.', mensaje.texto)

    def test_con_el_enlace_fijo_de_yappy_un_total_cambiado_sigue_sin_salir(self):
        """Ahí la clienta escribe el monto a mano: recordarle un total que ya no es el que se le dio no sale."""
        self.ajustes.write({'un_solo_enlace': False, 'enlace_linea_asistente': False})
        datos = self.pedir_enlace()
        self.assertNotIn('/mi-compra/', datos['frase_para_el_cliente'])
        self.sumar(self.villa)
        self.assertEqual(self.recordar() if self.conv.recordatorio_pago_en else 0, 0)
        self.assertFalse(self.conv.mensaje_ids.filtered(
            lambda m: m.autor == 'bot' and m.origen == 'odoo' and 'Le dejo de nuevo' in (m.texto or '')))


@tagged('post_install', '-at_install')
class TestElAvisoEnLaFrase(RecuadroCase):

    def frase(self):
        datos = self.lo_dice_caleb()
        return datos['frase_para_el_cliente'], datos['instruccion']

    def test_va_dentro_de_la_frase_una_sola_vez(self):
        frase, instruccion = self.frase()
        self.assertEqual(frase.count(AVISO_DEL_ENVIO), 1)
        self.assertIn('/mi-compra/', frase)
        self.assertLess(frase.index('/mi-compra/'), frase.index(AVISO_DEL_ENVIO), 'después del enlace')
        self.assertTrue(frase.endswith('El enlace vale por 8 horas.'))
        self.assertIn('no lo repitas', instruccion)

    def test_por_la_agencia_no_va(self):
        self.llenar(punto=False)
        self.orden._dcasa_envio_lineas().write({'dcasa_envio_agencia': 'Agencia Inventada',
                                                'name': 'Envío por Agencia Inventada: David'})
        frase, instruccion = self.frase()
        self.assertNotIn('se ajusta', frase)
        self.assertNotIn('no lo repitas', instruccion)
        self.assertIn('/mi-compra/', frase)

    def test_con_el_precio_que_puso_una_persona_no_va(self):
        self.orden._dcasa_envio_lineas()[:1].write({'dcasa_envio_lugar_id': False, 'price_unit': 5.0})
        self.assertEqual(self.orden._dcasa_ubic_no_recalcular(), 'ajeno')
        frase, _instruccion = self.frase()
        self.assertNotIn('se ajusta', frase)

    def test_con_la_casa_ya_confirmada_no_va(self):
        self.frase()
        self.marcar(self.abre(), CERCA)
        frase, _instruccion = self.frase()
        self.assertNotIn('se ajusta', frase)
        self.assertIn('$30', frase)
