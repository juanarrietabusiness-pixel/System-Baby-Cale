"""Los menús de Envíos para los choferes, sus pantallas del panel y su entrada en la Guía."""
from odoo.addons.dcasa_guia.models import guia as G
from odoo.tests import tagged

from .common import ChoferesComun


@tagged('post_install', '-at_install')
class TestMenusYGuiaDeChoferes(ChoferesComun):

    def menus_de(self, usuario):
        menus = self.env['ir.ui.menu'].with_user(usuario).load_menus(False)
        return {m['xmlid'] for m in menus.values() if isinstance(m, dict) and m.get('xmlid')}

    def test_cada_quien_ve_sus_menus(self):
        entregas, choferes = 'dcasa_choferes.menu_envios_entregas_choferes', 'dcasa_choferes.menu_envios_choferes'
        for usuario in (self.ger, self.zona):
            with self.subTest(usuario.login):
                menus = self.menus_de(usuario)
                self.assertIn(entregas, menus)
                self.assertIn(choferes, menus)
        for usuario in (self.vend, self.bodeguero):
            with self.subTest(usuario.login):
                menus = self.menus_de(usuario)
                self.assertIn(entregas, menus, 'Bodega y ventas miran las entregas')
                self.assertNotIn(choferes, menus, 'las fichas (celular y PIN) son de Gerencia')
        menus = self.menus_de(self.sin_rol)       # (un portal ni siquiera carga el menú del panel)
        self.assertNotIn(entregas, menus)
        self.assertNotIn(choferes, menus)

    def test_las_pantallas_cargan_para_quien_las_abre(self):
        for usuario in (self.ger, self.zona):
            for modelo, tipo in (('dcasa.chofer', 'list'), ('dcasa.chofer', 'form'), ('dcasa.chofer.entrega', 'list'),
                                 ('dcasa.chofer.entrega', 'form'), ('dcasa.chofer.evento', 'form'),
                                 ('dcasa.chofer.asignar', 'form')):
                with self.subTest(usuario=usuario.login, modelo=modelo, tipo=tipo):
                    vista = self.env[modelo].with_user(usuario).get_view(view_type=tipo)
                    self.assertIn('<' + tipo, vista['arch'])
        # Los botones del panel solo los ve quien puede usarlos.
        formulario = self.env['dcasa.chofer.entrega'].with_user(self.bodeguero).get_view(view_type='form')['arch']
        self.assertNotIn('action_asignar', formulario)
        formulario = self.env['dcasa.chofer.entrega'].with_user(self.zona).get_view(view_type='form')['arch']
        self.assertIn('action_asignar', formulario)
        self.assertIn('action_reofrecer', formulario)

    def test_la_guia_explica_darlos_de_alta_y_asignar(self):
        tareas = {t['id']: t for t in G.cargar_catalogo()['tareas']}
        self.assertEqual(tareas['choferes-dar-de-alta']['destino'], {'menu': 'dcasa_choferes.menu_envios_choferes'})
        self.assertEqual(tareas['choferes-asignar-entrega']['destino'],
                         {'menu': 'dcasa_choferes.menu_envios_entregas_choferes'})
        if 'dcasa.guia' not in self.env:
            self.skipTest('dcasa_guia no está instalado en esta base')
        Guia = self.env['dcasa.guia']
        de_gerencia = {t['id'] for t in Guia.with_user(self.ger).buscar('alta de chofer')}
        self.assertIn('choferes-dar-de-alta', de_gerencia)
        self.assertIn('choferes-asignar-entrega', {t['id'] for t in Guia.with_user(self.ger).buscar('asignar chofer')})
        de_vendedora = {t['id'] for t in Guia.with_user(self.vend).buscar('alta de chofer')}
        self.assertNotIn('choferes-dar-de-alta', de_vendedora, 'el alta y el PIN son de Gerencia')
        self.assertIn('choferes-asignar-entrega', {t['id'] for t in Guia.with_user(self.vend).buscar('asignar chofer')})

    def test_la_guia_no_promete_dinero_ni_fechas(self):
        textos = {}
        for clave in ('choferes-dar-de-alta', 'choferes-asignar-entrega'):
            tarea = next(t for t in G.cargar_catalogo()['tareas'] if t['id'] == clave)
            textos[clave] = ' '.join((tarea['titulo'], tarea['logras'], tarea.get('nota', '')))
            self.assertNotIn('$', textos[clave])
        self.assertIn('no mueve inventario ni dinero', textos['choferes-asignar-entrega'])

    def test_la_guia_explica_mandar_al_chofer_y_el_ajuste_de_que_pedidos_ven(self):
        tareas = {t['id']: t for t in G.cargar_catalogo()['tareas']}
        self.assertEqual(tareas['choferes-mandar-al-chofer']['destino'], {'menu': 'sale.menu_sale_order'})
        self.assertEqual(tareas['choferes-que-pedidos-ven']['destino'],
                         {'menu': 'dcasa_choferes.menu_envios_choferes_ajustes'})
        for clave in ('choferes-mandar-al-chofer', 'choferes-que-pedidos-ven'):
            tarea = tareas[clave]
            texto = ' '.join((tarea['titulo'], tarea['logras'], tarea.get('nota', '')))
            self.assertNotIn('$', texto)
            self.assertNotRegex(texto, r'\d{4}', 'sin fechas ni cifras inventadas')
        self.assertIn('No mueve inventario ni dinero', tareas['choferes-mandar-al-chofer']['nota'])
        if 'dcasa.guia' not in self.env:
            self.skipTest('dcasa_guia no está instalado en esta base')
        Guia = self.env['dcasa.guia']
        self.assertIn('choferes-mandar-al-chofer',
                      {t['id'] for t in Guia.with_user(self.zona).buscar('mandar al chofer')})
        self.assertIn('choferes-mandar-al-chofer',
                      {t['id'] for t in Guia.with_user(self.ger).buscar('mandar al chofer')})
        self.assertNotIn('choferes-mandar-al-chofer',
                         {t['id'] for t in Guia.with_user(self.vend).buscar('mandar al chofer')},
                         'mandar es de quien reparte y de Gerencia')
        self.assertIn('choferes-que-pedidos-ven',
                      {t['id'] for t in Guia.with_user(self.ger).buscar('que pedidos ven los choferes')})
        self.assertNotIn('choferes-que-pedidos-ven',
                         {t['id'] for t in Guia.with_user(self.zona).buscar('que pedidos ven los choferes')})
