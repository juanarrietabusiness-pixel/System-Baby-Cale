/**
 * «Conversaciones»: la pantalla donde el equipo atiende a los clientes con Juan (docs/JUAN_ODOO.md).
 * Escritorio: la lista (que puede reducirse a las fotos) y el hilo, que es lo que más espacio tiene; la ficha del cliente
 * va al lado solo en pantallas amplias y, en las demás, se abre encima y se cierra sola (ver preferencias.js).
 * Celular: una columna a la vez. Acción de cliente OWL, igual que la conciliación bancaria de dcasa_contabilidad.
 */
import { Component, onMounted, onWillUnmount, useEffect, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Almacen } from "./almacen";
import { usarAtrasDelTelefono } from "./atras";
import { BuscadorCatalogo } from "./catalogo";
import { DialogoAdjuntar } from "./adjuntar";
import { DialogoCotizacion } from "./cotizacion";
import { FichaCliente } from "./ficha";
import { HiloConversacion } from "./hilo";
import { ListaConversaciones } from "./lista";
import { esCelular, escucharCambioDeTamano } from "./preferencias";
import { ConfirmarToma } from "./toma";
import { VisorImagenes } from "./visor";

const CLAVE_ABIERTA = "dcasa.conversaciones.abierta";
/** La misma clave que usa Sofía (dcasa_sofia/static/src/js/sofia.js) para pasar su mensaje al chat. */
const CLAVE_MENSAJE_DE_SOFIA = "dcasa.sofia.mensaje_para_el_chat";

/** Lo que Sofía dejó para esta conversación (y lo borra: se usa una sola vez): ``{texto, sugerir}``. ``texto`` es el
 * mensaje que propuso; ``sugerir``, que al abrir se le pida a Juan un borrador («Guardar y responderle»). */
function leerMensajeDeSofia(conversacionId) {
    const nada = { texto: "", sugerir: false };
    try {
        const crudo = window.sessionStorage.getItem(CLAVE_MENSAJE_DE_SOFIA);
        window.sessionStorage.removeItem(CLAVE_MENSAJE_DE_SOFIA);
        const datos = crudo ? JSON.parse(crudo) : null;
        if (!datos || !conversacionId || Number(datos.conversacion_id) !== conversacionId || !(datos.vence > Date.now())) {
            return nada;
        }
        return {
            texto: typeof datos.texto === "string" ? datos.texto.slice(0, 4000) : "",
            sugerir: datos.sugerir === true,
        };
    } catch {
        return nada;
    }
}
const CADA_CUANTO = 30_000;
/** Cada cuánto esta pantalla dice «sigo aquí, viendo esta conversación». */
const CADA_CUANTO_PULSO = 20_000;
/** Al volver a ver la pestaña se pone al día, salvo que se haya sincronizado hace menos de esto. */
const AL_VOLVER_SIN_PASAR_DE = 20_000;

function leerAbierta() {
    try {
        return Number(window.sessionStorage.getItem(CLAVE_ABIERTA)) || null;
    } catch {
        return null;
    }
}

function guardarAbierta(id) {
    try {
        if (id) {
            window.sessionStorage.setItem(CLAVE_ABIERTA, String(id));
        } else {
            window.sessionStorage.removeItem(CLAVE_ABIERTA);
        }
    } catch {
        /* sin almacenamiento: la pantalla funciona igual */
    }
}

export class DcasaConversaciones extends Component {
    static template = "dcasa_conversaciones.Conversaciones";
    static components = { ListaConversaciones, HiloConversacion, FichaCliente, BuscadorCatalogo, DialogoCotizacion, DialogoAdjuntar, VisorImagenes, ConfirmarToma };
    static props = ["*"];

