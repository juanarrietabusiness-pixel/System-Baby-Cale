"""Brian/MCP: archivar la ficha de un cliente y unir dos fichas repetidas (pedido del dueño, 2026-12-02, al cargar los
contactos del CRM viejo).

Las dos son SENSIBLES: Brian las propone y una persona las confirma con un botón (panel o Telegram), viendo antes lo
que la ficha tiene ligado. Solo Gerencia y los administradores, y quedan en el registro de acciones.

* ``archivar_cliente``: ``active = False`` (se deshace desde Contactos, filtro «Archivados»). La tarjeta dice lo que
  tiene abierto: cotizaciones y ventas, facturas sin pagar, conversaciones y puntos de socio. No se archiva nada de eso;
  solo la ficha deja de salir al buscar y al vender.
* ``unir_clientes``: la fusión de Odoo, la MISMA de «Posibles duplicados» (``base.partner.merge.automatic.wizard`` con
  las reglas de ``dcasa_contactos/models/excepciones.py``): todo lo de la ficha que se une pasa a la que queda (ventas,
  facturas, conversaciones, notas y el libro de puntos: la fusión mueve sus asientos, no los edita ni los borra) y la
  ficha que se une se BORRA, como hace Odoo. Lo que la ficha que queda ya tiene manda. Dos fichas con código de socio
  (o de vendedor) no se unen, y Odoo solo deja unir fichas con correos distintos a un administrador.
* Nunca con la ficha de un usuario del sistema (activo o no), de un empleado o de la empresa: esas no son clientes.
"""
from markupsafe import Markup

from odoo import api, models
from odoo.addons.dcasa_contactos.models.excepciones import CODIGOS_DE_PROGRAMA

from . import herramientas_comun as c
from .registro import BrianError, herramienta

GERENCIA_O_ADMIN = (('dcasa_base.group_gerencia', 'base.group_system'),)
PARAM_FICHA = {'type': 'string', 'description': 'Nombre, celular, RUC/cédula o código de socio, p. ej. «6123-4567».'}
MAX_MOTIVO = 300


def _motivo(texto):
    motivo = ' '.join(str(texto or '').split())
    if not motivo:
        raise BrianError('Dime el motivo: queda escrito en la ficha.')
    return motivo[:MAX_MOTIVO]


