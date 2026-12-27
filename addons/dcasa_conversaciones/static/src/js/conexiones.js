/**
 * «Conexiones»: el estado en vivo de cada canal, el QR para vincular WhatsApp, reiniciar / desvincular el puente (con
 * confirmación), reintentar los mensajes de clientes que el puente apartó (2026-12-10; solo aparece si hay) y qué NOMBRES
 * de claves faltan. Nunca se muestra el valor de una clave. El QR no se escribe en la consola
 * ni se guarda: viaja de Odoo a esta pantalla y se pinta como imagen.
 */
import { Component, onMounted, onWillUnmount, useState } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { EncabezadoJuan } from "./resumen";
import { iconoDeCanal, mensajeDeError, repetirMientrasSeVe } from "./utilidades";

const CADA_CUANTO_REFRESCA = 30_000;
// El QR se pide cada 2 s mientras se muestra (2026-12-02: antes 4 s y se rendía a los ~3 min). Mientras la pantalla lo
// pide, el puente sigue generando códigos; si nadie lo pide en 5 min, se queda quieto hasta el próximo «Mostrar».
const CADA_CUANTO_QR = 2_000;
const DURANTE_CUANTO_QR = 5 * 60_000;

const NOMBRES_DE_ESTADO_DEL_QR = {
    necesita_qr: "Esperando que lo escanees",
    esperando_qr: "Esperando que lo escanees",
    conectado: "WhatsApp está conectado",
    conectada: "WhatsApp está conectado",
    arrancando: "El puente está arrancando…",
    apagado: "El puente está apagado",
    desvinculada: "El número está desvinculado: preparando un código nuevo…",
    desconectado: "Reconectando…",
    bloqueado: "WhatsApp restringió o cerró la cuenta: el puente no se reconecta solo. Antes de reiniciar o vincular, mira el aviso en el teléfono",
    bloqueada: "WhatsApp restringió o cerró la cuenta: el puente no se reconecta solo. Antes de reiniciar o vincular, mira el aviso en el teléfono",
    cerrada: "Reconectando…",
    iniciando: "El puente está arrancando…",
    generando: "Preparando un código nuevo…",
    vinculando: "Vinculando… no cierres esta pantalla ni toques nada en el teléfono",
    ocupado: "El puente está terminando de instalar la sesión. Espera un momento; no lo reinicies",
};

