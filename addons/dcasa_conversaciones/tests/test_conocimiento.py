"""Base de conocimiento, preguntas sin respuesta, lecciones aprendidas y proveedor de IA elegible desde Odoo."""
import json
import re
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_socios.models import reglas as R
from odoo.addons.dcasa_socios.tests.common import parche_de_reglas_de_prueba
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import BaseCase, new_test_user, tagged

from ..models import conocimiento_texto as C
from ..models.reglas_clientes import redactar
from .common import JuanCase


@tagged('post_install', '-at_install')
class TestTextoDelConocimiento(BaseCase):
    """Búsqueda por palabras y agrupación de preguntas parecidas (funciones puras)."""

    def test_palabras_significativas(self):
        self.assertEqual(C.tokens('¿Cuál es el horario de la tienda?'), ['horario', 'tienda'])
        self.assertEqual(C.tokens('Hola, quiero saber si tienen colchones'), ['colchon'])
        self.assertEqual(C.tokens('???'), [])
        self.assertEqual(C.tokens('cama king 2026'), ['cama', 'king', '2026'])

    def test_puntua_titulo_y_etiquetas_mas_que_el_contenido(self):
        en_titulo = C.puntuar('horario', 'Horario y WhatsApp', '', 'x')
        en_contenido = C.puntuar('horario', 'Tienda', '', 'El horario es de lunes a domingo')
        self.assertGreater(en_contenido, 0)
        self.assertGreater(en_titulo, en_contenido)
        self.assertGreater(C.puntuar('horario', 'Tienda', 'horario, abren', ''), en_contenido)

    def test_no_distingue_acentos_mayusculas_ni_plural(self):
        self.assertGreater(C.puntuar('GARANTÍAS de colchones', 'Garantía', '', 'Aplica a todos los colchon'), 0)

    def test_hace_falta_la_mitad_de_las_palabras(self):
        self.assertGreater(C.puntuar('garantía colchones', 'Garantía', '', ''), 0)             # 1 de 2
        self.assertEqual(C.puntuar('garantía colchones sofás', 'Garantía', '', ''), 0)         # 1 de 3
        self.assertEqual(C.puntuar('helicóptero', 'Garantía', 'cambios', 'texto'), 0)
        self.assertEqual(C.puntuar('', 'Garantía', '', ''), 0)

    def test_etiqueta_entera_en_el_mensaje(self):
        # 2027-01-02: la misma regla que usa el Worker (juan/src/dcasa/nota-de-la-tienda.ts).
        self.assertEqual(C.etiqueta_en('Mejor le pago cuando yo lo retire', 'pago cuando retire'),
                         len('pago cuando retire'))
        self.assertGreater(C.etiqueta_en('¿Cómo sé que sí me lo mandan?', 'cómo sé que mandan'), 0)
        self.assertEqual(C.etiqueta_en('cuando retire el pago', 'pago cuando retire'), 0)
        self.assertEqual(C.etiqueta_en('pago hoy y cuando pueda mi esposo mañana lo retire', 'pago cuando retire'), 0)
        self.assertEqual(C.etiqueta_en('¿tienen alguna MUESTRA?', 'tienen muestra'), len('tienen muestra'))
        # Una etiqueta de una sola palabra no cuenta, ni media palabra.
        self.assertEqual(C.etiqueta_en('¿tienen alguna muestra?', 'muestra, tienen'), 0)
        self.assertEqual(C.etiqueta_en('vi el mostrario de la tienda', 'muestra tienda'), 0)
        # Una palabra de cuatro letras o más vale como comienzo; una más corta, solo entera.
        self.assertGreater(C.etiqueta_en('¿Puedo pagarle al motorizado cuando me la entregue?',
                                         'pagar al motorizado'), 0)
        self.assertGreater(C.etiqueta_en('como no tienen muestras…', 'tienen muestra'), 0)
        self.assertEqual(C.etiqueta_en('¿es seguro?', 'el seguro'), 0)
        self.assertEqual(C.etiqueta_en('alto seguro', 'al seguro'), 0)
        self.assertEqual(C.etiqueta_en('¿llega hoy el pago?', 'hoy, pago'), 0)
        self.assertEqual(C.etiqueta_en('contra entrega, por favor', 'muestra, contra entrega, entrega'),
                         len('contra entrega'))
        self.assertEqual(C.etiqueta_en('', 'una muestra'), 0)
        self.assertEqual(C.etiqueta_en('una muestra', ''), 0)

    def test_agrupa_preguntas_iguales_o_muy_parecidas(self):
        self.assertTrue(C.son_parecidas('¿Tienen garantía en los colchones?', 'garantia de colchones'))
        self.assertTrue(C.son_parecidas('¿Hacen instalación?', 'hacen instalacion'))
        self.assertFalse(C.son_parecidas('¿Tienen garantía en los colchones?', '¿Instalan los muebles?'))
        self.assertFalse(C.son_parecidas('¿cuánto dura la garantía?', 'garantía'))
        self.assertEqual(C.clave('¿Tienen garantía en los colchones?'), C.clave('colchones, garantía'))


