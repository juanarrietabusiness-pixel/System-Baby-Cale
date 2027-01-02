"""``/mi-compra/<id>/<firma>``: la clienta completa lo que falta de su pedido, lo revisa y lo paga
(``models/compra_enlace.py``). Sin sesión: la firma del enlace es lo que autentica.

Las mismas defensas del enlace del mapa (``dcasa_ubicacion/controllers/publico.py``, de donde salen los límites):
cuerpo de a lo sumo 2 KB, 60 peticiones por minuto por IP, ``no-store``, sin indexar, CSP con nonce y nadie la mete en
un marco. El ``GET`` no lleva ningún dato de la clienta (la vista previa de WhatsApp también lo abre): la página los
pide después, y llegan tapados."""
from odoo import fields, http
from odoo.addons.dcasa_base.red import llave_ip
from odoo.addons.dcasa_enlace_pago.controllers.portal import _orden_con_acceso
from odoo.addons.dcasa_envios.controllers.choferes import excede
from odoo.addons.dcasa_ubicacion.controllers.publico import (
    MAX_CUERPO,
    MAX_POR_MINUTO,
    UbicacionPublica,
    _cuerpo,
    _demasiado,
    _json,
    _pagina,
    _tope_en_pagina,
    _whatsapp_de_la_tienda,
)
from odoo.addons.portal.controllers.portal_thread import PortalChatter
from odoo.addons.sale.controllers.portal import CustomerPortal
from odoo.addons.sale_stock.controllers.portal import SaleStockPortal
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.http import request

PLANTILLA = 'dcasa_compra.compra_pagina'
ACCIONES = {'datos': '_guardar_datos', 'entrega': '_poner_entrega', 'confirmar': '_confirmar_direccion',
            'aceptar': '_aceptar_total', 'mal': '_esta_mal', 'pagar': '_pagar'}


def _limite():
    return excede('compra:' + llave_ip(request.httprequest.remote_addr), maximo=MAX_POR_MINUTO)


class CompraDeLaClienta(http.Controller):

    @http.route('/mi-compra/<int:enlace_id>/<string:firma>', type='http', auth='public', methods=['GET'], csrf=False,
                save_session=False)
    def pagina(self, enlace_id, firma, **_parametros):
        ayuda = _whatsapp_de_la_tienda('Hola 👋 Necesito ayuda para completar mi pedido.')
        if _limite():
            return _tope_en_pagina(PLANTILLA, {'ruta': '', 'ayuda': ayuda})
        enlace = request.env['dcasa.compra.enlace']._del_enlace(enlace_id, firma)
        sirve = bool(enlace) and enlace._situacion() != 'no_sirve'
        return _pagina(PLANTILLA, {
            'empresa': request.env.company.sudo().name, 'ayuda': ayuda, 'estado': 'abierto' if sirve else 'no_sirve',
            'ruta': enlace._ruta() if sirve else ''}, status=200 if sirve else 404)

    @http.route('/mi-compra/<int:enlace_id>/<string:firma>/<string:accion>', type='http', auth='public',
                methods=['POST'], csrf=False, save_session=False, max_content_length=MAX_CUERPO)
    def accion(self, enlace_id, firma, accion, **_parametros):
        if _limite():
            return _demasiado()
        enlace = request.env['dcasa.compra.enlace']._del_enlace(enlace_id, firma)
        if not enlace or (accion != 'estado' and accion not in ACCIONES):
            return _json({'estado': {'situacion': 'no_sirve'}}, 404)
        cuerpo = _cuerpo()
        if cuerpo is None:
            return _json({'aviso': 'No nos llegó lo que escribió. Intente otra vez.'}, 400)
        if accion != 'estado':
            return _json(getattr(enlace, ACCIONES[accion])(cuerpo))
        if not enlace.abierto_el:
            enlace.abierto_el = fields.Datetime.now()
        return _json({'estado': enlace._como_lo_ve()})


class UbicacionDelPedidoConCompra(UbicacionPublica):

    @http.route()
    def enlace_del_pedido(self, orden_id, access_token=None, **parametros):
        """«Marcar mi casa» en la página del pedido: con el enlace único, eso se hace en la compra."""
        orden = _orden_con_acceso(CustomerPortal(), orden_id, access_token)
        ruta = orden and orden.sudo()._dcasa_compra_ruta()
        if ruta and not _limite():
            return request.redirect(ruta, code=303, local=True)
        return super().enlace_del_pedido(orden_id, access_token=access_token, **parametros)


class PortalPedidoConCompra(CustomerPortal):

    @http.route()
    def portal_order_page(self, order_id, access_token=None, payment_amount=None, **kw):
        """Mientras falte algo, ``payment_amount`` en la dirección tampoco abre la ventana de pagar. Y el reporte
        (``report_type``: pdf, html o text) lleva la dirección, el correo y el documento: sin sesión, solo la página."""
        if payment_amount or kw.get('report_type'):
            orden = _orden_con_acceso(self, order_id, access_token)
            if orden and payment_amount and orden.sudo()._dcasa_compra_por_que_no_paga():
                payment_amount = None
            if orden and orden._dcasa_compra_oculta_datos():
                kw.update(report_type=None, download=False)
        return super().portal_order_page(order_id, access_token=access_token, payment_amount=payment_amount, **kw)

    @http.route()
    def portal_my_sale_order_download_edi(self, order_id=None, access_token=None, **kw):
        """El pedido en XML lleva los mismos datos que el reporte."""
        orden = _orden_con_acceso(self, order_id, access_token)
        if orden and orden._dcasa_compra_oculta_datos():
            return request.redirect(orden.get_portal_url())
        return super().portal_my_sale_order_download_edi(order_id=order_id, access_token=access_token, **kw)


class GuiaDeEntregaConCompra(SaleStockPortal):

    def _stock_picking_check_access(self, picking_id, access_token=None):
        """La guía de entrega y la de devolución (PDF) se abren con el token del pedido y llevan su dirección."""
        guia = super()._stock_picking_check_access(picking_id, access_token=access_token)
        if guia.sale_id and guia.sale_id._dcasa_compra_oculta_datos():
            raise AccessError(request.env._('Inicie sesión para ver la guía de entrega.'))
        return guia


class MensajesDelPedidoConCompra(PortalChatter):

    @classmethod
    def _get_portal_message_fetch_domain(cls, records):
        """Los mensajes del pedido traen adjunta la cotización en PDF: sin sesión, ninguno."""
        if records._name == 'sale.order' and any(orden._dcasa_compra_oculta_datos() for orden in records):
            return Domain.FALSE
        return super()._get_portal_message_fetch_domain(records)