class BrianHerramientasFichas(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Ayudas (las usan también la política y sus tarjetas)
    # ------------------------------------------------------------------

    @api.model
    def _b_ficha_de_cliente(self, texto, etiqueta='cliente'):
        """La ficha (como ``ver_cliente``: nombre, celular, RUC o código; si hay varias, las opciones), o un
        ``BrianError`` si es la de alguien que no es cliente: un usuario del sistema (activo o no), un empleado o la
        empresa."""
        ficha = self._b_contacto(texto, etiqueta)
        todo = ficha.sudo().with_context(active_test=False)
        if todo.user_ids:
            raise BrianError(f'«{ficha.display_name}» es la ficha de un usuario del sistema '
                             f'({", ".join(todo.user_ids.mapped("login"))}): no se toca desde aquí. Un usuario se '
                             'desactiva en Ajustes › Usuarios.')
        if ficha in self.env['res.company'].sudo().search([]).partner_id:
            raise BrianError(f'«{ficha.display_name}» es la ficha de la empresa: no se toca.')
        if 'employee_ids' in todo._fields and todo.employee_ids:
            raise BrianError(f'«{ficha.display_name}» es la ficha de un empleado: no se toca desde aquí.')
        return ficha

    @api.model
    def _b_lo_ligado(self, ficha):
        """Lo que la ficha tiene abierto, en frases cortas (lo que se ve antes de confirmar). Con sudo: son conteos."""
        ficha = ficha.sudo()
        lineas = []
        Venta = self.env['sale.order'].sudo()
        cotizaciones = Venta.search_count([('partner_id', 'child_of', ficha.id), ('state', 'in', ('draft', 'sent'))])
        if cotizaciones:
            lineas.append(c.plural(cotizaciones, 'cotización abierta', 'cotizaciones abiertas'))
        ventas = Venta.search_count([('partner_id', 'child_of', ficha.id), ('state', '=', 'sale'),
                                     ('invoice_status', '!=', 'invoiced')])
        if ventas:
            lineas.append(c.plural(ventas, 'venta confirmada sin facturar del todo', 'ventas confirmadas sin facturar '
                                                                                    'del todo'))
        grupos = self.env['account.move'].sudo()._read_group([
            ('commercial_partner_id', '=', ficha.commercial_partner_id.id), ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'), ('payment_state', 'in', ('not_paid', 'partial'))],
            [], ['__count', 'amount_residual:sum'])
        facturas, debe = grupos[0] if grupos else (0, 0.0)
        if facturas:
            lineas.append(f"{c.plural(facturas, 'factura sin pagar', 'facturas sin pagar')} (debe {c.moneda(debe)})")
        if 'dcasa.conversacion' in self.env:
            abiertas = self.env['dcasa.conversacion'].sudo().search_count(
                [('partner_id', '=', ficha.id), ('estado', '!=', 'cerrada')])
            if abiertas:
                lineas.append(c.plural(abiertas, 'conversación abierta', 'conversaciones abiertas'))
        if ficha.dcasa_socio_codigo:
            lineas.append(f'socio {ficha.dcasa_socio_codigo} con {ficha.dcasa_saldo} puntos')
        return lineas

    @api.model
    def _b_describir_ficha(self, ficha):
        ficha = ficha.sudo()
        datos = [d for d in (ficha.phone, ficha.email) if d]
        return f'«{ficha.display_name}»' + (f' ({", ".join(datos)})' if datos else '')

    # ------------------------------------------------------------------
    # Archivar
    # ------------------------------------------------------------------

    @herramienta(
        nombre='archivar_cliente',
        descripcion='Archiva la ficha de un cliente (se deshace en Contactos › Archivados): deja de salir al buscar y '
                    'al vender. Antes de confirmar dice lo que tiene abierto. No con usuarios, empleados ni la '
                    'empresa.',
        parametros={'cliente': PARAM_FICHA,
                    'motivo': {'type': 'string', 'description': 'Por qué se archiva; queda escrito en la ficha.'}},
        requeridos=['cliente', 'motivo'],
        nivel='sensible', categoria='clientes', grupos=GERENCIA_O_ADMIN,
        ejemplos=['archiva a Ana Gómez, ya no es cliente', 'archiva la ficha repetida del 6123-4567'],
    )
    def _h_archivar_cliente(self, cliente, motivo):
        ficha = self._b_ficha_de_cliente(cliente)
        motivo = _motivo(motivo)
        ligado = self._b_lo_ligado(ficha)
        nombre = ficha.display_name
        ficha.write({'active': False})   # como quien confirma: con sus permisos
        cuerpo = Markup('<p>%s</p>') % f'Archivada desde Brian. Motivo: {motivo}'
        if ligado:
            cuerpo += Markup('<p>%s</p>') % f'Tenía abierto: {"; ".join(ligado)}.'
        ficha.message_post(body=cuerpo, message_type='comment', subtype_xmlid='mail.mt_note')
        return {
            'archivada': nombre, 'motivo': motivo, 'tenia_abierto': ligado or ['nada'],
            'como_deshacerlo': 'Contactos › Filtros › Archivados › abrir la ficha › Acción › Desarchivar.',
        }

    # ------------------------------------------------------------------
    # Unir dos fichas
    # ------------------------------------------------------------------

    @api.model
    def _b_fichas_para_unir(self, queda, archiva):
        """Las dos fichas, revisadas ANTES de proponer la unión (y otra vez al confirmar): ``(queda, se_une)``."""
        destino = self._b_ficha_de_cliente(queda, 'ficha que queda')
        origen = self._b_ficha_de_cliente(archiva, 'ficha que se une')
        if destino == origen:
            raise BrianError('Es la misma ficha: no hay nada que unir.')
        if destino.sudo().company_id != origen.sudo().company_id:
            raise BrianError('Son de empresas distintas en el sistema: no se unen.')
        fichas = (destino | origen).sudo()
        for campo, quienes in CODIGOS_DE_PROGRAMA:
            if campo in fichas._fields and len(fichas.filtered(campo)) > 1:
                raise BrianError(f'Las dos fichas tienen código de {quienes}: no se unen aquí, se perdería uno de los '
                                 'dos códigos. Revísalo con la dueña.')
        if not self.env.is_admin() and len({ficha.email or '' for ficha in fichas}) > 1:
            raise BrianError('Tienen correos distintos (o una no tiene): Odoo solo deja unirlas a un administrador del '
                             'sistema. Pon el mismo correo en las dos o pídeselo a un administrador.')
        return destino, origen

    @herramienta(
        nombre='unir_clientes',
        descripcion='Une una ficha repetida a la que queda, con la fusión de Odoo (la de Posibles duplicados): ventas, '
                    'facturas, conversaciones y puntos pasan a la que queda y la otra se borra. Pide confirmación.',
        parametros={'queda': {**PARAM_FICHA, 'description': 'La ficha que queda: nombre, celular, RUC o código.'},
                    'archiva': {**PARAM_FICHA, 'description': 'La ficha repetida que se une a la otra y desaparece.'}},
        requeridos=['queda', 'archiva'],
        nivel='sensible', categoria='clientes', grupos=GERENCIA_O_ADMIN,
        ejemplos=['une a Ana Gómez (6123-4567) con su ficha repetida Ana G.', 'fusiona estos dos clientes'],
    )
    def _h_unir_clientes(self, queda, archiva):
        destino, origen = self._b_fichas_para_unir(queda, archiva)
        unida, ligado = origen.display_name, self._b_lo_ligado(origen)
        asistente = self.env['base.partner.merge.automatic.wizard'].create({
            'partner_ids': [(6, 0, (destino | origen).ids)], 'dst_partner_id': destino.id})
        asistente.action_merge()   # las reglas de dcasa_contactos (socios, padrinos, la nota en la ficha que queda)
        if origen.exists():
            raise BrianError('Odoo no unió las fichas. Revísalo en Socios › Posibles duplicados.')
        return {
            'queda': destino.display_name, 'se_unio': unida, 'paso_a_la_que_queda': ligado or ['nada abierto'],
            'nota': 'La ficha que se unió ya no existe (así une Odoo); en la que queda hay una nota con lo que se '
                    'unió.',
        }


class BrianPoliticaFichas(models.AbstractModel):
    _inherit = 'brian.politica'

    @api.model
    def _verificar_archivar_cliente(self, argumentos):
        """Lo que no se puede (usuario, empleado, empresa, sin motivo) se dice antes de la tarjeta, no después."""
        self.env['brian.herramientas']._b_ficha_de_cliente(argumentos.get('cliente'))
        _motivo(argumentos.get('motivo'))

    @api.model
    def _verificar_unir_clientes(self, argumentos):
        self.env['brian.herramientas']._b_fichas_para_unir(argumentos.get('queda'), argumentos.get('archiva'))

    @api.model
    def _resumir_archivar_cliente(self, argumentos):
        """La tarjeta: quién y lo que tiene abierto, para verlo antes del clic."""
        Herramientas = self.env['brian.herramientas']
        try:
            ficha = Herramientas._b_ficha_de_cliente(argumentos.get('cliente'))
        except BrianError:
            return ''
        ligado = Herramientas._b_lo_ligado(ficha)
        lineas = [f'Archivar la ficha de {Herramientas._b_describir_ficha(ficha)}: deja de salir al buscar y al vender '
                  '(se deshace en Contactos › Archivados).']
        lineas += ['Tiene abierto (no se archiva, sigue igual):'] + [f'• {linea}' for linea in ligado] if ligado \
            else ['No tiene nada abierto.']
        lineas.append(f'• Motivo: {" ".join(str(argumentos.get("motivo") or "").split()) or "—"}')
        return '\n'.join(lineas)

    @api.model
    def _resumir_unir_clientes(self, argumentos):
        Herramientas = self.env['brian.herramientas']
        try:
            destino, origen = Herramientas._b_fichas_para_unir(argumentos.get('queda'), argumentos.get('archiva'))
        except BrianError:
            return ''
        ligado = Herramientas._b_lo_ligado(origen)
        lineas = [f'Unir {Herramientas._b_describir_ficha(origen)} a {Herramientas._b_describir_ficha(destino)}: todo '
                  'pasa a la que queda y la ficha que se une se BORRA (así une Odoo; no se deshace). Lo que la que '
                  'queda ya tiene manda.']
        lineas += ['Pasa a la que queda:'] + [f'• {linea}' for linea in ligado] if ligado else \
            ['La ficha que se une no tiene nada abierto.']
        return '\n'.join(lineas)
