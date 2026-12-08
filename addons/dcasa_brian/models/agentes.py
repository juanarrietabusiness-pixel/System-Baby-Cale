"""Agentes de IA en el MCP de Brian (Grok Bot, Muse, Claude u otros): quién es «agente», qué se les cierra SIEMPRE y
el interruptor de pausa. Ver docs/AGENTES_IA.md.

Un **usuario agente** es un usuario interno de Odoo que es miembro de un grupo marcado como «agente»:

* ``dcasa_brian.group_agente_ia`` (siempre existe: es el que se le da a una llave de agente de gerencia o de
  administración, junto con sus grupos de siempre);
* los de ``dcasa_brian.grupos_agente`` (parámetro del sistema, ids externos separados por coma; uno que no existe se
  ignora).

Qué cambia para un usuario agente (los demás usuarios no cambian):

1. **Lista permitida**: solo ve y corre las herramientas con ``agentes=True`` (``registro.py``), también en
   ``tools/list`` del MCP. Otras se pueden abrir sin tocar el decorador con ``nombres_para_agentes`` (o el parámetro
   ``dcasa_brian.herramientas_agentes``).
2. **Bloqueado siempre** (pedido del dueño, 2026-12-07): confirmar pagos, dar descuentos por encima del tope, borrar
   o editar el historial (facturas, conversaciones, mensajes, libros inmutables) y, desde el 2026-12-08, enseñarle,
   cambiarle o quitarle conocimiento al asistente de clientes (leerlo sí). Ni ve ni corre esas herramientas ni
   sus equivalentes, tengan o no ``agentes=True`` y aunque sus grupos normales (Caja, Gerencia, administrador) se las
   darían. Está en ``motivo_bloqueo`` y lo revisa la política en cada llamada (defensa en profundidad).
3. **Lo sensible lo confirma una persona** (``brian.herramientas.confirmar_de_agente``): de Gerencia o un
   administrador (o de los grupos de ``dcasa_brian.grupos_persona``); nunca el propio agente. Queda ``confirmado_por``
   en ``brian.accion``.
4. **Pausa** (``dcasa_brian.agentes_pausados``, el «botón rojo»): con el interruptor en verdadero, todo lo que ESCRIBE
   un agente (construcción y sensibles) se rechaza con un mensaje claro y queda en la bitácora como «bloqueada»; las
   lecturas siguen. Pausar: Gerencia o un administrador; reanudar: solo Gerencia (``poner_pausa`` y las herramientas
   ``pausar_agentes``/``reanudar_agentes``).
5. **No cuenta como persona**: un agente con el rol Gerencia tiene también Caja y Vendedora (los roles se implican),
   pero no es Caja ni una vendedora de verdad (``res.users._dcasa_solo_personas``, que ``dcasa_base`` consulta): no
   recibe conversaciones del reparto, ni avisos, ni claves de descuento; no cobra (``_dcasa_puede_cobrar``); no
   aprueba descuentos; y siempre pasa por el tope de descuento, aunque corra en sudo (``_dcasa_sin_tope``).
6. **«No contactar»**: nunca le escribe a quien lo pidió, por ningún canal (``dcasa_conversaciones``, en
   ``dcasa.mensaje.create``).
"""
import re

from odoo import api, models
from odoo.exceptions import AccessError
from odoo.tools import str2bool

from .registro import normalizar

GRUPO_AGENTE = 'dcasa_brian.group_agente_ia'
GRUPOS_AGENTE_DE_FABRICA = (GRUPO_AGENTE,)
GRUPOS_PERSONA_DE_FABRICA = ()
PARAM_GRUPOS_AGENTE = 'dcasa_brian.grupos_agente'
PARAM_GRUPOS_PERSONA = 'dcasa_brian.grupos_persona'
PARAM_HERRAMIENTAS = 'dcasa_brian.herramientas_agentes'
PARAM_PAUSA = 'dcasa_brian.agentes_pausados'
# Gerencia y administración: quienes confirman lo de los agentes, pausan y usan las herramientas de gerencia.
GERENCIA_O_ADMIN = ('sales_team.group_sale_manager', 'base.group_system')
# Reanudar a los agentes pausados: solo Gerencia (pedido del dueño, 2026-12-07).
SOLO_GERENCIA = ('sales_team.group_sale_manager',)

MENSAJE_PAGOS = ('Un agente de IA nunca confirma pagos: un pago lo confirma siempre una persona. Puedes dar tu '
                 'opinión con proponer_comprobante o pasarle la conversación a una persona.')
MENSAJE_DESCUENTOS = ('Un agente de IA no da ni autoriza descuentos por encima del tope: eso lo decide una persona de '
                      'Gerencia. Pídeselo a una persona.')
MENSAJE_HISTORIAL = ('Un agente de IA nunca borra ni edita el historial (facturas, conversaciones, mensajes, libros '
                     'de puntos o de acciones): se corrige con asientos contrarios, por una persona.')