    setup() {
        this.action = useService("action");
        this.almacen = useState(
            new Almacen({
                orm: useService("orm"),
                bus: useService("bus_service"),
                notification: useService("notification"),
            })
        );
        this.alVolverAVer = () => {
            if (document.visibilityState === "visible") {
                this.almacen.ahora = Date.now();
                this.almacen.marcarLeida();
                this.almacen.latido();
                // Una pestaña escondida pudo perder avisos (el navegador la duerme): al volver se pone al día.
                this.almacen.alVolverALaVista(AL_VOLVER_SIN_PASAR_DE);
            }
        };
        onMounted(async () => {
            // Se lee ANTES de esperar al servidor: el efecto de abajo borra la marca en cuanto la pantalla se monta, y
            // «Abrir» de la pantalla Reparto (y volver a cargar la página) dependen de que todavía esté.
            // «Abrir el chat» del CRM o de la ficha del contacto manda cuál abrir; si no, la que estaba a la vista.
            const recordada = Number(this.props.action?.params?.conversacion_id) || leerAbierta();
            // Sofía puede mandar el mensaje que propuso: queda escrito en el borrador de esa conversación. Se usa una
            // sola vez y solo si es de la conversación que se abre (recargar la página no lo vuelve a poner).
            const deSofia = leerMensajeDeSofia(recordada);
            document.addEventListener("visibilitychange", this.alVolverAVer);
            this.dejarDeEscucharElTamano = escucharCambioDeTamano(() => this.almacen.alCambiarElTamano());
            this.pulso = setInterval(() => {
                if (document.visibilityState === "visible") {
                    this.almacen.latido();
                }
            }, CADA_CUANTO_PULSO);
            this.reloj = setInterval(() => {
                this.almacen.ahora = Date.now();
                // Sin conexión en vivo no llegan avisos: la pantalla se revisa sola, para que nadie se quede sin ver un mensaje.
                if (!this.almacen.enVivo && document.visibilityState !== "hidden") {
                    this.almacen.resincronizar(CADA_CUANTO - 1000);
                }
            }, CADA_CUANTO);
            await this.almacen.iniciar();
            this.almacen.latido();
            if (recordada && !this.almacen.errorInicio) {
                if (deSofia.texto) {
                    this.almacen.proponerTexto(recordada, deSofia.texto);
                }
                this.almacen.abrir(recordada);
                if (deSofia.sugerir) {
                    // El borrador se pide ya, para ESA conversación: no depende de cuándo se dibuje la caja. Si no llega,
                    // la caja lo dice y ofrece «Reintentar»; los datos que guardó Sofía ya están guardados.
                    this.almacen.sugerirSiEstaVacio(recordada);
                }
            }
        });
        onWillUnmount(() => {
            document.removeEventListener("visibilitychange", this.alVolverAVer);
            this.dejarDeEscucharElTamano?.();
            clearInterval(this.reloj);
            clearInterval(this.pulso);
            this.almacen.salir();
            this.almacen.desuscribir();
        });
        // Se recuerda la conversación que está A LA VISTA. En el celular, de vuelta en la lista ya no hay ninguna: al
        // recargar la página (o volver con «atrás» desde otra pantalla) se ve la lista, no un chat que se había dejado.
        useEffect(
            (id) => guardarAbierta(id),
            () => [esCelular() && this.almacen.columna === "lista" ? null : this.almacen.seleccionadaId]
        );
        // El «atrás» del teléfono cierra lo de más arriba (fotos → ventana → ficha → chat) antes de salir de la pantalla.
        usarAtrasDelTelefono(
            () => (this.almacen.iniciado ? this.capasAbiertas.length : null),
            () => this.cerrarLaDeArriba()
        );
    }

    /** Lo que hay abierto encima de la lista en el celular, de abajo hacia arriba (ver atras.js). */
    get capasAbiertas() {
        const almacen = this.almacen;
        void almacen.tamanoVersion; // si la ventana cruza el límite del celular, se vuelve a contar
        if (!esCelular()) {
            return [];
        }
        const capas = [];
        if (almacen.columna !== "lista") {
            capas.push("hilo");
        }
        if (almacen.columna === "ficha") {
            capas.push("ficha");
        }
        if (almacen.panel) {
            capas.push("panel");
        }
        if (almacen.visor) {
            capas.push("visor");
        }
        return capas;
    }

    cerrarLaDeArriba() {
        const capa = this.capasAbiertas.at(-1);
        if (capa === "visor") {
            this.almacen.cerrarVisor();
        } else if (capa === "panel") {
            this.almacen.cerrarPanel();
        } else if (capa === "ficha") {
            this.almacen.cerrarFicha();
        } else if (capa === "hilo") {
            this.almacen.volverALaLista();
        }
    }

    get aviso() {
        const bot = this.almacen.bot;
        if (!this.almacen.iniciado) {
            return null;
        }
        if (!bot.conectado) {
            return {
                clase: "alerta",
                titulo: "Falta conectar el bot",
                texto: "El asistente todavía no contesta y «Sugerir» no funciona. Las vendedoras sí pueden atender.",
                enlace: this.almacen.usuario.es_gerencia ? "Ver Conexiones" : null,
            };
        }
        if (!bot.encendido) {
            return {
                clase: "info",
                titulo: "El asistente está apagado",
                texto: "Nadie recibe respuestas automáticas; las vendedoras atienden todo.",
                enlace: null,
            };
        }
        return null;
    }

    irAConexiones() {
        this.action.doAction("dcasa_conversaciones.accion_conexiones");
    }
}

registry.category("actions").add("dcasa_conversaciones", DcasaConversaciones);
