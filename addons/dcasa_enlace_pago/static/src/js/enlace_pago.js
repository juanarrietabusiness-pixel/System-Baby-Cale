/**
 * «Enlace de pago» en Conversaciones: el enlace para que la clienta pague su cotización en línea, sin crear cuenta. Se
 * copia o se le manda por el mismo chat. Qué se puede cobrar, el total, el texto y hasta cuándo vale lo dice el
 * servidor (`dcasa.conversacion.enlace_de_pago`).
 */
import { Component, onMounted, onWillUnmount, useExternalListener, useRef, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";
import { CajaRespuesta } from "@dcasa_conversaciones/js/caja";
import { DcasaConversaciones } from "@dcasa_conversaciones/js/conversaciones";
import { dolares, mensajeDeError } from "@dcasa_conversaciones/js/utilidades";

const MODELO = "dcasa.conversacion";

export class DialogoEnlacePago extends Component {
    static template = "dcasa_enlace_pago.Dialogo";
    static props = { almacen: Object };

    setup() {
        this.almacen = useState(this.props.almacen);
        this.dolares = dolares;
        // El chat en el que se abrió: si se cambia de chat, la ventana sigue hablando de este.
        this.conversacionId = this.almacen.seleccionadaId;
        this.local = useState({ cargando: true, error: "", cliente: true, ordenes: [], elegida: null, texto: "", ocupado: false });
        this.refPanel = useRef("panel");
        this._previo = document.activeElement;
        useExternalListener(window, "keydown", (ev) => this.alTeclear(ev), { capture: true });
        onMounted(() => this.cargar());
        onWillUnmount(() => this._previo?.focus?.());
    }

    get orden() {
        return this.local.ordenes.find((o) => o.id === this.local.elegida) || null;
    }

    async cargar() {
        try {
            const r = await this.almacen.orm.call(MODELO, "ordenes_para_enlace", [this.conversacionId]);
            Object.assign(this.local, { cliente: r.cliente, ordenes: r.ordenes, elegida: r.ordenes[0]?.id || null });
        } catch (error) {
            this.local.error = mensajeDeError(error);
        } finally {
            this.local.cargando = false;
            this.refPanel.el?.focus();
        }
    }

    elegir(id) {
        Object.assign(this.local, { elegida: id, texto: "", error: "" });
    }

    cerrar() {
        this.almacen.cerrarPanel();
    }

    alTeclear(ev) {
        if (ev.key === "Escape") {
            ev.preventDefault();
            ev.stopPropagation();
            this.cerrar();
        } else if (ev.key === "Tab") {
            const enfocables = [...this.refPanel.el.querySelectorAll("button, input")].filter((e) => !e.disabled);
            const primero = enfocables[0];
            const ultimo = enfocables[enfocables.length - 1];
            const activo = document.activeElement;
            if (ev.shiftKey && (activo === primero || activo === this.refPanel.el)) {
                ev.preventDefault();
                ultimo?.focus();
            } else if (!ev.shiftKey && activo === ultimo) {
                ev.preventDefault();
                primero?.focus();
            }
        }
    }

    /** Pide el enlace (y con `enviar`, lo manda). Si la atiende otra vendedora, el panel pregunta antes; si se cancela, null. */
    async pedir(enviar) {
        if (!this.orden || this.local.ocupado) {
            return null;
        }
        const orden = this.orden.id;
        Object.assign(this.local, { ocupado: true, error: "" });
        try {
            return await this.almacen._confirmandoLaToma(
                (kwargs = {}) => this.almacen.orm.call(MODELO, "enlace_de_pago", [this.conversacionId, orden], { enviar, ...kwargs }),
                this.conversacionId
            );
        } catch (error) {
            this.local.error = mensajeDeError(error);
            return null;
        } finally {
            this.local.ocupado = false;
        }
    }

    async copiar() {
        const r = await this.pedir(false);
        if (!r) {
            return;
        }
        this.local.texto = r.texto;
        try {
            await browser.navigator.clipboard.writeText(r.texto);
            this.almacen.notification.add("Mensaje copiado, con el enlace y el total.", { type: "success" });
        } catch {
            // El navegador no deja copiar: el mensaje queda a la vista para seleccionarlo.
        }
    }

    async mandar() {
        const r = await this.pedir(true);
        if (!r) {
            return;
        }
        if (r.conversacion) {
            this.almacen.actualizarFila(r.conversacion);
        }
        await this.almacen.refrescarAbierta();
        if (r.ya_estaba) {
            this.almacen.notification.add("Ese enlace ya se le mandó hace un momento.", { type: "info" });
        } else if (r.enviado) {
            this.almacen.notification.add(`Se le mandó el enlace de pago de ${r.orden}.`, { type: "success" });
        } else {
            this.almacen.notification.add("El enlace quedó por enviar: el canal no respondió y se reintenta solo.", { type: "warning" });
        }
        this.cerrar();
    }
}

patch(CajaRespuesta.prototype, {
    abrirEnlaceDePago() {
        this.almacen.abrirPanel("enlace_pago");
    },
});

DcasaConversaciones.components = { ...DcasaConversaciones.components, DialogoEnlacePago };