MENSAJE_CONOCIMIENTO = ('Un agente de IA no cambia lo que sabe el asistente de clientes (Conocimiento del bot): él se '
                        'lo dice a las clientas. Propónselo a una persona de Gerencia, que lo enseña por Brian o en la '
                        'pantalla.')
MENSAJE_PAUSA = ('Los agentes de IA están pausados: no pueden escribir ni cambiar nada hasta que Gerencia los reanude '
                 '(las consultas siguen funcionando).')
MENSAJE_SOLO_GERENCIA = 'Solo Gerencia reanuda a los agentes de IA.'

# Confirmar pagos. Los nombres que existen hoy; los patrones atrapan los que se agreguen (p. ej. «validar_comprobante»).
# OJO: «proponer_comprobante» NO está aquí: propone, no valida ni registra el pago.
BLOQUEADAS_POR_PAGOS = frozenset({
    'registrar_pago', 'conciliar_movimiento', 'cerrar_saldos_de_centavos',
})
# Dar o autorizar un descuento por encima del tope de la vendedora: lo decide una persona de Gerencia.
BLOQUEADAS_POR_DESCUENTOS = frozenset({
    'decidir_descuento', 'aplicar_descuento_con_clave',
})
_PATRON_DESCUENTOS = re.compile(r'^(autorizar|aprobar|decidir|aplicar|dar)_(el_|un_)?descuento')
# Lo que sabe el asistente de clientes (2026-12-08, revisión del conocimiento por MCP, traída de D'CASA): leerlo sí;
# enseñarle, cambiarlo o quitarlo, nunca, aunque alguien lo abra en «dcasa_brian.herramientas_agentes». El patrón
# atrapa los que se agreguen («ensenar_a_…», «…_conocimiento»).
BLOQUEADAS_POR_CONOCIMIENTO = frozenset({'ensenar_a_caleb', 'cambiar_conocimiento', 'borrar_conocimiento'})
_PATRON_CONOCIMIENTO = re.compile(r'^(ensenar|ensenale)_|_conocimiento(_|$)')
# Borrar o editar el historial: facturas (y sus líneas), cierres contables y los libros que solo aceptan asientos.
BLOQUEADAS_POR_HISTORIAL = frozenset({
    'editar_factura', 'agregar_linea_factura', 'quitar_linea_factura', 'publicar_factura', 'cerrar_mes',
    'ajustar_puntos', 'ajustar_puntos_vendedor',
})
_PATRON_PAGOS = re.compile(
    r'^(registrar|confirmar|validar|aprobar|conciliar|cobrar)_(el_|los_|un_|una_)?'
    r'(pago|pagos|cobro|cobros|comprobante|comprobantes|abono|abonos)(_|$)')
_PATRON_BORRAR = re.compile(r'^(eliminar|borrar|vaciar|purgar)(_|$)')
_PATRON_EDITAR = re.compile(
    r'^(editar|modificar|corregir|reescribir|cambiar|quitar|anular|ajustar)_.*'
    r'(historial|conversacion|mensaje|factura|libro|movimiento|asiento|bitacora|evento|accion)')
# Un ``modelo`` que es historial: una herramienta que escribe (no lee) sobre ellos se rechaza.
MODELOS_DE_HISTORIAL = frozenset({
    'account.move', 'account.move.line', 'account.payment', 'account.partial.reconcile', 'account.full.reconcile',
    'account.bank.statement', 'account.bank.statement.line', 'account.analytic.line', 'mail.message',
    'dcasa.movimiento', 'dcasa.vend.movimiento', 'dcasa.conversacion', 'dcasa.mensaje', 'dcasa.mensaje.parte',
    'dcasa.primer.contacto', 'brian.accion', 'brian.mensaje', 'brian.conversacion', 'brian.agente.ia.evento',
})