@tagged('post_install', '-at_install')
class TestBaseDeConocimiento(JuanCase):

    def entrada(self, **valores):
        return self.env['dcasa.conocimiento'].create({'titulo': 'Prueba', 'contenido': 'Texto de prueba', **valores})

    def tienda(self):
        """Una entrada automática con los datos de la tienda, como la crearía Gerencia (fábrica: ninguna)."""
        return self.env['dcasa.conocimiento'].create({
            'titulo': 'Dónde estamos, horario y WhatsApp', 'fuente': 'tienda',
            'etiquetas': 'dirección, ubicación, ubicados, dónde están, cómo llegar, mapa, horario, abren, cierran, '
                         'atienden, whatsapp, teléfono, contacto, correo, visitarnos, tienda, local'})

    def socios(self):
        """Una entrada automática con las reglas de Socios, como la crearía Gerencia (fábrica: ninguna)."""
        return self.env['dcasa.conocimiento'].create({
            'titulo': "Programa Socios D'CASA: puntos, premios e invitados", 'fuente': 'socios',
            'etiquetas': 'socios, puntos, premios, canje, canjear, invitar, referido, cumpleaños, programa, registro, '
                         'pin'})

    def test_una_instalacion_nueva_no_trae_conocimiento_ni_preguntas(self):
        """Pedido del dueño (2026-11-18): el conocimiento del bot va en cero; cada negocio pone el suyo."""
        Conocimiento = self.env['dcasa.conocimiento'].with_context(active_test=False)
        self.assertFalse(Conocimiento.search([]), 'Ninguna entrada de fábrica, ni activa ni inactiva')
        self.assertFalse(self.env['dcasa.pregunta_pendiente'].search([]), 'Ninguna pregunta sin respuesta de fábrica')
        datos = self.env['ir.model.data'].search([('model', 'in', ('dcasa.conocimiento', 'dcasa.pregunta_pendiente'))])
        self.assertFalse(datos, 'Ningún módulo trae entradas de conocimiento ni preguntas en sus datos')
        for xmlid in ('conocimiento_tienda', 'conocimiento_socios', 'conocimiento_garantia', 'conocimiento_compra'):
            self.assertFalse(self.env.ref(f'dcasa_conversaciones.{xmlid}', raise_if_not_found=False), xmlid)

    def test_sin_conocimiento_el_asistente_no_sabe_nada_de_la_tienda(self):
        """Con la base vacía, ni el horario, ni la dirección, ni Socios, ni la garantía: nada sale de fábrica."""
        Conocimiento = self.env['dcasa.conocimiento']
        for consulta in ('¿Cuál es el horario de atención?', '¿Dónde están?', 'cómo gano puntos',
                         'garantía de los colchones', 'cómo se hace una compra', 'Ley 45'):
            self.assertEqual(Conocimiento._buscar(consulta, 3), [], consulta)

    def test_las_automaticas_no_tocan_entregas_flete_financiamiento_ni_apartados(self):
        for entrada in self.tienda() | self.socios():
            texto = f'{entrada.titulo} {entrada.contenido_vigente} {entrada.etiquetas}'.lower()
            for prohibida in ('entrega', 'flete', 'financiamiento', 'financiar', 'apartad', 'descuento'):
                self.assertNotIn(prohibida, texto, f'«{entrada.titulo}» menciona {prohibida}')

    def test_dondeestamos_se_arma_con_los_datos_vivos(self):
        entrada = self.tienda()
        self.assertFalse(entrada.contenido, 'No hay texto guardado que se pueda quedar viejo')
        texto = entrada.contenido_vigente
        # La empresa de fábrica (Baby Caleb, 2026-11-18): sin dirección todavía; su WhatsApp, su correo y su horario.
        self.assertNotIn(' está en ', texto, 'sin dirección cargada no se dice ninguna')
        self.assertIn('+507 6757-5065', texto)
        self.assertIn('babycalebpanama@gmail.com', texto)
        self.assertIn('lunes, martes, miércoles, jueves, viernes, sábado, de 9:00 a. m. a 6:00 p. m.', texto)
        self.ajustes.write({'horario_inicio': 10.0, 'horario_fin': 19.0})
        entrada.invalidate_recordset()
        self.assertIn('10:00 a. m. a 7:00 p. m.', entrada.contenido_vigente)
        self.env.company.sudo().write({'street': 'Calle Zzprueba', 'city': 'Ciudad de Zzprueba'})
        entrada.invalidate_recordset()
        self.assertIn('Baby Caleb Panamá está en Calle Zzprueba, Ciudad de Zzprueba.', entrada.contenido_vigente)

    def test_socios_sale_de_puntos_json_y_nunca_se_guarda(self):
        entrada = self.socios()
        self.assertFalse(entrada.contenido, 'No hay texto guardado que se pueda quedar viejo')
        # Con puntos.json de fábrica (todo PENDIENTE): solo que el programa todavía no está disponible.
        self.assertEqual(entrada.contenido_vigente, R.NO_DISPONIBLE)
        with parche_de_reglas_de_prueba():
            entrada.invalidate_recordset()
            self.assertEqual(entrada.contenido_vigente, '\n'.join(redactar(R.cargar_reglas())['resumen']))
            cambiadas = R.cargar_reglas()
        cambiadas['referido']['puntosAlPadrino'] = 777
        with patch.object(R, 'cargar_reglas', return_value=cambiadas):
            entrada.invalidate_recordset()
            self.assertIn('777 puntos', entrada.contenido_vigente)

    def test_una_etiqueta_entera_en_el_mensaje_pone_la_entrada_de_primera(self):
        """2027-01-02: un mensaje largo de la clienta no comparte la mitad de sus palabras con la nota, pero trae
        escrita una de sus etiquetas: esa nota sale, y de primera."""
        Conocimiento = self.env['dcasa.conocimiento']
        nota = Conocimiento.create({'titulo': 'Cuando duda de pagar por adelantado',
                                    'contenido': 'Se le entiende y se le explica.',
                                    'etiquetas': 'pago cuando retire, contra entrega'})
        Conocimiento.create({'titulo': 'Mejor momento para escribir',
                             'contenido': 'Si hay dudas mejor escribir temprano.', 'etiquetas': 'mejor, dudas'})
        mensaje = 'Si hay que esperar tanto entonces mejor le pago cuando yo lo retire, así quedo tranquila'
        self.assertEqual(C.puntuar(mensaje, nota.titulo, nota.etiquetas, nota.contenido), 0,
                         'por palabras sola no saldría')
        (mejor, puntos), *_ = Conocimiento._buscar(mensaje, 3)
        self.assertEqual(mejor, nota)
        self.assertGreater(puntos, C.PESO_ETIQUETA_ENTERA)

    def test_buscar_devuelve_las_3_mejores_y_solo_activas(self):
        for i in range(5):
            self.entrada(titulo=f'Zzmueble {i}', contenido='Zzmueble y su cuidado', etiquetas='zzmueble')
        self.entrada(titulo='Zzmueble inactivo', contenido='zzmueble', etiquetas='zzmueble', activo=False)
        resultados = self.env['dcasa.conocimiento']._buscar('zzmueble', 3)
        self.assertEqual(len(resultados), 3)
        self.assertTrue(all(e.activo for e, _ in resultados))
        self.assertNotIn('Zzmueble inactivo', [e.titulo for e, _ in resultados])

    def test_buscar_encuentra_lo_que_pregunta_la_gente(self):
        tienda, socios = self.tienda(), self.socios()
        Conocimiento = self.env['dcasa.conocimiento']
        mejor = lambda texto: (Conocimiento._buscar(texto, 3) or [(None, 0)])[0][0]   # noqa: E731
        self.assertEqual(mejor('¿Cuál es el horario de atención?'), tienda)
        self.assertEqual(mejor('¿Dónde están?'), tienda)
        self.assertEqual(mejor('cómo gano puntos'), socios)
        self.assertEqual(mejor('premios del programa de socios'), socios)

    def test_lo_inactivo_no_se_encuentra_hasta_que_la_duena_lo_activa(self):
        garantia = self.entrada(
            titulo='Garantía, cambios y devoluciones', activo=False,
            etiquetas='garantía, garantia, cambio, cambios, devolución, devolucion, devolver, reclamo, defecto',
            contenido='Las condiciones de la garantía te las confirma una vendedora.')
        Conocimiento = self.env['dcasa.conocimiento']
        self.assertFalse(Conocimiento._buscar('garantía de los colchones', 3))
        garantia.with_user(self.gerente).action_activar()
        (mejor, _), *_ = Conocimiento._buscar('garantía de los colchones', 3)
        self.assertEqual(mejor, garantia)

    def test_sin_coincidencias(self):
        self.assertEqual(self.env['dcasa.conocimiento']._buscar('helicóptero', 3), [])
        self.assertEqual(self.env['dcasa.conocimiento']._buscar('¿?', 3), [])

    def test_gerencia_edita_las_demas_solo_leen(self):
        entrada = self.entrada(titulo='De Gerencia')
        entrada.with_user(self.gerente).write({'contenido': 'Nuevo texto'})
        self.assertEqual(entrada.contenido, 'Nuevo texto')
        self.assertEqual(entrada.with_user(self.vendedora).titulo, 'De Gerencia')
        with self.assertRaises(AccessError):
            entrada.with_user(self.vendedora).write({'contenido': 'x'})
        with self.assertRaises(AccessError):
            self.env['dcasa.conocimiento'].with_user(self.vendedora).create({'titulo': 'x', 'contenido': 'y'})
        with self.assertRaises(AccessError):
            entrada.with_user(self.vendedora).action_activar()
        Conocimiento = self.env['dcasa.conocimiento'].with_user(self.gerente)
        self.assertTrue(Conocimiento.create({'titulo': 'x', 'contenido': 'y'}))

    def test_el_personal_sin_ventas_no_lo_ve(self):
        with self.assertRaises(AccessError):
            self.env['dcasa.conocimiento'].with_user(self.interno).search([])

    def test_editar_actualiza_la_ultima_revision(self):
        entrada = self.entrada(ultima_revision=fields.Date.today() - timedelta(days=90))
        entrada.contenido = 'Cambió'
        self.assertEqual(entrada.ultima_revision, fields.Date.context_today(entrada))

    def test_una_entrada_manual_necesita_contenido(self):
        with self.assertRaises(ValidationError):
            self.env['dcasa.conocimiento'].create({'titulo': 'Vacía', 'contenido': '  '})
        with self.assertRaises(ValidationError):
            self.entrada(contenido='x' * 5001)

    def test_los_cambios_quedan_en_el_historial(self):
        entrada = self.entrada()
        self.env.cr.precommit.run()   # lo creado en esta misma transacción no deja historial de cambios
        entrada.titulo = 'Otro título'
        self.env.cr.precommit.run()
        self.assertIn('Título', ' '.join(entrada.message_ids.tracking_value_ids.field_id.mapped('field_description')))