export class ConexionesJuan extends Component {
    static template = "dcasa_conversaciones.Conexiones";
    static components = { EncabezadoJuan };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.iconoDeCanal = iconoDeCanal;
        this.state = useState({
            datos: null,
            cargando: true,
            error: null,
            qr: { visible: false, cargando: false, imagen: null, estado: null, mensaje: null, desde: 0, vence: null, restante: null },
            trabajando: null, // "reiniciar" | "desvincular" | "reintentar"
            // Los mensajes de clientes que el puente apartó: solo cuántos y hace cuánto (nunca el mensaje ni el número).
            apartados: null,
        });
        onMounted(() => {
            this.cargar();
            this.detenerReloj = repetirMientrasSeVe(() => this.cargar(true), CADA_CUANTO_REFRESCA);
        });
        onWillUnmount(() => {
            this.detenerReloj?.();
            this.detenerQr();
        });
        // La cuenta atrás del código se mueve cada segundo entre una pregunta y otra.
        this.relojCuenta = null;
    }

    get d() {
        return this.state.datos;
    }

    async cargar(silencioso = false) {
        if (!silencioso) {
            this.state.cargando = true;
        }
        try {
            const datos = await (silencioso ? this.orm.silent : this.orm).call("dcasa.juan.panel", "conexiones", []);
            this.state.datos = datos;
            this.state.error = null;
            await this.cargarApartados(datos);
        } catch (error) {
            if (!silencioso) {
                this.state.error = mensajeDeError(error);
            }
        } finally {
            this.state.cargando = false;
        }
    }

    /** Los apartados del puente, solo si el WhatsApp por QR está prendido. Si no se pueden leer, no se muestra nada. */
    async cargarApartados(datos) {
        const qr = (datos?.canales || []).find((c) => c.id === "whatsapp_qr");
        if (!datos?.ok || !qr?.activo || !qr?.configurado) {
            this.state.apartados = null;
            return;
        }
        try {
            const r = await this.orm.silent.call("dcasa.juan.panel", "mensajes_apartados", []);
            this.state.apartados = r.ok && r.total > 0 ? r : null;
        } catch {
            this.state.apartados = null;
        }
    }

    /** «Llegaron hace…»: del más viejo que todavía se puede entregar. */
    get textoDeApartados() {
        const a = this.state.apartados;
        if (!a) {
            return "";
        }
        const vigentes = a.apartados.filter((x) => !x.vencido && typeof x.llego_hace_min === "number");
        const viejo = vigentes.length ? Math.max(...vigentes.map((x) => x.llego_hace_min)) : null;
        const hace = viejo === null ? "" : viejo < 120 ? ` El más viejo llegó hace ${viejo} min.` : ` El más viejo llegó hace ${Math.floor(viejo / 60)} h.`;
        const vencidos = a.vencidos ? ` ${a.vencidos} ya tienen más de 48 h y no se entregan.` : "";
        return `${a.total} mensaje(s) de clientes no se pudieron entregar a Juan tras varios intentos y quedaron apartados.${hace}${vencidos}`;
    }

    /** Cómo se ve cada canal: una palabra + un ícono (nunca solo color). */
    estadoDe(canal) {
        if (!canal.activo) {
            return { clase: "apagado", icono: "fa-power-off", texto: "Apagado", ayuda: "Está apagado en Ajustes de Juan." };
        }
        if (!canal.configurado) {
            return { clase: "alerta", icono: "fa-exclamation-triangle", texto: "Faltan claves", ayuda: "Pega estas claves en el Worker de Juan (solo se muestran los nombres)." };
        }
        if (canal.conectado === false) {
            const detalle = canal.detalle ? NOMBRES_DE_ESTADO_DEL_QR[canal.detalle] || canal.detalle : null;
            return { clase: "alerta", icono: "fa-chain-broken", texto: "Desconectado", ayuda: detalle ? `Estado: ${detalle}.` : "El canal no está conectado." };
        }
        if (canal.conectado === true) {
            return { clase: "ok", icono: "fa-check-circle", texto: "Conectado", ayuda: null };
        }
        return { clase: "listo", icono: "fa-check", texto: "Listo", ayuda: "Tiene todas sus claves. Este canal no reporta conexión en vivo." };
    }

    get nombreDelEstadoDelQr() {
        const q = this.state.qr;
        return NOMBRES_DE_ESTADO_DEL_QR[q.estado] || (q.mensaje ? q.mensaje : "Pidiendo el código…");
    }

    // --- El código QR ---------------------------------------------------------------------------------

    mostrarQr() {
        this.detenerQr();
        Object.assign(this.state.qr, { visible: true, imagen: null, estado: null, mensaje: null, desde: Date.now(), vence: null, restante: null });
        this.relojCuenta = setInterval(() => this.contar(), 1000);
        this.pedirQr();
    }

    ocultarQr() {
        this.detenerQr();
        Object.assign(this.state.qr, { visible: false, imagen: null });
    }

    detenerQr() {
        // Una pregunta que todavía viaja de la vuelta anterior no arma otra vuelta en paralelo.
        this.vueltaQr = (this.vueltaQr || 0) + 1;
        clearTimeout(this.temporizadorQr);
        this.temporizadorQr = null;
        clearInterval(this.relojCuenta);
        this.relojCuenta = null;
    }

    /** Segundos que le quedan al código que se ve (el puente dice cuánto vale cada uno). */
    contar() {
        const q = this.state.qr;
        q.restante = q.imagen && q.vence ? Math.max(0, Math.ceil((q.vence - Date.now()) / 1000)) : null;
    }

    async pedirQr() {
        const qr = this.state.qr;
        if (!qr.visible) {
            return;
        }
        const vuelta = this.vueltaQr;
        qr.cargando = true;
        try {
            const r = await this.orm.silent.call("dcasa.juan.panel", "qr", []);
            if (vuelta !== this.vueltaQr) {
                return;
            }
            qr.imagen = r.qr || null;
            qr.estado = r.estado;
            qr.mensaje = r.ok ? r.mensaje : r.mensaje || "No pude pedir el código.";
            qr.vence = r.qr && typeof r.vence_en_s === "number" ? Date.now() + r.vence_en_s * 1000 : null;
        } catch (error) {
            if (vuelta !== this.vueltaQr) {
                return;
            }
            qr.mensaje = mensajeDeError(error);
            qr.imagen = null;
            qr.vence = null;
        } finally {
            qr.cargando = false;
        }
        this.contar();
        if (["conectado", "conectada"].includes(qr.estado)) {
            qr.imagen = null;
            this.detenerQr();
            this.notification.add("WhatsApp quedó conectado.", { type: "success" });
            this.cargar(true);
            return;
        }
        if (!qr.visible) {
            return;
        }
        if (this.qrVencio) {
            // Sin pedidos, el puente deja de generar códigos a los 5 min: se para aquí también (vuelve con «Pedir un código nuevo»).
            this.detenerQr();
            qr.imagen = null;
            return;
        }
        this.temporizadorQr = setTimeout(() => this.pedirQr(), CADA_CUANTO_QR);
    }

    get qrVencio() {
        // «Vinculando» (ya se escaneó) no vence: se sigue preguntando hasta que conecte.
        const q = this.state.qr;
        return q.visible && q.estado !== "vinculando" && q.estado !== "ocupado" && Date.now() - q.desde >= DURANTE_CUANTO_QR;
    }

    // --- Reiniciar y desvincular (siempre con confirmación) ------------------------------------------------

    confirmarReiniciar() {
        this.dialog.add(ConfirmationDialog, {
            title: "¿Reiniciar el puente de WhatsApp?",
            body: "El puente se apaga y vuelve a prender en menos de un minuto. La sesión se conserva: no hace falta escanear el QR. Durante ese rato no entran ni salen mensajes de WhatsApp (los que lleguen se guardan).",
            confirmLabel: "Reiniciar",
            cancelLabel: "Cancelar",
            confirm: () => this.accion("reiniciar", "reiniciar_puente", "Se pidió reiniciar el puente. Vuelve en menos de un minuto."),
            cancel: () => {},
        });
    }

    confirmarDesvincular() {
        this.dialog.add(ConfirmationDialog, {
            title: "¿Desvincular el número de WhatsApp?",
            body: "Se cierra la sesión de WhatsApp de la tienda. Para volver a conectar, alguien tiene que escanear un QR nuevo con el teléfono. Mientras tanto nadie recibe ni contesta por WhatsApp.",
            confirmLabel: "Sí, desvincular",
            confirmClass: "btn-danger",
            cancelLabel: "No, dejarlo conectado",
            confirm: async () => {
                // El puente abre solo una sesión nueva (2026-12-02): el QR aparece aquí mismo en unos segundos, sin «Reiniciar».
                if (await this.accion("desvincular", "desvincular_puente", "El número quedó desvinculado. En unos segundos aparece aquí un código nuevo para vincularlo otra vez.")) {
                    this.mostrarQr();
                }
            },
            cancel: () => {},
        });
    }

    confirmarReintentar() {
        this.dialog.add(ConfirmationDialog, {
            title: "¿Volver a pasarle a Juan los mensajes apartados?",
            body: "Vuelven a la fila y Juan los recibe en orden en menos de un minuto. Si el cliente escribió hace menos de 2 horas, Juan le contesta como siempre; si fue hace más, lo guarda en la conversación sin contestarlo solo. Si vuelven a fallar, se apartan otra vez.",
            confirmLabel: "Reintentar",
            cancelLabel: "Cancelar",
            confirm: () => this.accion("reintentar", "reintentar_apartados", (r) => r.mensaje || "Listo."),
            cancel: () => {},
        });
    }

    async accion(clave, metodo, exito) {
        this.state.trabajando = clave;
        try {
            const r = await this.orm.call("dcasa.juan.panel", metodo, []);
            this.notification.add(typeof exito === "function" ? exito(r || {}) : exito, { type: "success" });
            await this.cargar(true);
            return true;
        } catch (error) {
            this.notification.add(mensajeDeError(error), { type: "danger" });
            return false;
        } finally {
            this.state.trabajando = null;
        }
    }

    abrirAjustes() {
        this.action.doAction("dcasa_conversaciones.action_dcasa_juan_ajustes");
    }
}

registry.category("actions").add("dcasa_juan_conexiones", ConexionesJuan);
