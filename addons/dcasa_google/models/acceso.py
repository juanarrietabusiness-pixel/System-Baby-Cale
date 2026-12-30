"""Lo que «Entrar con Google» necesita de la ficha y de los correos, y que en esta tienda no estaba.

* **El correo verificado** (``dcasa_correo_verificado``): aquí solo lo verifica Google. A una ficha solo se le manda un
  código si su correo está verificado o es el mismo que Google acaba de verificar.
* **El celular**: cómo se lee el que teclea la persona y qué fichas lo tienen.
* **Los correos de acceso** (el código y el aviso): con el marco de la marca y con la política de ``dcasa_correo`` (el
  mismo interruptor que la factura: apagado de fábrica y nunca en staging).

Todo es privado: nada de esto se llama por RPC.
"""
from markupsafe import Markup

from odoo import api, fields, models
from odoo.addons.dcasa_socios.models import reglas as RS
from odoo.exceptions import AccessError, UserError
from odoo.tools import email_normalize, formataddr

# Lo que solo escribe el sistema (con lo que Google verificó), nunca una persona a mano.
CAMPOS_DEL_CORREO = frozenset({'dcasa_correo_verificado', 'dcasa_correo_verificado_en'})
CABECERA_CORREO = 'X-Dcasa-Correo'   # la que lee la política de dcasa_correo (politica.py)
CORREO_DE_SONDEO = 'cliente@example.com'   # para preguntar si hoy salen correos a clientes; no se le escribe


