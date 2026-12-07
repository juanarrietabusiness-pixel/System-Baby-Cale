"""La pantalla «Agentes de IA» (2026-12-06): crear, ver y quitar agentes y sus llaves.

* Crear un agente: el usuario técnico (interno, sin contraseña ni correo de verdad, con los grupos de su tipo) y UNA
  llave de alcance «brian» que vence cuando se dijo (por omisión 30 días; máximo un año).
* La llave se ve UNA sola vez: no queda en ningún campo, mensaje, registro ni log.
* Renovar (llave nueva y se va la vieja), quitar (todas) y desactivar (se archiva, no se borra).
* Todo lo comprueba el servidor: Gerencia y administración sí; una vendedora no; un agente nunca (ni con los grupos de
  Gerencia y administración). Reanudar a los agentes es solo de Gerencia.
* La llave creada SÍ pasa el controlador del MCP y una global no.
"""
import json
from datetime import datetime, time, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_brian.models.agente_ia import DIAS_MAXIMO, DIAS_POR_OMISION
from odoo.addons.dcasa_brian.models.agente_ia_asistentes import NOMBRE_EN_EL_CLIENTE
from odoo.addons.dcasa_brian.models.herramientas_comun import hoy_en_panama
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import SQL
from odoo.tools.misc import file_path

TABLAS_A_REVISAR = ('brian\\_%', 'mail\\_%', 'res\\_users%', 'res\\_partner%', 'ir\\_logging', 'ir\\_attachment',
                    'ir\\_config\\_parameter', 'bus\\_bus')


def usuario_de(env, login, grupos):
    return new_test_user(env, login=login, name=login.replace('_', ' ').title(),
                         groups=f'base.group_user,{grupos}', password=login)


class _Base:
    """Los usuarios y ayudas que comparten todas las pruebas."""

    @classmethod
    def usuarios(cls):
        cls.gerente = usuario_de(cls.env, 'pa_gerente', 'sales_team.group_sale_manager')
        cls.administrador = usuario_de(cls.env, 'pa_admin', 'base.group_system')    # administra, pero NO es Gerencia
        cls.jefe = usuario_de(cls.env, 'pa_jefe', 'sales_team.group_sale_manager,base.group_system')
        cls.vendedora = usuario_de(cls.env, 'pa_vendedora', 'dcasa_base.group_vendedora')
        cls.agente = usuario_de(cls.env, 'pa_agente', 'dcasa_brian.group_agente_ia')
        # Un agente con TODOS los permisos de un jefe: Gerencia y administración (para ver que no le sirven).
        cls.jefe_agente = usuario_de(
            cls.env, 'pa_jefe_agente', 'dcasa_base.group_gerencia,base.group_system,dcasa_brian.group_agente_ia')
        cls.Llaves = cls.env['res.users.apikeys']

    def asistente(self, usuario, nombre='Grok Bot', tipo='gerencia', dias=DIAS_POR_OMISION):
        return self.env['brian.agente.ia.crear'].with_user(usuario).create({
            'nombre': nombre, 'tipo': tipo, 'vence': hoy_en_panama() + timedelta(days=dias)})

    def crear_agente(self, usuario=None, **kwargs):
        """Crea un agente con el asistente. Devuelve (la acción que muestra la llave, la llave, la ficha)."""
        usuario = usuario or self.gerente
        accion = self.asistente(usuario, **kwargs).action_crear()
        llave = accion['context']['default_llave']
        ficha = self.env['brian.agente.ia'].sudo().search([('name', '=', accion['context']['default_agente'])],
                                                           order='id desc', limit=1)
        return accion, llave, ficha

    def llave_global_de(self, usuario, nombre='Global puesta a mano'):
        """Una llave global en el usuario de un agente, como las que ya existían de antes: hoy ``_generate`` no deja
        crearla (``models/apikeys.py``), así que se permite solo mientras se crea."""
        with patch.object(type(self.Llaves), '_brian_llave_global_permitida', lambda s: True):
            return self.Llaves.with_user(usuario).sudo()._generate(
                None, nombre, fields.Datetime.now() + timedelta(days=1))

    def llaves_de(self, usuario):
        return self.Llaves.sudo().search([('user_id', '=', usuario.id)])

    def eventos(self, tipo=None):
        dominio = [('tipo', '=', tipo)] if tipo else []
        return self.env['brian.agente.ia.evento'].sudo().search(dominio, order='id')

    def usuario_de_la_llave(self, llave, alcance='brian'):
        return self.Llaves._check_credentials(scope=alcance, key=llave)

    def panel(self, usuario):
        accion = self.env['brian.agente.ia.panel'].with_user(usuario).action_abrir()
        return self.env['brian.agente.ia.panel'].with_user(usuario).browse(accion['res_id'])


