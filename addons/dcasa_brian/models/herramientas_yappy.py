"""Brian y el Yappy Comercial de la empresa (lote del jefe, 1.9, 2026-12-04).

Un dato, un solo dueño: ``res.company.dcasa_yappy_comercial`` (``dcasa_base``). Lo imprime el pie de la factura, del
comprobante de pago y de la cotización («Pague con Yappy Comercial: @…»; ``dcasa_invoice``) y lo nombran los correos de
pago (``dcasa_correo``). Se cambia en *Ajustes › Empresas › (la empresa) › Documentos › Cómo pagar* o con estas
herramientas:

* ``ver_yappy_comercial`` (lectura, Gerencia): el de ahora y dónde sale.
* ``cambiar_yappy_comercial`` (sensible: es a dónde le dicen a la clienta que pague): pide confirmación y lo aprueba
  una persona. Solo quien puede editar la empresa (administración); queda en el historial de Brian y en la ficha.
"""
from markupsafe import Markup, escape

from odoo import api, models
from odoo.addons.dcasa_base.models.res_company import RE_YAPPY_COMERCIAL, yappy_comercial

from .registro import BrianError, herramienta

GERENCIA = ('sales_team.group_sale_manager',)
ADMIN_EMPRESA = ('base.group_erp_manager',)
DONDE_SALE = ('el pie de la factura, del comprobante de pago y de la cotización, y los correos de pago')


class BrianHerramientasYappy(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _yappy_validado(self, yappy):
        """El Yappy limpio («@…») o '' para quitarlo; un nombre que no sirve se rechaza aquí, antes de la tarjeta."""
        if yappy is None:
            raise BrianError('Dime el Yappy Comercial, por ejemplo «@minegocio» (vacío para quitarlo).')
        limpio = yappy_comercial(str(yappy))
        if limpio and not RE_YAPPY_COMERCIAL.match(limpio):
            raise BrianError('El Yappy Comercial va como sale en el directorio de Yappy: «@» y de 2 a 40 letras o '
                             'números (puede llevar «.», «_» o «-»), por ejemplo «@minegocio».')
        return limpio

    @api.model
    def _yappy_datos(self):
        empresa = self.env.company.sudo()
        return {'empresa': empresa.name, 'yappy_comercial': empresa.dcasa_yappy_comercial or '',
                'donde_sale': DONDE_SALE,
                'donde_se_cambia': 'Ajustes › Empresas › la empresa, pestaña de Documentos, sección «Cómo pagar»',
                'vacio': 'Vacío: no se imprime ni se nombra en ningún documento ni correo.'}

    @api.model
    @herramienta(
        nombre='ver_yappy_comercial',
        descripcion='El Yappy Comercial de la empresa con que pagan las clientas (p. ej. @minegocio): el que se '
                    'imprime en el pie de la factura, el comprobante y la cotización, y va en los correos de pago.',
        nivel='lectura', categoria='ventas', grupos=GERENCIA,
        ejemplos=['¿qué Yappy sale en las facturas?', '¿con qué Yappy le decimos que pague?'],
    )
    def _h_ver_yappy_comercial(self):
        return self._yappy_datos()

    @api.model
    @herramienta(
        nombre='cambiar_yappy_comercial',
        descripcion='Cambia el Yappy Comercial de la empresa (p. ej. @minegocio) que sale en el pie de la factura, '
                    'el comprobante y la cotización y en los correos de pago. Vacío lo quita. Pide confirmación.',
        parametros={'yappy': {'type': 'string', 'description': 'Como sale en el directorio de Yappy, p. ej. '
                                                               '«@minegocio». Vacío para quitarlo.'}},
        # Sin «requeridos»: Brian trata un requerido vacío como faltante, y aquí vacío quiere decir «quitarlo». Si no
        # viene, _yappy_validado lo pide.
        nivel='sensible', categoria='ventas', grupos=ADMIN_EMPRESA,
        ejemplos=['nuestro Yappy ahora es @minegocio → cambiar_yappy_comercial(yappy="@minegocio")',
                  'que no salga el Yappy en las facturas → cambiar_yappy_comercial(yappy="")'],
    )
    def _h_cambiar_yappy_comercial(self, yappy=None):
        nuevo = self._yappy_validado(yappy)
        empresa = self.env.company
        # Como quien pide (sin sudo): solo quien puede editar la ficha de la empresa.
        empresa.check_access('write')
        antes = empresa.dcasa_yappy_comercial or ''
        empresa.write({'dcasa_yappy_comercial': nuevo or False})
        nota = self.env._('%(quien)s cambió el Yappy Comercial de los documentos y correos (por Brian): %(antes)s → '
                          '%(ahora)s.', quien=self.env.user.name, antes=antes or '(vacío)', ahora=nuevo or '(vacío)')
        empresa.sudo().partner_id.message_post(body=Markup('<p>%s</p>') % escape(nota), subtype_xmlid='mail.mt_note')
        return {'cambiado': True, 'antes': antes, **self._yappy_datos()}


class BrianPoliticaYappy(models.AbstractModel):
    _inherit = 'brian.politica'

    def _verificar_cambiar_yappy_comercial(self, argumentos):
        """Un nombre que no sirve no llega ni a la tarjeta «¿Lo hago?»."""
        self.env['brian.herramientas']._yappy_validado(argumentos.get('yappy'))

    def _resumir_cambiar_yappy_comercial(self, argumentos):
        """La tarjeta «¿Lo hago?»: el de ahora y el nuevo (es a dónde se le dice a la clienta que pague)."""
        ahora = self.env.company.sudo().dcasa_yappy_comercial or '(vacío)'
        nuevo = yappy_comercial(str(argumentos.get('yappy') or '')) or '(vacío: no se imprime)'
        return (f'Cambiar el Yappy Comercial con que pagan las clientas.\n• Ahora: {ahora}\n• Nuevo: {nuevo}\n'
                f'Sale en {DONDE_SALE}.')