class ResPartner(models.Model):
    _inherit = 'res.partner'

    dcasa_correo_verificado = fields.Char(
        string='Correo verificado', readonly=True, copy=False, groups='sales_team.group_sale_salesman',
        help='La dirección que Google comprobó que es de esta persona. Si el correo de la ficha cambia, deja de estar '
             'verificado.')
    dcasa_correo_verificado_en = fields.Datetime(string='Correo verificado el', readonly=True, copy=False,
                                                 groups='sales_team.group_sale_salesman')

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(CAMPOS_DEL_CORREO.intersection(vals) for vals in vals_list):
            raise AccessError(self.env._('El correo verificado no se escribe a mano.'))
        return super().create(vals_list)

    def write(self, vals):
        if CAMPOS_DEL_CORREO.intersection(vals) and not self.env.su:
            raise AccessError(self.env._('El correo verificado no se escribe a mano.'))
        resultado = super().write(vals)
        if 'email' in vals:
            for ficha in self.sudo():
                verificado = ficha.dcasa_correo_verificado
                if verificado and verificado != email_normalize(ficha.email or ''):
                    ficha.write({'dcasa_correo_verificado': False, 'dcasa_correo_verificado_en': False})
        return resultado

    def _dcasa_correo_esta_verificado(self):
        self.ensure_one()
        ficha = self.commercial_partner_id.sudo()
        correo = email_normalize(ficha.email or '')
        return bool(correo and ficha.dcasa_correo_verificado_en and ficha.dcasa_correo_verificado == correo)

    # ------------------------------------------------------------------------
    # La persona y su celular
    # ------------------------------------------------------------------------

    def _dcasa_primer_nombre(self):
        self.ensure_one()
        nombre = ((self.name or '').split() or [''])[0]
        return nombre[:1].upper() + nombre[1:].lower() if nombre else ''

    @api.model
    def _dcasa_fichas_del_telefono(self, celular):
        """Las fichas (la titular, no sus contactos) que tienen ese celular de Panamá, como llave del programa o en su
        teléfono. Archivadas incluidas; sin las empresas propias ni el visitante del sitio."""
        Partner = self.sudo().with_context(active_test=False)
        celular = celular_escrito(celular)
        if not celular:
            return Partner.browse()
        fichas = Partner.search(['|', ('dcasa_celular', '=', celular), ('dcasa_telefono_digitos', '=', celular)],
                                order='id', limit=50)
        fichas = Partner.browse().union(*(partner._dcasa_titular() for partner in fichas))
        propias = self.env['res.company'].sudo().search([]).partner_id
        return (fichas - propias).filtered(lambda ficha: not ficha._is_public())

    # ------------------------------------------------------------------------
    # Los correos de acceso
    # ------------------------------------------------------------------------

    @api.model
    def _dcasa_base_publica(self):
        """La dirección pública del sitio: el dominio del sitio web o ``web.base.url`` (la que fija el arranque). NUNCA
        la cabecera ``Host`` de quien pide la página."""
        publica = self.env.company.sudo()._dcasa_url_publica()
        return (publica or self.env['ir.config_parameter'].sudo().get_param('web.base.url') or '').rstrip('/')

    @api.model
    def _dcasa_puede_mandar_acceso(self, correo):
        """¿Va a salir de verdad un correo de acceso a ``correo``? Lo decide la política de ``dcasa_correo`` (clave de
        Resend, interruptor de Gerencia y producción); sin esa clave, solo si Odoo tiene un servidor de correo. Así la
        página no promete un código que no va a llegar."""
        if 'dcasa.correo' in self.env:
            servicio = self.env['dcasa.correo'].sudo()
            if servicio._hay_clave():
                from odoo.addons.dcasa_correo.models import politica  # noqa: PLC0415 (dcasa_correo es opcional)
                return politica.puede_salir('acceso', servicio._activo_para_clientes(), servicio._entorno(), [correo],
                                            servicio._correos_internos())[0]
        return bool(self.env['ir.mail_server'].sudo().search_count([], limit=1))

    @api.model
    def _dcasa_correos_a_clientes(self):
        return bool(self._dcasa_puede_mandar_acceso(CORREO_DE_SONDEO))

    @api.model
    def _dcasa_marca_del_correo(self):
        """Lo que pinta ``correo_marco``: sale de la empresa y del sitio, nada escrito a mano."""
        base = self._dcasa_base_publica()
        compania = self.env.company.sudo()
        website = self.env['website'].sudo().search([], order='sequence, id', limit=1)
        whatsapp = website._dcasa_whatsapp_url() if website else ''
        return {
            'base': base, 'logo': f'{base}/dcasa_base/static/img/logo.png', 'nombre': compania.name or '',
            'whatsapp': f'{base}{whatsapp}' if whatsapp.startswith('/') else whatsapp,
        }

    def _dcasa_encolar_correo(self, asunto, plantilla, valores, clase):
        """Arma el correo con la marca y lo deja en la cola de Odoo para el correo de la ficha."""
        self.ensure_one()
        ficha = self.commercial_partner_id.sudo()
        correo = email_normalize(ficha.email or '')
        if not correo:
            raise UserError(self.env._('Esa ficha no tiene un correo bien escrito.'))
        cuerpo = self.env['ir.qweb']._render(plantilla, dict(
            valores, nombre=ficha._dcasa_primer_nombre(), asunto=asunto, marca=self._dcasa_marca_del_correo(),
        ), minimal_qcontext=True)
        compania = self.env.company
        self.env['mail.mail'].sudo().create({
            'subject': asunto,
            'body_html': Markup(cuerpo),
            'email_to': formataddr((ficha.name or '', correo)),
            'email_from': compania.email_formatted or compania.email or False,
            'headers': repr({CABECERA_CORREO: clase}),
            'model': 'res.partner',
            'res_id': ficha.id,
            'auto_delete': True,   # el código es un secreto: no se queda guardado en la cola
        })
        cron = self.env.ref('mail.ir_cron_mail_scheduler_action', raise_if_not_found=False)
        if cron:
            cron.sudo()._trigger()
        return correo


def celular_escrito(valor):
    """El celular como lo teclea la persona («6123-4567», «+507 6123-4567», «00507…») en sus 8 números, o ``''`` si no
    es de Panamá (un número de otro país no se recorta: sería el de otra persona)."""
    digitos = RS.solo_digitos(valor).removeprefix('00') if isinstance(valor, str) else ''
    if len(digitos) == 11 and digitos.startswith('507'):
        digitos = digitos[3:]
    return digitos if RS.celular_valido(digitos) else ''