@tagged('post_install', '-at_install')
class TestCrearAgente(_Base, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usuarios()

    def test_crea_el_usuario_tecnico_con_su_llave_del_mcp(self):
        accion, llave, ficha = self.crear_agente(nombre='Grok Bot')
        usuario = ficha.user_id
        # Interno (no portal ni compartido), activo, sin contraseña ni correo de verdad.
        self.assertEqual(usuario.name, 'Grok Bot')
        self.assertTrue(usuario.active)
        self.assertFalse(usuario.share)
        self.assertTrue(usuario._is_internal())
        self.assertEqual(usuario.login, 'agente-grok-bot@agentes.invalid')
        self.assertFalse(usuario.email)
        self.assertEqual(usuario.notification_type, 'inbox')
        self.env.cr.execute('SELECT password FROM res_users WHERE id = %s', [usuario.id])
        self.assertFalse(self.env.cr.fetchone()[0], 'sin contraseña usable: no entra por la web')
        self.assertEqual(usuario.create_uid, self.gerente, 'queda a nombre de quien lo creó')
        # Es agente de gerencia o administración: el grupo de agente y el rol Gerencia, nunca administrador del sistema.
        self.assertTrue(usuario._brian_es_agente())
        self.assertTrue(usuario.has_group('dcasa_brian.group_agente_ia'))
        self.assertTrue(usuario.has_group('dcasa_base.group_gerencia'))
        self.assertFalse(usuario.has_group('base.group_system'), 'nunca administrador del sistema')
        self.assertEqual(ficha.tipo, 'gerencia')
        # UNA llave, de alcance «brian», que vence al final del día escogido (hora de Panamá).
        llaves = self.llaves_de(usuario)
        self.assertEqual(len(llaves), 1)
        self.assertEqual(llaves.scope, 'brian')
        dia = hoy_en_panama() + timedelta(days=DIAS_POR_OMISION)
        self.assertEqual(llaves.expiration_date, datetime.combine(dia + timedelta(days=1), time(4, 59, 59)))
        self.assertEqual(self.usuario_de_la_llave(llave), usuario.id)
        self.assertFalse(self.usuario_de_la_llave(llave, 'rpc'), 'una llave del MCP no abre el resto de la API')
        self.assertEqual(ficha.estado_llave, 'vigente')
        self.assertEqual(ficha.llave_vence, llaves.expiration_date)
        # Queda en el libro: quién y cuándo, sin secretos.
        movimiento = self.eventos('creado')
        self.assertEqual((len(movimiento), movimiento.create_uid, movimiento.agente_id), (1, self.gerente, ficha))
        self.assertIn(usuario.login, movimiento.detalle)
        self.assertNotIn(llave, movimiento.detalle)

    def test_solo_hay_el_agente_de_gerencia_o_administracion(self):
        """En esta instalación hay un solo tipo de agente: el de gerencia o administración (sin colas de casos)."""
        from odoo.addons.dcasa_brian.models.agente_ia import grupos_del_tipo  # noqa: PLC0415
        opciones = self.env['brian.agente.ia.crear']._fields['tipo'].selection
        self.assertEqual([clave for clave, _etiqueta in opciones], ['gerencia'])
        self.assertEqual(self.env['brian.agente.ia.crear'].with_user(self.gerente).default_get(['tipo'])['tipo'],
                         'gerencia')
        with self.assertRaises(UserError):
            grupos_del_tipo(self.env, 'zona')

    def test_la_llave_vence_a_los_30_dias_por_omision_y_nunca_pasa_de_un_ano(self):
        por_omision = self.env['brian.agente.ia.crear'].with_user(self.gerente).default_get(['vence'])['vence']
        self.assertEqual(por_omision, hoy_en_panama() + timedelta(days=30))
        usuarios_antes = self.env['res.users'].with_context(active_test=False).search_count([])
        for dias, mensaje in ((-1, 'antes de hoy'), (DIAS_MAXIMO + 1, 'un año')):
            with self.subTest(dias=dias), self.assertRaises(UserError) as error:
                self.asistente(self.gerente, nombre=f'Agente {dias}', dias=dias).action_crear()
            self.assertIn(mensaje, str(error.exception))
        self.assertEqual(self.env['res.users'].with_context(active_test=False).search_count([]), usuarios_antes,
                         'un error no deja un usuario a medias')
        # Hoy y dentro de exactamente un año sí.
        for dias in (0, DIAS_MAXIMO):
            with self.subTest(dias=dias):
                _accion, llave, ficha = self.crear_agente(nombre=f'Vale {dias}', dias=dias)
                llaves = self.llaves_de(ficha.user_id)
                dia = hoy_en_panama() + timedelta(days=dias)
                self.assertEqual(llaves.expiration_date, datetime.combine(dia + timedelta(days=1), time(4, 59, 59)))
                self.assertEqual(self.usuario_de_la_llave(llave), ficha.user_id.id)

    def test_el_nombre_se_limpia_y_el_correo_tecnico_no_se_repite(self):
        _a, _l, uno = self.crear_agente(nombre='  Ñandú   Bot  ')
        self.assertEqual(uno.name, 'Ñandú Bot')
        self.assertEqual(uno.login, 'agente-nandu-bot@agentes.invalid')
        # El mismo nombre de un agente activo se rechaza (no se confunden); desactivado, se puede repetir.
        with self.assertRaises(UserError):
            self.asistente(self.gerente, nombre='ñandú bot').action_crear()
        uno.with_user(self.gerente).action_desactivar()
        _a, _l, otro = self.crear_agente(nombre='Ñandú Bot')
        self.assertEqual(otro.login, 'agente-nandu-bot-2@agentes.invalid')
        for malo in ('', ' ', 'X', 'a' * 61):
            with self.subTest(nombre=malo), self.assertRaises(UserError):
                self.asistente(self.gerente, nombre=malo).action_crear()

    def test_un_tipo_que_no_existe_se_rechaza(self):
        from odoo.addons.dcasa_brian.models.agente_ia import grupos_del_tipo  # noqa: PLC0415
        for tipo in (False, '', 'administrador_del_sistema'):
            with self.subTest(tipo=tipo), self.assertRaises(UserError):
                grupos_del_tipo(self.env, tipo)

    def test_administracion_tambien_crea(self):
        _accion, llave, ficha = self.crear_agente(self.administrador, nombre='Hecho por administración')
        self.assertEqual(ficha.user_id.create_uid, self.administrador)
        self.assertEqual(self.usuario_de_la_llave(llave), ficha.user_id.id)


@tagged('post_install', '-at_install')
class TestLaLlaveSeVeUnaVez(_Base, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usuarios()

    def test_la_llave_viaja_solo_en_la_accion_que_la_muestra(self):
        accion, llave, ficha = self.crear_agente(nombre='Una Vez')
        self.assertEqual(accion['res_model'], 'brian.agente.ia.llave')
        self.assertEqual(accion['target'], 'new')
        self.assertRegex(llave, r'^[0-9a-f]{40}$')
        # El formulario la muestra desde el contexto de ESA acción…
        Muestra = self.env['brian.agente.ia.llave'].with_user(self.gerente)
        datos = Muestra.with_context(**accion['context']).default_get(['llave', 'agente', 'vence_texto', 'url'])
        self.assertEqual(datos['llave'], llave)
        self.assertEqual(datos['agente'], 'Una Vez')
        self.assertEqual(datos['vence_texto'], (hoy_en_panama() + timedelta(days=30)).strftime('%d/%m/%Y'))
        self.assertTrue(datos['url'].endswith('/brian/mcp'))
        # …y sin ese contexto no hay nada que mostrar: ninguna otra pantalla la devuelve.
        self.assertEqual(Muestra.default_get(['llave']), {})
        self.assertNotIn('llave', ficha._fields, 'la ficha no tiene un campo con la llave')

    def test_no_queda_en_ningun_campo_mensaje_registro_ni_log(self):
        with self.assertLogs('odoo', 'INFO') as registro:
            _accion, llave, ficha = self.crear_agente(nombre='Sin Rastro')
            asistente = self.env['brian.agente.ia.renovar'].with_user(self.gerente).create({
                'agente_id': ficha.id, 'vence': hoy_en_panama() + timedelta(days=10)})
            nueva = asistente.action_renovar()['context']['default_llave']
        self.assertNotIn(llave, '\n'.join(registro.output), 'nada de la llave en los logs')
        self.assertNotIn(nueva, '\n'.join(registro.output))
        self.env.flush_all()
        encontrados = []
        self.env.cr.execute(SQL(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public' "
            "AND data_type IN ('character varying', 'text', 'json', 'jsonb') AND table_name LIKE ANY(%s)",
            list(TABLAS_A_REVISAR)))
        for tabla, columna in self.env.cr.fetchall():
            for secreto in (llave, nueva):
                self.env.cr.execute(SQL('SELECT count(*) FROM %s WHERE %s::text LIKE %s', SQL.identifier(tabla),
                                        SQL.identifier(columna), f'%{secreto}%'))
                if self.env.cr.fetchone()[0]:
                    encontrados.append((tabla, columna))
        self.assertFalse(encontrados, f'La llave quedó escrita en: {encontrados}')
        # Y los movimientos que dejó la pantalla tampoco la traen.
        for movimiento in self.eventos():
            self.assertNotIn(llave, movimiento.detalle or '')
            self.assertNotIn(nueva, movimiento.detalle or '')

    def test_los_modelos_de_la_pantalla_no_tienen_donde_guardarla(self):
        """El modelo que la muestra es abstracto (sin tabla); ningún campo de los demás puede traerla."""
        Llave = self.env['brian.agente.ia.llave']
        self.assertTrue(Llave._abstract)
        for nombre in ('brian.agente.ia', 'brian.agente.ia.evento', 'brian.agente.ia.panel', 'brian.agente.ia.crear',
                       'brian.agente.ia.renovar'):
            for campo in self.env[nombre]._fields:
                self.assertNotIn(campo, ('llave', 'key', 'clave', 'token', 'secreto'), f'{nombre}.{campo}')


@tagged('post_install', '-at_install')
class TestRenovarQuitarDesactivar(_Base, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usuarios()

    def renovar(self, ficha, usuario, dias=30):
        accion = ficha.with_user(usuario).action_renovar_llave()
        self.assertEqual(accion['res_model'], 'brian.agente.ia.renovar')
        asistente = self.env['brian.agente.ia.renovar'].with_user(usuario).with_context(**accion['context']).create({
            'agente_id': ficha.id, 'vence': hoy_en_panama() + timedelta(days=dias)})
        return asistente.action_renovar()['context']['default_llave']

    def test_renovar_crea_una_llave_nueva_y_revoca_la_vieja(self):
        _accion, vieja, ficha = self.crear_agente(nombre='Renovable')
        global_ = self.llave_global_de(ficha.user_id)
        self.assertEqual(self.usuario_de_la_llave(global_), ficha.user_id.id)
        nueva = self.renovar(ficha, self.administrador, dias=90)
        self.assertNotEqual(nueva, vieja)
        self.assertFalse(self.usuario_de_la_llave(vieja), 'la vieja deja de servir')
        self.assertFalse(self.usuario_de_la_llave(global_), 'también se va una global: la llave del agente es una')
        self.assertEqual(self.usuario_de_la_llave(nueva), ficha.user_id.id)
        llaves = self.llaves_de(ficha.user_id)
        self.assertEqual((len(llaves), llaves.scope), (1, 'brian'))
        dia = hoy_en_panama() + timedelta(days=90)
        self.assertEqual(llaves.expiration_date, datetime.combine(dia + timedelta(days=1), time(4, 59, 59)))
        movimiento = self.eventos('renovada')
        self.assertEqual((len(movimiento), movimiento.create_uid), (1, self.administrador))
        self.assertIn('Se quitaron 2 llaves anteriores', movimiento.detalle)
        self.assertNotIn(nueva, movimiento.detalle)
        self.assertNotIn(vieja, movimiento.detalle)

    def test_renovar_con_una_fecha_mala_no_toca_la_llave_de_ahora(self):
        _accion, llave, ficha = self.crear_agente(nombre='Intacta')
        for dias in (-1, DIAS_MAXIMO + 1):
            with self.subTest(dias=dias), self.assertRaises(UserError):
                self.renovar(ficha, self.gerente, dias=dias)
        self.assertEqual(self.usuario_de_la_llave(llave), ficha.user_id.id)
        self.assertEqual(len(self.llaves_de(ficha.user_id)), 1)

    def test_quitar_la_llave_revoca_todas_y_el_agente_se_queda(self):
        _accion, llave, ficha = self.crear_agente(nombre='Sin Llave')
        global_ = self.llave_global_de(ficha.user_id)
        self.assertEqual(ficha.estado_llave, 'vigente')
        self.assertEqual(ficha.llaves_globales, 1)
        aviso = ficha.with_user(self.gerente).action_quitar_llaves()
        self.assertEqual((aviso['tag'], aviso['params']['type']), ('display_notification', 'success'))
        self.assertFalse(self.llaves_de(ficha.user_id))
        self.assertFalse(self.usuario_de_la_llave(llave))
        self.assertFalse(self.usuario_de_la_llave(global_))
        self.assertTrue(ficha.user_id.active, 'el usuario sigue: solo se quitó la llave')
        ficha.invalidate_recordset()
        self.assertEqual((ficha.estado_llave, ficha.llaves_vigentes, ficha.llave_vence), ('sin_llave', 0, False))
        movimiento = self.eventos('quitada')
        self.assertEqual((len(movimiento), movimiento.create_uid), (1, self.gerente))
        self.assertIn('2 llaves', movimiento.detalle)
        # Sin llaves no pasa nada: se avisa.
        otra_vez = ficha.with_user(self.gerente).action_quitar_llaves()
        self.assertIn('no tenía llaves', otra_vez['params']['message'])

    def test_una_llave_global_sola_se_ve_como_tal(self):
        _accion, _llave, ficha = self.crear_agente(nombre='Global Sola')
        ficha.with_user(self.gerente).action_quitar_llaves()
        self.llave_global_de(ficha.user_id)
        ficha.invalidate_recordset()
        self.assertEqual((ficha.estado_llave, ficha.llaves_vigentes, ficha.llaves_globales), ('global', 0, 1))

    def test_desactivar_archiva_quita_las_llaves_y_conserva_la_bitacora(self):
        _accion, llave, ficha = self.crear_agente(nombre='Se Va')
        usuario = ficha.user_id
        spec = self.env['brian.herramientas']._todas()['estado_de_agentes']
        accion_de_brian = self.env['brian.accion'].with_user(usuario).registrar(spec, {}, canal='mcp')
        accion_de_brian.marcar('hecha')
        aviso = ficha.with_user(self.gerente).action_desactivar()
        self.assertEqual(aviso['params']['type'], 'success')
        self.assertFalse(usuario.active)
        self.assertTrue(usuario.exists(), 'no se borra')
        self.assertFalse(self.llaves_de(usuario))
        self.assertFalse(self.usuario_de_la_llave(llave))
        self.assertTrue(accion_de_brian.exists(), 'lo que hizo se conserva en el registro de Brian')
        self.assertEqual(self.env['brian.accion'].sudo().search_count([('usuario_id', '=', usuario.id)]), 1)
        self.assertTrue(ficha.exists())
        self.assertFalse(ficha.user_activo)
        self.assertEqual(self.eventos('creado').agente_id, ficha, 'el libro conserva lo anterior')
        movimiento = self.eventos('desactivado')
        self.assertEqual((len(movimiento), movimiento.create_uid), (1, self.gerente))
        # Ya no se le renueva ni se le quita nada.
        with self.assertRaises(UserError):
            ficha.with_user(self.gerente).action_renovar_llave()
        # Y la pantalla lo pone en «Desactivados».
        panel = self.panel(self.gerente)
        self.assertNotIn(ficha, panel.agente_ids)
        self.assertIn(ficha, panel.desactivado_ids)

    def test_al_administrador_principal_no_se_le_toca(self):
        """Aunque tuviera el grupo de agente, ni su llave ni su acceso se tocan desde la pantalla."""
        self.env.ref('base.user_admin').write({'group_ids': [(4, self.env.ref('dcasa_brian.group_agente_ia').id)]})
        self.env['brian.agente.ia']._sincronizar()
        ficha = self.env['brian.agente.ia'].search([('user_id', '=', self.env.ref('base.user_admin').id)])
        self.assertTrue(ficha)
        for metodo in ('action_renovar_llave', 'action_quitar_llaves', 'action_desactivar'):
            with self.subTest(metodo), self.assertRaises(UserError):
                getattr(ficha.with_user(self.jefe), metodo)()
        self.assertTrue(self.env.ref('base.user_admin').active)

    def test_un_administrador_del_sistema_solo_lo_toca_otro_administrador(self):
        otro = usuario_de(self.env, 'pa_otro_admin', 'base.group_system,dcasa_brian.group_agente_ia')
        self.env['brian.agente.ia']._sincronizar()
        ficha = self.env['brian.agente.ia'].search([('user_id', '=', otro.id)])
        with self.assertRaises(UserError):
            ficha.with_user(self.gerente).action_desactivar()
        ficha.with_user(self.administrador).action_quitar_llaves()   # otro administrador sí
        self.assertTrue(otro.active)


@tagged('post_install', '-at_install')
class TestPermisosDeLaPantalla(_Base, TransactionCase):
    """Gerencia y administración sí; una vendedora no; un agente nunca (ni con los grupos de un jefe)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usuarios()
        _accion, cls.llave, cls.ficha = cls.crear_agente_de_clase()

    @classmethod
    def crear_agente_de_clase(cls):
        asistente = cls.env['brian.agente.ia.crear'].with_user(cls.gerente).create({
            'nombre': 'Del Permiso', 'tipo': 'gerencia', 'vence': hoy_en_panama() + timedelta(days=30)})
        accion = asistente.action_crear()
        ficha = cls.env['brian.agente.ia'].sudo().search([('name', '=', 'Del Permiso')])
        return accion, accion['context']['default_llave'], ficha

    def estado(self):
        """Lo que NO debe cambiar cuando se rechaza un intento: usuarios, llaves, libro y pausa."""
        return (self.env['res.users'].with_context(active_test=False).search_count([]),
                self.Llaves.sudo().search_count([]), self.env['brian.agente.ia.evento'].sudo().search_count([]),
                self.env['brian.agentes'].pausados(), self.ficha.user_id.active)

    def intentos(self, usuario):
        """Todo lo que puede intentar ``usuario`` sobre un agente que ya existe: cada uno debe ser AccessError."""
        Panel = self.env['brian.agente.ia.panel']
        panel = Panel.sudo().create({})
        crear = self.env['brian.agente.ia.crear'].sudo().create({
            'nombre': 'No Debe Existir', 'tipo': 'gerencia', 'vence': hoy_en_panama() + timedelta(days=30)})
        renovar = self.env['brian.agente.ia.renovar'].sudo().create({
            'agente_id': self.ficha.id, 'vence': hoy_en_panama() + timedelta(days=30)})
        ficha = self.ficha.with_user(usuario)
        return {
            'abrir la pantalla': lambda: Panel.with_user(usuario).action_abrir(),
            'abrir el asistente': lambda: panel.with_user(usuario).action_crear_agente(),
            'pausar': lambda: panel.with_user(usuario).action_pausar(),
            'reanudar': lambda: panel.with_user(usuario).action_reanudar(),
            'crear un agente': lambda: crear.with_user(usuario).action_crear(),
            'crear un agente (sudo)': lambda: crear.with_user(usuario).sudo().action_crear(),
            'ver la ficha': ficha.action_ver,
            'renovar (abrir)': ficha.action_renovar_llave,
            'renovar': renovar.with_user(usuario).action_renovar,
            'quitar la llave': ficha.action_quitar_llaves,
            'quitar la llave (sudo)': ficha.sudo().action_quitar_llaves,
            'desactivar': ficha.action_desactivar,
        }

    def test_una_vendedora_no_puede_nada(self):
        antes = self.estado()
        for que, intento in self.intentos(self.vendedora).items():
            with self.subTest(que), self.assertRaises(AccessError):
                intento()
        self.assertEqual(self.estado(), antes)
        # Ni siquiera crear sus asistentes ni leer la lista.
        with self.assertRaises(AccessError):
            self.env['brian.agente.ia.crear'].with_user(self.vendedora).create({'nombre': 'x'})
        with self.assertRaises(AccessError):
            self.env['brian.agente.ia'].with_user(self.vendedora).search([])
        with self.assertRaises(AccessError):
            self.env['brian.agente.ia.evento'].with_user(self.vendedora).search([])

    def test_un_agente_nunca_ni_con_los_grupos_de_gerencia_y_administracion(self):
        """Ni las llaves propias ni las ajenas, ni crear ni quitar agentes, ni pausar: aunque su usuario sea de Gerencia
        y administración (el ``sudo`` tampoco abre la puerta: se mira al usuario)."""
        for agente in (self.agente, self.jefe_agente, self.ficha.user_id):
            antes = self.estado()
            for que, intento in self.intentos(agente).items():
                with self.subTest(agente=agente.login, intento=que), self.assertRaises(AccessError):
                    intento()
            self.assertEqual(self.estado(), antes, agente.login)
            with self.assertRaises(AccessError):
                self.env['brian.agente.ia'].with_user(agente).search([])
            with self.assertRaises(AccessError):
                self.env['brian.agente.ia.crear'].with_user(agente).create({'nombre': 'x'})
        # La llave propia de un agente, creada por la ruta de siempre, no le da cómo crear otras por la pantalla.
        self.assertEqual(self.usuario_de_la_llave(self.llave), self.ficha.user_id.id)

    def test_gerencia_y_administracion_si_pueden(self):
        for usuario in (self.gerente, self.administrador, self.jefe):
            with self.subTest(usuario.login):
                _accion, llave, ficha = self.crear_agente(usuario, nombre=f'De {usuario.login}')
                nueva = self.env['brian.agente.ia.renovar'].with_user(usuario).create({
                    'agente_id': ficha.id, 'vence': hoy_en_panama() + timedelta(days=5)}).action_renovar()
                self.assertTrue(nueva['context']['default_llave'])
                ficha.with_user(usuario).action_quitar_llaves()
                ficha.with_user(usuario).action_desactivar()
                self.assertFalse(ficha.user_id.active)

    def test_la_pausa_pausar_es_de_gerencia_y_administracion_reanudar_solo_de_gerencia(self):
        Agentes = self.env['brian.agentes']
        panel = self.panel(self.gerente)
        # Administración (sin Gerencia) pausa…
        self.panel(self.administrador).action_pausar()
        self.assertTrue(Agentes.pausados())
        # …pero no reanuda.
        with self.assertRaises(AccessError):
            self.panel(self.administrador).action_reanudar()
        self.assertTrue(Agentes.pausados())
        for usuario in (self.vendedora, self.agente, self.jefe_agente):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                panel.sudo().with_user(usuario).action_reanudar()
        self.assertTrue(Agentes.pausados())
        panel.action_reanudar()
        self.assertFalse(Agentes.pausados())
        # Gerencia pausa y administración + Gerencia reanuda.
        panel.action_pausar()
        self.assertTrue(Agentes.pausados())
        self.panel(self.jefe).action_reanudar()
        self.assertFalse(Agentes.pausados())
        self.assertEqual([m.tipo for m in self.eventos() if m.tipo in ('pausa', 'reanudacion')],
                         ['pausa', 'reanudacion', 'pausa', 'reanudacion'])
        self.assertEqual(self.eventos('pausa')[0].create_uid, self.administrador)
        self.assertEqual(self.eventos('reanudacion')[0].create_uid, self.gerente)

    def test_la_pausa_de_la_pantalla_es_el_interruptor_del_mcp(self):
        """Lo que pausa la pantalla es el mismo interruptor que corta lo que escribe un agente por el MCP."""
        parametros = self.env['ir.config_parameter'].sudo()
        self.panel(self.gerente).action_pausar()
        self.assertEqual(parametros.get_param('dcasa_brian.agentes_pausados'), 'True')
        self.panel(self.gerente).action_reanudar()
        self.assertEqual(parametros.get_param('dcasa_brian.agentes_pausados'), 'False')


@tagged('post_install', '-at_install')
class TestLaPantalla(_Base, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usuarios()

    def test_el_menu_es_solo_de_gerencia_y_administracion(self):
        menu = self.env.ref('dcasa_brian.menu_brian_agentes')
        bitacora = self.env.ref('dcasa_brian.menu_brian_agentes_movimientos')
        for usuario, se_ve in ((self.gerente, True), (self.administrador, True), (self.jefe, True),
                               (self.vendedora, False), (self.agente, False)):
            with self.subTest(usuario.login):
                visibles = self.env['ir.ui.menu'].with_user(usuario)._visible_menu_ids()
                self.assertEqual(menu.id in visibles, se_ve)
                self.assertEqual(bitacora.id in visibles, se_ve)

    def test_la_ficha_se_abre_solo_para_mirar(self):
        _a, _l, ficha = self.crear_agente(nombre='Para Mirar')
        accion = ficha.with_user(self.gerente).action_ver()
        self.assertEqual((accion['res_model'], accion['res_id'], accion['target']),
                         ('brian.agente.ia', ficha.id, 'new'))
        self.assertEqual(accion['views'], [(self.env.ref('dcasa_brian.vista_agente_ia_form').id, 'form')])

    def test_la_accion_del_menu_abre_la_pantalla(self):
        accion = self.env.ref('dcasa_brian.accion_agentes_ia').with_user(self.gerente).run()
        self.assertEqual((accion['type'], accion['res_model']), ('ir.actions.act_window', 'brian.agente.ia.panel'))
        self.assertTrue(self.env['brian.agente.ia.panel'].browse(accion['res_id']).with_user(self.gerente).exists())
        with self.assertRaises(AccessError):
            self.env.ref('dcasa_brian.accion_agentes_ia').with_user(self.jefe_agente).run()
        with self.assertRaises(AccessError):
            self.env.ref('dcasa_brian.accion_agentes_ia').with_user(self.vendedora).run()

    def test_la_pantalla_lista_los_agentes_con_lo_que_han_hecho(self):
        _a, _l, activo = self.crear_agente(nombre='Con Actividad')
        _a, _l, vacio = self.crear_agente(nombre='Sin Actividad')
        spec = self.env['brian.herramientas']._todas()['estado_de_agentes']
        Accion = self.env['brian.accion'].with_user(activo.user_id)
        Accion.registrar(spec, {}, canal='mcp').marcar('hecha')
        Accion.registrar(spec, {}, canal='mcp').marcar('por_confirmar')
        vieja = Accion.registrar(spec, {}, canal='mcp')
        vieja.marcar('hecha')
        self.env.cr.execute("UPDATE brian_accion SET create_date = create_date - interval '3 days' WHERE id = %s",
                            [vieja.id])
        self.env['brian.accion'].invalidate_model()
        # Lo de una persona no cuenta para el agente.
        self.env['brian.accion'].with_user(self.gerente).registrar(spec, {}, canal='chat').marcar('hecha')
        panel = self.panel(self.gerente)
        self.assertIn(activo, panel.agente_ids)
        self.assertIn(vacio, panel.agente_ids)
        self.assertNotIn(self.gerente, panel.agente_ids.user_id, 'una persona no es un agente')
        self.assertTrue(panel.hay_agentes)
        con, sin = panel.agente_ids.filtered(lambda f: f == activo), panel.agente_ids.filtered(lambda f: f == vacio)
        self.assertEqual((con.acciones_hoy, con.esperan_confirmacion), (2, 1))
        self.assertAlmostEqual(con.ultima_accion, fields.Datetime.now(), delta=timedelta(minutes=2))
        self.assertEqual((sin.acciones_hoy, sin.esperan_confirmacion, sin.ultima_accion), (0, 0, False))
        self.assertEqual((con.tipo, sin.tipo), ('gerencia', 'gerencia'))
        self.assertTrue(con.user_activo)
        self.assertTrue(con.login.endswith('@agentes.invalid'))
        self.assertEqual(con.estado_llave, 'vigente')

    def test_un_usuario_con_el_grupo_de_agente_puesto_a_mano_tambien_aparece(self):
        manual = usuario_de(self.env, 'pa_manual', 'dcasa_brian.group_agente_ia')
        persona = usuario_de(self.env, 'pa_persona', 'dcasa_base.group_vendedora')
        panel = self.panel(self.gerente)
        fichas = panel.agente_ids
        self.assertIn(manual, fichas.user_id)
        self.assertNotIn(persona, fichas.user_id)
        self.assertEqual(fichas.filtered(lambda f: f.user_id == manual).tipo, 'basico')
        self.assertEqual(fichas.filtered(lambda f: f.user_id == manual).estado_llave, 'sin_llave')
        # Abrirla otra vez no repite la ficha, y quien deja de ser agente deja de salir.
        self.assertEqual(len(self.panel(self.gerente).agente_ids.filtered(lambda f: f.user_id == manual)), 1)
        manual.write({'group_ids': [(3, self.env.ref('dcasa_brian.group_agente_ia').id)]})
        self.assertNotIn(manual, self.panel(self.gerente).agente_ids.user_id)

    def test_la_pantalla_dice_si_estan_pausados(self):
        panel = self.panel(self.gerente)
        self.assertFalse(panel.pausados)
        panel.action_pausar()
        panel.invalidate_recordset()
        self.assertTrue(panel.pausados)
        self.assertEqual(self.env['brian.agentes'].pausados(), True)
        panel.action_pausar()      # ya estaba: no repite el movimiento
        self.assertEqual(len(self.eventos('pausa')), 1)
        panel.action_reanudar()
        panel.invalidate_recordset()
        self.assertFalse(panel.pausados)
        panel.action_reanudar()
        self.assertEqual(len(self.eventos('reanudacion')), 1)

    def test_las_instrucciones_traen_la_direccion_del_mcp_de_esta_instalacion(self):
        panel = self.panel(self.gerente)
        base = (self.env['ir.config_parameter'].sudo().get_param('web.base.url') or '').rstrip('/')
        self.assertEqual(panel.url_mcp, f'{base}/brian/mcp')
        ejemplo = json.loads(panel.ejemplo_json)
        # El nombre con que el programa del agente lo muestra: neutro, sin el nombre de otro negocio.
        self.assertEqual(NOMBRE_EN_EL_CLIENTE, 'brian')
        servidor = ejemplo['mcpServers'][NOMBRE_EN_EL_CLIENTE]
        self.assertEqual((servidor['type'], servidor['url']), ('http', panel.url_mcp))
        self.assertEqual(servidor['headers']['Authorization'], 'Bearer PEGA_AQUI_LA_LLAVE')
        self.assertIn(f'--transport http {NOMBRE_EN_EL_CLIENTE} {panel.url_mcp}', panel.comando_claude)
        self.assertIn('Bearer PEGA_AQUI_LA_LLAVE', panel.comando_claude)
        # Un texto de ejemplo, nunca una llave de verdad.
        self.assertNotRegex(panel.comando_claude + panel.ejemplo_json, r'[0-9a-f]{40}')

    def test_los_movimientos_se_ven_y_nadie_los_edita_ni_los_borra(self):
        _a, _l, ficha = self.crear_agente(nombre='Con Libro')
        movimientos = self.panel(self.gerente).evento_ids
        self.assertIn('creado', movimientos.mapped('tipo'))
        evento = self.eventos('creado')[-1]
        for usuario in (self.gerente, self.jefe, self.env.user):
            with self.assertRaises(AccessError):
                evento.with_user(usuario).write({'detalle': 'otra cosa'})
            with self.assertRaises(AccessError):
                evento.with_user(usuario).unlink()
        for usuario in (self.gerente, self.jefe):
            with self.assertRaises(AccessError):
                self.env['brian.agente.ia.evento'].with_user(usuario).create({'tipo': 'creado', 'detalle': 'falso'})
        self.assertEqual(ficha.evento_ids, self.eventos('creado').filtered(lambda e: e.agente_id == ficha))
        # La ficha tampoco se escribe por la interfaz.
        with self.assertRaises(AccessError):
            ficha.with_user(self.jefe).write({'user_id': self.gerente.id})

    def test_las_vistas_traen_lo_que_se_pidio(self):
        Panel = self.env['brian.agente.ia.panel']
        gerente = Panel.with_user(self.gerente).get_views([(False, 'form')])['views']['form']['arch']
        for texto in ('Crear agente', 'Pausar agentes', 'Reanudar agentes', 'Cómo conectar un agente',
                      'Una llave global NO sirve', 'CopyClipboardChar', 'agente_ids', 'desactivado_ids', 'evento_ids',
                      'url_mcp', 'ejemplo_json', 'comando_claude', 'Solo Gerencia los reanuda'):
            self.assertIn(texto, gerente, texto)
        # «Reanudar» es solo de Gerencia: a administración (sin Gerencia) ni se le dibuja.
        administracion = Panel.with_user(self.administrador).get_views([(False, 'form')])['views']['form']['arch']
        self.assertIn('action_pausar', administracion)
        self.assertNotIn('action_reanudar', administracion)
        self.assertIn('action_reanudar', gerente)
        kanban = self.env['brian.agente.ia'].with_user(self.gerente).get_views([(False, 'kanban')])['views']['kanban']
        for texto in ('Renovar llave', 'Quitar llave', 'Desactivar', 'acciones hoy', 'esperan permiso',
                      'Última acción', 'Con llave', 'Sin llave', 'no sirve'):
            self.assertIn(texto, kanban['arch'], texto)
        llave = self.env['brian.agente.ia.llave'].with_user(self.gerente).get_views([(False, 'form')])
        arch = llave['views']['form']['arch']
        for texto in ('no se vuelve a mostrar', 'CopyClipboardButton', 'Copiar la llave', 'Ya la guardé'):
            self.assertIn(texto, arch, texto)
        crear = self.env['brian.agente.ia.crear'].with_user(self.gerente).get_views([(False, 'form')])
        self.assertIn('action_crear', crear['views']['form']['arch'])
        renovar = self.env['brian.agente.ia.renovar'].with_user(self.gerente).get_views([(False, 'form')])
        self.assertIn('action_renovar', renovar['views']['form']['arch'])

    def test_los_ajustes_de_brian_llevan_a_la_pantalla(self):
        arch = self.env['res.config.settings'].with_user(self.administrador).get_views(
            [(False, 'form')])['views']['form']['arch']
        self.assertIn('Abrir Agentes de IA', arch)

    def test_la_guia_la_encuentra(self):
        with open(file_path('dcasa_guia/data/guia.json'), encoding='utf-8') as archivo:
            tareas = {t['id']: t for t in json.load(archivo)['tareas']}
        self.assertEqual(tareas['agentes-ia']['destino']['menu'], 'dcasa_brian.menu_brian_agentes')
        if 'dcasa.guia' not in self.env:
            self.skipTest('La Guía no está instalada en esta corrida.')
        def ids_de(usuario):
            return {t['id'] for c in self.env['dcasa.guia'].with_user(usuario).obtener()['categorias']
                    for t in c['tareas']}
        self.assertIn('agentes-ia', ids_de(self.gerente))
        self.assertNotIn('agentes-ia', ids_de(self.vendedora))


@tagged('post_install', '-at_install')
class TestLaLlaveCreadaEntraPorElMcp(_Base, HttpCase):
    """Por el controlador de verdad (``POST /brian/mcp``): la llave de la pantalla sirve; una global, no."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usuarios()

    def pedir(self, llave, metodo='tools/list'):
        return self.url_open('/brian/mcp', headers={'Content-Type': 'application/json',
                                                    'Authorization': f'Bearer {llave}'},
                             data=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': metodo}))

    def test_la_llave_creada_pasa_el_controlador_y_una_global_no(self):
        for tipo in ('gerencia',):
            with self.subTest(tipo=tipo):
                _accion, llave, ficha = self.crear_agente(nombre=f'Por MCP {tipo}', tipo=tipo)
                respuesta = self.pedir(llave)
                self.assertEqual(respuesta.status_code, 200, respuesta.text)
                herramientas = {h['name'] for h in respuesta.json()['result']['tools']}
                self.assertIn('rechazar_accion', herramientas)
                for cerrada in ('registrar_pago', 'confirmar_venta', 'crear_usuario'):
                    self.assertNotIn(cerrada, herramientas, 'un agente nunca ve lo que se le cierra')
                # Una llave global del MISMO agente la rechaza el MCP.
                global_ = self.llave_global_de(ficha.user_id)
                rechazada = self.pedir(global_)
                self.assertEqual(rechazada.status_code, 403)
                self.assertIn('alcance «brian»', rechazada.json()['error']['message'])
                # Renovarla: la vieja ya no entra (401) y la nueva sí.
                nueva = self.env['brian.agente.ia.renovar'].with_user(self.gerente).create({
                    'agente_id': ficha.id, 'vence': hoy_en_panama() + timedelta(days=3)}).action_renovar()
                self.assertEqual(self.pedir(llave).status_code, 401)
                self.assertEqual(self.pedir(nueva['context']['default_llave']).status_code, 200)

    def test_quitar_la_llave_o_desactivar_corta_la_entrada(self):
        _a, llave, ficha = self.crear_agente(nombre='Corto')
        self.assertEqual(self.pedir(llave).status_code, 200)
        ficha.with_user(self.gerente).action_quitar_llaves()
        self.assertEqual(self.pedir(llave).status_code, 401)
        _a, otra, ficha = self.crear_agente(nombre='Corto Dos')
        self.assertEqual(self.pedir(otra).status_code, 200)
        ficha.with_user(self.gerente).action_desactivar()
        self.assertEqual(self.pedir(otra).status_code, 401)

    def test_la_pausa_de_la_pantalla_frena_a_la_llave_creada(self):
        _a, llave, _ficha = self.crear_agente(nombre='Frenado')
        self.panel(self.gerente).action_pausar()
        respuesta = self.pedir(llave, 'tools/list')
        self.assertEqual(respuesta.status_code, 200, 'las consultas siguen')
        self.assertTrue(self.env['brian.agentes'].pausados())
