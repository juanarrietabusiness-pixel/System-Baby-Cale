/**
 * «Pagos por validar» del Inicio: los comprobantes que esperan, con «Sí entró» y «No entró» (docs/BABY_CALEB.md).
 *
 * Todo lo decide el servidor (`dcasa.pago.validacion`: quién puede, cuánto se factura, qué se registra). «Sí entró»
 * manda el monto que la persona vio: si cambió mientras tanto, el servidor no registra nada y lo dice.
 *
 * **Lista o columnas.** En la computadora se puede ver en columnas («Por validar» · «Validados» · «Rechazados», lo
 * resuelto de hoy) y arrastrar una tarjeta que espera: soltarla en «Validados» es tocar «Sí entró» y en «Rechazados»,
 * «No entró». Nada se registra hasta confirmar; «Volver» la devuelve. Lo ya resuelto no se arrastra (no existe una
 * reversa del pago). «Quitar de la lista» es para el que ya se resolvió por otro lado: no factura, no cobra ni escribe.
 * En el celular no hay columnas: la lista y los botones.
 */
import { Component, onWillUnmount, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { useService } from "@web/core/utils/hooks";

const MODELO = "dcasa.pago.validacion";
const CADA_CUANTO = 60000;
const RECUERDO = "dcasa_pagos_vista";
// A qué botón equivale soltar en cada columna.
const AL_SOLTAR = { validado: "si", rechazado: "no" };

/** La vista con que se quedó esta pestaña (si el navegador no deja guardar, la lista). */
function vistaRecordada() {
    try {
        return browser.sessionStorage.getItem(RECUERDO) === "columnas" ? "columnas" : "lista";
    } catch {
        return "lista";
    }
}

export class PagosPorValidar extends Component {
    static template = "dcasa_interfaz.PagosPorValidar";
    static props = { datos: Object, dinero: Function };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.aviso = useService("notification");
        this.ui = useState(useService("ui"));
        // `abierto`: el pago que se está contestando y qué se tocó ("si", "no" o "quitar"); los tres piden confirmar.
        // `soltado`: la columna donde se soltó ese pago (espera su confirmación ahí). `arrastrando` y `sobre`: solo
        // mientras se arrastra.
        this.state = useState({
            datos: this.props.datos, abierto: null, que: "", ocupado: false, error: "",
            vista: vistaRecordada(), soltado: "", arrastrando: null, sobre: "",
        });
        const reloj = browser.setInterval(() => this.refrescar(), CADA_CUANTO);
        onWillUnmount(() => browser.clearInterval(reloj));
    }

    async refrescar() {
        if (this.state.abierto || this.state.ocupado || this.state.arrastrando || document.hidden) {
            return;
        }
        const datos = await this.orm.silent.call(MODELO, "inicio_pagos", []).catch(() => null);
        if (datos && !this.state.abierto && !this.state.ocupado && !this.state.arrastrando) {
            this.state.datos = datos;
        }
    }

    // ------------------------------------------------------------------
    // Lista o columnas
    // ------------------------------------------------------------------

    /** En el celular siempre la lista (arrastrar con el dedo no es cómodo). */
    get enColumnas() {
        return this.state.vista === "columnas" && !this.ui.isSmall;
    }

    ver(vista) {
        this.volver();
        this.state.vista = vista;
        try {
            browser.sessionStorage.setItem(RECUERDO, vista);
        } catch {
            // Sin permiso para guardar: la vista vale mientras dure la pantalla.
        }
    }

    get columnas() {
        const datos = this.state.datos;
        const soltada = this.state.soltado && datos.filas.find((f) => f.id === this.state.abierto);
        const columna = (clave, nombre, resueltos, pista, nota) => ({
            clave, nombre, pista, nota,
            cantidad: resueltos?.cantidad || 0,
            filas: resueltos?.filas || [],
            soltada: soltada && this.state.soltado === clave ? soltada : null,
        });
        return [
            {
                clave: "pendiente", nombre: "Por validar", cantidad: datos.cantidad, soltada: null,
                filas: soltada ? datos.filas.filter((f) => f.id !== soltada.id) : datos.filas,
            },
            columna("validado", "Validados", datos.validados, "Suelta aquí: sí entró",
                "Lo validado no se devuelve arrastrando: deshacer un pago se hace en la factura."),
            columna("rechazado", "Rechazados", datos.rechazados, "Suelta aquí: no entró",
                "Si la clienta manda el comprobante otra vez, vuelve a salir aquí."),
        ];
    }

    // ------------------------------------------------------------------
    // Arrastrar (solo lo que espera y esta persona puede contestar; el servidor lo vuelve a revisar)
    // ------------------------------------------------------------------

    alTomar(fila, ev) {
        if (!fila.arrastra || this.state.ocupado) {
            ev.preventDefault();
            return;
        }
        this.volver();
        ev.dataTransfer.effectAllowed = "move";
        ev.dataTransfer.setData("text/plain", String(fila.id));
        this.state.arrastrando = fila.id;
    }

    alPasar(columna, ev) {
        if (this.state.arrastrando && AL_SOLTAR[columna.clave]) {
            ev.preventDefault();
            ev.dataTransfer.dropEffect = "move";
            this.state.sobre = columna.clave;
        }
    }

    alSalir(columna, ev) {
        if (this.state.sobre === columna.clave && !ev.currentTarget.contains(ev.relatedTarget)) {
            this.state.sobre = "";
        }
    }

    /** Soltar es tocar el botón de esa columna: abre la misma confirmación; todavía no se registra nada. */
    alSoltar(columna, ev) {
        const fila = this.state.datos.filas.find((f) => f.id === this.state.arrastrando);
        const que = AL_SOLTAR[columna.clave];
        this.alTerminar();
        if (!fila || !que || !fila.arrastra) {
            return;
        }
        ev.preventDefault();
        this.abrir(fila, que);
        this.state.soltado = columna.clave;
    }

    alTerminar() {
        Object.assign(this.state, { arrastrando: null, sobre: "" });
    }

    // ------------------------------------------------------------------
    // Contestar
    // ------------------------------------------------------------------

    abrir(fila, que) {
        Object.assign(this.state, { abierto: fila.id, que, error: "", soltado: "" });
    }

    volver() {
        Object.assign(this.state, { abierto: null, que: "", error: "", soltado: "" });
    }

    siEntro(fila) {
        return this.contestar("inicio_si_entro", [fila.id, fila.monto]);
    }

    noEntro(fila) {
        return this.contestar("inicio_no_entro", [fila.id]);
    }

    quitar(fila) {
        return this.contestar("inicio_quitar", [fila.id]);
    }

    async contestar(metodo, argumentos) {
        if (this.state.ocupado) {
            return;
        }
        Object.assign(this.state, { ocupado: true, error: "" });
        try {
            const respuesta = await this.orm.call(MODELO, metodo, argumentos);
            this.volver();
            if (respuesta.datos) {
                this.state.datos = respuesta.datos;
            }
            this.aviso.add(respuesta.texto, { type: respuesta.repetido ? "warning" : "success" });
        } catch (error) {
            // No se registró nada: se dice aquí mismo, al lado del pago.
            this.state.error = error?.data?.message || "No se pudo guardar. Revise la conexión y vuelva a intentar.";
        } finally {
            this.state.ocupado = false;
        }
    }

    /** La conversación de ese comprobante (o su venta, si no tiene). */
    async abrirEnSuLugar(fila) {
        this.action.doAction(await this.orm.call(MODELO, "inicio_abrir", [fila.id]));
    }
}