class BrianAgentes(models.AbstractModel):
    """Reglas de los agentes de IA. AbstractModel sin ACL: nada de aquí se llama por RPC (todo es ``_`` o privado)."""
    _name = 'brian.agentes'
    _description = 'Agentes de IA de Brian'

    # ------------------------------------------------------------------
    # Quién es agente, quién es persona
    # ------------------------------------------------------------------

    @api.model
    def _ids_externos_de(self, de_fabrica, parametro):
        extra = (self.env['ir.config_parameter'].sudo().get_param(parametro) or '').split(',')
        vistos, salida = set(), []
        for xmlid in [*de_fabrica, *(x.strip() for x in extra)]:
            if xmlid and '.' in xmlid and xmlid not in vistos:
                vistos.add(xmlid)
                salida.append(xmlid)
        return salida

    @api.private
    @api.model
    def grupos_agente(self):
        """Los ids externos de los grupos que vuelven agente a un usuario (los que no existen no estorban)."""
        return self._ids_externos_de(GRUPOS_AGENTE_DE_FABRICA, PARAM_GRUPOS_AGENTE)

    @api.private
    @api.model
    def grupos_persona(self):
        """Los ids externos de los grupos de las personas que confirman lo de los agentes (además de Gerencia)."""
        return self._ids_externos_de(GRUPOS_PERSONA_DE_FABRICA, PARAM_GRUPOS_PERSONA)

    @api.private
    @api.model
    def nombres_para_agentes(self):
        """PUNTO DE EXTENSIÓN. Nombres de herramientas que se abren a los agentes sin que su decorador diga
        ``agentes=True`` (otro módulo puede sumar aquí las que reusa). Lo que está bloqueado SIEMPRE no se abre aunque
        aparezca aquí. Además, ``dcasa_brian.herramientas_agentes``."""
        extra = (self.env['ir.config_parameter'].sudo().get_param(PARAM_HERRAMIENTAS) or '').split(',')
        return {nombre.strip() for nombre in extra if nombre.strip()}

    # ------------------------------------------------------------------
    # Lo que está bloqueado SIEMPRE
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def motivo_bloqueo(self, spec, argumentos=None):
        """Por qué esta herramienta está cerrada SIEMPRE a los agentes (``''`` si no lo está). Mira el nombre (los
        que existen y los patrones de los que vengan), y el ``modelo`` de los argumentos: una herramienta que escribe
        sobre el historial no se abre aunque se llame de otra forma."""
        nombre = normalizar(spec.get('nombre', ''))
        if nombre in BLOQUEADAS_POR_PAGOS or _PATRON_PAGOS.match(nombre):
            return MENSAJE_PAGOS
        if nombre in BLOQUEADAS_POR_DESCUENTOS or _PATRON_DESCUENTOS.match(nombre):
            return MENSAJE_DESCUENTOS
        if nombre in BLOQUEADAS_POR_CONOCIMIENTO or (
                spec.get('nivel') != 'lectura' and _PATRON_CONOCIMIENTO.search(nombre)):
            return MENSAJE_CONOCIMIENTO
        if nombre in BLOQUEADAS_POR_HISTORIAL or _PATRON_BORRAR.match(nombre) or _PATRON_EDITAR.match(nombre):
            return MENSAJE_HISTORIAL
        modelo = (argumentos or {}).get('modelo') or (argumentos or {}).get('model')
        if spec.get('nivel') != 'lectura' and isinstance(modelo, str) and modelo in MODELOS_DE_HISTORIAL:
            return MENSAJE_HISTORIAL
        return ''

    # ------------------------------------------------------------------
    # La pausa
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def pausados(self):
        """¿Los agentes están pausados? (``dcasa_brian.agentes_pausados``; apagado de fábrica)."""
        valor = self.env['ir.config_parameter'].sudo().get_param(PARAM_PAUSA)
        return str2bool(valor or 'False', default=False)

    @api.private
    @api.model
    def poner_pausa(self, pausar):
        """Pausa (``True``) o reanuda (``False``) a los agentes. Pausar: Gerencia o un administrador; reanudar: solo
        Gerencia; nunca un agente. Quien llama es ``self.env.user`` (lo comprueba aquí, no la pantalla). Devuelve el
        estado en que queda."""
        usuario = self.env.user
        if not self.env.su:
            if usuario._brian_es_agente() or not any(usuario.has_group(g) for g in GERENCIA_O_ADMIN):
                raise AccessError(self.env._('Solo Gerencia pausa o reanuda a los agentes de IA.'))
            if not pausar and not any(usuario.has_group(g) for g in SOLO_GERENCIA):
                raise AccessError(self.env._('Solo Gerencia reanuda a los agentes de IA.'))
        self.env['ir.config_parameter'].sudo().set_param(PARAM_PAUSA, 'True' if pausar else 'False')
        return bool(pausar)


class ResUsers(models.Model):
    _inherit = 'res.users'

    def _brian_es_agente(self):
        """¿Es un usuario agente (un agente de IA)? Miembro de algún grupo de ``brian.agentes.grupos_agente``. Vale para
        quien llama con cualquier usuario: se mira con sudo (``has_group`` de otro usuario pide ser interno)."""
        self.ensure_one()
        usuario = self.sudo()
        return any(usuario.has_group(xmlid) for xmlid in self.env['brian.agentes'].grupos_agente())

    def _dcasa_solo_personas(self):
        """Un agente de IA no es una persona (punto 5 de arriba): no cuenta como Caja, Gerencia ni vendedora, no recibe
        avisos, actividades ni claves de descuento, no cobra, no aprueba descuentos y siempre pasa por el tope
        (``dcasa_base`` pregunta aquí en cada uno de esos lugares)."""
        return super()._dcasa_solo_personas().filtered(lambda usuario: not usuario._brian_es_agente())

    def _brian_puede_confirmar_agentes(self):
        """¿Puede permitir o rechazar lo que propone un agente? Una persona de Gerencia, un administrador o de un
        grupo de ``brian.agentes.grupos_persona``; un agente no (salvo que además esté en uno de esos grupos de
        personas)."""
        self.ensure_one()
        usuario = self.sudo()
        persona = any(usuario.has_group(xmlid) for xmlid in self.env['brian.agentes'].grupos_persona())
        jefe = any(usuario.has_group(xmlid) for xmlid in GERENCIA_O_ADMIN)
        if not (persona or jefe):
            return False
        return persona or not usuario._brian_es_agente()
