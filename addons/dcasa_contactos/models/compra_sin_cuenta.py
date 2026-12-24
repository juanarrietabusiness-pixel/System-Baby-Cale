"""Compra web sin cuenta con el celular o el correo de una ficha que ya existe (pedido del dueño, 2026-12-19).

El caso: casi todo el que escribe por WhatsApp ya tiene ficha (Juan la crea con su celular) pero no tiene cuenta en la
tienda. Antes, al escribir su celular en el checkout, el candado de «un celular, una persona» lo frenaba («Ese celular
ya está registrado…») y no podía comprar. Ahora la compra sigue:

* Lo que la persona escribió (nombre, correo, celular, dirección, referencia) queda en un contacto NUEVO que cuelga de
  esa ficha (``parent_id``) y lleva la marca ``dcasa_compra_sin_cuenta``. El pedido, la factura y los avisos usan ese
  contacto: lo que se escribió para esta compra, nunca lo de la ficha.
* Ese contacto es su PROPIA ficha comercial (``commercial_partner_id`` = él mismo). Así el visitante no alcanza nada de
  la ficha: ni sus direcciones (Odoo enseña en el checkout las de la ficha comercial), ni su nombre (el nombre completo
  de un contacto de Odoo es «Ficha, Contacto»: aquí solo el suyo), ni su cédula (Odoo copia los datos comerciales de la
  ficha a sus contactos: a este no), ni sus puntos (el carrito y la factura impresa leen la ficha comercial).
* La ficha no cambia: nada de lo escrito se le copia (ni la dirección del «primer contacto» de Odoo).
* Es de esa ficha para el equipo («un celular, una persona»): sale en sus contactos y en su chatter, y los puntos de
  esa compra, cuando se pagan, van a la ficha (``_dcasa_titular``; llave = celular). Si el equipo confirma que es la
  misma persona, «Es la misma persona» quita la marca: el contacto pasa a ser una dirección más de la ficha y la
  persona ve esa compra en su Mi cuenta. Antes no (un celular mal escrito le enseñaría a otra persona la compra ajena).
* Un dato escrito en la tienda no prueba quién es la persona (website_dcasa/tests/test_privacidad_checkout.py).
"""
from odoo import api, fields, models, tools
from odoo.exceptions import AccessError, UserError

from . import claves


