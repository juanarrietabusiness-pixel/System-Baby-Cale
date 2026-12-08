import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

# El nombre del Yappy Comercial como sale en el directorio de Yappy: «@» y de 2 a 40 letras, números, «.», «_» o «-».
RE_YAPPY_COMERCIAL = re.compile(r'^@[A-Za-z0-9._-]{2,40}$')


def yappy_comercial(texto):
    """«babycalebpanama» o « @babycalebpanama » → «@babycalebpanama»; vacío → ''. No valida (eso lo hace la
    restricción del campo)."""
    texto = ''.join((texto or '').split())
    if not texto:
        return ''
    return texto if texto.startswith('@') else f'@{texto}'


class ResCompany(models.Model):
    _inherit = 'res.company'

    l10n_pa_dv = fields.Char(related='partner_id.l10n_pa_dv', readonly=False)
    # Un dato, un solo dueño (lote del jefe, 1.9, 2026-12-04): el Yappy Comercial con que pagan las clientas. Lo leen el
    # pie del PDF (factura, comprobante, cotización; dcasa_invoice) y los correos de pago (dcasa_correo). De fábrica, el
    # de Baby Caleb (data/res_company_data.xml, noupdate: una base ya instalada no cambia sola; se pone en Ajustes ›
    # Empresas › Documentos o con la herramienta cambiar_yappy_comercial).
    dcasa_yappy_comercial = fields.Char(
        'Yappy Comercial (para pagar)',
        help='El nombre del Yappy Comercial del negocio, como sale en el directorio de Yappy (por ejemplo '
             '«@minegocio»). Se imprime en el pie de la factura, el comprobante de pago y la cotización («Pague con '
             'Yappy Comercial: …») y va en los correos de pago. Vacío: no se imprime ni se nombra.')

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._dcasa_yappy_normalizado(vals) for vals in vals_list])

    def write(self, vals):
        return super().write(self._dcasa_yappy_normalizado(vals))

    @api.model
    def _dcasa_yappy_normalizado(self, vals):
        if 'dcasa_yappy_comercial' in vals:
            vals = dict(vals, dcasa_yappy_comercial=yappy_comercial(vals['dcasa_yappy_comercial']) or False)
        return vals

    @api.constrains('dcasa_yappy_comercial')
    def _check_dcasa_yappy_comercial(self):
        for empresa in self:
            if empresa.dcasa_yappy_comercial and not RE_YAPPY_COMERCIAL.match(empresa.dcasa_yappy_comercial):
                raise ValidationError(self.env._(
                    'El Yappy Comercial va como sale en el directorio de Yappy: «@» y de 2 a 40 letras o números '
                    '(puede llevar «.», «_» o «-»), por ejemplo «@minegocio». Vacío: no se imprime.'))
