/**
 * Inicio › «Entregas pendientes» partido en dos (así en el origen, 19 dic 2026).
 *
 * A la IZQUIERDA, la lista de siempre (la de Inventario, con su búsqueda, sus filtros y su «Validar»). A la DERECHA, un
 * mini tablero de lo que ya pasó a los choferes: listo en bodega por mandar, mandado sin tomar, con el chofer, en camino,
 * la clienta no estaba, devuelto y entregado hoy, con su cuenta y sus pedidos (``dcasa.chofer.tablero.panel_logistica``).
 *
 * El borde entre las dos se arrastra, como el de quien reparte y Conversaciones (``dcasa_zona_ataque/.../separador.js``): el
 * ancho del tablero queda recordado para esta persona en este navegador (las mismas preferencias de Conversaciones), doble
 * clic lo deja como estaba y también se mueve con las flechas del teclado. En el celular van una debajo de la otra.
 */
import { Component, onMounted, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { user } from "@web/core/user";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { ListController } from "@web/views/list/list_controller";
import { StockListView } from "@stock/views/stock_empty_list_help";
import { guardarPreferencia, leerPreferencia } from "@dcasa_conversaciones/js/preferencias";

export const ANCHO_PANEL_MIN = 300;
export const ANCHO_PANEL_MAX = 760;
export const ANCHO_PANEL_NORMAL = 440;
/** La lista nunca se queda con menos que esto, aunque la persona haya ensanchado mucho el tablero. */
export const LISTA_MIN = 420;
export const PASO_CON_TECLADO = 20;
const PREFERENCIA = "logistica_ancho_panel";
const CADA_CUANTO_MS = 60000;

export function acotarAncho(px) {
    const n = Number(px);
    if (!Number.isFinite(n) || n <= 0) {
        return ANCHO_PANEL_NORMAL;
    }
    return Math.round(Math.min(ANCHO_PANEL_MAX, Math.max(ANCHO_PANEL_MIN, n)));
}

export function anchoRecordado(usuarioId = user.userId) {
    const guardado = Number(leerPreferencia(PREFERENCIA, usuarioId));
    return guardado >= ANCHO_PANEL_MIN && guardado <= ANCHO_PANEL_MAX ? Math.round(guardado) : ANCHO_PANEL_NORMAL;
}

export function recordarAncho(px, usuarioId = user.userId) {
    guardarPreferencia(PREFERENCIA, String(acotarAncho(px)), usuarioId);
}

/** El separador: una franja entre la lista y el tablero (rol ``separator``, con su valor, su mínimo y su máximo). */
export class DcSeparadorEntregas extends Component {
    static template = "dcasa_choferes.SeparadorEntregas";
    static props = { estado: Object };

    setup() {
        this.estado = useState(this.props.estado);
        this.anchoMin = ANCHO_PANEL_MIN;
        this.anchoMax = ANCHO_PANEL_MAX;
        this.terminarArrastre = null;
        onWillUnmount(() => this.terminarArrastre?.());
    }

    panel() {
        return document.querySelector(".o_dc_entregas_dividida .o_dc_entregas_der");
    }

    poner(px, guardar = false) {
        this.estado.ancho = acotarAncho(px);
        if (guardar) {
            recordarAncho(this.estado.ancho);
        }
    }

    empezarArrastre(ev) {
        if (ev.button !== undefined && ev.button !== 0) {
            return;
        }
        const panel = this.panel();
        if (!panel) {
            return;
        }
        ev.preventDefault();
        // El tablero crece lo que el puntero se mueve a la izquierda desde donde se tomó el borde.
        const inicio = Math.round(panel.getBoundingClientRect().width);
        const x0 = ev.clientX;
        try {
            ev.currentTarget.setPointerCapture?.(ev.pointerId);
        } catch {
            /* sin captura del puntero: se escucha en el documento igual */
        }
        this.estado.arrastrando = true;
        document.body.classList.add("o_dc_arrastrando_ancho");
        const mover = (e) => this.poner(inicio + (x0 - e.clientX));
        const soltar = () => this.terminarArrastre?.();
        this.terminarArrastre = () => {
            document.removeEventListener("pointermove", mover);
            document.removeEventListener("pointerup", soltar);
            document.removeEventListener("pointercancel", soltar);
            document.body.classList.remove("o_dc_arrastrando_ancho");
            this.estado.arrastrando = false;
            this.terminarArrastre = null;
            recordarAncho(this.estado.ancho);
        };
        document.addEventListener("pointermove", mover);
        document.addEventListener("pointerup", soltar);
        document.addEventListener("pointercancel", soltar);
    }

    conTeclado(ev) {
        // El tablero está a la derecha: la flecha izquierda lo ensancha.
        const pasos = { ArrowLeft: PASO_CON_TECLADO, ArrowRight: -PASO_CON_TECLADO };
        if (ev.key in pasos) {
            ev.preventDefault();
            this.poner(this.estado.ancho + pasos[ev.key], true);
        } else if (ev.key === "Home" || ev.key === "End") {
            ev.preventDefault();
            this.poner(ev.key === "Home" ? ANCHO_PANEL_MAX : ANCHO_PANEL_MIN, true);
        }
    }

    restablecer() {
        this.poner(ANCHO_PANEL_NORMAL, true);
    }
}

/** El mini tablero de la derecha: lo que ya pasó a los choferes. */
export class DcPanelLogistica extends Component {
    static template = "dcasa_choferes.PanelLogistica";
    static props = { vista: { type: Object, optional: true } };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.estado = useState({ datos: null, error: "", abierto: {} });
        onWillStart(() => this.cargar());
        onMounted(() => {
            this.reloj = setInterval(() => this.cargar(), CADA_CUANTO_MS);
        });
        onWillUnmount(() => clearInterval(this.reloj));
    }

    async cargar() {
        try {
            this.estado.datos = await this.orm.call("dcasa.chofer.tablero", "panel_logistica", []);
            this.estado.error = "";
        } catch {
            this.estado.error = "No se pudo leer cómo van los envíos. Vuelve a intentarlo.";
        }
    }

    alternar(clave) {
        this.estado.abierto[clave] = !this.estado.abierto[clave];
    }

    async abrir(fila) {
        const accion = await this.orm.call("dcasa.chofer.tablero", "panel_abrir", [fila.id]);
        await this.action.doAction(accion);
    }

    /** «Ver tablero completo»: Envíos › Tablero de entregas, el de siempre (la misma acción del menú). */
    async abrirTablero() {
        await this.action.doAction("dcasa_choferes.accion_abrir_tablero_entregas");
    }

    /** «⤢ Ampliar»: el tablero ocupa todo el ancho de esta pantalla (y «Volver a la lista» lo deja como estaba). */
    alternarAmpliado() {
        if (this.props.vista) {
            this.props.vista.ampliado = !this.props.vista.ampliado;
        }
    }

    get ampliado() {
        return Boolean(this.props.vista?.ampliado);
    }
}

export class DcEntregasDivididasController extends ListController {
    static template = "dcasa_choferes.EntregasDivididasController";
    static components = { ...ListController.components, DcSeparadorEntregas, DcPanelLogistica };

    setup() {
        super.setup();
        this.anchoPanel = useState({ ancho: anchoRecordado(), arrastrando: false, ampliado: false });
    }

    get estiloAncho() {
        const w = acotarAncho(this.anchoPanel.ancho);
        return `--dc-logis-panel: min(${w}px, max(${ANCHO_PANEL_MIN}px, 100% - ${LISTA_MIN}px));`;
    }
}

export const DcEntregasDivididasView = {
    ...StockListView,
    Controller: DcEntregasDivididasController,
};

registry.category("views").add("dcasa_entregas_divididas", DcEntregasDivididasView);
