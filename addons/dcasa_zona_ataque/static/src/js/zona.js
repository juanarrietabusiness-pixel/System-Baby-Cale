/**
 * Zona de Ataque: las ventas a medias, en el orden en que conviene atenderlas. El servidor (dcasa.za.caso) decide quién
 * está, en qué orden y qué puede hacer cada persona; aquí se muestra y se llama a la acción que se elige. Nada se le
 * escribe a la clienta desde aquí: «Abrir el chat» deja el mensaje en la caja y la persona lo revisa y lo envía.
 */
import { Component, onMounted, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { mensajeDeError } from "@dcasa_conversaciones/js/utilidades";

const MODELO = "dcasa.za.caso";
/** La misma clave con la que Sofía le pasa un mensaje al chat (la lee conversaciones.js una sola vez). */
const CLAVE_MENSAJE_PARA_EL_CHAT = "dcasa.sofia.mensaje_para_el_chat";
const VIGENCIA_DEL_MENSAJE = 2 * 60 * 1000;
export const TODAS = "todas";
export const PROGRAMADAS = "programadas";

/** «2027-01-05» → «5/1/2027» (sin pasar por la zona horaria del navegador). */
export function fechaCorta(texto) {
    const [anio, mes, dia] = (texto || "").split("-").map(Number);
    return dia ? `${dia}/${mes}/${anio}` : "";
}

/** Los filtros de arriba con su conteo: todas, cada motivo que haya y las programadas. */
export function filtros(datos, elegido) {
    const cuenta = (clave) => datos.casos.filter((c) => c.motivo === clave).length;
    return [
        { clave: TODAS, nombre: "Todas", cuantas: datos.casos.length },
        ...datos.motivos.map((m) => ({ ...m, cuantas: cuenta(m.clave) }))
            .filter((m) => m.cuantas || m.clave === elegido),
        { clave: PROGRAMADAS, nombre: "Para otro día", cuantas: datos.programados.length },
    ];
}

/** Los grupos de la pantalla con sus casos, en el orden del servidor y sin los vacíos. */
export function porGrupos(datos, elegido) {
    if (elegido === PROGRAMADAS) {
        return datos.programados.length
            ? [{ clave: PROGRAMADAS, nombre: "Para otro día", casos: datos.programados }] : [];
    }
    const visibles = datos.casos.filter((c) => elegido === TODAS || c.motivo === elegido);
    return datos.grupos.map((g) => ({ ...g, casos: visibles.filter((c) => c.grupo === g.clave) }))
        .filter((g) => g.casos.length);
}

export class ZonaDeAtaque extends Component {
    static template = "dcasa_zona_ataque.Panel";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.fechaCorta = fechaCorta;
        this.state = useState({ datos: null, error: null, ocupado: false, filtro: TODAS, abierto: null });
        onMounted(() => this.pedir("panel"));
    }

    get d() {
        return this.state.datos;
    }

    get filtros() {
        return filtros(this.d, this.state.filtro);
    }

    get grupos() {
        return porGrupos(this.d, this.state.filtro);
    }

    /** Llama al servidor y pone la lista que devuelve. ``true`` si salió bien. */
    async pedir(metodo, args = []) {
        if (this.state.ocupado) {
            return false;
        }
        this.state.ocupado = true;
        try {
            this.state.datos = await this.orm.call(MODELO, metodo, args);
            this.state.error = null;
            return true;
        } catch (error) {
            if (this.d) {
                this.notification.add(mensajeDeError(error), { type: "danger" });
            } else {
                this.state.error = mensajeDeError(error);
            }
            return false;
        } finally {
            this.state.ocupado = false;
        }
    }

    filtrar(clave) {
        this.state.filtro = clave;
        this.state.abierto = null;
    }

    /** Abre (o cierra) la caja de «Otro día», «No va a comprar» o «Nota» dentro de la tarjeta. */
    abrirCaja(caso, tipo) {
        const abierto = this.state.abierto;
        const igual = abierto && abierto.id === caso.id && abierto.tipo === tipo;
        this.state.abierto = igual ? null : { id: caso.id, tipo, dia: "", motivo: "", nota: "" };
    }

    caja(caso) {
        return this.state.abierto?.id === caso.id ? this.state.abierto : null;
    }

    async guardarCaja(caso) {
        const { tipo, dia, motivo, nota } = this.state.abierto;
        const llamada = {
            volver: ["volver_a_escribir", [caso.id, dia, nota]],
            perdida: ["no_va_a_comprar", [caso.id, motivo, nota]],
            nota: ["anotar_nota", [caso.id, nota]],
        }[tipo];
        if (!(await this.pedir(...llamada))) {
            return;
        }
        this.state.abierto = null;
        if (tipo === "perdida") {
            const cerrar = this.notification.add(`${caso.clienta} salió de la lista.`, {
                type: "success",
                buttons: [{
                    name: "Deshacer",
                    onClick: () => {
                        cerrar();
                        this.pedir("deshacer", [caso.id]);
                    },
                }],
            });
        }
    }

    async abrirChat(caso) {
        if (this.state.ocupado) {
            return;
        }
        this.state.ocupado = true;
        try {
            const accion = await this.orm.call(MODELO, "abrir_chat", [caso.id]);
            if (caso.mensaje && !caso.contesto) {
                try {
                    window.sessionStorage.setItem(CLAVE_MENSAJE_PARA_EL_CHAT, JSON.stringify({
                        conversacion_id: caso.conversacion_id, texto: caso.mensaje, sugerir: false,
                        vence: Date.now() + VIGENCIA_DEL_MENSAJE,
                    }));
                } catch {
                    // Sin almacenamiento del navegador el chat abre igual, sin el mensaje escrito.
                }
            }
            await this.action.doAction(accion);
        } catch (error) {
            this.notification.add(mensajeDeError(error), { type: "danger" });
        } finally {
            this.state.ocupado = false;
        }
    }

    enlaceWhatsApp(caso) {
        return `https://wa.me/${caso.celular}?text=${encodeURIComponent(caso.mensaje)}`;
    }

    abrirCotizacion(caso) {
        this.action.doAction({
            type: "ir.actions.act_window", res_model: "sale.order", res_id: caso.orden_id,
            views: [[false, "form"]], target: "current",
        });
    }
}

registry.category("actions").add("dcasa_zona_ataque.panel", ZonaDeAtaque);
