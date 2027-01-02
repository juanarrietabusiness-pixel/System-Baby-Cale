"""La clienta completa lo que falta de su pedido, confirma a dónde va y lo paga, con UN solo enlace (de D'CASA; aquí
desde el 2026-12-30, docs/ENLACE_DE_COMPRA.md).

Abre el enlace sin iniciar sesión, completa «Sus datos» (una sola vez: quedan en su ficha), marca su casa en el mapa,
confirma la dirección, revisa el total y paga. Si ya estaba todo, solo confirma la dirección y paga. Quién cambia qué lo
decide ESTE archivo, no la página:

* **Nombre y documento:** los llena solo si faltan (o corrige lo que puso con este enlace). Guardados, los ve tapados y
  solo puede decir «está mal», que le avisa a quien la atiende.
* **Correo y dirección:** los llena si faltan; si ya había, da otro PARA ESTE PEDIDO (un contacto y una dirección
  aparte): lo de la ficha no se pisa ni se borra.
* **Celular:** nunca; es el del chat.
* **Con un pago en curso, pagada o confirmada:** no se edita nada. Con un pago a medio abrir puede llenar el nombre, el
  documento o el correo SI FALTAN (no cambian el total): la entrega no.
* **Un documento que ya es de otra ficha:** nunca se unen solas ni se le dice a la clienta. Sigue con su compra; queda
  en el pedido (``dcasa_compra_cedula``) y a quien la atiende le queda una tarea para revisarlo.
* **El asistente** manda el enlace, pero no recibe los datos: al chat solo llega «completó su nombre», sin el valor.

El enlace (``/mi-compra/<id>/<firma>``): la firma es un HMAC del secreto de la base; vence con el enlace de pago y deja
de abrir si el pedido se cancela o pasa a otra clienta. Pasar a pagar hereda esa hora: nadie se da más tiempo.
"""
import hashlib
import json
import logging
import re
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from odoo import api, fields, models
from odoo.addons.dcasa_contactos.models import claves
from odoo.addons.dcasa_contactos.models.res_partner import SIN_DUPLICADOS
from odoo.addons.dcasa_enlace_pago.models.sale_order import COTIZACION, ESTADOS_CON_ENLACE, dia_y_hora
from odoo.addons.dcasa_envios.motor.texto import dinero
from odoo.addons.dcasa_socios.models import bien_escrito as B
from odoo.addons.dcasa_socios.models import reglas as RSOC
from odoo.addons.dcasa_sofia.models import reglas as RS
from odoo.addons.dcasa_ubicacion.motor import geo
from odoo.exceptions import ConcurrencyError, UserError, ValidationError
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY
from odoo.tools import consteq
from odoo.tools.misc import hmac

from . import identificacion as I
from .sale_order import AGENCIA, DOMICILIO, ENTREGA_POR_DECIR, RETIRO

_logger = logging.getLogger(__name__)

RUTA = '/mi-compra/'
# La página de la compra pide la del pedido (donde de verdad se paga), no otra vez la suya (``reglas.py``).
PAGINA_DEL_PEDIDO = 'dcasa_compra_pagina_del_pedido'
# Lo que el asistente le avisa con el enlace cuando el envío puede cambiar con su casa (texto del dueño, 2027-01-02).
AVISO_DEL_ENVIO = ('Si su casa queda más lejos o más cerca, el envío se ajusta ahí mismo y usted ve el total final '
                   'antes de pagar.')
DIAS_QUE_SE_GUARDA = 180
MAX_NOMBRE = 80
MAX_CORREO = 120
REPORTABLES = {'nombre': 'el nombre', 'cedula': 'el documento'}
# Lo que se llena una sola vez: queda en su ficha.
DATOS = {'nombre', 'cedula', 'correo'}
UNA_SOLA_VEZ = {'nombre', 'cedula', 'correo', 'entrega', 'casa'}
_NOMBRE_LIMPIO = re.compile(r"^[^\W\d_]+(?:[ .'’\-]+[^\W\d_]+)*\.?$")


def nombre_tapado(nombre):
    """«Marta Prueba Pérez» → «Marta P••• P•••»."""
    palabras = (nombre or '').split()
    return ' '.join(palabras[:1] + [f'{p[:1]}•••' for p in palabras[1:]])


def correo_tapado(correo):
    local, _arroba, dominio = (correo or '').partition('@')
    return f'{local[:1]}•••{local[-1:] if len(local) > 3 else ""}@{dominio}' if dominio else ''


def telefono_tapado(telefono):
    digitos = RSOC.solo_digitos(telefono)
    if not digitos:
        return ''
    pais = '+507 ' if len(digitos) == 8 or digitos.startswith('507') else '+'
    return f'{pais}••••-{digitos[-4:]}'


def referencia_tapada(texto):
    """«Casa 24, portón negro» → «Casa 2•••»: lo justo para reconocerla."""
    texto = ' '.join((texto or '').split())
    return f'{texto[:6].strip()}•••' if texto else ''


