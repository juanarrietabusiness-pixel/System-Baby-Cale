"""El checkout y «Mis direcciones» con una compra web sin cuenta (dcasa_contactos, compra_sin_cuenta.py).

El contacto de una compra sin cuenta cuelga de una ficha, pero es su propia ficha comercial. Odoo deja editar en el
checkout y en «Mis direcciones» cualquier dirección que cuelgue de la ficha de quien mira: la ficha no edita lo que
escribió quien compró sin cuenta (puede ser otra persona que escribió mal su celular) hasta que el equipo confirme que
es la misma persona. Y quien compra sin cuenta solo edita lo suyo (eso ya lo hace Odoo: su ficha comercial es él)."""
from odoo import models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    def _can_be_edited_by_current_customer(self, **kwargs):
        puede = super()._can_be_edited_by_current_customer(**kwargs)
        raiz = self.commercial_partner_id
        if puede and raiz.dcasa_compra_sin_cuenta:
            return self._get_current_partner(**kwargs).commercial_partner_id == raiz
        return puede
