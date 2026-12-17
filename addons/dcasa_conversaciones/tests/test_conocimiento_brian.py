"""Brian/MCP mantiene el Conocimiento del bot como la pantalla (regla del dueño: todo lo del panel también por MCP).

``ver_conocimiento`` (lectura), ``ensenar_a_caleb``, ``cambiar_conocimiento`` y ``borrar_conocimiento`` (construcción):
solo Gerencia, como quien pide (sin sudo), con nota «por Brian» en el historial de la entrada. ``ensenar_a_caleb``
crea o actualiza el tema; ``borrar_conocimiento`` solo APAGA (reversible). Las automáticas (``socios`` y ``tienda``) se
apagan y se encienden, pero su contenido no se escribe. Los textos de las pruebas son inventados."""
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from ..models.herramientas_conocimiento import MAX_ENTRADAS, MAX_LETRAS_LISTA, MAX_RESPUESTA
from ..models.herramientas_juan import MAX_CONOCIMIENTO
from .common import JuanCase

HERRAMIENTAS = ('ver_conocimiento', 'ensenar_a_caleb', 'cambiar_conocimiento', 'borrar_conocimiento')


@tagged('post_install', '-at_install')
class TestConocimientoPorBrian(JuanCase):

    def brian(self, nombre, argumentos=None, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.gerente).ejecutar(
            nombre, argumentos or {}, canal='mcp')

    def ok(self, respuesta):
        self.assertTrue(respuesta.get('ok'), respuesta)
        return respuesta['datos']

    def error(self, respuesta):
        self.assertFalse(respuesta.get('ok'), respuesta)
        self.assertFalse(respuesta.get('requiere_confirmacion'), respuesta)
        return respuesta['error']

    def entrada(self, **valores):
        return self.env['dcasa.conocimiento'].create({'titulo': 'Zzprueba', 'contenido': 'Texto de prueba', **valores})

    def notas_de_brian(self, entrada):
        return entrada.message_ids.filtered(lambda m: 'por Brian' in (m.body or ''))

    # ------------------------------------------------------------------
    # Permisos
    # ------------------------------------------------------------------

    def test_solo_gerencia_las_ve_y_las_usa(self):
        catalogo = {h['name']: h for h in self.env['brian.herramientas'].with_user(self.gerente).catalogo()}
        self.assertEqual([catalogo[n]['nivel'] for n in HERRAMIENTAS], ['lectura'] + ['construccion'] * 3)
        entrada = self.entrada(titulo='Zzhorario de envíos')
        for usuario in (self.vendedora, self.interno, self.juan):
            with self.subTest(usuario=usuario.login):
                nombres = {h['name'] for h in self.env['brian.herramientas'].with_user(usuario).catalogo()}
                self.assertFalse(set(HERRAMIENTAS) & nombres)
                self.error(self.brian('ver_conocimiento', {}, usuario))
                self.error(self.brian('ensenar_a_caleb', {'tema': 'Zzotra', 'respuesta': 'x'}, usuario))
                self.error(self.brian('cambiar_conocimiento', {'entrada': str(entrada.id), 'activo': False}, usuario))
                self.error(self.brian('borrar_conocimiento', {'entrada': str(entrada.id)}, usuario))
        self.assertTrue(entrada.activo)
        self.assertFalse(self.env['dcasa.conocimiento'].search([('titulo', '=', 'Zzotra')]))

    def test_sin_gerencia_el_acceso_real_tambien_lo_frena(self):
        """Aunque alguien se saltara el catálogo, el método revisa el permiso como quien pide (sin sudo): la vendedora
        puede leer el modelo (lo consulta el chat) pero no es Gerencia."""
        entrada = self.entrada()
        Herramientas = self.env['brian.herramientas'].with_user(self.vendedora)
        with self.assertRaises(AccessError):
            Herramientas._h_ver_conocimiento()
        with self.assertRaises(AccessError):
            Herramientas._h_ensenar_a_caleb('Zzotra', 'Texto')
        with self.assertRaises(AccessError):
            Herramientas._h_cambiar_conocimiento(str(entrada.id), activo=False)
        with self.assertRaises(AccessError):
            Herramientas._h_borrar_conocimiento(str(entrada.id))
        self.assertTrue(entrada.activo)

    # ------------------------------------------------------------------
    # ver_conocimiento
    # ------------------------------------------------------------------

    def test_ver_sin_conocimiento_dice_como_empezar(self):
        datos = self.ok(self.brian('ver_conocimiento'))
        self.assertEqual((datos['total'], datos['entradas']), (0, []))
        self.assertIn('ensenar_a_caleb', datos['nota'])

    def test_ver_lista_y_busca(self):
        envios = self.entrada(titulo='Zzhorario de envíos', etiquetas='envío, delivery',
                              contenido='Lo pagado antes de la hora de corte sale ese día.')
        largo = 'Zztallas: ' + 'una talla por peso del bebé. ' * 40
        tallas = self.entrada(titulo='Zztallas de pañales', etiquetas='talla, tamaño', contenido=largo)
        vieja = self.entrada(titulo='Zzpromoción vieja', contenido='Ya no va.', activo=False)

        datos = self.ok(self.brian('ver_conocimiento'))
        ids = [f['id'] for f in datos['entradas']]
        self.assertEqual(sorted(ids), sorted((envios | tallas).ids), 'de fábrica, solo las activas')
        self.assertEqual((datos['total'], datos['activas_en_total'], datos['apagadas_en_total']), (2, 2, 1))
        self.assertIn('incluir_apagadas', datos['nota'])
        fila = next(f for f in datos['entradas'] if f['id'] == tallas.id)
        self.assertTrue(fila['contenido_recortado'])
        self.assertLessEqual(len(fila['contenido']), MAX_LETRAS_LISTA + 1)
        self.assertIn('recortado', datos['nota'])
        self.assertEqual(set(fila), {'id', 'titulo', 'activo', 'fuente', 'etiquetas', 'ultima_revision', 'contenido',
                                     'contenido_recortado', 'siempre_a_la_vista'})   # 2026-12-17
        self.assertEqual((fila['fuente'], fila['activo'], fila['etiquetas'], fila['siempre_a_la_vista']),
                         ('manual', True, 'talla, tamaño', False))
        self.assertTrue(datos['abrir']['accion'], 'botón a la pantalla Conocimiento del bot')

        con_apagadas = self.ok(self.brian('ver_conocimiento', {'incluir_apagadas': 'sí'}))
        self.assertIn(vieja.id, [f['id'] for f in con_apagadas['entradas']])
        self.assertEqual(con_apagadas['total'], 3)

        busqueda = self.ok(self.brian('ver_conocimiento', {'buscar': 'ENVIOS delivery'}))
        self.assertEqual([f['id'] for f in busqueda['entradas']], [envios.id])
        self.assertFalse(self.ok(self.brian('ver_conocimiento', {'buscar': 'zzhelicoptero'}))['entradas'])

        # Con el id o el título exacto (sin mirar mayúsculas ni acentos): la entrada entera.
        for buscar in (str(tallas.id), f'#{tallas.id}', 'ZZTALLAS DE PANALES'):
            with self.subTest(buscar=buscar):
                entera = self.ok(self.brian('ver_conocimiento', {'buscar': buscar}))
                self.assertTrue(entera['completo'])
                (fila,) = entera['entradas']
                self.assertEqual(fila['contenido'], largo)
                self.assertNotIn('contenido_recortado', fila)
                self.assertEqual(entera['abrir'], {'modelo': 'dcasa.conocimiento', 'res_id': tallas.id,
                                                   'titulo': 'Zztallas de pañales'})
        # Una apagada también se ve entera si se pide por su id.
        self.assertFalse(self.ok(self.brian('ver_conocimiento', {'buscar': str(vieja.id)}))['entradas'][0]['activo'])

    def test_ver_pone_tope_a_la_lista(self):
        for i in range(MAX_ENTRADAS + 2):
            self.entrada(titulo=f'Zztema {i:02d}')
        datos = self.ok(self.brian('ver_conocimiento'))
        self.assertEqual((datos['total'], datos['mostradas'], len(datos['entradas'])),
                         (MAX_ENTRADAS + 2, MAX_ENTRADAS, MAX_ENTRADAS))
        self.assertIn(f'Muestro {MAX_ENTRADAS} de {MAX_ENTRADAS + 2}', datos['nota'])

    def test_ver_una_automatica_da_el_texto_que_usa_el_asistente(self):
        tienda = self.env['dcasa.conocimiento'].create({'titulo': 'Zzdónde estamos', 'fuente': 'tienda',
                                                        'etiquetas': 'horario, whatsapp'})
        (fila,) = self.ok(self.brian('ver_conocimiento', {'buscar': str(tienda.id)}))['entradas']
        self.assertEqual(fila['fuente'], 'tienda')
        self.assertEqual(fila['contenido'], tienda.contenido_vigente)
        self.assertTrue(fila['contenido'])
        self.assertIn('no se escribe a mano', fila['se_arma_sola'])

    # ------------------------------------------------------------------
    # ensenar_a_caleb
    # ------------------------------------------------------------------

    def test_ensenar_crea_una_entrada_manual_activa_con_nota(self):
        datos = self.ok(self.brian('ensenar_a_caleb', {
            'tema': '  Zzcambios  de talla ', 'respuesta': 'Se cambia la caja cerrada dentro de la semana.',
            'como_preguntan': ['cambio', ' talla ', 'Cambio', 'devolución, cambiar']}))
        self.assertEqual(datos['accion'], 'creada')
        self.assertIn('Caleb', datos['mensaje'], 'el nombre sale de Ajustes de Juan')
        entrada = self.env['dcasa.conocimiento'].browse(datos['entrada']['id'])
        self.assertEqual((entrada.titulo, entrada.fuente, entrada.activo), ('Zzcambios de talla', 'manual', True))
        self.assertEqual(entrada.contenido, 'Se cambia la caja cerrada dentro de la semana.')
        self.assertEqual(entrada.etiquetas, 'cambio, talla, devolución, cambiar', 'sin vacías ni repetidas')
        self.assertEqual((entrada.create_uid, entrada.autor_id), (self.gerente, self.gerente), 'como quien pide')
        (nota,) = self.notas_de_brian(entrada)
        self.assertIn('Gerente Prueba', nota.body)
        self.assertEqual(nota.author_id, self.gerente.partner_id)
        self.assertEqual(datos['abrir']['res_id'], entrada.id)
        # Caleb ya la encuentra, sin despliegue: la consulta lee la base al momento.
        self.assertEqual(self.env['dcasa.conocimiento']._buscar('¿puedo cambiar la talla?', 3)[0][0], entrada)
        accion = self.env['brian.accion'].sudo().search([('herramienta', '=', 'ensenar_a_caleb')], limit=1)
        self.assertEqual((accion.estado, accion.canal), ('hecha', 'mcp'))

    def test_ensenar_el_mismo_tema_actualiza_en_vez_de_duplicar(self):
        existente = self.entrada(titulo='Zzhorario de Envíos', contenido='Antes de la 1.', etiquetas='envío hoy')
        Conocimiento = self.env['dcasa.conocimiento']
        antes = Conocimiento.search_count([])
        datos = self.ok(self.brian('ensenar_a_caleb', {
            'tema': 'zzHORARIO de envios', 'respuesta': 'Lo que se paga temprano sale el mismo día.',
            'como_preguntan': 'delivery, ENVÍO HOY'}))
        self.assertEqual((datos['accion'], datos['entrada']['id']), ('actualizada', existente.id))
        self.assertIn('actualicé', datos['mensaje'])
        self.assertEqual(Conocimiento.search_count([]), antes, 'no crea otra')
        self.assertEqual(existente.titulo, 'Zzhorario de Envíos', 'el tema se queda como estaba escrito')
        self.assertEqual(existente.contenido, 'Lo que se paga temprano sale el mismo día.', 'la respuesta reemplaza')
        self.assertEqual(existente.etiquetas, 'envío hoy, delivery', 'las formas de preguntar se suman sin repetir')
        self.assertIn('el contenido', self.notas_de_brian(existente).body)
        # Una apagada del mismo tema también se actualiza, y se enciende.
        existente.activo = False
        datos = self.ok(self.brian('ensenar_a_caleb', {'tema': 'Zzhorario de envíos', 'respuesta': 'Otra vez.'}))
        self.assertEqual((datos['accion'], existente.activo, existente.contenido), ('actualizada', True, 'Otra vez.'))
        self.assertIn('la encendió', ' '.join(self.notas_de_brian(existente).mapped('body')))
        self.assertEqual(Conocimiento.search_count([]), antes)
        # Lo mismo otra vez: lo dice sin escribir.
        mensajes = len(existente.message_ids)
        datos = self.ok(self.brian('ensenar_a_caleb', {'tema': 'ZZHORARIO DE ENVIOS', 'respuesta': ' Otra vez. ',
                                                       'como_preguntan': 'Delivery'}))
        self.assertEqual(datos['accion'], 'sin_cambios')
        self.assertIn('no cambié nada', datos['mensaje'])
        self.assertEqual(len(existente.message_ids), mensajes)

    def test_ensenar_con_varias_del_mismo_tema_usa_la_activa_o_pide_el_id(self):
        activa = self.entrada(titulo='Zzdoble')
        apagada = self.entrada(titulo='zzdoble', activo=False)
        datos = self.ok(self.brian('ensenar_a_caleb', {'tema': 'Zzdoble', 'respuesta': 'Nueva.'}))
        self.assertEqual(datos['entrada']['id'], activa.id)
        self.assertEqual(apagada.contenido, 'Texto de prueba')
        activa.activo = False
        error = self.error(self.brian('ensenar_a_caleb', {'tema': 'Zzdoble', 'respuesta': 'Otra.'}))
        self.assertIn(str(activa.id), error)
        self.assertIn(str(apagada.id), error)
        self.assertIn('cambiar_conocimiento', error)

    def test_ensenar_no_pisa_las_automaticas(self):
        tienda = self.env['dcasa.conocimiento'].create({'titulo': 'Zzdónde estamos', 'fuente': 'tienda'})
        error = self.error(self.brian('ensenar_a_caleb', {'tema': 'ZZDONDE ESTAMOS', 'respuesta': 'Texto inventado'}))
        self.assertIn('se arma sola', error)
        self.assertFalse(tienda.contenido)
        self.assertEqual(self.env['dcasa.conocimiento'].search_count([('titulo', 'ilike', 'zzdónde')]), 1)

    def test_ensenar_respeta_las_validaciones(self):
        Conocimiento = self.env['dcasa.conocimiento']
        antes = Conocimiento.search_count([])
        self.assertIn('Falta el contenido', self.error(self.brian('ensenar_a_caleb', {
            'tema': 'Zzvacía', 'respuesta': '   \n '})))
        self.assertIn(str(MAX_RESPUESTA), self.error(self.brian('ensenar_a_caleb', {
            'tema': 'Zzlarga', 'respuesta': 'x' * (MAX_RESPUESTA + 1)})))
        self.assertIn('tema', self.error(self.brian('ensenar_a_caleb', {'respuesta': 'Sin tema'})))
        self.assertIn('comas', self.error(self.brian('ensenar_a_caleb', {
            'tema': 'Zzrara', 'respuesta': 'x', 'como_preguntan': {'a': 1}})))
        self.assertEqual(Conocimiento.search_count([]), antes)
        self.ok(self.brian('ensenar_a_caleb', {'tema': 'Zzjusta', 'respuesta': 'x' * MAX_RESPUESTA}))

    # ------------------------------------------------------------------
    # borrar_conocimiento
    # ------------------------------------------------------------------

    def test_borrar_solo_apaga_y_se_puede_volver_a_encender(self):
        entrada = self.entrada(titulo='Zzpromoción vieja', contenido='Zzpromo de dos por uno.', etiquetas='zzpromo')
        Conocimiento = self.env['dcasa.conocimiento']
        antes = Conocimiento.search_count([])
        datos = self.ok(self.brian('borrar_conocimiento', {'entrada': 'ZZPROMOCION VIEJA'}))
        self.assertTrue(datos['quitada'])
        self.assertIn(f'cambiar_conocimiento(entrada={entrada.id}, activo=true)', datos['mensaje'])
        self.assertTrue(entrada.exists(), 'no se borra de la base')
        self.assertEqual(Conocimiento.search_count([]), antes)
        self.assertFalse(entrada.activo)
        self.assertFalse(Conocimiento._buscar('zzpromo', 3), 'Caleb deja de usarla al instante')
        (nota,) = self.notas_de_brian(entrada)
        self.assertIn('quedó apagada', nota.body)
        self.assertEqual(nota.author_id, self.gerente.partner_id)
        # Otra vez: ya estaba quitada, no escribe.
        mensajes = len(entrada.message_ids)
        otra = self.ok(self.brian('borrar_conocimiento', {'entrada': str(entrada.id)}))
        self.assertFalse(otra['quitada'])
        self.assertEqual(len(entrada.message_ids), mensajes)
        # Reversible.
        self.ok(self.brian('cambiar_conocimiento', {'entrada': str(entrada.id), 'activo': True}))
        self.assertEqual(Conocimiento._buscar('zzpromo', 3)[0][0], entrada)

    def test_borrar_una_automatica_la_apaga(self):
        socios = self.env['dcasa.conocimiento'].create({'titulo': 'Zzprograma socios', 'fuente': 'socios'})
        self.assertTrue(self.ok(self.brian('borrar_conocimiento', {'entrada': socios.id}))['quitada'])
        self.assertFalse(socios.activo)
        self.assertIn('No encontré', self.error(self.brian('borrar_conocimiento', {'entrada': 'Zzno existe'})))

    # ------------------------------------------------------------------
    # cambiar_conocimiento
    # ------------------------------------------------------------------

    def test_cambiar_el_contenido_por_id_o_titulo(self):
        entrada = self.entrada(titulo='Zzformas de pago', contenido='Solo Yappy.', etiquetas='pago')
        datos = self.ok(self.brian('cambiar_conocimiento', {
            'entrada': str(entrada.id), 'contenido': 'Yappy o transferencia.', 'etiquetas': 'pago, yappy'}))
        self.assertTrue(datos['cambiado'])
        self.assertEqual((entrada.contenido, entrada.etiquetas), ('Yappy o transferencia.', 'pago, yappy'))
        self.assertEqual(entrada.write_uid, self.gerente)
        (nota,) = self.notas_de_brian(entrada)
        self.assertIn('el contenido', nota.body)
        self.assertIn('las etiquetas', nota.body)
        # Por su título exacto, sin mirar mayúsculas ni acentos (un número entero también vale como id).
        self.ok(self.brian('cambiar_conocimiento', {'entrada': 'ZZFORMAS DE PAGO', 'titulo': 'Zzcómo pagar'}))
        self.assertEqual(entrada.titulo, 'Zzcómo pagar')
        self.ok(self.brian('cambiar_conocimiento', {'entrada': entrada.id, 'contenido': 'Con Yappy.'}))
        self.assertEqual(entrada.contenido, 'Con Yappy.')
        self.assertEqual(len(self.notas_de_brian(entrada)), 3)

    def test_si_nada_cambia_lo_dice_sin_escribir(self):
        entrada = self.entrada(titulo='Zzigual', contenido='Lo mismo.', etiquetas='uno, dos')
        mensajes = len(entrada.message_ids)
        datos = self.ok(self.brian('cambiar_conocimiento', {
            'entrada': 'Zzigual', 'contenido': ' Lo mismo. ', 'etiquetas': 'uno,dos', 'activo': True}))
        self.assertFalse(datos['cambiado'])
        self.assertIn('no cambié nada', datos['mensaje'])
        self.assertEqual(len(entrada.message_ids), mensajes)
        self.assertIn('Dime qué cambiar', self.error(self.brian('cambiar_conocimiento', {'entrada': 'Zzigual'})))

    def test_apagar_y_encender(self):
        entrada = self.entrada(titulo='Zzgarantía', contenido='La confirma una vendedora.', etiquetas='garantía')
        Conocimiento = self.env['dcasa.conocimiento']
        datos = self.ok(self.brian('cambiar_conocimiento', {'entrada': 'zzgarantia', 'activo': 'no'}))
        self.assertFalse(entrada.activo)
        self.assertIn('ya no la usa', datos['mensaje'])
        self.assertFalse(Conocimiento._buscar('zzgarantía', 3), 'el asistente ya no la encuentra')
        self.ok(self.brian('cambiar_conocimiento', {'entrada': str(entrada.id), 'activo': True}))
        self.assertTrue(entrada.activo)
        self.assertEqual(Conocimiento._buscar('zzgarantía', 3)[0][0], entrada)
        notas = ' '.join(self.notas_de_brian(entrada).mapped('body'))
        self.assertIn('la apagó', notas)
        self.assertIn('la encendió', notas)

    def test_las_automaticas_no_se_escriben_pero_se_apagan(self):
        Conocimiento = self.env['dcasa.conocimiento']
        tienda = Conocimiento.create({'titulo': 'Zzdónde estamos', 'fuente': 'tienda', 'etiquetas': 'horario'})
        socios = Conocimiento.create({'titulo': 'Zzprograma socios', 'fuente': 'socios', 'etiquetas': 'puntos'})
        for automatica in (tienda, socios):
            with self.subTest(fuente=automatica.fuente):
                error = self.error(self.brian('cambiar_conocimiento', {
                    'entrada': str(automatica.id), 'contenido': 'Texto inventado', 'activo': False}))
                self.assertIn('se arma sola', error)
                self.assertTrue(automatica.activo, 'con el error no se cambia nada')
                self.assertFalse(automatica.contenido)
                self.ok(self.brian('cambiar_conocimiento', {'entrada': str(automatica.id), 'activo': False}))
                self.assertFalse(automatica.activo)
                self.ok(self.brian('cambiar_conocimiento', {'entrada': str(automatica.id), 'activo': True,
                                                            'etiquetas': 'otra, más'}))
                self.assertEqual((automatica.activo, automatica.etiquetas), (True, 'otra, más'))

    def test_no_deja_dos_activas_con_el_mismo_titulo(self):
        activa = self.entrada(titulo='Zzenvío gratis')
        apagada = self.entrada(titulo='ZZENVIO GRATIS', activo=False)
        otra = self.entrada(titulo='Zzotro tema')
        self.assertIn(str(activa.id), self.error(self.brian('cambiar_conocimiento', {
            'entrada': str(apagada.id), 'activo': True})))
        self.assertFalse(apagada.activo)
        self.assertIn(str(activa.id), self.error(self.brian('cambiar_conocimiento', {
            'entrada': str(otra.id), 'titulo': 'zzenvio gratis'})))
        self.assertEqual(otra.titulo, 'Zzotro tema')
        # Por título, si una sola está activa, es esa.
        self.ok(self.brian('cambiar_conocimiento', {'entrada': 'zzenvío gratis', 'contenido': 'Nuevo.'}))
        self.assertEqual((activa.contenido, apagada.contenido), ('Nuevo.', 'Texto de prueba'))

    def test_entrada_que_no_existe_o_es_ambigua(self):
        self.assertIn('No encontré', self.error(self.brian('cambiar_conocimiento', {
            'entrada': 'Zzno existe', 'activo': False})))
        uno = self.entrada(titulo='Zzdoble', activo=False)
        dos = self.entrada(titulo='zzdoble', activo=False)
        error = self.error(self.brian('cambiar_conocimiento', {'entrada': 'Zzdoble', 'contenido': 'x'}))
        self.assertIn('varias', error)
        self.assertIn(str(uno.id), error)
        self.assertIn(str(dos.id), error)
        self.assertIn(str(MAX_RESPUESTA), self.error(self.brian('cambiar_conocimiento', {
            'entrada': str(uno.id), 'contenido': 'x' * (MAX_RESPUESTA + 1)})))
        self.assertEqual(uno.contenido, 'Texto de prueba')

    # ------------------------------------------------------------------
    # Los cuidados de la revisión (2026-12-08, traídos de D'CASA)
    # ------------------------------------------------------------------

    def test_no_escribe_mas_de_lo_que_el_asistente_lee(self):
        """El asistente lee solo las primeras MAX_CONOCIMIENTO letras de cada entrada: por Brian no se escribe más, y
        si una entrada de la pantalla se pasa, ver_conocimiento lo avisa."""
        self.assertLessEqual(MAX_RESPUESTA, MAX_CONOCIMIENTO)
        error = self.error(self.brian('ensenar_a_caleb', {'tema': 'Zzlarga',
                                                          'respuesta': 'x' * (MAX_CONOCIMIENTO + 1)}))
        self.assertIn('el asistente no lee más', error)
        larga = self.entrada(titulo='Zzlarga de la pantalla', contenido='x' * (MAX_CONOCIMIENTO + 10))
        fila = self.ok(self.brian('ver_conocimiento', {'buscar': str(larga.id)}))['entradas'][0]
        self.assertIn(str(MAX_CONOCIMIENTO), fila['asistente_no_lee_todo'])
        corta = self.entrada(titulo='Zzcorta')
        self.assertNotIn('asistente_no_lee_todo', self.ok(self.brian('ver_conocimiento', {
            'buscar': str(corta.id)}))['entradas'][0])

    def test_no_escribe_cifras_de_socios(self):
        """Las cifras del programa Socios salen solas de puntos.json (regla 1 de Socios): no se escriben a mano."""
        Conocimiento = self.env['dcasa.conocimiento']
        antes = Conocimiento.search_count([])
        for texto in ('Por cada $1 de compra gana 1 punto.', 'Las socias tienen 10 % de descuento.',
                      'Los socios tienen 10 % de descuento.', 'El canje empieza desde 500 pts.',
                      'Su referido le da 5.000 puntos.'):
            with self.subTest(texto=texto):
                self.assertIn('puntos.json', self.error(self.brian('ensenar_a_caleb', {
                    'tema': 'Zzsocios a mano', 'respuesta': texto})))
        self.assertEqual(Conocimiento.search_count([]), antes)
        entrada = self.entrada(titulo='Zzsocios')
        self.assertIn('puntos.json', self.error(self.brian('cambiar_conocimiento', {
            'entrada': str(entrada.id), 'contenido': 'Gane 2 puntos por dólar.'})))
        self.assertEqual(entrada.contenido, 'Texto de prueba')
        # Sin cifra del programa sí: hablar de Socios, un teléfono, «puntos de entrega» o un precio de envío.
        for texto in ('Para ser socio escríbanos al 6123-4567 y pregunte sus puntos por aquí.',
                      'Tenemos 2 puntos de entrega en Arraiján.', 'El envío a Arraiján cuesta $5.'):
            with self.subTest(texto=texto):
                self.ok(self.brian('cambiar_conocimiento', {'entrada': str(entrada.id), 'contenido': texto}))

    def test_devuelve_el_contenido_anterior_para_volver_atras(self):
        entrada = self.entrada(titulo='Zzhorario', contenido='Contestamos desde las 9.')
        datos = self.ok(self.brian('cambiar_conocimiento', {
            'entrada': str(entrada.id), 'contenido': 'Contestamos desde las 8.'}))
        self.assertEqual(datos['contenido_anterior'], 'Contestamos desde las 9.')
        datos = self.ok(self.brian('ensenar_a_caleb', {'tema': 'zzhorario', 'respuesta': 'Contestamos desde las 10.'}))
        self.assertEqual(datos['contenido_anterior'], 'Contestamos desde las 8.')
        self.assertEqual(entrada.contenido, 'Contestamos desde las 10.')
        datos = self.ok(self.brian('cambiar_conocimiento', {'entrada': str(entrada.id), 'etiquetas': 'hora'}))
        self.assertNotIn('contenido_anterior', datos, 'sin cambiar el contenido no hace falta')

    def test_avisa_si_la_entrada_espera_una_aprobacion(self):
        """Una entrada con la nota «PENDIENTE…» avisa al encenderla o al enseñarla."""
        pendiente = self.entrada(titulo='Zzgarantía', activo=False, nota='PENDIENTE DE APROBACIÓN DEL DUEÑO')
        datos = self.ok(self.brian('cambiar_conocimiento', {'entrada': str(pendiente.id), 'activo': True}))
        self.assertIn('pendiente', datos['aviso'])
        self.assertTrue(pendiente.activo)
        datos = self.ok(self.brian('ensenar_a_caleb', {'tema': 'Zzgarantía', 'respuesta': 'Cambio en 7 días.'}))
        self.assertIn('aviso', datos)
        sin_nota = self.entrada(titulo='Zzsin nota', activo=False)
        self.assertNotIn('aviso', self.ok(self.brian('cambiar_conocimiento', {
            'entrada': str(sin_nota.id), 'activo': True})))

    def test_un_agente_de_ia_no_cambia_lo_que_sabe_el_asistente(self):
        """Aunque sea de Gerencia y se le abran las herramientas por el parámetro, un agente de IA solo LEE el
        conocimiento: lo que el asistente les dice a las clientas lo cambia una persona."""
        agente = new_test_user(self.env, login='zz_agente_conocimiento', name='Agente Conocimiento',
                               groups='base.group_user,sales_team.group_sale_manager,dcasa_brian.group_agente_ia')
        self.assertTrue(agente._brian_es_agente())
        self.env['ir.config_parameter'].sudo().set_param('dcasa_brian.herramientas_agentes', ', '.join(HERRAMIENTAS))
        entrada = self.entrada(titulo='Zzhorario de envíos')
        nombres = {h['name'] for h in self.env['brian.herramientas'].with_user(agente).catalogo()}
        self.assertIn('ver_conocimiento', nombres)
        self.assertFalse({'ensenar_a_caleb', 'cambiar_conocimiento', 'borrar_conocimiento'} & nombres)
        for nombre, argumentos in (('ensenar_a_caleb', {'tema': 'Zzde agente', 'respuesta': 'x'}),
                                   ('cambiar_conocimiento', {'entrada': str(entrada.id), 'contenido': 'x'}),
                                   ('borrar_conocimiento', {'entrada': str(entrada.id)})):
            with self.subTest(herramienta=nombre):
                self.assertIn('no tienes permiso', self.error(self.brian(nombre, argumentos, agente)))
        self.assertEqual((entrada.contenido, entrada.activo), ('Texto de prueba', True))
        self.assertFalse(self.env['dcasa.conocimiento'].search([('titulo', '=', 'Zzde agente')]))
        # El motivo, el mismo que da la política si alguna vez se llegara a ejecutar.
        Agentes = self.env['brian.agentes']
        spec = self.env['brian.herramientas']._todas()['ensenar_a_caleb']
        self.assertIn('no cambia lo que sabe el asistente', Agentes.motivo_bloqueo(spec, {}))
        for nombre in ('ensenale_a_caleb', 'ensenar_a_andres', 'cambiar_conocimiento_web', 'borrar_conocimiento'):
            self.assertTrue(Agentes.motivo_bloqueo({'nombre': nombre, 'nivel': 'construccion'}), nombre)
        self.assertEqual(Agentes.motivo_bloqueo({'nombre': 'ver_conocimiento', 'nivel': 'lectura'}), '')
