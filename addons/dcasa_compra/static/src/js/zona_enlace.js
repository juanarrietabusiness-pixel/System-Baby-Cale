/**
 * «Enlace de pago» en la Zona de Ataque: se copia o se le manda a la clienta por su chat, por la misma ruta de
 * Conversaciones. Qué se puede cobrar, el mensaje y a quién se le puede escribir lo decide el servidor
 * (`dcasa.za.caso.enlace_para_pagar`).
 */
import { browser } from "@web/core/browser/browser";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { duenaDelError, mensajeDeError } from "@dcasa_conversaciones/js/utilidades";
import { ZonaDeAtaque } from "@dcasa_zona_ataque/js/zona";

patch(ZonaDeAtaque.prototype, {
    setup() {
        super.setup(...arguments);
        this.dialogo = useService("dialog");
    },

    abrirPago(caso) {
        this.abrirCaja(caso, "pago");
        if (this.state.abierto) {
            Object.assign(this.state.abierto, { texto: "", avisos: [] });
        }
    },

    /** Pide el enlace (y con `enviar` lo manda). Si la atiende otra vendedora, pregunta antes de tomarla. */
    async pedirEnlace(caso, enviar, extra = {}) {
        if (this.state.ocupado) {
            return null;
        }
        this.state.ocupado = true;
        try {
            return await this.orm.call("dcasa.za.caso", "enlace_para_pagar", [caso.id], { enviar, ...extra });
        } catch (error) {
            const duena = duenaDelError(error);
            if (duena?.id && !extra.tomar_de) {
                this.dialogo.add(ConfirmationDialog, {
                    title: "La atiende otra persona",
                    body: `La atiende ${duena.nombre}. ¿La toma usted para seguir con el enlace?`,
                    confirmLabel: "Sí, la tomo",
                    cancelLabel: "No",
                    confirm: () => this[enviar ? "mandarEnlace" : "copiarEnlace"](caso, { tomar_de: duena.id }),
                    cancel: () => {},
                });
            } else {
                this.notification.add(mensajeDeError(error), { type: "danger" });
            }
            return null;
        } finally {
            this.state.ocupado = false;
        }
    },

    async copiarEnlace(caso, extra) {
        const r = await this.pedirEnlace(caso, false, extra);
        if (!r) {
            return;
        }
        if (this.caja(caso)?.tipo === "pago") {
            Object.assign(this.state.abierto, { texto: r.texto, avisos: r.avisos });
        }
        try {
            await browser.navigator.clipboard.writeText(r.texto);
            this.notification.add("Mensaje copiado, con el enlace y el total.", { type: "success" });
        } catch {
            // El navegador no deja copiar: el mensaje queda a la vista para seleccionarlo.
        }
    },

    async mandarEnlace(caso, extra) {
        const r = await this.pedirEnlace(caso, true, extra);
        if (!r) {
            return;
        }
        if (r.ya_estaba) {
            this.notification.add("Ese enlace ya se le mandó hace un momento.", { type: "info" });
        } else if (r.enviado) {
            this.notification.add(`Se le mandó el enlace de pago de ${r.orden}.`, { type: "success" });
        } else {
            this.notification.add("El enlace quedó por enviar: el canal no respondió y se reintenta solo.", { type: "warning" });
        }
        this.state.abierto = null;
        await this.pedir("panel");
    },
});
