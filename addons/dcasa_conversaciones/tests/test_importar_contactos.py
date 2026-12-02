"""``importar_contactos``: los ~1.750 contactos del CRM viejo de WhatsApp, por MCP, sin duplicar (2026-12-02).

La llave es el celular (con o sin 507; los de otro país, completos), lo que ya existe no se pisa, «No contactar» solo
se enciende, la misma tanda dos veces no cambia nada y «solo revisar» no escribe nada.
"""
from odoo.tests import new_test_user, tagged

from .common import JuanCase

ORIGEN = 'CRM viejo'


@tagged('post_install', '-at_install')
class TestImportarContactos(JuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin = cls.env.ref('base.user_admin')
        cls.Partner = cls.env['res.partner'].with_context(active_test=False)

    def importar(self, filas, solo_revisar=False, usuario=None, origen=ORIGEN):
        return self.env['brian.herramientas'].with_user(usuario or self.gerente).ejecutar(
            'importar_contactos', {'filas': filas, 'origen': origen, 'solo_revisar': solo_revisar}, canal='mcp')

    def ok(self, respuesta):
        self.assertTrue(respuesta.get('ok'), respuesta)
        return respuesta['datos']

    def conteo(self, datos):
        return {k: datos[k] for k in ('creados', 'actualizados', 'sin_cambios', 'omitidos', 'errores')}

    def fichas(self, llave):
        return self.Partner.search([('dcasa_telefono_llave', '=', llave)])

    def notas(self, ficha):
        return self.env['mail.message'].search([
            ('model', '=', 'res.partner'), ('res_id', '=', ficha.id), ('message_type', '=', 'comment'),
            ('subtype_id', '=', self.env.ref('mail.mt_note').id)])

    # -- Quién ----------------------------------------------------------------------------------------------------

    def test_solo_gerencia_y_administradores(self):
        especificacion = self.env['brian.herramientas']._todas()['importar_contactos']
        self.assertEqual(especificacion['nivel'], 'construccion')
        self.assertTrue(especificacion['privado'])
        self.assertEqual(especificacion['parametros']['filas']['maxItems'], 100)
        for usuario in (self.vendedora, self.interno):
            catalogo = {e['name'] for e in self.env['brian.herramientas'].with_user(usuario).catalogo()}
            self.assertNotIn('importar_contactos', catalogo, usuario.name)
            self.assertFalse(self.importar([{'celular': '6123-4501'}], usuario=usuario)['ok'])
        self.assertFalse(self.fichas('pa:61234501'))
        for usuario in (self.gerente, self.admin):
            catalogo = {e['name'] for e in self.env['brian.herramientas'].with_user(usuario).catalogo()}
            self.assertIn('importar_contactos', catalogo, usuario.name)

    # -- La llave: el celular ---------------------------------------------------------------------------------------

    def test_crea_y_no_duplica_con_o_sin_507(self):
        datos = self.ok(self.importar([
            {'nombre': 'Ana Pérez', 'celular': '6123-4501', 'segmento': 'VIP'},
            {'nombre': 'Ana con otro nombre', 'celular': '+507 6123 4501', 'segmento': 'Frecuente'},
            {'nombre': 'Beto', 'celular': '50761234502'},
        ]))
        self.assertEqual(self.conteo(datos), {'creados': 2, 'actualizados': 1, 'sin_cambios': 0, 'omitidos': 0,
                                              'errores': 0})
        ana = self.fichas('pa:61234501')
        self.assertEqual(len(ana), 1)
        self.assertEqual(ana.name, 'Ana Pérez', 'la segunda fila no le cambia el nombre')
        self.assertEqual(sorted(ana.category_id.mapped('name')), ['CRM viejo: Frecuente', 'CRM viejo: VIP'])
        self.assertEqual(ana.dcasa_creado_por, 'importado: CRM viejo')
        self.assertEqual(ana.create_uid, self.gerente, 'queda quién la cargó')
        self.assertEqual(sorted(datos['etiquetas_nuevas']), ['CRM viejo: Frecuente', 'CRM viejo: VIP'])
        self.assertEqual(len(self.fichas('pa:61234502')), 1)

    def test_los_de_otro_pais_van_completos_y_no_se_confunden_con_panama(self):
        panama = self.Partner.create({'name': 'Panameña', 'phone': '6123-4599'})
        datos = self.ok(self.importar([
            {'nombre': 'Colombiana', 'celular': '+57 300 6123 4599'},
            {'nombre': 'Venezolano', 'celular': '58 412 1234567'},
            {'nombre': 'Venezolano otra vez', 'celular': '00584121234567', 'segmento': 'Exterior'},
        ]))
        self.assertEqual((datos['creados'], datos['actualizados']), (2, 1))
        colombiana = self.fichas('intl:5730061234599')
        self.assertEqual((colombiana.name, colombiana.phone), ('Colombiana', '+5730061234599'))
        self.assertNotEqual(colombiana, panama)
        self.assertEqual(len(self.fichas('intl:584121234567')), 1)
        self.assertEqual(panama.name, 'Panameña')

    def test_lo_que_no_se_entiende_se_omite_con_su_motivo(self):
        datos = self.ok(self.importar([
            {'nombre': 'Sin número', 'celular': 'no tiene'},
            {'nombre': 'Muy corto', 'celular': '1234'},
            {'nombre': 'Campo raro', 'celular': '6123-4503', 'correo': 'x@y.com'},
            'esto no es un contacto',
            {'nombre': 'Marca rara', 'celular': '6123-4504', 'no_contactar': 'tal vez'},
            {'celular': '6123-4505'},
        ]))
        self.assertEqual(self.conteo(datos), {'creados': 1, 'actualizados': 0, 'sin_cambios': 0, 'omitidos': 5,
                                              'errores': 0})
        motivos = {d['fila']: d['motivo'] for d in datos['detalle_omitidos']}
        self.assertEqual(motivos[1], 'celular inválido')
        self.assertEqual(motivos[2], 'celular inválido')
        self.assertIn('correo', motivos[3])
        self.assertIn('no es un contacto', motivos[4])
        self.assertIn('no_contactar', motivos[5])
        self.assertTrue(all('6123' not in d['celular'] for d in datos['detalle_omitidos']), 'el celular, tapado')
        sin_nombre = self.fichas('pa:61234505')
        self.assertEqual(sin_nombre.name, 'CRM viejo +507 6123-4505', 'sin nombre: uno provisional')

    def test_el_celular_de_alguien_del_equipo_no_se_toca(self):
        cajera = new_test_user(self.env, login='importar_cajera', name='Cajera', groups='base.group_user')
        cajera.partner_id.phone = '6123-4506'
        datos = self.ok(self.importar([{'nombre': 'Cliente', 'celular': '6123-4506', 'segmento': 'VIP',
                                         'no_contactar': True}]))
        self.assertEqual((datos['omitidos'], datos['creados']), (1, 0))
        self.assertIn('equipo', datos['detalle_omitidos'][0]['motivo'])
        self.assertFalse(cajera.partner_id.category_id)
        self.assertFalse(cajera.partner_id.dcasa_no_contactar)

    # -- Lo que existe no se pisa -----------------------------------------------------------------------------------

    def test_a_una_ficha_existente_solo_se_le_agrega(self):
        karen = self.Partner.create({'name': 'Karen Real', 'phone': '6123-4507', 'email': 'karen@ejemplo.com',
                                     'street': 'Calle 50'})
        datos = self.ok(self.importar([{
            'nombre': 'Otro Nombre', 'celular': '50761234507', 'segmento': 'Mayorista',
            'nota': 'Compra pañales etapa 3 cada mes.\x00 <script>alert(1)</script>'}]))
        self.assertEqual(datos['actualizados'], 1)
        self.assertEqual((karen.name, karen.email, karen.street), ('Karen Real', 'karen@ejemplo.com', 'Calle 50'))
        self.assertEqual(karen.category_id.mapped('name'), ['CRM viejo: Mayorista'])
        (nota,) = self.notas(karen)
        self.assertIn('Compra pañales etapa 3 cada mes.', nota.body)
        self.assertIn('Importado de CRM viejo', nota.body)
        self.assertNotIn('<script>', nota.body, 'lo que llega es dato: se guarda escapado')
        self.assertEqual(nota.author_id, self.gerente.partner_id)

    def test_no_contactar_solo_se_enciende(self):
        apagada = self.Partner.create({'name': 'Quiere ofertas', 'phone': '6123-4508'})
        encendida = self.Partner.create({'name': 'No le escriban', 'phone': '6123-4509', 'dcasa_no_contactar': True})
        datos = self.ok(self.importar([
            {'celular': '6123-4508', 'no_contactar': True, 'motivo_no_contactar': 'Pidió que no le escribieran'},
            {'celular': '6123-4509', 'no_contactar': False},
            {'celular': '6123-4510', 'no_contactar': 'sí', 'nombre': 'Nueva sin mensajes'},
        ]))
        self.assertEqual((datos['actualizados'], datos['sin_cambios'], datos['creados']), (1, 1, 1))
        self.assertTrue(apagada.dcasa_no_contactar)
        self.assertTrue(encendida.dcasa_no_contactar, 'false en la fila no la apaga')
        self.assertTrue(self.fichas('pa:61234510').dcasa_no_contactar)
        self.assertTrue(any('No contactar: Pidió que no le escribieran' in m.body for m in self.notas(apagada)))

    # -- Idempotente, revisar sin escribir, tope -------------------------------------------------------------------

    def tanda(self):
        self.Partner.create({'name': 'Ya estaba', 'phone': '6123-4511'})
        return [
            {'nombre': 'Nueva', 'celular': '6123-4512', 'segmento': 'VIP', 'nota': 'Vino por Instagram.'},
            {'nombre': 'Otro nombre', 'celular': '6123-4511', 'segmento': 'Frecuente', 'no_contactar': True,
             'motivo_no_contactar': 'Se mudó'},
            {'nombre': 'Inválido', 'celular': '12'},
        ]

    def test_la_misma_tanda_dos_veces_no_cambia_nada(self):
        filas = self.tanda()
        primera = self.ok(self.importar(filas))
        self.assertEqual(self.conteo(primera), {'creados': 1, 'actualizados': 1, 'sin_cambios': 0, 'omitidos': 1,
                                                'errores': 0})
        fichas = self.Partner.search_count([])
        mensajes = self.env['mail.message'].search_count([('model', '=', 'res.partner')])
        etiquetas = self.env['res.partner.category'].search_count([])
        segunda = self.ok(self.importar(filas))
        self.assertEqual(self.conteo(segunda), {'creados': 0, 'actualizados': 0, 'sin_cambios': 2, 'omitidos': 1,
                                                'errores': 0})
        self.assertEqual(segunda['etiquetas_nuevas'], [])
        self.assertEqual(self.Partner.search_count([]), fichas)
        self.assertEqual(self.env['mail.message'].search_count([('model', '=', 'res.partner')]), mensajes)
        self.assertEqual(self.env['res.partner.category'].search_count([]), etiquetas)

    def test_solo_revisar_no_escribe_nada_y_dice_lo_mismo_que_hara(self):
        filas = self.tanda()
        fichas = self.Partner.search_count([])
        mensajes = self.env['mail.message'].search_count([])
        etiquetas = self.env['res.partner.category'].search_count([])
        revision = self.ok(self.importar(filas, solo_revisar=True))
        self.assertEqual(self.Partner.search_count([]), fichas)
        self.assertEqual(self.env['mail.message'].search_count([]), mensajes)
        self.assertEqual(self.env['res.partner.category'].search_count([]), etiquetas)
        self.assertEqual(sorted(revision['etiquetas_nuevas']), ['CRM viejo: Frecuente', 'CRM viejo: VIP'])
        self.assertIn('no se escribió nada', revision['nota'])
        (nueva,) = revision['muestra']['creados']
        self.assertEqual((nueva['nombre'], nueva['celular']), ('Nueva', '+507 ••••-4512'))
        (vieja,) = revision['muestra']['actualizados']
        self.assertEqual(vieja['nombre'], 'Ya estaba', 'se ve con su nombre de siempre')
        self.assertEqual(vieja['cambios'], ['etiqueta «CRM viejo: Frecuente»', 'No contactar', 'nota'])
        hecho = self.ok(self.importar(filas))
        self.assertEqual(self.conteo(hecho), self.conteo(revision))
        self.assertNotIn('muestra', hecho)

    def test_la_muestra_es_de_cinco_por_resultado(self):
        filas = [{'nombre': f'Cliente {n}', 'celular': f'6123-46{n:02d}'} for n in range(8)]
        revision = self.ok(self.importar(filas, solo_revisar=True))
        self.assertEqual(revision['creados'], 8)
        self.assertEqual(len(revision['muestra']['creados']), 5)

    def test_cien_filas_como_maximo(self):
        respuesta = self.importar([{'celular': f'6200{n:04d}'} for n in range(101)])
        self.assertFalse(respuesta['ok'])
        self.assertIn('el máximo es 100', respuesta['error'])
        self.assertFalse(self.importar([], solo_revisar=True)['ok'])
        self.assertIn('origen', self.importar([{'celular': '6123-4513'}], origen='  ')['error'])
        self.assertIn('solo_revisar', self.importar([{'celular': '6123-4513'}], solo_revisar='quizás')['error'])

    def test_la_auditoria_no_guarda_nombres_ni_celulares(self):
        self.ok(self.importar([{'nombre': 'Lucía Privada', 'celular': '6123-4514', 'nota': 'Vive en Arraiján'}]))
        accion = self.env['brian.accion'].sudo().search([('herramienta', '=', 'importar_contactos')],
                                                        order='id desc', limit=1)
        self.assertEqual((accion.estado, accion.nivel, accion.canal), ('hecha', 'construccion', 'mcp'))
        for privado in ('Lucía', '6123', 'Arraiján'):
            self.assertNotIn(privado, accion.argumentos)
            self.assertNotIn(privado, accion.resultado or '')
        self.assertIn(ORIGEN, accion.argumentos)