class ResPartner(models.Model):
    _inherit = 'res.partner'

    dcasa_compra_sin_cuenta = fields.Boolean(
        'Compra web sin cuenta', readonly=True, copy=False, index='btree_not_null',
        help='Lo escribió en la tienda alguien sin cuenta, con el celular o el correo de la ficha de la que cuelga. '
             'Guarda los datos de esa compra; no ve ni recibe nada de la ficha. Si es la misma persona, toca «Es la '
             'misma persona».')

    # ------------------------------------------------------------------
    # Su propia ficha comercial: nada de la ficha madre le llega
    # ------------------------------------------------------------------

    @api.depends('is_company', 'parent_id.commercial_partner_id', 'dcasa_compra_sin_cuenta')
    def _compute_commercial_partner(self):
        super()._compute_commercial_partner()
        for partner in self:
            if partner.dcasa_compra_sin_cuenta:
                partner.commercial_partner_id = partner

    def _get_complete_name(self):
        """Solo su nombre: «Ficha, Contacto» le enseñaría al visitante el nombre de la ficha (en la confirmación, en el
        correo y en la factura)."""
        if self.dcasa_compra_sin_cuenta and self.name:
            return self.name.strip()
        return super()._get_complete_name()

    def _commercial_sync_to_descendants(self, fields_to_sync=None):
        """Lo de Odoo, sin bajar los datos comerciales (la cédula, el tipo de receptor) a un contacto de compra sin
        cuenta ni a lo que cuelga de él. Igual que ``res.partner._commercial_sync_to_descendants`` de base, con ese
        filtro de más."""
        if not self.child_ids.filtered('dcasa_compra_sin_cuenta'):
            return super()._commercial_sync_to_descendants(fields_to_sync)
        commercial_partner = self.commercial_partner_id
        if fields_to_sync is None:
            fields_to_sync = self._commercial_fields()
        sync_vals = commercial_partner._convert_fields_to_values(fields_to_sync)
        sync_children = self.child_ids.filtered(lambda c: not c.is_company and not c.dcasa_compra_sin_cuenta)
        children_ids_to_sync = tools.OrderedSet()
        for child in sync_children:
            if any(self.env['res.partner']._fields[fname].convert_to_write(child[fname], self) != sync_vals[fname]
                   for fname in fields_to_sync):
                children_ids_to_sync.add(child.id)
            child._commercial_sync_to_descendants(fields_to_sync)
        if children_ids_to_sync:
            self.env['res.partner'].browse(children_ids_to_sync).write(sync_vals)
        return None

    def address_get(self, adr_pref=None):
        """Lo de Odoo (``res.partner.address_get`` de base, mismo recorrido) con dos cortes: desde un contacto de compra
        sin cuenta no se sube a la ficha (si no, el pago exprés le ponía al pedido la dirección de entrega de la
        ficha y la enseñaba en /shop/payment), y desde la ficha no se baja a él (su dirección no es de la ficha)."""
        adr_pref = set(adr_pref or [])
        if 'contact' not in adr_pref:
            adr_pref.add('contact')
        result = {}
        visited = set()
        for partner in self:
            current_partner = partner
            while current_partner:
                to_scan = [current_partner]
                while to_scan:
                    record = to_scan.pop(0)
                    visited.add(record)
                    if record.type in adr_pref and not result.get(record.type):
                        result[record.type] = record.id
                    if len(result) == len(adr_pref):
                        return result
                    record.child_ids.fetch(['type', 'child_ids', 'is_company', 'parent_id', 'dcasa_compra_sin_cuenta'])
                    to_scan = [c for c in record.child_ids
                               if c not in visited and not c.is_company and not c.dcasa_compra_sin_cuenta] + to_scan
                if current_partner.is_company or not current_partner.parent_id \
                        or current_partner.dcasa_compra_sin_cuenta:
                    break
                current_partner = current_partner.parent_id
        default = result.get('contact', self.id or False)
        for adr_type in adr_pref:
            result[adr_type] = result.get(adr_type) or default
        return result

    def _handle_first_contact_creation(self):
        """Odoo le copia a la ficha sin dirección la del primer contacto: lo que escribió un visitante nunca."""
        if self.dcasa_compra_sin_cuenta:
            return None
        return super()._handle_first_contact_creation()

    def _dcasa_titular(self):
        """La ficha madre: el celular (o el correo) es de ella. Para sus puntos y para «un celular, una persona»."""
        self.ensure_one()
        if self.dcasa_compra_sin_cuenta and self.parent_id:
            return self.parent_id.commercial_partner_id
        return super()._dcasa_titular()

    # ------------------------------------------------------------------
    # Quién es la dueña del dato
    # ------------------------------------------------------------------

    @api.model
    def _dcasa_duena_del_dato(self, celular=None, correo=None, ruc=None):
        """La ficha que tiene ese celular o, si no, ese correo o esa cédula (manda el celular), o vacío. Cuenta
        también la persona que ya tiene cuenta en la tienda (usuario del portal); nunca el equipo, una empresa propia ni
        el visitante del sitio. Si el celular es de una ficha y el correo de otra, gana la del celular y la otra no se
        toca. Con sudo: lo que devuelve NUNCA se le enseña a quien escribió el dato."""
        Partner = self.sudo().with_context(active_test=False)
        Usuarios = self.env['res.users'].sudo().with_context(active_test=False)
        propias = self.env['res.company'].sudo().search([]).partner_id.ids
        escritos = {'celular': celular, 'correo': correo, 'ruc': ruc}
        for etiqueta, clave in (('celular', claves.llave_telefono(celular)), ('correo', claves.llave_correo(correo)),
                                ('ruc', claves.llave_vat(ruc))):
            if not clave:
                continue
            dato = {etiqueta: escritos[etiqueta]}
            ficha = Partner._dcasa_buscar_ficha(**dato)
            if ficha:
                return ficha
            # La persona que ya tiene cuenta en la tienda: su ficha no cuenta como «ficha» del candado (tiene usuario),
            # pero sigue siendo ella.
            candidatas = Partner.search(
                [('parent_id', '=', False), ('employee_ids', '=', False), ('id', 'not in', propias),
                 ('user_ids', '!=', False)] + Partner._dcasa_dominio_de_la_llave(etiqueta, clave),
                order='id', limit=10)
            for candidata in candidatas:
                usuarios = Usuarios.search([('partner_id', '=', candidata.id)])
                if usuarios and all(usuario.share for usuario in usuarios) and not candidata._is_public():
                    return candidata
        return Partner.browse()

    @api.model
    def _dcasa_valores_compra_sin_cuenta(self, duena):
        """Lo que convierte la dirección que se va a crear en un contacto de compra sin cuenta de ``duena``."""
        return {'parent_id': duena.id, 'type': 'other', 'dcasa_compra_sin_cuenta': True, 'company_name': False}

    # ------------------------------------------------------------------
    # El equipo: «Es la misma persona»
    # ------------------------------------------------------------------

    def action_dcasa_es_la_misma_persona(self):
        """El equipo comprobó que quien compró sin cuenta es la persona de la ficha: el contacto pasa a ser una
        dirección más de la ficha (y la compra sale en su Mi cuenta). Solo Ventas; queda anotado en las dos fichas."""
        if not self.env.user.has_group('sales_team.group_sale_salesman'):
            raise AccessError(self.env._('Solo Ventas puede confirmar que es la misma persona.'))
        for contacto in self:
            if not (contacto.dcasa_compra_sin_cuenta and contacto.parent_id):
                raise UserError(self.env._('Este contacto no es de una compra web sin cuenta.'))
        for contacto in self.sudo():
            ficha = contacto.parent_id
            contacto.write({'dcasa_compra_sin_cuenta': False})
            contacto._compute_complete_name()   # ya puede llamarse «Ficha, Contacto», como sus otras direcciones
            texto = self.env._(
                '%(quien)s confirmó que «%(nombre)s» (compra web sin cuenta) es la misma persona de esta ficha: ahora '
                'es una dirección suya y esa compra sale en su Mi cuenta.', quien=self.env.user.name,
                nombre=contacto.name or '')
            ficha._dcasa_dejar_rastro(texto)
            contacto._dcasa_dejar_rastro(texto)
        return True