@tagged('post_install', '-at_install')
class TestPreguntasSinRespuesta(JuanCase):

    def setUp(self):
        super().setUp()
        self.Pregunta = self.env['dcasa.pregunta_pendiente']
        self.conv_a = self.conversacion(id_externo='50761230001')
        self.conv_b = self.conversacion(id_externo='50761230002')

    def preguntar(self, pregunta, conv=None, resumen=None):
        return self.Pregunta._registrar(pregunta, resumen, conv or self.conv_a)

    def test_registra_una_pregunta_nueva(self):
        pregunta, nueva = self.preguntar('¿Instalan los muebles?', resumen='Hablaban de una cama king')
        self.assertTrue(nueva)
        self.assertEqual((pregunta.estado, pregunta.veces), ('nueva', 1))
        self.assertEqual(pregunta.texto, '¿Instalan los muebles?')
        self.assertEqual(pregunta.resumen, 'Hablaban de una cama king')
        self.assertEqual(pregunta.conversacion_id, self.conv_a)

    def test_la_misma_pregunta_de_otra_persona_suma(self):
        primera, _ = self.preguntar('¿Instalan los muebles?')
        segunda, nueva = self.preguntar('instalan los muebles', conv=self.conv_b)
        self.assertFalse(nueva)
        self.assertEqual(primera, segunda)
        self.assertEqual(primera.veces, 2)
        self.assertEqual(primera.conversacion_ids, self.conv_a | self.conv_b)

    def test_preguntas_muy_parecidas_se_agrupan(self):
        primera, _ = self.preguntar('¿Tienen garantía en los colchones?')
        parecida, nueva = self.preguntar('Quiero saber la garantia de colchones', conv=self.conv_b)
        self.assertFalse(nueva)
        self.assertEqual(parecida, primera)

    def test_preguntas_distintas_no_se_mezclan(self):
        primera, _ = self.preguntar('¿Instalan los muebles?')
        otra, nueva = self.preguntar('¿Aceptan Yappy?', conv=self.conv_b)
        self.assertTrue(nueva)
        self.assertNotEqual(primera, otra)
        self.assertEqual(self.Pregunta.search_count([('estado', '=', 'nueva')]), 2)

    def test_el_mismo_cliente_repitiendo_no_suma(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        self.preguntar('¿Instalan los muebles?')       # el modelo reintentó
        self.assertEqual(pregunta.veces, 1)
        pregunta.ultima_vez = fields.Datetime.now() - timedelta(hours=2)
        self.preguntar('¿Instalan los muebles?')       # pasó más de una hora: otra vez
        self.assertEqual(pregunta.veces, 2)

    def test_una_atendida_ya_no_agrupa(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        pregunta.estado = 'atendida'
        otra, nueva = self.preguntar('¿Instalan los muebles?', conv=self.conv_b)
        self.assertTrue(nueva)
        self.assertNotEqual(otra, pregunta)

    def test_texto_largo_se_recorta(self):
        pregunta, _ = self.preguntar('¿Instalan? ' + 'x' * 900)
        self.assertEqual(len(pregunta.texto), 500)

    def test_el_boton_abre_el_formulario_con_la_pregunta(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        pregunta.veces = 3
        accion = pregunta.with_user(self.gerente).action_convertir_en_conocimiento()
        self.assertEqual((accion['res_model'], accion['view_mode']), ('dcasa.conocimiento', 'form'))
        self.assertEqual(accion['context']['default_titulo'], '¿Instalan los muebles?')
        self.assertEqual(accion['context']['default_pregunta_id'], pregunta.id)
        self.assertIn('3 veces', accion['context']['default_nota'])
        self.assertEqual(pregunta.estado, 'nueva', 'No cambia nada hasta que ella guarda la respuesta')

    def test_el_ciclo_completo_la_duena_responde_y_el_bot_aprende(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        self.assertFalse(self.env['dcasa.conocimiento']._buscar('instalan los muebles', 3))
        contexto = pregunta.with_user(self.gerente).action_convertir_en_conocimiento()['context']
        entrada = self.env['dcasa.conocimiento'].with_user(self.gerente).with_context(**contexto).create({
            'titulo': '¿Instalan los muebles?', 'contenido': 'Eso lo confirma una vendedora según el mueble.',
            'etiquetas': 'instalación, armado'})
        self.assertEqual(entrada.pregunta_id, pregunta)
        self.assertEqual((pregunta.estado, pregunta.conocimiento_id), ('atendida', entrada))
        (hallada, _), *_ = self.env['dcasa.conocimiento']._buscar('¿hacen la instalación de los muebles?', 3)
        self.assertEqual(hallada, entrada)

    def test_descartar_y_reabrir(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        pregunta.with_user(self.gerente).action_descartar()
        self.assertEqual(pregunta.estado, 'descartada')
        pregunta.with_user(self.gerente).action_reabrir()
        self.assertEqual(pregunta.estado, 'nueva')

    def test_solo_gerencia_atiende_las_preguntas(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        self.assertEqual(pregunta.with_user(self.vendedora).veces, 1)    # leer, sí
        for metodo in ('action_descartar', 'action_reabrir', 'action_convertir_en_conocimiento'):
            with self.assertRaises(AccessError):
                getattr(pregunta.with_user(self.vendedora), metodo)()
        with self.assertRaises(AccessError):
            pregunta.with_user(self.vendedora).write({'estado': 'descartada'})
        with self.assertRaises(AccessError):
            self.Pregunta.with_user(self.interno).search([])

    def test_el_menu_de_preguntas_lo_ven_las_vendedoras_y_el_de_conocimiento_solo_gerencia(self):
        """2026-11-09: las vendedoras también contestan las preguntas sin respuesta (pedido de la dueña)."""
        menu = self.env.ref('dcasa_conversaciones.menu_dcasa_preguntas_pendientes')
        self.assertEqual(menu.name, 'Preguntas sin respuesta')
        self.assertIn(menu.id, self.env['ir.ui.menu'].with_user(self.gerente)._visible_menu_ids())
        self.assertIn(menu.id, self.env['ir.ui.menu'].with_user(self.vendedora)._visible_menu_ids())
        self.assertNotIn(menu.id, self.env['ir.ui.menu'].with_user(self.interno)._visible_menu_ids())
        conocimiento = self.env.ref('dcasa_conversaciones.menu_dcasa_conocimiento')
        self.assertEqual(conocimiento.name, 'Conocimiento del bot')
        self.assertIn(conocimiento.id, self.env['ir.ui.menu'].with_user(self.gerente)._visible_menu_ids())
        self.assertNotIn(conocimiento.id, self.env['ir.ui.menu'].with_user(self.vendedora)._visible_menu_ids())

    # ------------------------------------------------------------------
    # «Contestar»: vendedoras y Gerencia (2026-11-09)
    # ------------------------------------------------------------------

    def contestar(self, pregunta, texto, usuario=None):
        usuario = usuario or self.vendedora
        accion = pregunta.with_user(usuario).action_contestar()
        self.assertEqual((accion['res_model'], accion['target']), ('dcasa.pregunta.responder', 'new'))
        asistente = self.env['dcasa.pregunta.responder'].with_user(usuario).with_context(
            **accion['context']).create({'respuesta': texto})
        return asistente.action_guardar()

    def test_la_vendedora_contesta_y_el_asistente_la_usa_al_momento(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        self.assertFalse(self.env['dcasa.conocimiento']._buscar('instalan los muebles', 3))
        aviso = self.contestar(pregunta, '  Sí, te lo armamos en la tienda si lo pides al comprar.  ')
        self.assertEqual(aviso['tag'], 'display_notification')
        entrada = pregunta.conocimiento_id
        self.assertEqual(pregunta.estado, 'atendida')
        self.assertTrue(entrada.activo)
        self.assertEqual(entrada.contenido, 'Sí, te lo armamos en la tienda si lo pides al comprar.')
        self.assertEqual((entrada.titulo, entrada.autor_id, entrada.pregunta_id),
                         ('¿Instalan los muebles?', self.vendedora, pregunta))
        self.assertIn('Vendedora Prueba', entrada.nota)
        self.assertEqual((pregunta.respuesta_de_id, pregunta.respuesta_con_cifras), (self.vendedora, False))
        (hallada, _), *_ = self.env['dcasa.conocimiento']._buscar('¿Ustedes instalan los muebles?', 3)
        self.assertEqual(hallada, entrada)
        self.assertIn('Vendedora Prueba', pregunta.message_ids[0].body)

    def test_con_numeros_o_dinero_espera_a_gerencia(self):
        pregunta, _ = self.preguntar('¿Cuánto cuesta el armado?')
        aviso = self.contestar(pregunta, 'El armado cuesta $15 dentro de La Chorrera.')
        self.assertIn('Gerencia', aviso['params']['message'])
        self.assertEqual(pregunta.estado, 'nueva', 'sigue en la lista para que Gerencia la revise')
        self.assertFalse(pregunta.conocimiento_id)
        self.assertFalse(self.env['dcasa.conocimiento'].search([('pregunta_id', '=', pregunta.id)]))
        self.assertEqual((pregunta.respuesta_vendedora, pregunta.respuesta_de_id, pregunta.respuesta_con_cifras),
                         ('El armado cuesta $15 dentro de La Chorrera.', self.vendedora, True))
        # Gerencia la convierte con el botón de siempre: nace como borrador INACTIVO con ese texto.
        contexto = pregunta.with_user(self.gerente).action_convertir_en_conocimiento()['context']
        self.assertEqual(contexto['default_contenido'], 'El armado cuesta $15 dentro de La Chorrera.')
        self.assertFalse(contexto['default_activo'])
        self.assertIn('confírmalas', contexto['default_nota'])

    def test_gerencia_contesta_directo_aunque_tenga_cifras(self):
        pregunta, _ = self.preguntar('¿Cuánto cuesta el armado?')
        self.contestar(pregunta, 'El armado cuesta $15 dentro de La Chorrera.', usuario=self.gerente)
        self.assertEqual(pregunta.estado, 'atendida')
        self.assertTrue(pregunta.conocimiento_id.activo)
        self.assertEqual(pregunta.conocimiento_id.autor_id, self.gerente)

    def test_no_se_contesta_dos_veces_ni_vacia_ni_larguisima(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        Asistente = self.env['dcasa.pregunta.responder'].with_user(self.vendedora)
        for texto, error in (('   ', 'Escribe'), ('x' * 5001, '5000')):
            with self.subTest(texto=texto[:5]), self.assertRaisesRegex(UserError, error):
                Asistente.create({'pregunta_id': pregunta.id, 'respuesta': texto}).action_guardar()
        abierta = Asistente.create({'pregunta_id': pregunta.id, 'respuesta': 'Sí, lo armamos.'})
        self.contestar(pregunta, 'Sí, te lo armamos.')
        with self.assertRaisesRegex(UserError, 'ya atendió'):
            abierta.action_guardar()
        with self.assertRaisesRegex(UserError, 'ya atendió'):
            pregunta.with_user(self.vendedora).action_contestar()
        self.assertEqual(self.env['dcasa.conocimiento'].search_count([('pregunta_id', '=', pregunta.id)]), 1)

    def test_la_vendedora_no_gana_otros_permisos(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        self.contestar(pregunta, 'Sí, te lo armamos.')
        entrada = pregunta.conocimiento_id
        with self.assertRaises(AccessError):
            entrada.with_user(self.vendedora).write({'contenido': 'Otra cosa'})
        with self.assertRaises(AccessError):
            entrada.with_user(self.vendedora).action_desactivar()
        with self.assertRaises(AccessError):
            pregunta.with_user(self.vendedora).write({'estado': 'nueva'})
        with self.assertRaises(AccessError):
            self.env['dcasa.conocimiento'].with_user(self.vendedora).create({'titulo': 'x', 'contenido': 'y'})

    def test_sin_ventas_no_se_contesta(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        with self.assertRaises(AccessError):
            pregunta.with_user(self.interno).action_contestar()
        with self.assertRaises(AccessError):
            self.env['dcasa.pregunta.responder'].with_user(self.interno).create(
                {'pregunta_id': pregunta.id, 'respuesta': 'Sí'})
        asistente = self.env['dcasa.pregunta.responder'].create({'pregunta_id': pregunta.id, 'respuesta': 'Sí'})
        with self.assertRaises(AccessError):
            asistente.with_user(self.interno).action_guardar()
        self.assertEqual(pregunta.estado, 'nueva')

    def test_un_precio_en_la_pregunta_no_pasa_con_un_si(self):
        """Revisión adversarial 2026-11-09: el título nace de la pregunta del cliente; con un «sí» se confirmaba un
        precio que el cliente inventó."""
        pregunta, _ = self.preguntar('¿El juego de sala Roma de $899 lo dejan en $750 pagando de contado?')
        self.contestar(pregunta, 'Sí, pagando de contado sí se puede.')
        self.assertEqual(pregunta.estado, 'nueva')
        self.assertFalse(self.env['dcasa.conocimiento'].search([('pregunta_id', '=', pregunta.id)]))
        self.assertTrue(pregunta.respuesta_con_cifras)

    def test_politicas_y_numeros_en_palabras_los_revisa_gerencia(self):
        casos = ('La garantía es de un año por defectos de fábrica.', 'El envío es gratis en La Chorrera.',
                 'Te damos quince por ciento de descuento.', 'Queda a mitad de precio.', 'Sale en ＄quince.',
                 'Sí, te lo apartamos con un abono.', 'Sí, aceptamos devoluciones.')
        for i, texto in enumerate(casos):
            with self.subTest(texto=texto):
                pregunta, _ = self.preguntar(f'¿Pregunta de prueba número {chr(65 + i)} sobre la tienda?',
                                             conv=self.conversacion(id_externo=f'5076123{i:04d}'))
                pregunta.texto = f'¿Cómo funciona lo de la tienda {chr(65 + i)}?'
                self.contestar(pregunta, texto)
                self.assertEqual(pregunta.estado, 'nueva', 'queda para Gerencia')
                self.assertEqual(pregunta.respuesta_vendedora, texto)
        self.assertFalse(C.necesita_revision('Sí, te lo armamos en la tienda si lo pides al comprar.'))
        self.assertFalse(C.necesita_revision('Una cama queen'), '«una» es artículo, no cifra')
        # Verbos conjugados, plazos y horarios (segunda revisión adversarial, 2026-11-09).
        for frase in ('Sí, te lo enviamos a Arraiján y lo pagas al recibirlo.', 'Te lo entregamos en una semana.',
                      'Te llega mañana mismo.', 'Lo financiamos con la tarjeta de la tienda.',
                      'Te lo garantizamos de por vida.', 'Sí, hacemos cambios si el mueble llega dañado.',
                      'Te lo llevamos a tu casa sin cobrarte nada.', 'Abrimos los domingos en la tarde.'):
            with self.subTest(frase=frase):
                self.assertTrue(C.necesita_revision(frase))

    def test_el_tema_se_puede_editar_y_se_limpia(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles? escríbanme a karen.prueba@example.com')
        accion = pregunta.with_user(self.vendedora).action_contestar()
        asistente = self.env['dcasa.pregunta.responder'].with_user(self.vendedora).with_context(
            **accion['context']).create({'respuesta': 'Sí, te lo armamos.'})
        self.assertNotIn('@', asistente.titulo, 'el correo del cliente no pasa al tema')
        asistente.titulo = 'Armado de muebles'
        asistente.action_guardar()
        self.assertEqual(pregunta.conocimiento_id.titulo, 'Armado de muebles')

    def test_dos_propuestas_seguidas_no_se_pierden(self):
        pregunta, _ = self.preguntar('¿Cuánto cuesta el armado?')
        self.contestar(pregunta, 'El armado cuesta $20.')
        otra = new_test_user(self.env, login='juan_vendedora_2', name='Otra Vendedora',
                             groups='base.group_user,sales_team.group_sale_salesman')
        self.contestar(pregunta, 'El armado cuesta $35.', usuario=otra)
        self.assertEqual(pregunta.respuesta_vendedora, 'El armado cuesta $35.')
        historial = ' '.join(pregunta.message_ids.mapped('body'))
        self.assertIn('$20', historial, 'la primera propuesta queda en el historial')
        self.assertIn('$35', historial)

    def test_una_descartada_no_se_contesta(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        asistente = self.env['dcasa.pregunta.responder'].with_user(self.vendedora).create(
            {'pregunta_id': pregunta.id, 'respuesta': 'Sí.'})
        pregunta.with_user(self.gerente).action_descartar()
        with self.assertRaisesRegex(UserError, 'ya atendió'):
            asistente.action_guardar()

    def test_cada_vendedora_ve_solo_su_ventanita(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        mia = self.env['dcasa.pregunta.responder'].with_user(self.vendedora).create(
            {'pregunta_id': pregunta.id, 'respuesta': 'Sí.'})
        otra = new_test_user(self.env, login='juan_vendedora_3', name='Tercera Vendedora',
                             groups='base.group_user,sales_team.group_sale_salesman')
        self.assertFalse(self.env['dcasa.pregunta.responder'].with_user(otra).search([('id', '=', mia.id)]))
        with self.assertRaises(AccessError):
            mia.with_user(otra).action_guardar()

    def test_el_historial_no_se_apaga_desde_afuera(self):
        pregunta, _ = self.preguntar('¿Instalan los muebles?')
        accion = pregunta.with_user(self.vendedora).action_contestar()
        asistente = self.env['dcasa.pregunta.responder'].with_user(self.vendedora).with_context(
            **accion['context'], tracking_disable=True, mail_create_nolog=True, mail_notrack=True).create(
            {'respuesta': 'Sí, te lo armamos.'})
        asistente.action_guardar()
        self.assertTrue(pregunta.conocimiento_id.message_ids, 'la entrada nace con su historial')
        self.assertIn('Vendedora Prueba', ' '.join(pregunta.message_ids.mapped('body')))

    def test_la_vendedora_ve_contestar_y_no_los_botones_de_gerencia(self):
        for vista in ('form', 'list'):
            with self.subTest(vista=vista):
                arch = self.Pregunta.with_user(self.vendedora).get_view(view_type=vista)['arch']
                self.assertIn('action_contestar', arch)
                self.assertNotIn('action_convertir_en_conocimiento', arch)
                self.assertNotIn('action_descartar', arch)
                arch_g = self.Pregunta.with_user(self.gerente).get_view(view_type=vista)['arch']
                self.assertIn('action_contestar', arch_g)
                self.assertIn('action_convertir_en_conocimiento', arch_g)
        self.assertTrue(self.env['dcasa.pregunta.responder'].with_user(self.vendedora).get_view(
            view_type='form')['arch'])

    def test_las_vistas_cargan(self):
        for modelo in ('dcasa.conocimiento', 'dcasa.pregunta_pendiente'):
            for tipo in ('list', 'form', 'search'):
                with self.subTest(modelo=modelo, tipo=tipo):
                    self.assertTrue(self.env[modelo].with_user(self.gerente).get_view(view_type=tipo)['arch'])


@tagged('post_install', '-at_install')
class TestRespuestasDeLasVendedoras(BaseCase):
    """Las funciones puras que eligen y limpian lo que una vendedora contestó."""

    def test_elige_el_mensaje_que_parece_contestar_la_pregunta(self):
        candidatos = [
            (1, 'Hola, soy Ana de D\'CASA, te ayudo'),
            (2, 'Sí, hacemos la instalación de la cama y del closet sin costo dentro de La Chorrera.'),
            (3, 'Cualquier otra duda me avisas por aquí, con gusto te atiendo en lo que necesites.'),
        ]
        self.assertEqual(C.mejor_respuesta('¿Instalan los muebles?', candidatos), 2)

    def test_un_saludo_corto_o_un_mensaje_de_otro_tema_no_es_una_respuesta(self):
        saludos = [(1, 'Hola, instalación'), (2, 'Gracias por escribirnos, que tengas buen día')]
        self.assertIsNone(C.mejor_respuesta('¿Instalan los muebles?', saludos))
        self.assertIsNone(C.mejor_respuesta('¿Instalan los muebles?', []))
        self.assertIsNone(C.mejor_respuesta('???', [(1, 'Sí hacemos la instalación sin costo en La Chorrera')]))

    def test_empate_gana_el_primero_y_gana_quien_comparte_mas_palabras(self):
        igual = [(1, 'Aceptamos Yappy y también transferencia ACH al comprar la cama'),
                 (2, 'Aceptamos Yappy y también transferencia ACH al comprar la cama')]
        self.assertEqual(C.mejor_respuesta('¿Aceptan Yappy o transferencia?', igual), 1)
        mas = [(1, 'Aceptamos Yappy en la tienda, pasa cuando quieras por aquí'),
               (2, 'Aceptamos Yappy y también transferencia ACH al comprar la cama')]
        self.assertEqual(C.mejor_respuesta('¿Aceptan Yappy o transferencia?', mas), 2)

    def test_limpia_correos_y_numeros_largos_pero_no_las_medidas(self):
        texto = 'Escríbeme a ana@dcasapty.com o al +507 6026-1919. La cama mide 160 x 200 y cuesta 349.99.'
        limpio = C.limpiar_respuesta(texto)
        self.assertNotIn('ana@dcasapty.com', limpio)
        self.assertNotIn('6026', limpio)
        self.assertIn('[correo]', limpio)
        self.assertIn('[número]', limpio)
        self.assertIn('160 x 200', limpio)
        self.assertIn('349.99', limpio)

    def test_recorta_en_una_oracion_y_arregla_espacios(self):
        largo = ' '.join(f'Oración número {i} con algo de texto.' for i in range(60))
        limpio = C.limpiar_respuesta('Hola   mundo.\n\n\n\n' + largo, largo=300)
        self.assertLessEqual(len(limpio), 300)
        self.assertTrue(limpio.endswith('.'))
        self.assertNotIn('   ', limpio)

    def test_avisa_si_menciona_dinero_o_numeros(self):
        self.assertTrue(C.tiene_cifras('Cuesta $349 más ITBMS'))
        self.assertTrue(C.tiene_cifras('Son 30 días'))
        self.assertFalse(C.tiene_cifras('Sí, instalamos sin costo en La Chorrera'))


@tagged('post_install', '-at_install')
class TestRespuestasDeVendedorasEnPreguntas(JuanCase):
    """De noche se busca lo que una vendedora contestó a una pregunta sin respuesta; se propone, nunca se activa."""

    def setUp(self):
        super().setUp()
        self.Pregunta = self.env['dcasa.pregunta_pendiente']
        self.conv = self.conversacion(id_externo='50761230001', nombre='Karen')
        self.pregunta, _ = self.Pregunta._registrar('¿Instalan los muebles?', 'Hablaban de una cama', self.conv)
        self.ahora = fields.Datetime.now()

    def contesta(self, texto, minutos=10, conv=None, usuario=None):
        mensaje = self.registrar(texto, id_externo=(conv or self.conv).id_externo, autor='vendedora',
                                 ts=self.ahora + timedelta(minutes=minutos))[1]
        if usuario:
            mensaje.sudo().with_context(dcasa_mensaje_sistema=True).write({'usuario_id': usuario.id, 'origen': 'odoo'})
        return mensaje

    def test_guarda_lo_que_contesto_la_vendedora_sin_activar_nada(self):
        self.contesta('Hola Karen, soy Ana', 5)
        self.contesta('Sí, hacemos la instalación de la cama sin costo en La Chorrera. Escríbeme al 6026-1919.', 10,
                      usuario=self.vendedora)
        self.assertEqual(self.Pregunta._cron_buscar_respuestas(), 1)
        self.assertEqual(self.pregunta.respuesta_vendedora,
                         'Sí, hacemos la instalación de la cama sin costo en La Chorrera. Escríbeme al [número].')
        self.assertEqual(self.pregunta.respuesta_de_id, self.vendedora)
        self.assertFalse(self.pregunta.respuesta_con_cifras)
        self.assertEqual(self.pregunta.estado, 'nueva', 'Sigue nueva: la entrada la crea y la activa Gerencia')
        self.assertFalse(self.env['dcasa.conocimiento'].search([('pregunta_id', '=', self.pregunta.id)]))

    def test_no_toma_mensajes_de_otra_conversacion_ni_anteriores_ni_fuera_de_ventana_ni_programados(self):
        otra = self.conversacion(id_externo='50761230002')
        self.contesta('Sí, hacemos la instalación de muebles sin costo en La Chorrera', 10, conv=otra)
        self.contesta('Sí, hacemos la instalación de muebles sin costo en La Chorrera', -60 * 24)
        self.contesta('Sí, hacemos la instalación de muebles sin costo en La Chorrera', 60 * 24 * 8)
        self.Mensaje.sudo().create({
            'conversacion_id': self.conv.id, 'id_mensaje': 'odoo-prog-1', 'tipo': 'mensaje', 'direccion': 'saliente',
            'autor': 'vendedora', 'texto': 'Sí, hacemos la instalación de muebles sin costo en La Chorrera',
            'origen': 'odoo', 'estado_envio': 'programado', 'programado_para': self.ahora + timedelta(days=1),
            'ts': self.ahora + timedelta(minutes=20)})
        self.assertEqual(self.Pregunta._cron_buscar_respuestas(), 0)
        self.assertFalse(self.pregunta.respuesta_vendedora)

    def test_marca_si_la_respuesta_trae_cifras(self):
        self.contesta('Sí, instalamos los muebles; el servicio cuesta $25 dentro de La Chorrera', 10)
        self.Pregunta._cron_buscar_respuestas()
        self.assertTrue(self.pregunta.respuesta_con_cifras)

    def test_solo_busca_en_las_nuevas_y_no_pisa_lo_ya_encontrado(self):
        self.contesta('Sí, instalamos los muebles sin costo dentro de La Chorrera', 10)
        atendida, _ = self.Pregunta._registrar('¿Aceptan Yappy para pagar?', None, self.conv)
        atendida.estado = 'atendida'
        self.Pregunta._cron_buscar_respuestas()
        self.assertTrue(self.pregunta.respuesta_vendedora)
        self.assertFalse(atendida.respuesta_vendedora)
        primera = self.pregunta.respuesta_vendedora
        self.contesta('Y también armamos el closet dentro de La Chorrera sin costo', 20)
        self.assertEqual(self.Pregunta._cron_buscar_respuestas(), 0)
        self.assertEqual(self.pregunta.respuesta_vendedora, primera)

    def test_sin_conversaciones_o_sin_respuesta_no_pasa_nada(self):
        sin_conv = self.Pregunta.sudo().create({'texto': '¿Hacen entregas?', 'clave': 'entrega hacen'})
        self.assertFalse(sin_conv._buscar_respuesta())
        self.assertEqual(self.Pregunta._cron_buscar_respuestas(), 0)

    def test_el_boton_abre_la_entrada_como_borrador_inactivo_con_la_respuesta(self):
        self.contesta('Sí, instalamos los muebles; el servicio cuesta $25 dentro de La Chorrera', 10,
                      usuario=self.vendedora)
        self.Pregunta._cron_buscar_respuestas()
        contexto = self.pregunta.with_user(self.gerente).action_convertir_en_conocimiento()['context']
        self.assertEqual(contexto['default_contenido'], self.pregunta.respuesta_vendedora)
        self.assertFalse(contexto['default_activo'])
        self.assertIn('Vendedora Prueba', contexto['default_nota'])
        self.assertIn('confírmalas', contexto['default_nota'])
        entrada = self.env['dcasa.conocimiento'].with_user(self.gerente).with_context(**contexto).create(
            {'titulo': '¿Instalan los muebles?'})
        self.assertFalse(entrada.activo, 'Nace inactiva: el asistente no la ve hasta que Gerencia la active')
        self.assertFalse(self.env['dcasa.conocimiento']._buscar('instalan los muebles', 3))
        entrada.with_user(self.gerente).action_activar()
        self.assertTrue(self.env['dcasa.conocimiento']._buscar('instalan los muebles', 3))

    def test_sin_respuesta_de_vendedora_el_boton_sigue_como_antes(self):
        contexto = self.pregunta.with_user(self.gerente).action_convertir_en_conocimiento()['context']
        self.assertNotIn('default_contenido', contexto)
        self.assertNotIn('default_activo', contexto)

    def test_el_cron_existe_y_corre_de_noche(self):
        cron = self.env.ref('dcasa_conversaciones.ir_cron_buscar_respuestas')
        self.assertEqual((cron.interval_type, cron.interval_number, cron.active), ('days', 1, True))
        self.assertEqual(cron.model_id.model, 'dcasa.pregunta_pendiente')


@tagged('post_install', '-at_install')
class TestLeccionesAprendidas(JuanCase):

    def test_van_en_config_como_lista(self):
        self.ajustes.lecciones_aprendidas = (
            'Cuando pregunten por Yappy, di que una vendedora lo confirma\n\n  Siempre saluda por el nombre  \n')
        self.assertEqual(self.ajustes.como_json()['lecciones'], [
            'Cuando pregunten por Yappy, di que una vendedora lo confirma', 'Siempre saluda por el nombre'])

    def test_vacias_por_defecto(self):
        self.assertEqual(self.ajustes.como_json()['lecciones'], [])

    def test_maximo_20_lineas(self):
        self.ajustes.lecciones_aprendidas = '\n'.join(f'Lección {i}' for i in range(20))
        self.assertEqual(len(self.ajustes.como_json()['lecciones']), 20)
        with self.assertRaises(ValidationError):
            self.ajustes.lecciones_aprendidas = '\n'.join(f'Lección {i}' for i in range(21))

    def test_las_lineas_en_blanco_no_cuentan_para_el_maximo(self):
        self.ajustes.lecciones_aprendidas = '\n\n'.join(f'Lección {i}' for i in range(20))

    def test_cada_leccion_es_corta(self):
        with self.assertRaises(ValidationError):
            self.ajustes.lecciones_aprendidas = 'x' * 301

    def test_solo_gerencia_las_edita(self):
        self.ajustes.with_user(self.gerente).lecciones_aprendidas = 'Una lección'
        with self.assertRaises(AccessError):
            self.ajustes.with_user(self.vendedora).lecciones_aprendidas = 'Otra'


@tagged('post_install', '-at_install')
class TestProveedorDeIA(JuanCase):
    """La dueña elige el proveedor de IA desde Odoo; las claves viven solo en el Worker."""

    def test_valores_por_defecto(self):
        a = self.ajustes
        self.assertEqual((a.proveedor_ia, a.proveedor_respaldo_ia), ('anthropic', False))
        self.assertEqual((a.modelo_rapido, a.modelo_inteligente), ('claude-haiku-4-5', 'claude-sonnet-5-5'))
        self.assertEqual(a.presupuesto_ia_mensual_usd, 30)

    def test_config_trae_los_nombres_exactos(self):
        datos = self.ajustes.como_json()
        self.assertEqual(datos['proveedor_ia'], 'anthropic')
        self.assertIsNone(datos['proveedor_respaldo_ia'])
        self.assertEqual((datos['modelo_rapido'], datos['modelo_inteligente']),
                         ('claude-haiku-4-5', 'claude-sonnet-5-5'))
        self.assertEqual(set(datos['precios']), {'rapido', 'inteligente'})
        for nivel in datos['precios'].values():
            self.assertEqual(set(nivel), {'entrada', 'salida', 'cache'})
        self.assertEqual(datos['presupuesto_ia_mensual_usd'], 30)

    def test_los_precios_vacios_son_nulos_nunca_cifras_inventadas(self):
        self.assertEqual(self.ajustes.como_json()['precios'], {
            'rapido': {'entrada': None, 'salida': None, 'cache': None},
            'inteligente': {'entrada': None, 'salida': None, 'cache': None}})

    def test_los_precios_se_guardan_por_nivel(self):
        self.ajustes.write({
            'precio_rapido_entrada_usd_mtok': 1.0, 'precio_rapido_salida_usd_mtok': 5.0,
            'precio_inteligente_entrada_usd_mtok': 3.0, 'precio_inteligente_cache_usd_mtok': 0.3})
        self.assertEqual(self.ajustes.como_json()['precios'], {
            'rapido': {'entrada': 1.0, 'salida': 5.0, 'cache': None},
            'inteligente': {'entrada': 3.0, 'salida': None, 'cache': 0.3}})
        with self.assertRaises(ValidationError):
            self.ajustes.precio_rapido_salida_usd_mtok = -1

    def test_meta_con_su_modelo(self):
        self.ajustes.write({'proveedor_ia': 'meta', 'modelo_rapido': 'muse-spark-1.3',
                            'modelo_inteligente': 'muse-spark-1.3', 'proveedor_respaldo_ia': 'anthropic'})
        datos = self.ajustes.como_json()
        self.assertEqual((datos['proveedor_ia'], datos['proveedor_respaldo_ia']), ('meta', 'anthropic'))
        self.assertEqual((datos['modelo_rapido'], datos['modelo_inteligente']), ('muse-spark-1.3', 'muse-spark-1.3'))

    def test_al_cambiar_de_proveedor_los_modelos_pasan_a_los_suyos(self):
        # En el formulario (registro nuevo, como el onchange): al cambiar de proveedor llegan los suyos.
        formulario = self.env['dcasa.juan.ajustes'].new({'proveedor_ia': 'anthropic'})
        formulario.proveedor_ia = 'meta'
        self.assertEqual((formulario.modelo_rapido, formulario.modelo_inteligente),
                         ('muse-ember-1.1', 'muse-ember-1.1'))
        formulario.proveedor_ia = 'anthropic'
        self.assertEqual((formulario.modelo_rapido, formulario.modelo_inteligente),
                         ('claude-haiku-4-5', 'claude-sonnet-5-5'))
        # Guardando solo el proveedor (Brian, el MCP, una importación) pasa lo mismo.
        self.ajustes.proveedor_ia = 'meta'
        self.assertEqual((self.ajustes.modelo_rapido, self.ajustes.modelo_inteligente),
                         ('muse-ember-1.1', 'muse-ember-1.1'))

    def test_un_modelo_guardado_nunca_se_cambia_solo(self):
        # La dueña eligió Spark a mano: ni otro guardado ni un cambio en el respaldo lo pisan con el de fábrica.
        self.ajustes.write({'proveedor_ia': 'meta', 'modelo_rapido': 'muse-spark-1.2',
                            'modelo_inteligente': 'muse-spark-1.3'})
        self.ajustes.write({'proveedor_respaldo_ia': 'anthropic', 'presupuesto_ia_mensual_usd': 40})
        self.ajustes.proveedor_ia = 'meta'
        self.assertEqual((self.ajustes.modelo_rapido, self.ajustes.modelo_inteligente),
                         ('muse-spark-1.2', 'muse-spark-1.3'))
        self.assertEqual(self.ajustes.como_json()['modelo_rapido'], 'muse-spark-1.2')

    def test_los_modelos_por_defecto_de_cada_proveedor_viajan_en_config(self):
        por_defecto = self.ajustes.como_json()['modelos_por_defecto']
        self.assertEqual(por_defecto['anthropic'], {'rapido': 'claude-haiku-4-5', 'inteligente': 'claude-sonnet-5-5'})
        self.assertEqual(por_defecto['meta'], {'rapido': 'muse-ember-1.1', 'inteligente': 'muse-ember-1.1'},
                         'Meta: Muse Ember 1.1 (pedido del dueño, 2026-12-14)')
        self.assertEqual(por_defecto['openai'], {'rapido': '', 'inteligente': ''}, 'OpenAI: no se inventa un modelo')

    def test_el_respaldo_no_puede_ser_el_mismo(self):
        with self.assertRaises(ValidationError):
            self.ajustes.proveedor_respaldo_ia = 'anthropic'

    def test_hay_que_escribir_los_modelos(self):
        for valores in ({'modelo_rapido': ''}, {'modelo_inteligente': '   '}, {'modelo_rapido': 'dos palabras'}):
            with self.subTest(valores=valores), self.assertRaises(ValidationError):
                self.ajustes.write(valores)

    def test_aviso_de_los_modelos_contributor(self):
        self.assertFalse(self.ajustes.aviso_contributor)
        # Meta los retira el 16-12-2026: ya no se pueden elegir…
        for valores in ({'proveedor_ia': 'meta', 'modelo_rapido': 'muse-spark-1.3-contributor'},
                        {'proveedor_respaldo_ia': 'meta', 'modelo_inteligente_respaldo': 'muse-spark-1.2-contributor'}):
            with self.subTest(valores=valores), self.assertRaises(ValidationError) as error:
                self.ajustes.write(valores)
            self.assertIn('contributor', str(error.exception))
        # …pero uno que ya estaba guardado (de antes) no se cambia solo: se avisa en el formulario.
        self.ajustes.flush_recordset()
        self.env.cr.execute("UPDATE dcasa_juan_ajustes SET proveedor_ia = 'meta', "
                            "modelo_rapido = 'muse-spark-1.3-contributor' WHERE id = %s", [self.ajustes.id])
        self.ajustes.invalidate_recordset()
        self.assertTrue(self.ajustes.aviso_contributor)
        self.ajustes.presupuesto_ia_mensual_usd = 35   # guardar otra cosa no lo toca
        self.assertEqual(self.ajustes.modelo_rapido, 'muse-spark-1.3-contributor')
        arch = self.env['dcasa.juan.ajustes'].get_view(view_type='form')['arch']
        self.assertIn('contributor', arch)
        self.assertIn('Meta los retira', arch)

    def test_en_odoo_no_hay_claves_de_api(self):
        campos = self.env['dcasa.juan.ajustes']._fields
        for nombre, campo in campos.items():
            if campo.type in ('char', 'text') and nombre not in (
                    'nombre_publico', 'modelo_rapido', 'modelo_inteligente', 'modelo_rapido_respaldo',
                    'modelo_inteligente_respaldo'):
                self.assertNotRegex(nombre, r'(?i)(api|clave|key|secret|token)', nombre)
        self.assertFalse([n for n in campos if re.search(r'(?i)(api_?key|clave_api|secret)', n)])
        self.assertNotIn('sk-', json.dumps(self.ajustes.como_json()))

    def test_solo_gerencia_cambia_el_proveedor(self):
        self.ajustes.with_user(self.gerente).proveedor_ia = 'meta'
        with self.assertRaises(AccessError):
            self.ajustes.with_user(self.vendedora).proveedor_ia = 'openai'