class CompraEnlace(models.Model):
    _name = 'dcasa.compra.enlace'
    _description = 'Enlace para que la clienta complete sus datos y pague'
    _order = 'id desc'

    sal = fields.Char(required=True, readonly=True, copy=False, groups='base.group_system')
    orden_id = fields.Many2one('sale.order', 'Pedido', required=True, readonly=True, ondelete='cascade', index=True)
    partner_id = fields.Many2one('res.partner', 'Clienta', required=True, readonly=True, ondelete='cascade')
    vence = fields.Datetime(required=True, readonly=True)
    # Sube con cada cambio de la clienta: dos pestañas abiertas no se pisan sin avisar.
    version = fields.Integer(readonly=True, default=0)
    abierto_el = fields.Datetime('Lo abrió', readonly=True)
    toco_algo = fields.Boolean('Ya completó algo', readonly=True)
    a_pagar_el = fields.Datetime('Pasó a pagar', readonly=True)
    # Lo que puso con este enlace: eso (y solo eso) lo puede corregir ella misma.
    nombre_puesto = fields.Char(readonly=True)
    cedula_puesta = fields.Char(readonly=True)
    correo_puesto = fields.Char(readonly=True)
    casa_id = fields.Many2one('res.partner', 'La casa que marca', readonly=True, ondelete='set null')
    reportes = fields.Char('Dijo que está mal', readonly=True)

    # ------------------------------------------------------------------
    # El enlace
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def _encendido(self):
        return bool(self.env['dcasa.juan.ajustes'].obtener().un_solo_enlace)

    @api.private
    @api.model
    def _vigente(self, orden):
        return self.sudo().search([
            ('orden_id', '=', orden.id), ('partner_id', '=', orden.sudo().partner_id.id),
            ('vence', '>', fields.Datetime.now())], limit=1)

    @api.private
    @api.model
    def _para(self, orden):
        """El enlace vigente de este pedido (el mismo cada vez: copiarlo y mandarlo dan la misma dirección) o uno nuevo
        si no hay o ya venció. Vence cuando vence el enlace de pago de la venta."""
        orden = orden.sudo()
        enlace = self._vigente(orden)
        if enlace:
            enlace.vence = orden.dcasa_enlace_vence
        else:
            # Lo que puso con el enlace anterior de este pedido lo sigue pudiendo corregir: si no, la página nueva se
            # vería distinta según ese dato sea o no de otra ficha.
            previo = self.sudo().search(
                [('orden_id', '=', orden.id), ('partner_id', '=', orden.partner_id.id)], limit=1)
            enlace = self.sudo().create({
                'vence': orden.dcasa_enlace_vence, 'sal': secrets.token_hex(16), 'orden_id': orden.id,
                'partner_id': orden.partner_id.id, 'cedula_puesta': previo.cedula_puesta,
                'correo_puesto': previo.correo_puesto})
        if not orden.dcasa_compra_enlace:
            orden.dcasa_compra_enlace = True
        return enlace

    @api.private
    def _firma_del_enlace(self):
        self.ensure_one()
        return hmac(self.env(su=True), 'dcasa-compra-enlace', (self.id, self.sudo().sal))[:32]

    @api.private
    def _ruta(self):
        return f'{RUTA}{self.id}/{self._firma_del_enlace()}'

    @api.private
    def _url(self):
        return self.sudo().orden_id.get_base_url().rstrip('/') + self._ruta()

    @api.private
    @api.model
    def _del_enlace(self, enlace_id, firma):
        """El registro de esa dirección, o vacío (sin decir por qué)."""
        enlace = self.sudo().browse(enlace_id).exists() if 0 < enlace_id < 2**31 else self.sudo().browse()
        if not enlace or not isinstance(firma, str) or not firma.isascii() or not consteq(
                enlace._firma_del_enlace(), firma):
            return self.sudo().browse()
        return enlace

    @api.private
    def _situacion(self):
        """``abierto``, ``pago`` (en curso), ``pagada``, ``confirmada``, ``caja``, ``vencida`` o ``no_sirve``."""
        self.ensure_one()
        enlace = self.sudo()
        orden = enlace.orden_id
        if not self._encendido() or enlace.vence < fields.Datetime.now() or orden.state not in ESTADOS_CON_ENLACE \
                or orden.partner_id != enlace.partner_id:
            return 'no_sirve'
        marcha = orden._dcasa_cobro_en_marcha()
        if marcha == 'pagada':
            return 'pagada'
        if marcha == 'comprobante':
            return 'caja'
        # También uno a medio abrir: si el total cambia ahora, paga el viejo y la venta no se confirma.
        if marcha == 'en_proceso' or orden._dcasa_ubic_no_recalcular() == 'pago':
            return 'pago'
        if orden.state not in COTIZACION:
            return 'confirmada'
        if orden.validity_date and orden.validity_date < fields.Date.context_today(orden):
            return 'vencida'
        return 'abierto'

    @api.private
    def _bajo_candado(self):
        """Todo lo que escribe pasa por aquí: el pedido apartado (``_dcasa_apartar_cotizacion``, el mismo candado del
        asistente y del pago que nace) y releído. Dos pestañas van una detrás de la otra."""
        self.ensure_one()
        self.env.flush_all()
        self.sudo().orden_id._dcasa_apartar_cotizacion()
        self.env.invalidate_all()
        return self.sudo()

    # ------------------------------------------------------------------
    # Lo que ve la clienta (nada guardado sale entero)
    # ------------------------------------------------------------------

    @api.private
    def _huella_del_pedido(self):
        """Cambia si cambia algo de lo que el cliente está aceptando: las líneas, el envío, el total o a dónde va. El
        contacto con el correo de este pedido no cuenta: diría si ese correo ya es de otra ficha."""
        orden = self.sudo().orden_id
        factura = orden.partner_invoice_id
        if factura.dcasa_correo_de_compra:
            factura = orden.partner_id
        lineas = [(ln.id, ln.name, ln.product_uom_qty, ln.price_total) for ln in orden.order_line]
        crudo = json.dumps([lineas, orden.amount_total, orden.partner_shipping_id.id, factura.id,
                            orden.carrier_id.id])
        return hashlib.sha256(crudo.encode()).hexdigest()[:20]

    @api.private
    def _entrega(self, faltan):
        """A dónde va, con lo guardado tapado."""
        orden, cliente = self.sudo().orden_id, self.sudo().partner_id
        como, destino = orden._dcasa_compra_como(), orden._dcasa_compra_destino()
        donde = casa = ''
        if como == AGENCIA:
            lineas = orden._dcasa_envio_lineas()
            linea = (lineas.filtered('dcasa_envio_agencia') or lineas)[:1]
            donde = (linea.name or '').split('\n')[0]
        elif como == DOMICILIO:
            donde = destino._dcasa_ubic_donde() if destino._dcasa_ubic_punto() else (destino.city or '')
            casa = referencia_tapada(destino.dcasa_referencia)
        guardada = ''
        if como != AGENCIA and cliente._dcasa_ubic_confiable() and not (como == DOMICILIO and destino == cliente):
            guardada = cliente._dcasa_ubic_donde() or self.env._('la casa que ya nos dio')
        monto = orden._dcasa_ubic_monto_envio()
        # Sin tarifa para su casa, el envío que traía es de otro lugar: no se le enseña como si fuera el suyo.
        por_confirmar = 'envio' in faltan
        return {
            'como': como, 'donde': donde, 'casa': casa, 'guardada': guardada,
            'precio': self.env._('Por confirmar') if por_confirmar
            else dinero(monto) if monto > 0 else self.env._('Sin costo') if como == RETIRO else '',
            'sin_envio': dinero(orden.amount_total - monto) if por_confirmar else '',
            'retiro': bool(self._metodo_de_retiro()) and como != AGENCIA,
            'vetado': orden._dcasa_lugar_vetado() if 'vetado' in faltan else '',
            # Con lo que se confirma: si la dirección cambia mientras mira, lo que vio ya no vale.
            'huella': orden._dcasa_compra_huella_de_la_casa(),
        }

    @api.private
    def _cambio_de_envio(self, faltan):
        """El recuadro del envío: ``None`` si paga por el envío lo que se le dijo (o si primero tiene que decir a dónde
        va); si no, el de antes, el de ahora y el total nuevo, y si lo tiene que aceptar (solo cuando sube)."""
        orden = self.sudo().orden_id
        cambio = None if ENTREGA_POR_DECIR & set(faltan) else orden._dcasa_compra_cambio_de_envio()
        if not cambio:
            return None
        return {'sube': cambio['sube'], 'por_aceptar': 'aceptar' in faltan,
                'antes': dinero(cambio['antes']) if cambio['antes'] > 0 else self.env._('Sin costo'),
                'ahora': dinero(cambio['ahora']) if cambio['ahora'] > 0 else self.env._('Sin costo'),
                'total': dinero(cambio['total'])}

    @api.private
    def _como_lo_ve(self):
        """El estado para la página: qué falta, lo guardado TAPADO, las líneas y el total."""
        self.ensure_one()
        enlace = self.sudo()
        situacion = enlace._situacion()
        if situacion in ('no_sirve', 'vencida', 'pagada'):
            return {'situacion': situacion}
        orden, cliente = enlace.orden_id, enlace.partner_id
        faltan = orden._dcasa_compra_faltan() if orden.state in COTIZACION else []
        edita = situacion == 'abierto'
        completa = enlace._completa_datos(situacion, faltan)
        # Un pago que ya salió hacia el banco: ni se edita ni se paga otra vez. Uno a medio abrir se puede retomar.
        en_camino = situacion == 'pago' and bool(orden.transaction_ids.filtered(
            lambda tx: tx.state in ('pending', 'authorized', 'done') and not tx._dcasa_compra_se_quedo()))
        ficha = orden._dcasa_compra_ficha_del_documento()
        documento = orden.dcasa_compra_cedula or ficha.vat
        lineas = orden.order_line.filtered(lambda ln: not ln.display_type and not ln._dcasa_es_envio())
        return {
            'situacion': situacion, 'version': enlace.version, 'huella': enlace._huella_del_pedido(),
            'faltan': faltan, 'edita': edita, 'completa': completa, 'pago_en_camino': en_camino,
            'aviso_de_pago': orden._dcasa_compra_pago_en_camino() or orden._dcasa_compra_aviso_de_pago(),
            'una_sola_vez': bool((edita or completa) and UNA_SOLA_VEZ & set(faltan)),
            'puede_pagar': bool(not faltan and not en_camino and situacion in ('abierto', 'confirmada', 'pago')),
            'saludo': RS.primer_nombre(cliente.name),
            'aviso_de_salida': orden._dcasa_aviso_de_salida(),
            'datos': {
                'nombre': {'falta': 'nombre' in faltan, 'valor': '' if 'nombre' in faltan
                           else nombre_tapado(cliente.name), 'edita': bool(edita and enlace._puede_nombre())},
                'cedula': {'falta': 'cedula' in faltan, 'valor': '' if 'cedula' in faltan
                           else I.enmascarada(documento), 'tipo': I.etiqueta(documento),
                           'edita': bool(edita and enlace._puede_cedula())},
                'correo': {'falta': 'correo' in faltan, 'valor': '' if 'correo' in faltan
                           else correo_tapado(orden._dcasa_compra_correo()), 'edita': edita,
                           # Solo si su ficha ya tenía otro: si no, sería contarle que ese correo es de otra ficha.
                           'solo_este_pedido': bool(orden.partner_invoice_id.dcasa_correo_de_compra
                                                    and not enlace._correo_libre())},
                'celular': {'valor': telefono_tapado(cliente.phone)},
            },
            'entrega': enlace._entrega(faltan),
            'cambio': enlace._cambio_de_envio(faltan),
            'vence': dia_y_hora(enlace.vence),
            'pedido': {
                'numero': orden.name, 'total': dinero(orden.amount_total), 'itbms': bool(orden.amount_tax),
                'lineas': [{'cantidad': f'{ln.product_uom_qty:g}', 'nombre': enlace._nombre_de_linea(ln),
                            'total': dinero(ln.price_total)} for ln in lineas]},
        }

    @api.private
    @api.model
    def _nombre_de_linea(self, linea):
        if linea.product_id and not linea.price_total < 0:
            return linea.product_id.with_context(display_default_code=False).display_name
        return (linea.name or '').split('\n')[0]

    # ------------------------------------------------------------------
    # Avisarle a quien la atiende
    # ------------------------------------------------------------------

    @api.private
    def _avisar(self, texto, chat=None, tarea=None):
        """Una nota en el pedido y, si toca, la línea del sistema en su chat y una tarea para quien la atiende. ``chat``
        nunca lleva un dato personal: ese hilo lo lee también el asistente. Un aviso que falla nunca frena la compra."""
        self.ensure_one()
        orden = self.sudo().orden_id
        try:
            with self.env.cr.savepoint():
                if texto:
                    orden.message_post(body=texto, subtype_xmlid='mail.mt_note')
                conv = self.env['dcasa.conversacion']._de_la_venta(orden) if chat else None
                if conv:
                    conv._notificar_panel('mensaje', conv._aviso(chat))
                personas = orden._dcasa_enlace_quien_atiende() if tarea else None
                if personas:
                    orden.activity_schedule('mail.mail_activity_data_todo', user_id=personas[0].id, summary=tarea,
                                            note=texto)
        except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
            raise
        except Exception:   # noqa: BLE001 — el aviso es un extra
            _logger.exception('Compra: no se pudo avisar del enlace %s.', self.id)

    @api.private
    def _toco(self, **valores):
        self.sudo().write({**valores, 'version': self.sudo().version + 1, 'toco_algo': True})

    # ------------------------------------------------------------------
    # «Sus datos»
    # ------------------------------------------------------------------

    @api.private
    def _puede_nombre(self):
        enlace = self.sudo()
        nombre = enlace.partner_id.name
        return bool(RS.falta_el_nombre(nombre) or (enlace.nombre_puesto and enlace.nombre_puesto == nombre))

    @api.private
    def _puede_cedula(self):
        enlace = self.sudo()
        ficha = enlace.orden_id._dcasa_compra_ficha_del_documento()
        return bool(not (ficha.vat or '').strip() or not I.revisar(ficha.vat)['ok']
                    or (enlace.cedula_puesta and enlace.cedula_puesta == ficha.vat))

    @api.private
    def _correo_libre(self):
        """¿El correo de su ficha se puede cambiar? Sí si no tiene, si no sirve o si lo puso ella con su enlace."""
        enlace = self.sudo()
        guardado = (enlace.partner_id.email or '').strip().lower()
        return bool(not guardado or B.problema_del_correo(guardado)[0] or enlace.correo_puesto == guardado)

    @api.private
    def _completa_datos(self, situacion, faltan):
        """¿Con un pago a medio abrir le falta algo de «Sus datos»? Eso no cambia el total: se puede llenar."""
        return bool(situacion == 'pago' and DATOS & set(faltan) and self.sudo().orden_id._dcasa_compra_pago_a_medias())

    @api.private
    def _guardar_datos(self, cuerpo):
        """``{ok, errores: {campo: {mensaje, sugerencia?}}, estado}``. Lo que está bien se guarda aunque otra cosa esté
        mal: si se va a la mitad, eso ya quedó."""
        enlace = self._bajo_candado()
        no = enlace._no_se_edita(cuerpo, datos=True)
        if no:
            return no
        errores, version = {}, enlace.version
        # Con un pago a medio abrir, solo lo que falta.
        abierto, faltaban = enlace._situacion() == 'abierto', enlace.orden_id._dcasa_compra_faltan()
        for campo in ('nombre', 'cedula', 'correo'):
            valor = cuerpo.get(campo) if abierto or campo in faltaban else None
            if isinstance(valor, str) and valor.strip():
                error = getattr(enlace, f'_poner_{campo}')(valor, cuerpo)
                if error:
                    errores[campo] = error if isinstance(error, dict) else {'mensaje': error}
        faltan = enlace.orden_id._dcasa_compra_faltan()
        vacios = {'nombre': self.env._('Escriba su nombre y su apellido.'), 'cedula': I.mensaje(
            self.env, 'vacio'), 'correo': self.env._('Escriba su correo: ahí le llega su factura.')}
        for campo, mensaje in vacios.items():
            if campo in faltan and campo not in errores:
                errores[campo] = {'mensaje': mensaje}
        if not errores and enlace.version != version:
            enlace._avisar('', chat=self.env._('La clienta completó sus datos con el enlace de su pedido %s.',
                                               enlace.orden_id.name))
        return {'ok': not errores, 'errores': errores, 'estado': enlace._como_lo_ve()}

    @api.private
    def _no_se_edita(self, cuerpo, datos=False):
        """La respuesta si ya no se puede editar o si cambió en otra pestaña; si no, ``None``. ``datos``: lo que quiere
        es completar «Sus datos»."""
        estado = self._como_lo_ve()
        if estado['situacion'] != 'abierto' and not (datos and estado.get('completa')):
            return {'ok': False, 'errores': {}, 'cerrado': True, 'estado': estado}
        if cuerpo.get('version') != estado['version']:
            return {'ok': False, 'errores': {}, 'estado': estado, 'aviso': self.env._(
                'Esto cambió en otra ventana. Revise cómo quedó y siga.')}
        return None

    @api.private
    def _poner_nombre(self, valor, _cuerpo):
        enlace = self.sudo()
        if not enlace._puede_nombre():
            return None   # alguien del equipo ya lo puso: manda lo guardado
        nombre = geo.texto_corto(valor, MAX_NOMBRE + 1)
        if len(nombre) > MAX_NOMBRE or not _NOMBRE_LIMPIO.match(nombre):
            return self.env._('Escriba solo su nombre y su apellido, con letras.')
        if RS.falta_el_nombre(nombre):
            return self.env._('Escriba su nombre y su apellido.')
        cliente = enlace.partner_id
        antes = cliente.name
        if nombre != antes:
            cliente.write({'name': nombre})
            enlace._toco(nombre_puesto=cliente.name)
            enlace._avisar(self.env._('La clienta completó su nombre con el enlace: %(ahora)s (antes: «%(antes)s»).',
                                      ahora=cliente.name, antes=antes or '—'))
        return None

    @api.private
    def _poner_cedula(self, valor, cuerpo):
        enlace = self.sudo()
        if not enlace._puede_cedula():
            return None
        tipo = cuerpo.get('tipo') if cuerpo.get('tipo') in I.NOMBRES else None
        datos = I.revisar(valor, tipo)
        if not datos['ok']:
            return I.mensaje(self.env, datos['codigo'], tipo)
        ficha, orden = enlace.orden_id._dcasa_compra_ficha_del_documento(), enlace.orden_id
        antes = (ficha.vat or '').strip()
        if datos['valor'] in (antes, orden.dcasa_compra_cedula):
            return None
        # Ya había una, escrita sin guiones: la clienta pone los guiones, no otro número.
        if antes and antes != enlace.cedula_puesta and I.revisar(antes)['codigo'] == 'sin_guiones' \
                and not I.solo_cambian_los_guiones(antes, datos['valor']):
            enlace._reportar('cedula')
            return self.env._('No es la misma que tenemos. Ya le avisamos a quien la atiende: escríbanos por el chat.')
        otra = enlace._de_otra_ficha(ficha, datos['valor'])
        if not otra:
            valores = {'vat': datos['valor']}
            # Con la factura electrónica encendida, el DV pide además la ubicación de la DGI: lo completa el equipo.
            if datos['dv'] and not ficha.l10n_pa_dv and not enlace._fe_encendida():
                valores['l10n_pa_dv'] = datos['dv']
            try:
                with self.env.cr.savepoint():
                    ficha.write(valores)
            except ValidationError:   # otra ficha la guardó en este mismo momento
                otra = enlace._de_otra_ficha(ficha, datos['valor']) or True
        if otra:
            enlace._cedula_por_revisar(datos, otra)
            return None
        if orden.dcasa_compra_cedula:
            orden.dcasa_compra_cedula = False
        enlace._toco(cedula_puesta=ficha.vat)
        detalle = self.env._(' Es poco común: revísenla.') if datos['aviso'] else ''
        if datos['tipo'] == 'pasaporte':
            detalle += self.env._(' Es un pasaporte: pongan su país en la ficha.')
        if datos['dv'] and 'l10n_pa_dv' not in valores:
            detalle += self.env._(' Dio también el DV %s.', datos['dv'])
        enlace._avisar(self.env._('La clienta completó su documento con el enlace: %(tipo)s %(valor)s.%(detalle)s',
                                  tipo=I.NOMBRES[datos['tipo']], valor=datos['valor'], detalle=detalle))
        return None

    @api.private
    def _fe_encendida(self):
        empresa = self.sudo().orden_id.company_id
        return bool('l10n_pa_fe_activo' in empresa._fields and empresa._l10n_pa_fe_operando())

    @api.private
    def _de_otra_ficha(self, ficha, valor):
        """La OTRA ficha que ya tiene ese documento (también una persona con cuenta en la tienda), o vacío. Nunca se le
        dice a la clienta."""
        for forma in I.variantes(valor):
            otra = ficha._dcasa_otra_ficha('ruc', claves.llave_vat(forma)) or ficha._dcasa_duena_del_dato(ruc=forma)
            if otra and otra != ficha:
                return otra
        return ficha.browse()

    @api.private
    def _cedula_por_revisar(self, datos, otra):
        """Ya es de otra ficha: el pedido la guarda aparte, la compra sigue y la persona lo revisa."""
        enlace = self.sudo()
        enlace.orden_id.dcasa_compra_cedula = datos['valor']
        enlace._toco()
        de_quien = otra.display_name if isinstance(otra, models.BaseModel) else self.env._('otra ficha')
        enlace._avisar(self.env._(
            'La clienta dio el documento %(valor)s, que ya está en la ficha de «%(otra)s». No se guardó en la suya ni '
            'se unieron, y a ella no se le dijo nada. Si paga así, su factura sale a su nombre sin cédula. Revisen si '
            'es la misma persona (Socios › Posibles duplicados).', valor=datos['valor'], otra=de_quien),
            tarea=self.env._('Cédula repetida: revisar'))

    @api.private
    def _leer_correo(self, valor, seguro):
        """``(correo, error)``: el correo limpio, o qué está mal."""
        cliente = self.sudo().partner_id
        correo = geo.texto_corto(valor, MAX_CORREO + 1).lower()
        codigo, sugerencia = ('formato', None) if len(correo) > MAX_CORREO else B.problema_del_correo(correo)
        raro = codigo == 'dedo' and seguro == correo   # un dominio poco común que ella dijo que está bien
        error = None
        if codigo and not raro:
            if sugerencia:
                error = {'mensaje': self.env._('¿Quiso decir %s?', sugerencia), 'sugerencia': sugerencia,
                         'seguro': codigo == 'dedo'}
            else:
                error = self.env._('Escriba su correo de verdad: ahí le llega su factura.') if codigo == 'relleno' \
                    else self.env._('Revise su correo. Debe verse así: nombre@gmail.com')
        elif not raro:
            correo = B.correo_limpio(correo)
        if not error and correo in cliente._dcasa_correos_del_equipo(excepto=cliente):
            # Sin decir de quién es.
            error = self.env._('No podemos mandar su factura a ese correo: escriba otro.')
        return correo, error

    @api.private
    def _poner_correo(self, valor, cuerpo):
        enlace = self.sudo()
        cliente, orden = enlace.partner_id, enlace.orden_id
        correo, error = enlace._leer_correo(valor, cuerpo.get('correo_seguro'))
        if error:
            return error
        guardado = (cliente.email or '').strip().lower()
        if correo == guardado:   # vuelve al de su ficha
            if orden.partner_invoice_id.dcasa_correo_de_compra:
                orden.partner_invoice_id = cliente
                enlace._toco()
            return None
        if enlace._correo_libre() and not cliente._dcasa_otra_ficha('correo', correo) \
                and cliente._dcasa_duena_del_dato(correo=correo) in (cliente, cliente.browse()):
            cliente.email = correo
            if orden.partner_invoice_id.dcasa_correo_de_compra:
                orden.partner_invoice_id = cliente
            enlace._toco(correo_puesto=correo)
            enlace._avisar(self.env._('La clienta completó su correo con el enlace: %s.', correo))
            return None
        # Ya tenía uno (o ese es de otra ficha, y no se le dice): solo para este pedido.
        contacto = orden.partner_invoice_id
        if contacto.dcasa_correo_de_compra:
            if contacto.email != correo:
                contacto.email = correo
                enlace._toco()
        else:
            orden.partner_invoice_id = self.env['res.partner'].sudo().with_context(**{SIN_DUPLICADOS: True}).create({
                'email': correo, 'parent_id': cliente.id, 'type': 'other', 'name': cliente.name,
                'dcasa_correo_de_compra': True, 'phone': cliente.phone, 'street': cliente.street,
                'street2': cliente.street2, 'city': cliente.city, 'state_id': cliente.state_id.id,
                'country_id': cliente.country_id.id})
            enlace._toco()
        enlace._avisar(self.env._('La clienta pidió que la factura de este pedido le llegue a %s. El correo de su '
                                  'ficha no cambió.', correo))
        return None

    # ------------------------------------------------------------------
    # «Su entrega»
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def _metodo_de_retiro(self):
        """El «Retiro en la tienda», solo si está activo y publicado (en Baby Caleb hoy está archivado)."""
        return self.env['delivery.carrier'].sudo().search(
            [('dcasa_es_retiro', '=', True), ('is_published', '=', True)], limit=1)

    @api.private
    def _error_de_entrega(self, mensaje):
        return {'ok': False, 'estado': self._como_lo_ve(), 'errores': {'entrega': {'mensaje': mensaje}}}

    @api.private
    def _poner_entrega(self, cuerpo):
        """``opcion``: ``mapa`` (devuelve ``ir``: la página del mapa, que al confirmar vuelve sola), ``guardada`` (la
        casa de su ficha) o ``retiro``. ``otra``: dijo «No, a otra» — su dirección guardada no se toca."""
        enlace = self._bajo_candado()
        no = enlace._no_se_edita(cuerpo)
        if no:
            return no
        orden, opcion = enlace.orden_id, cuerpo.get('opcion')
        if orden._dcasa_compra_como() == AGENCIA:
            return enlace._error_de_entrega(self.env._(
                'Su pedido va por la agencia. Escríbanos por el chat para cambiarlo.'))
        if enlace._envio_de_una_persona():
            texto = self.env._('La clienta quiere cambiar la entrega de %s, pero el precio del envío lo puso una '
                               'persona: no se cambió nada. Escríbanle.', orden.name)
            enlace._avisar(texto, chat=texto, tarea=self.env._('Quiere cambiar la dirección'))
            return enlace._error_de_entrega(self.env._(
                'El precio de su envío lo acordó con la tienda. Ya le avisamos a quien la atiende: escríbanos por el '
                'chat para cambiar la dirección.'))
        if opcion == 'mapa':
            return {'ok': True, 'errores': {}, 'ir': enlace._enlace_del_mapa(otra=cuerpo.get('otra') is True)}
        antes = orden.amount_total
        orden._dcasa_compra_envio_dicho_si_falta()
        if opcion == 'guardada' and enlace.partner_id._dcasa_ubic_confiable():
            enlace._llevar_a(enlace.partner_id)
            enlace._envio_al_dia()
            enlace._casa_marcada(antes)
            return {'ok': True, 'errores': {}, 'estado': enlace._como_lo_ve()}
        metodo = enlace._metodo_de_retiro()
        if opcion == 'retiro' and metodo:
            orden._set_delivery_method(metodo)
            orden.dcasa_compra_sin_tarifa = False
            enlace._toco()
            texto = self.env._('La clienta escogió retirar en la tienda. Total: %(ahora)s (antes %(antes)s).',
                               ahora=dinero(orden.amount_total), antes=dinero(antes))
            enlace._avisar(texto, chat=texto)
            return {'ok': True, 'errores': {}, 'estado': enlace._como_lo_ve()}
        return enlace._error_de_entrega(self.env._('Escoja cómo se lo entregamos.'))

    @api.private
    def _envio_de_una_persona(self):
        """¿Ya hay una dirección completa con un envío cuyo precio puso una persona? Otra dirección dejaría ese precio
        para un lugar que nadie cotizó."""
        orden = self.sudo().orden_id
        return bool(orden._dcasa_ubic_no_recalcular() == 'ajeno' and 'casa' not in orden._dcasa_compra_faltan())

    @api.private
    def _enlace_del_mapa(self, otra=False):
        """La página del mapa (``/u/<secreto>``) para este pedido. Una dirección confiable nunca se pisa: la nueva es
        una dirección aparte de la clienta. Sin punto confiable, se completa la que tiene."""
        enlace = self.sudo()
        orden, cliente = enlace.orden_id, enlace.partner_id
        destino = orden._dcasa_compra_destino()
        Mapa = self.env['dcasa.ubicacion.enlace'].sudo()
        suya = destino.commercial_partner_id == cliente.commercial_partner_id
        propia = enlace.casa_id if enlace.casa_id.dcasa_otra_casa and enlace.casa_id.parent_id == cliente else None
        if not otra and suya and not destino._dcasa_ubic_confiable():
            mapa, url = Mapa._crear(destino, orden=orden, creado_por='pedido')
        elif propia and (propia == destino or not propia._dcasa_ubic_punto()):
            mapa, url = Mapa._crear(propia, orden=orden, creado_por='pedido')
        else:
            mapa, url = Mapa._crear(cliente, orden=orden, creado_por='pedido', para_otra_casa=True)
        mapa.dcasa_compra_id = enlace
        if enlace.casa_id != mapa.partner_id:
            enlace.casa_id = mapa.partner_id
        return '/u/' + url.rsplit('/u/', 1)[1]

    @api.private
    def _llevar_a(self, casa):
        """El pedido va a domicilio a ``casa``. Quien llama pone el envío al día después."""
        orden = self.sudo().orden_id
        if orden.partner_shipping_id != casa:
            orden.partner_shipping_id = casa
        if not orden.carrier_id.dcasa_por_cotizar and orden._dcasa_ubic_no_recalcular() != 'ajeno':
            domicilio = orden._dcasa_envio_transportista()
            if domicilio:
                orden.carrier_id = domicilio

    @api.private
    def _envio_al_dia(self):
        """El envío (y el total) salen del punto de la dirección, con las reglas de siempre."""
        orden = self.sudo().orden_id
        if orden.carrier_id.dcasa_por_cotizar and not orden._dcasa_ubic_no_recalcular() \
                and orden._dcasa_envio_por_ubicacion():
            orden._dcasa_ubic_envio_al_punto()

    @api.private
    def _revisar_tarifa(self):
        """¿Quedó sin costo de envío porque la tabla no da precio para su casa? No paga hasta que lo vea el equipo."""
        orden = self.sudo().orden_id
        falta = bool(not orden._dcasa_envio_por_ubicacion() and (
            not any(ln.price_unit > 0 for ln in orden._dcasa_envio_lineas())
            or orden._dcasa_ubic_envio_de_otro_lugar()))
        if orden.dcasa_compra_sin_tarifa != falta:
            orden.dcasa_compra_sin_tarifa = falta
        return falta and not orden._dcasa_lugar_vetado()

    @api.private
    def _casa_marcada(self, antes):
        """Acaba de decir a dónde va: cuenta como confirmada (si el punto es confiable) y el equipo se entera."""
        enlace = self.sudo()
        orden = enlace.orden_id
        casa = orden._dcasa_compra_destino()
        enlace._toco()
        if casa._dcasa_ubic_confiable():
            orden._dcasa_compra_confirmar_casa()
        texto = self.env._('La clienta marcó con el enlace a dónde va su pedido %(n)s: %(donde)s. Total: %(ahora)s '
                           '(antes %(antes)s).', n=orden.name,
                           donde=casa._dcasa_ubic_donde() or self.env._('sin zona en la tabla'),
                           ahora=dinero(orden.amount_total), antes=dinero(antes))
        tarea = None
        if enlace._revisar_tarifa():
            texto += ' ' + self.env._('Ese lugar no tiene tarifa: no puede pagar hasta que le pongan el envío o toquen '
                                      '«Cobrar sin envío» en la cotización.')
            tarea = self.env._('Poner el precio del envío')
        elif orden._dcasa_ubic_no_recalcular() == 'ajeno':
            texto += ' ' + self.env._('El precio del envío lo puso una persona y no cambió: '
                                      'revisen si está bien para ese lugar.')
            tarea = self.env._('Revisar el precio del envío')
        enlace._avisar(texto, chat=texto, tarea=tarea)

    @api.private
    def _confirmar_direccion(self, cuerpo):
        """«Sí, a esta dirección». Vale solo para la que está viendo; el envío queda con el precio de esa casa."""
        enlace = self._bajo_candado()
        orden, estado = enlace.orden_id, enlace._como_lo_ve()
        if estado['situacion'] not in ('abierto', 'pago') or estado['pago_en_camino']:
            return {'ok': False, 'errores': {}, 'cerrado': True, 'estado': estado}
        if 'confirmar' not in estado['faltan']:
            return {'ok': 'casa' not in estado['faltan'], 'errores': {}, 'estado': estado}
        if cuerpo.get('casa') != estado['entrega']['huella']:
            return {'ok': False, 'errores': {}, 'estado': estado, 'aviso': self.env._(
                'La dirección cambió mientras la revisaba. Mírela y díganos si es ahí.')}
        antes = orden.amount_total
        if estado['situacion'] == 'abierto':
            orden._dcasa_compra_envio_dicho_si_falta()
            enlace._envio_al_dia()
        orden._dcasa_compra_confirmar_casa()
        enlace.version += 1
        tarea = None
        texto = self.env._('La clienta confirmó a dónde va su pedido %(n)s: %(donde)s.', n=orden.name,
                           donde=orden._dcasa_compra_destino()._dcasa_ubic_donde() or '—')
        if enlace._revisar_tarifa():
            texto += ' ' + self.env._('Ese lugar no tiene tarifa: no puede pagar hasta que le pongan el envío o toquen '
                                      '«Cobrar sin envío» en la cotización.')
            tarea = self.env._('Poner el precio del envío')
        enlace._avisar(texto, chat=texto, tarea=tarea)
        respuesta = {'ok': True, 'errores': {}, 'estado': enlace._como_lo_ve()}
        if orden.currency_id.compare_amounts(antes, orden.amount_total) and not respuesta['estado'].get('cambio'):
            respuesta['aviso'] = self.env._('Con el envío a esa dirección, el total es %s.', dinero(orden.amount_total))
        return respuesta

    @api.private
    def _aceptar_total(self, cuerpo):
        """«Acepto el total de $…»: el envío subió con su casa y, hasta que lo acepte, no paga. Vale solo para el
        pedido que está viendo (``huella``): si cambió mientras lo miraba, lo ve otra vez."""
        enlace = self._bajo_candado()
        orden, estado = enlace.orden_id, enlace._como_lo_ve()
        if estado['situacion'] not in ('abierto', 'pago') or estado['pago_en_camino']:
            return {'ok': False, 'errores': {}, 'cerrado': True, 'estado': estado}
        if 'aceptar' not in estado['faltan']:
            return {'ok': True, 'errores': {}, 'estado': estado}
        if cuerpo.get('huella') != estado['huella']:
            return {'ok': False, 'errores': {}, 'estado': estado, 'aviso': self.env._(
                'Su pedido cambió mientras lo revisaba: el total ahora es %s. Mírelo y acéptelo.',
                estado['pedido']['total'])}
        cambio = estado['cambio']
        orden._dcasa_compra_aceptar_envio()
        enlace.version += 1
        texto = self.env._('La clienta aceptó el total nuevo de su pedido %(n)s: %(total)s (envío: antes %(antes)s, '
                           'ahora %(ahora)s).', n=orden.name, total=cambio['total'], antes=cambio['antes'],
                           ahora=cambio['ahora'])
        enlace._avisar(texto, chat=texto)
        return {'ok': True, 'errores': {}, 'estado': enlace._como_lo_ve()}

    # ------------------------------------------------------------------
    # «Está mal» y pagar
    # ------------------------------------------------------------------

    @api.private
    def _reportar(self, dato):
        """Avisa una sola vez por dato: tocarlo muchas veces no llena de tareas a nadie."""
        enlace = self.sudo()
        ya = set((enlace.reportes or '').split(',')) - {''}
        if dato in ya:
            return
        enlace.reportes = ','.join(sorted(ya | {dato}))
        enlace._avisar(self.env._('La clienta dice que %s que tenemos guardado está mal. Pregúntenle y corríjanlo en '
                                  'su ficha.', self.env._(REPORTABLES[dato])), chat=self.env._(
                                      'La clienta dice que un dato suyo está mal: está en la nota de su pedido %s.',
                                      enlace.orden_id.name), tarea=self.env._('Dato mal: revisar'))

    @api.private
    def _esta_mal(self, cuerpo):
        enlace = self._bajo_candado()
        dato = cuerpo.get('dato')
        if dato not in REPORTABLES or enlace._situacion() in ('no_sirve', 'vencida'):
            return {'ok': False}
        enlace._reportar(dato)
        return {'ok': True}

    @api.private
    def _agotados(self):
        """Lo que lee la clienta si algo de su cotización ya no está en bodega, o ``None``. Avisa aquí mismo y no con
        ``_dcasa_enlace_frenar_agotados``: ese escribe la venta por otra conexión y esperaría para siempre el candado
        que ya tiene esta."""
        enlace = self.sudo()
        orden = enlace.orden_id
        if not self.env['dcasa.juan.ajustes'].obtener().enlace_linea_frenar_agotados:
            return None
        faltan = orden._dcasa_enlace_agotados()
        if not faltan:
            return None
        try:
            with self.env.cr.savepoint():
                orden._dcasa_enlace_escribir_aviso([(p.display_name, pide, libres) for p, pide, libres in faltan])
        except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
            raise
        except Exception:   # noqa: BLE001 — el aviso es un extra
            _logger.exception('Compra: no se pudo avisar que algo de %s se agotó.', orden.name)
        return orden._dcasa_enlace_mensaje_agotado(faltan)

    @api.private
    def _pagar(self, cuerpo):
        """``{ok, ir}``: la página de pago de siempre, por el total. Si algo de lo que aceptó cambió (el equipo tocó la
        cotización), no pasa: devuelve el total nuevo para que lo vea primero."""
        enlace = self._bajo_candado()
        estado, orden = enlace._como_lo_ve(), enlace.orden_id
        if not estado.get('puede_pagar'):
            return {'ok': False, 'errores': {}, 'estado': estado}
        if cuerpo.get('huella') != estado['huella']:
            return {'ok': False, 'errores': {}, 'estado': estado, 'aviso': self.env._(
                'Su pedido cambió: el total ahora es %s. Revíselo y toque «Pagar» otra vez.',
                estado['pedido']['total'])}
        agotados = enlace._agotados()
        if agotados:
            return {'ok': False, 'errores': {}, 'estado': estado, 'aviso': agotados}
        try:
            with self.env.cr.savepoint():
                url = self.env['dcasa.enlace.pago'].sudo().with_context(**{PAGINA_DEL_PEDIDO: True})._url(orden)
                # Pasar a pagar no le da más tiempo: hereda la hora de este enlace.
                orden.dcasa_enlace_vence = enlace.vence
        except UserError:
            return {'ok': False, 'errores': {}, 'estado': estado, 'aviso': self.env._(
                'Ahora mismo no se puede pagar en línea. Escríbanos por el chat y le ayudamos.')}
        if not enlace.a_pagar_el:
            enlace.a_pagar_el = fields.Datetime.now()
            texto = self.env._('La clienta revisó su pedido %(n)s con el enlace y pasó a pagar %(total)s.',
                               n=orden.name, total=dinero(orden.amount_total))
            enlace._avisar(texto, chat=texto)
        partes = urlsplit(url)
        return {'ok': True, 'ir': f'{partes.path}?{partes.query}'}

    @api.autovacuum
    def _gc_enlaces_viejos(self):
        self.sudo().search([('vence', '<', fields.Datetime.now() - timedelta(days=DIAS_QUE_SE_GUARDA))]).unlink()
