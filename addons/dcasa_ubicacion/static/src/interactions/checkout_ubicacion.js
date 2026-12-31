/**
 * Checkout: «¿Dónde le entregamos?» (views/checkout_templates.xml, docs/UBICACION.md).
 *
 * Usa el mismo mapa que la página del enlace del chat (static/src/lib/mapa_entrega.js, que va en el paquete del sitio):
 * pin fijo, «Mi ubicación», buscador de barriadas y lugares de la tienda. Cuando el punto cambia (y es bueno), el
 * servidor dice la zona, el precio del envío y si lo escrito nombra otro distrito (/tienda/ubicacion/zona).
 *
 * OPCIÓN B (2026-12-27; la opción A, «la franja», está en el historial y en docs/UBICACION.md): el mapa es un paso a
 * pantalla completa.
 *   - En el formulario solo queda un resumen del punto (``.o_dcasa_ubic_punto``): sin punto, «Marcar en el mapa»; con
 *     el punto aceptado, la zona y el precio del envío con «Cambiar».
 *   - El botón abre la capa (``dialog.o_dcasa_ubic_capa``, con ``showModal``): arriba, volver, el título y el buscador;
 *     el mapa llena el resto; abajo, la hoja (``.o_dcasa_ubic_tarjeta``), que dice SIEMPRE qué falta y, con la zona,
 *     la zona, el precio del envío y «Sí, aceptar» (apagado mientras no haya zona). En la hoja viven también el aviso
 *     de otro distrito («📍 Es aquí» / «🏠 Es otra casa») y «📶 Sin señal. Toque para reintentar».
 *   - Lo que se mueve en la capa es un BORRADOR (``this.ultimo`` y su zona). El punto solo entra al formulario (los
 *     campos ocultos ``dcasa_ubic_*``) con «Sí, aceptar» o «📍 Es aquí»; al aceptar, la capa se cierra y el foco va al
 *     número de casa. «Volver» (o Escape) cierra sin aceptar: el formulario queda como estaba y el borrador vuelve al
 *     punto que tenía el formulario (``this.elMio``), si tenía uno. El gesto de «atrás» del teléfono hace lo mismo:
 *     abrir la capa agrega un paso al historial, para que «atrás» la cierre en vez de salir del checkout.
 *   - «Confirmar» (el botón de Odoo) ya NO da por bueno un punto movido a mano: sin punto aceptado dice «Falta su
 *     punto» y lleva al botón. La única excepción es el punto que el formulario YA muestra con su zona y su precio (el
 *     de la ficha, o el que dio hoy en el chat de la tienda): ese sigue de largo, como siempre. Solo el «📍 Es aquí»
 *     manda ``dcasa_ubic_cruce_ok`` (el servidor lo exige: controllers/checkout.py).
 *
 * Si falta algo, no se envía: la página baja hasta el bloque, dice ahí qué falta y lleva el foco. Si «Confirmar» solo
 * esperaba la zona del punto del formulario («⏳ Un momento»), sigue solo cuando llega. Si lo que falta es un campo de
 * Odoo (la barriada o calle, la ciudad: el mapa no las llena con un punto «Fuera de nuestra lista»), la página lo trae
 * al centro de la pantalla y el navegador dice ahí qué falta (no detrás de la barra fija de «Confirmar»).
 *
 * Lo escrito manda: la calle y la ciudad solo se llenan si están vacías (o si las llenó el mapa antes, o si llegó con
 * «Sí» desde la tarjeta del chat: ``data-del-chat``), y lo que llenó el mapa no cuenta como «lo que escribió» para el
 * aviso de cruce. La calle se llama «Barriada o calle» en los dos modos (el número va en «Número de casa e
 * indicaciones»); «Departamento, suite» vacío se esconde; al «Escribir», el número de casa va después de la ciudad.
 */
import { CustomerAddress } from "@portal/interactions/address";
import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";

const CASA = "dcasa_referencia";
const BOTON_DE_ODOO = '[name="website_sale_main_button"]';
const SIN_SENAL = "📶 Sin señal. Toque para reintentar";
const ESPERA = "⏳ Un momento: estamos viendo su zona";
const SIN_PUNTO = "📍 Toque «Mi ubicación» o busque su barriada";
const VIENDO = "Viendo su zona…";
const MUEVE = "Mueva el mapa";
const SIN_ZONA = "o_dcasa_ubic_sin_punto"; // la hoja, apagada: dice qué falta, sin zona ni precio
const PASO = "dcasaCapaDelMapa"; // en history.state: el paso que agrega la capa, para que «atrás» la cierre
const CON_CAPA = "o_dcasa_con_capa"; // en <html>, con la capa abierta: lo de atrás no se desplaza
// Lo que «Confirmar» escribe en el formulario cuando el punto no está aceptado: se resuelve en el mapa.
const FALTA_PUNTO = "📍 Falta su punto: toque «Marcar en el mapa»";
const FALTA_REVISAR = "📍 Revise su punto: toque «Marcar en el mapa»";

// El número de casa va siempre (el dueño, 2026-11-25, como en PedidosYa). Odoo, al cargar y al cambiar el país, le
// quita «required» a todo campo que no está en su lista (portal/interactions/address.js): aquí no se lo quita.
patch(CustomerAddress.prototype, {
    _markRequired(name, required) {
        return super._markRequired(name, name === CASA ? true : required);
    },
});

export class CheckoutUbicacion extends Interaction {
    // Solo el bloque del checkout: la tarjeta «Marcar mi casa» del pedido y de «¡Gracias por su compra!» lleva la misma
    // clase (para sus estilos) y sin el mapa esto fallaba («classList» de null) en esas páginas.
    static selector = "#div_dcasa_ubicacion";

    setup() {
        this.form = this.el.closest("form");
        this.ultimo = null; // el borrador: lo último que dijo el mapa
        this.zonaValida = false;
        this.zonaError = false;
        this.zonaRed = false; // el error es de la red (o del tope de intentos): se puede reintentar
        this.zonaPunto = null; // de qué punto es la zona que se ve
        this.zonaCorta = ""; // la barriada (o lo que haya), para la etiqueta sobre el pin
        this.datosZona = null; // lo que dijo el servidor: con ello se llenan la calle y la ciudad al aceptar
        this.hayCruce = false;
        this.cruceOk = false;
        this.textoPrevia = null;
        this.textoRed = SIN_SENAL;
        this.pedido = 0;
        this.reloj = null;
        this.relojBuscar = null;
        this.relojTexto = null;
        this.llenadoPorElMapa = new Set();
        this.etiquetaCalle = null;
        this.elMio = null; // el punto que TIENE el formulario: el que ya traía o el último aceptado
        this.abierta = false; // la capa del mapa
        this.reconfirmar = false;
        this.faltaEspera = false;
    }

    start() {
        const q = (s) => this.el.querySelector(s);
        this.capa = q(".o_dcasa_ubic_capa");
        this.capaTitulo = q(".o_dcasa_capa_titulo");
        this.botonAbrir = q(".o_dcasa_ubic_abrir");
        this.botonCambiar = q(".o_dcasa_ubic_cambiar_punto");
        this.puntoDatos = q(".o_dcasa_ubic_punto_datos");
        this.puntoZona = q(".o_dcasa_ubic_punto_zona");
        this.puntoPrecio = q(".o_dcasa_ubic_punto_precio");
        this.puntoEstado = q(".o_dcasa_ubic_punto_estado");
        this.guia = q(".o_dcasa_ubic_guia");
        this.tarjeta = q(".o_dcasa_ubic_tarjeta");
        this.pregunta = q(".o_dcasa_ubic_pregunta");
        this.pista = q(".o_dcasa_ubic_pista");
        this.zona = q(".o_dcasa_ubic_zona");
        this.zonaLinea = q(".o_dcasa_ubic_dato_zona");
        this.precio = q(".o_dcasa_ubic_precio");
        this.precioLinea = this.tarjeta.querySelector(".o_dcasa_ubic_dato_precio");
        this.cruce = q(".o_dcasa_ubic_cruce");
        this.cruceBotones = q(".o_dcasa_ubic_cruce_botones");
        this.cruceSi = q(".o_dcasa_ubic_cruce_si");
        this.cruceNo = q(".o_dcasa_ubic_cruce_no");
        this.reintentar = q(".o_dcasa_ubic_reintentar");
        this.botonSi = q(".o_dcasa_ubic_si");
        this.botonGps = q(".o_dcasa_ubic_gps");
        this.ok = q(".o_dcasa_ubic_ok");
        this.resumen = q(".o_dcasa_ubic_resumen");
        this.resumenTexto = q(".o_dcasa_ubic_resumen_texto");
        this.direccionAbierta = false; // «Corregir»: la clienta quiere ver y cambiar la calle y la ciudad
        this.aviso = q(".o_dcasa_ubic_aviso");
        this.referencia = q(`[name=${CASA}]`);
        this.casa = q(".o_dcasa_ubic_casa");
        this.lista = q(".o_dcasa_ubic_lista");
        this.buscar = q(".o_dcasa_ubic_buscar");
        this.faltaPunto = q(".o_dcasa_ubic_falta_punto");
        this.faltaCasa = q(".o_dcasa_ubic_falta_casa");
        this.oculto = (n) => this.el.querySelector(`[name=dcasa_ubic_${n}]`);
        // Donde vive el número de casa en el modo mapa (al «Escribir» se va después de la ciudad).
        this.lugarCasa = document.createComment("casa");
        this.casa.before(this.lugarCasa);
        // «Confirmar» de Odoo: se revisa ANTES que Odoo (fase de captura) para frenar el envío si falta algo.
        this.addListener(document, "click", (ev) => this.alEnviar(ev), { capture: true });
        this.addListener(this.referencia, "input", () => this.quitarFalta(this.faltaCasa));
        for (const radio of this.el.querySelectorAll("[name=dcasa_ubic_modo]")) {
            this.addListener(radio, "change", () => this.modo());
        }
        for (const nombre of ["street", "street2", "city"]) {
            const campo = this.form && this.form.querySelector(`[name=${nombre}]`);
            if (campo) this.addListener(campo, "input", () => this.alEscribir(nombre));
        }
        // «Departamento, suite, etc.» sobra: el número y las indicaciones van en el bloque. Solo si está vacío (si
        // tiene algo, se ve: no se esconde lo que el aviso de cruce podría nombrar).
        const depto = this.form?.querySelector("[name=street2]");
        if (depto && !depto.value.trim()) depto.closest("#div_street2")?.classList.add("d-none");
        if (this.el.dataset.delChat) {
            // Dijo «Sí» a la ubicación del chat: la calle y la ciudad que tenía se cambian por las del punto.
            this.llenadoPorElMapa.add("street");
            this.llenadoPorElMapa.add("city");
        }
        this.vigilarErrores();
        this.etiquetarCalle(true);
        this.modo();
        const Mapa = window.DcasaMapaEntrega;
        if (!Mapa) return;
        this.addListener(this.botonAbrir, "click", () => this.abrirCapa());
        this.addListener(this.botonCambiar, "click", () => this.abrirCapa());
        this.addListener(q(".o_dcasa_capa_volver"), "click", () => this.cerrarCapa(false));
        // Escape (y el «atrás» de Android en Chrome): con la lista de resultados abierta, la cierra; si no, vuelve.
        this.addListener(this.capa, "cancel", (ev) => {
            ev.preventDefault();
            this.alEscape();
        });
        // El gesto de «atrás» (Safari, Instagram, Facebook) no dispara «cancel»: gasta el paso que agregó abrirCapa.
        this.addListener(window, "popstate", () => this.alIrAtras());
        // Si el navegador la cerró por su cuenta, que el formulario quede igual que con «Volver».
        this.addListener(this.capa, "close", () => this.cerrarCapa(false));
        this.addListener(this.capa, "keydown", (ev) => {
            // Sin ``showModal`` (un navegador viejo) no hay evento «cancel»: Escape se atiende a mano.
            if (ev.key === "Escape" && !this.capa.showModal) {
                ev.preventDefault();
                this.alEscape();
            } else if (ev.key === "Tab") {
                this.atraparElFoco(ev);
            }
        });
        this.addListener(this.botonSi, "click", () => this.confirmar(true));
        this.addListener(q(".o_dcasa_ubic_corregir"), "click", () => {
            this.direccionAbierta = true;
            this.resumirDireccion();
        });
        this.addListener(this.cruceSi, "click", () => this.esAqui());
        this.addListener(this.cruceNo, "click", () => this.esOtraCasa());
        this.addListener(this.reintentar, "click", () => this.previa());
        this.addListener(window, "online", () => {
            if (this.zonaError && this.zonaRed) this.previa();
        });
        this.addListener(this.buscar, "input", () => this.alBuscar());
        this.addListener(this.buscar, "keydown", (ev) => {
            // «Intro» en el buscador no manda el formulario de la dirección: elige el primer resultado.
            if (ev.key !== "Enter") return;
            ev.preventDefault();
            this.lista.querySelector(".o_dcasa_ubic_opcion")?.click();
        });
        this.mapa = Mapa.montar({
            mapa: q(".o_dcasa_ubic_mapa"),
            clave: this.el.dataset.clave || "",
            botonGps: this.botonGps,
            aviso: this.aviso,
            permiso: q(".o_dcasa_ubic_permiso"),
            buscadorArriba: true, // el aviso vive en la hoja, debajo del buscador y del mapa: «busque su barriada 👆»
            capa: true, // el mapa llena la capa: se mueve con un dedo
            alCambiar: (p) => this.cambio(p),
            alSinMapa: () => this.capa.classList.add("o_dcasa_capa_sin_mapa"),
        });
        if (!this.el.dataset.clave) this.capa.classList.add("o_dcasa_capa_sin_mapa");
        const lat = parseFloat(this.el.dataset.lat), lon = parseFloat(this.el.dataset.lon);
        if (Number.isFinite(lat) && Number.isFinite(lon)) {
            // El punto de la ficha (o el del chat: «whatsapp», «enlace») o el que dio en el chat de la tienda: es el
            // punto del formulario. Se ve en el resumen con su zona y su precio, y «Confirmar» lo acepta.
            const precision = parseInt(this.el.dataset.precision, 10);
            this.elMio = { lat, lon, origen: this.el.dataset.origen || "pin",
                           precision: Number.isFinite(precision) ? precision : null };
            this.mapa.centrar(lat, lon, 18, this.elMio.origen, this.elMio.precision);
            if (this.ultimo?.lat != null) {
                this.elMio.lat = this.ultimo.lat;
                this.elMio.lon = this.ultimo.lon;
            }
        }
        this.actualizar();
    }

    /** Los errores que el servidor devuelve al enviar la dirección (``#errors``, arriba de la página): se leen como un aviso
     *  (rol de alerta, a la vista) y, si es un dato que ya está registrado, con dos salidas claras: entrar a la cuenta o
     *  escribirnos por WhatsApp (auditoría de claridad de D'CASA, 2026-11-28). */
    vigilarErrores() {
        const errores = document.getElementById("errors");
        if (!errores) return;
        errores.setAttribute("role", "alert");
        errores.setAttribute("aria-live", "assertive");
        const revisar = () => {
            document.querySelector(".o_dcasa_errores_ayuda")?.remove();
            const texto = errores.textContent.trim();
            if (!texto) return;
            errores.scrollIntoView({ block: "center", behavior: "smooth" });
            if (!/ya está registrado/.test(texto)) return;
            const ayuda = document.createElement("div");
            ayuda.className = "o_dcasa_errores_ayuda";
            const entrar = document.createElement("a");
            entrar.className = "btn btn-primary";
            entrar.href = "/web/login?redirect=" + encodeURIComponent("/shop/checkout");
            entrar.textContent = "Entrar a mi cuenta";
            ayuda.append(entrar);
            const wa = document.querySelector('a[href*="api.whatsapp.com/send"]')?.href;
            if (wa) {
                const escribir = document.createElement("a");
                escribir.className = "btn btn-outline-primary";
                escribir.href = wa;
                escribir.target = "_blank";
                escribir.rel = "noopener";
                escribir.textContent = "Escribirnos por WhatsApp";
                ayuda.append(escribir);
            }
            errores.after(ayuda);
        };
        this.observadorErrores = new MutationObserver(revisar);
        this.observadorErrores.observe(errores, { childList: true, subtree: true, characterData: true });
    }

    destroy() {
        this.observadorErrores?.disconnect();
        document.querySelector(".o_dcasa_errores_ayuda")?.remove();
        clearTimeout(this.reloj);
        clearTimeout(this.relojBuscar);
        clearTimeout(this.relojTexto);
        if (this.abierta) {
            this.abierta = false;
            this.cerrarElDialogo();
            this.quitarElPaso();
        }
        this.mapa?.destruir();
        this.form?.classList.remove("o_dcasa_dir_resumida");
        this.etiquetarCalle(false);
        this.ponerCasa(true);
        this.lugarCasa?.remove();
    }

    enMapa() {
        return !!this.el.querySelector("#o_dcasa_modo_mapa")?.checked;
    }

    modo() {
        const enMapa = this.enMapa();
        this.el.querySelector(".o_dcasa_ubic_parte_mapa").classList.toggle("d-none", !enMapa);
        // El número de casa y las indicaciones van siempre (en el mapa o escrita).
        this.referencia.required = true;
        this.quitarFalta(this.faltaPunto);
        this.ponerCasa(enMapa);
        this.resumirDireccion();
    }

    /** Con el mapa, el número de casa va en el bloque (debajo del resumen del punto). Al «Escribir», después de la calle
     *  y la ciudad (auditoría 2: se pedía antes que la calle). Odoo reordena la ciudad y el código postal entre ellos: el
     *  número va antes de la línea que abre el país, así queda después de los dos. */
    ponerCasa(enMapa) {
        if (!this.casa || !this.lugarCasa?.parentNode) return;
        const fuera = !enMapa && this.form;
        const pais = fuera && this.form.querySelector("#div_country");
        if (fuera && pais) {
            const antes = pais.previousElementSibling?.classList.contains("w-100") ? pais.previousElementSibling : pais;
            antes.before(this.casa);
        } else {
            this.lugarCasa.after(this.casa);
        }
        for (const clase of ["col-lg-12", "mb-2", "o_dcasa_ubicacion", "o_dcasa_ubic_casa_fuera"]) {
            this.casa.classList.toggle(clase, !!(fuera && pais));
        }
    }

    /** La calle de Odoo («Calle y número») se llama «Barriada o calle» en los dos modos: el número de casa va en
     *  «Número de casa e indicaciones» y se pedía dos veces (auditorías 1 y 2). */
    etiquetarCalle(nuestra) {
        const campo = this.form?.querySelector("[name=street]");
        const etiqueta = campo?.id && this.form.querySelector(`label[for="${campo.id}"]`);
        if (!etiqueta) return;
        if (this.etiquetaCalle === null) this.etiquetaCalle = etiqueta.textContent.trim();
        etiqueta.textContent = nuestra ? "Barriada o calle" : this.etiquetaCalle;
    }

    confirmado() {
        return this.oculto("confirmada").value === "1";
    }

    /** ¿El borrador es el punto que tiene el formulario (el que ya traía o el último aceptado)? */
    esElMio() {
        const p = this.ultimo;
        return !!(this.elMio && p && p.lat !== null && window.DcasaMapaEntrega.distanciaM(p, this.elMio) < 1);
    }

    // --- La capa -------------------------------------------------------------------------------------------------

    abrirCapa() {
        if (this.abierta || !this.mapa) return;
        this.abierta = true;
        this.quitarFalta(this.faltaPunto);
        document.documentElement.classList.add(CON_CAPA);
        // Si quedó el paso de antes (se recargó la página con la capa abierta), se usa ese: nunca hay dos.
        if (!this.hayPaso()) {
            // Al gastar el paso, el navegador devolvería la página a donde estaba y el número de casa (que recibe el
            // foco) quedaría fuera de la pantalla: mientras la capa está abierta, el desplazamiento lo lleva la página.
            clearTimeout(this.relojDesplazar);
            history.scrollRestoration = "manual";
            history.pushState({ ...history.state, [PASO]: true }, "");
        }
        if (this.capa.showModal) {
            this.capa.showModal();
        } else {
            // Un navegador sin «dialog» modal: la misma capa, fija y por encima de todo (sin atrapar el foco).
            this.capa.classList.add("o_dcasa_capa_sin_modal");
            this.capa.setAttribute("open", "");
        }
        // El foco, al título (no al buscador: en el teléfono abriría el teclado encima del mapa).
        this.capaTitulo.focus({ preventScroll: true });
        // El mapa se creó con la capa cerrada: ahora que tiene tamaño, que Google lo mida y vuelva a su punto.
        requestAnimationFrame(() => this.abierta && this.mapa.alMostrar());
        // Escribió la calle o la ciudad con la capa cerrada: el aviso de otro distrito se mira otra vez.
        if (this.ultimo?.bueno && this.zonaValida && this.textoEscrito() !== this.textoPrevia) this.previa();
        this.actualizar();
    }

    cerrarElDialogo() {
        if (this.capa.open && this.capa.showModal) this.capa.close();
        this.capa.removeAttribute("open");
        this.capa.classList.remove("o_dcasa_capa_sin_modal");
        document.documentElement.classList.remove(CON_CAPA);
    }

    /** Cierra la capa. Con ``aceptado`` el punto ya está en los campos ocultos; sin él («Volver», Escape), el
     *  formulario queda como estaba y el borrador vuelve al punto del formulario. */
    cerrarCapa(aceptado) {
        if (!this.abierta) return;
        this.abierta = false;
        clearTimeout(this.relojBuscar);
        this.lista.textContent = "";
        this.cerrarElDialogo();
        this.quitarElPaso();
        if (!aceptado) this.volverAlMio();
        this.actualizar();
        // El foco, a lo que sigue: el número de casa si falta; si no, al botón que abrió la capa.
        const boton = this.puntoDatos.classList.contains("d-none") ? this.botonAbrir : this.botonCambiar;
        (aceptado && !this.referencia.value.trim() ? this.referencia : boton).focus();
    }

    hayPaso() {
        return !!history.state?.[PASO];
    }

    /** Se cerró con un botón: el paso que agregó la capa se gasta, para que el próximo «atrás» sí salga del checkout.
     *  Si se cerró con «atrás», el navegador ya lo gastó. */
    quitarElPaso() {
        if (this.hayPaso()) history.back();
    }

    /** «Atrás» con la capa abierta: la cierra, igual que «Volver». */
    alIrAtras() {
        if (this.hayPaso()) return;
        // Después de «popstate» el navegador todavía puede desplazar: se espera un momento para dejarlo como estaba.
        this.relojDesplazar = setTimeout(() => (history.scrollRestoration = "auto"), 200);
        if (this.abierta) this.cerrarCapa(false);
    }

    /** El foco no se sale de la capa: del último control, Tab vuelve al primero (y al revés con Mayús + Tab). El
     *  «dialog» modal ya impide llegar a lo de atrás; sin esto el foco pasaba por la barra del navegador. */
    atraparElFoco(ev) {
        const controles = [...this.capa.querySelectorAll("button, input, a[href]")]
            .filter((c) => !c.disabled && c.getClientRects().length);
        if (!controles.length) return;
        const primero = controles[0], ultimo = controles[controles.length - 1];
        const actual = document.activeElement;
        const fuera = !controles.includes(actual);
        if (ev.shiftKey ? actual === primero || fuera : actual === ultimo) {
            ev.preventDefault();
            (ev.shiftKey ? ultimo : primero).focus();
        }
    }

    alEscape() {
        if (this.lista.childElementCount) {
            this.lista.textContent = "";
            this.buscar.focus();
        } else {
            this.cerrarCapa(false);
        }
    }

    /** «Volver» sin aceptar: si el formulario tenía un punto y el borrador se fue a otro lado, el mapa vuelve a él
     *  (así lo que se ve en el resumen, lo que se compara con lo escrito y lo que viaja es el mismo punto). Sin punto
     *  en el formulario, el borrador se queda donde está para la próxima vez. */
    volverAlMio() {
        if (!this.elMio || this.esElMio()) return;
        this.mapa.centrar(this.elMio.lat, this.elMio.lon, 18, this.elMio.origen, this.elMio.precision);
    }

    // --- El borrador ---------------------------------------------------------------------------------------------

    cambio(p) {
        this.ultimo = p;
        // El mismo punto del que ya se ve la zona (Satélite, el zoom con el botón): nada que pedir otra vez.
        if (p.bueno && this.zonaValida && this.zonaPunto && this.zonaPunto.lat === p.lat && this.zonaPunto.lon === p.lon) {
            this.actualizar();
            return;
        }
        this.zonaValida = false;
        this.zonaError = false;
        this.zonaRed = false;
        this.hayCruce = false;
        this.reconfirmar = false;
        this.pedido++; // lo que estaba en camino ya no vale
        clearTimeout(this.reloj);
        if (p.bueno) {
            this.reloj = setTimeout(() => this.previa(), 500);
        } else {
            // Sin un punto bueno no hay zona ni precio que mostrar (auditoría 1): el aviso de la hoja dice qué hacer.
            this.tarjeta.classList.add(SIN_ZONA);
        }
        this.mostrarBotones();
        this.actualizar();
    }

    /** Quita el «sí» del formulario: lo escrito cambió y ahora nombra otro distrito (se resuelve en el mapa). */
    desconfirmar() {
        this.oculto("confirmada").value = "";
        this.oculto("cruce_ok").value = "";
        this.cruceOk = false;
        this.resumirDireccion();
        this.actualizar();
    }

    /** Con el punto aceptado y la calle y la ciudad llenadas por el mapa, esas filas se esconden y un renglón dice cómo
     *  quedó la dirección («Corregir» las abre). Nunca esconde un campo vacío ni uno que escribió la clienta, ni en el
     *  modo «Escribir»: ahí la dirección es lo que escribe. */
    resumirDireccion() {
        const campo = (n) => this.form?.querySelector(`[name=${n}]`);
        const calle = campo("street"), ciudad = campo("city");
        const llenas = !!(calle?.value.trim() && ciudad?.value.trim());
        const delMapa = this.llenadoPorElMapa.has("street") && this.llenadoPorElMapa.has("city");
        const resumir = this.enMapa() && this.confirmado() && llenas && delMapa && !this.direccionAbierta;
        this.form?.classList.toggle("o_dcasa_dir_resumida", resumir);
        this.resumen?.classList.toggle("d-none", !resumir);
        if (resumir && this.resumenTexto) {
            this.resumenTexto.textContent =
                `Su dirección: ${calle.value.trim()}, ${ciudad.value.trim()}. Solo falta su número de casa.`;
        }
    }

    /** Con el aviso de cruce, «📍 Es aquí» / «🏠 Es otra casa» en lugar de «Sí, aceptar». */
    mostrarBotones() {
        this.botonSi.classList.toggle("d-none", this.hayCruce);
        this.cruceBotones.classList.toggle("d-none", !this.hayCruce);
    }

    /** Pone al día lo que se ve: la hoja y la etiqueta del pin (la capa) y el resumen del punto (el formulario). */
    actualizar() {
        const p = this.ultimo;
        const puede = !!(p && p.bueno && this.zonaValida);
        this.botonSi.disabled = !puede;
        this.cruceSi.disabled = !puede;
        // La hoja nunca está muda: sin punto todavía, dice por dónde empezar (lo demás lo escribe el mapa).
        if (!(p && p.lat !== null) && !this.aviso.textContent.trim()) this.aviso.textContent = SIN_PUNTO;
        this.pregunta.textContent = this.pregunta.dataset[puede ? "conZona" : "sinZona"];
        // Sobre el pin, lo que el sistema está leyendo.
        this.pista.textContent = puede ? this.zonaCorta : p?.bueno && !this.zonaError ? VIENDO : MUEVE;
        this.pintarElResumen(puede);
    }

    /** El resumen del punto en el formulario. Solo muestra una zona y un precio del punto que el formulario tiene (el
     *  aceptado, o el que ya traía): un borrador que no se aceptó en la capa no se ve aquí. Con la capa abierta no se
     *  toca (en la computadora el formulario se ve detrás): se pone al día al cerrarla. */
    pintarElResumen(puede) {
        if (this.abierta) return;
        const listo = this.confirmado();
        const mio = listo || this.esElMio();
        const viendo = !!this.ultimo?.bueno && !this.zonaValida && !this.zonaError;
        let conDatos = mio && puede && (listo || !this.hayCruce);
        if (conDatos) {
            this.puntoZona.textContent = this.zona.textContent;
            this.puntoPrecio.textContent = this.precio.textContent;
            this.resumenPintado = true;
        } else if (mio && viendo && this.resumenPintado) {
            // Se está mirando otra vez la zona del mismo punto (volvió sin aceptar, o escribió la calle): lo que ya se
            // veía se queda hasta que llegue, sin que el bloque salte.
            conDatos = true;
        }
        let estado = "";
        if (mio && !conDatos) {
            this.resumenPintado = false;
            if (this.zonaError) estado = this.zonaRed ? "📶 Sin señal. Toque «Confirmar» para reintentar" : `📍 ${this.zona.textContent}`;
            else if (this.hayCruce) estado = this.cruce.textContent;
            else if (viendo) estado = VIENDO;
            else estado = "📍 Abra el mapa y ponga el pin en su puerta";
        }
        this.puntoDatos.classList.toggle("d-none", !conDatos);
        this.botonAbrir.classList.toggle("d-none", conDatos);
        this.guia.classList.toggle("d-none", mio);
        this.puntoEstado.textContent = estado;
        this.ok.classList.toggle("d-none", !(listo && conDatos));
    }

    /** Lo que escribió la clienta (no lo que llenó el mapa: eso daba un aviso de cruce falso, auditoría 1). */
    textoEscrito() {
        const valor = (n) =>
            this.llenadoPorElMapa.has(n) ? "" : (this.form?.querySelector(`[name=${n}]`)?.value || "").trim();
        return ["street", "street2", "city"].map(valor).filter(Boolean).join(", ");
    }

    /** Escribió en la calle o la ciudad: si cambia lo que se compara con el punto del formulario, se vuelve a ver el
     *  cruce. Sin cruce, el «sí» sigue; con cruce, queda por resolver en el mapa. */
    alEscribir(nombre) {
        this.llenadoPorElMapa.delete(nombre);
        this.resumirDireccion();
        clearTimeout(this.relojTexto);
        this.relojTexto = setTimeout(() => {
            if (this.abierta || !this.esElMio()) return; // un borrador sin aceptar se mira al abrir la capa
            if (this.ultimo.bueno && this.zonaValida && this.textoEscrito() !== this.textoPrevia) {
                this.reconfirmar = this.confirmado();
                this.desconfirmar();
                this.previa();
            }
        }, 700);
    }

    async previa() {
        if (!this.ultimo || !this.ultimo.bueno) return;
        clearTimeout(this.reloj);
        const n = ++this.pedido;
        const punto = { lat: this.ultimo.lat, lon: this.ultimo.lon };
        const texto = this.textoEscrito();
        this.textoPrevia = texto;
        this.zonaValida = false;
        this.zonaError = false;
        this.zonaRed = false;
        this.tarjeta.classList.remove(SIN_ZONA);
        this.zonaLinea.classList.remove("d-none");
        this.precioLinea.classList.remove("d-none");
        this.reintentar.classList.add("d-none");
        this.zona.textContent = VIENDO;
        this.precio.textContent = "";
        this.actualizar();
        let r;
        try {
            r = await this.waitFor(rpc("/tienda/ubicacion/zona", {
                lat: punto.lat, lon: punto.lon, texto, con_mapa: !!this.mapa?.conMapa(),
            }));
        } catch {
            // Sin señal (o el servidor no contestó): no es que el punto no sirva (auditoría 2).
            r = { error: SIN_SENAL, red: true };
        }
        if (n !== this.pedido) return;
        if (r.error) {
            this.zonaError = true;
            this.zonaRed = !!r.red || r.motivo === "tope";
            this.reconfirmar = false;
            if (this.zonaRed) {
                this.zonaLinea.classList.add("d-none");
                this.precioLinea.classList.add("d-none");
                this.textoRed = r.red ? SIN_SENAL : `⏳ ${r.error} Toque para reintentar`;
                this.reintentar.querySelector("span").textContent = this.textoRed;
                this.reintentar.classList.remove("d-none");
            } else {
                this.zona.textContent = r.error;
                this.precioLinea.classList.add("d-none");
            }
            if (this.faltaEspera) {
                // «Confirmar» esperaba la zona: ahora dice qué pasó (sin volver a pedirla sola: sin señal, sería un ciclo).
                this.faltaPunto.textContent = this.zonaRed ? this.textoRed : `📍 ${r.error}`;
                this.faltaEspera = false;
            }
            this.actualizar();
            return;
        }
        this.zonaValida = true;
        this.zonaPunto = punto;
        this.datosZona = r;
        // De un vistazo: la barriada (o el corregimiento) y el distrito; el precio, grande, con el camión al lado.
        this.zonaCorta = r.barriada || r.corregimiento || r.distrito || "Fuera de nuestra lista";
        this.zona.textContent = [r.barriada || r.corregimiento, r.distrito].filter(Boolean).join(", ")
            || "Fuera de nuestra lista";
        // A donde no enviamos, se dice aquí mismo: puede guardar la dirección, pero ese envío no se puede pagar.
        this.precio.textContent = r.no_enviamos
            || (r.precio ? `Envío ${r.precio}` : "Envío: se lo confirmamos");
        this.precioLinea.classList.toggle("o_dcasa_no_enviamos", !!r.no_enviamos);
        this.hayCruce = !!r.aviso;
        this.cruce.textContent = r.aviso || "";
        // Con la capa abierta es un borrador: la calle y la ciudad se llenan al aceptar. Cerrada, es el punto del
        // formulario (el que traía, o el aceptado que se mira otra vez): se llenan ya.
        if (!this.abierta) this.llenarDelPunto();
        this.mostrarBotones();
        this.actualizar();
        const esperaba = this.faltaEspera;
        if (esperaba) {
            this.faltaEspera = false;
            this.quitarFalta(this.faltaPunto);
        }
        if (this.reconfirmar && !this.hayCruce) {
            // Escribió la calle después del «sí» y no hay cruce: el «sí» sigue.
            this.confirmar(false);
        }
        this.reconfirmar = false;
        if (esperaba) this.seguirTrasLaEspera();
    }

    /** «Confirmar» esperaba la zona y ya llegó: si no falta nada, sigue solo (antes había que tocarlo otra vez y
     *  parecía que no hacía nada: staging, 2026-11-26); si falta otra cosa, la dice. */
    seguirTrasLaEspera() {
        const boton = this.botonQueEspera;
        this.botonQueEspera = null;
        if (!boton?.isConnected || !this.el.isConnected) return;
        const falta = this.loQueFalta();
        if (falta) {
            this.mostrarFalta(falta);
        } else {
            boton.click();
        }
    }

    /** La ciudad y la barriada del punto, en los campos de Odoo (solo si están vacíos o los llenó el mapa antes). */
    llenarDelPunto() {
        const r = this.datosZona;
        if (!r) return;
        this.llenarSiVacio("city", r.distrito || "");
        this.llenarSiVacio("street", [r.barriada, r.corregimiento].filter(Boolean).join(", "));
    }

    llenarSiVacio(nombre, valor) {
        const campo = this.form?.querySelector(`[name=${nombre}]`);
        if (!campo || !valor) return;
        if (campo.value.trim() && !this.llenadoPorElMapa.has(nombre)) return;
        campo.value = valor;
        this.llenadoPorElMapa.add(nombre);
        // Lo que compara el aviso de cruce no cambia: lo del mapa no cuenta como escrito.
    }

    /** El «sí»: el borrador entra al formulario (los campos ocultos) y, si la capa está abierta, se cierra. */
    confirmar(conFoco) {
        if (this.botonSi.disabled || !this.ultimo) return;
        this.oculto("lat").value = this.ultimo.lat;
        this.oculto("lon").value = this.ultimo.lon;
        this.oculto("origen").value = this.ultimo.origen || "pin";
        this.oculto("precision").value = this.ultimo.precision ?? "";
        this.oculto("cruce_ok").value = this.cruceOk ? "1" : "";
        this.oculto("confirmada").value = "1";
        this.elMio = { lat: this.ultimo.lat, lon: this.ultimo.lon, origen: this.ultimo.origen || "pin",
                       precision: this.ultimo.precision ?? null };
        this.llenarDelPunto();
        this.direccionAbierta = false;
        this.resumirDireccion();
        this.quitarFalta(this.faltaPunto);
        if (this.abierta) {
            this.cerrarCapa(true);
        } else {
            this.actualizar();
            if (conFoco && !this.referencia.value.trim()) this.referencia.focus();
        }
    }

    /** «📍 Es aquí»: el punto es el bueno aunque lo escrito nombre otro distrito. */
    esAqui() {
        if (this.cruceSi.disabled) return;
        this.cruceOk = true;
        this.confirmar(true);
    }

    /** «🏠 Es otra casa» (un regalo: la dirección de la mamá): a buscar esa barriada, o a «Escribir». */
    esOtraCasa() {
        this.aviso.textContent = "🔍 Busque la barriada de esa casa 👆 (o vuelva y toque «Escribir»)";
        this.buscar.focus();
    }

    /** Lo que le falta al punto, o ``null`` si «Confirmar» lo puede aceptar. Solo acepta el punto que el formulario ya
     *  muestra con su zona y su precio (el que traía); un punto nuevo se acepta en la capa, con «Sí, aceptar». */
    loQueFaltaDelPunto() {
        const p = this.ultimo;
        const abrir = { donde: this.faltaPunto, texto: FALTA_PUNTO, foco: this.botonAbrir };
        if (!this.esElMio()) return abrir;
        if (!p.bueno) return { ...abrir, texto: FALTA_REVISAR };
        const espera = { donde: this.faltaPunto, texto: ESPERA, foco: this.faltaPunto, espera: true };
        if (this.zonaError && this.zonaRed) {
            // La señal volvió (o no): se vuelve a pedir la zona en vez de repetir el error (auditoría 2).
            this.previa();
            return espera;
        }
        if (this.zonaError) return { ...abrir, texto: `📍 ${this.zona.textContent}` };
        if (!this.zonaValida || this.textoEscrito() !== this.textoPrevia) {
            // Todavía no está la zona, o escribió la calle o la ciudad recién: se compara otra vez con el punto.
            if (this.zonaValida) this.previa();
            return espera;
        }
        if (this.hayCruce && !this.cruceOk) return { ...abrir, texto: FALTA_REVISAR };
        return null;
    }

    /** ¿Qué le falta para poder seguir? ``null`` si nada (y, con el mapa, el «sí» ya quedó en los campos ocultos). */
    loQueFalta() {
        if (this.enMapa() && !this.confirmado()) {
            const falta = this.loQueFaltaDelPunto();
            if (falta) return falta;
            this.confirmar(false); // el punto que el formulario ya mostraba: «Confirmar» cuenta como el «sí»
        }
        if (!this.referencia.value.trim()) {
            return { donde: this.faltaCasa, texto: "🏠 Escriba su número de casa", foco: this.referencia };
        }
        const campo = this.campoVacio();
        return campo ? { campo } : null;
    }

    /** El primer campo de Odoo que el navegador no deja pasar (la barriada o calle, la ciudad, el nombre…), o ``null``.
     *  Con un punto «Fuera de nuestra lista» (o sin la tabla de lugares) el mapa no llena la calle ni la ciudad, y el
     *  aviso del navegador salía encima de la barra fija de «Confirmar»: la clienta no veía qué le faltaba (staging,
     *  2026-11-26). Ahora la página lo trae al centro de la pantalla antes de que el navegador lo diga. */
    campoVacio() {
        if (!this.form) return null;
        for (const campo of this.form.querySelectorAll("input, select, textarea")) {
            if (campo.type === "hidden" || campo.disabled || !campo.willValidate) continue;
            if (!(campo.offsetParent || campo.getClientRects().length)) continue;
            if (!campo.checkValidity()) return campo;
        }
        return null;
    }

    alEnviar(ev) {
        const boton = ev.target?.closest?.(BOTON_DE_ODOO);
        if (!boton || !this.el.isConnected) return;
        const falta = this.loQueFalta();
        if (!falta) return; // todo bien: sigue Odoo (valida lo suyo y manda el formulario)
        ev.preventDefault();
        ev.stopPropagation();
        // Si solo espera la zona, sigue solo cuando llegue (``seguirTrasLaEspera``).
        this.botonQueEspera = falta.espera ? boton : null;
        this.mostrarFalta(falta);
    }

    mostrarFalta({ donde, texto, foco, espera, campo }) {
        this.quitarFalta(this.faltaPunto);
        this.quitarFalta(this.faltaCasa);
        this.faltaEspera = !!espera;
        if (campo) {
            // Al centro (lejos de la barra fija de abajo) y con el aviso del navegador junto al campo.
            campo.scrollIntoView({ block: "center", behavior: "instant" });
            campo.focus({ preventScroll: true });
            campo.reportValidity();
            return;
        }
        if (donde) {
            donde.textContent = texto;
            donde.classList.remove("d-none");
            const casa = donde === this.faltaCasa;
            (casa ? this.referencia : this.el).scrollIntoView({ block: casa ? "center" : "start", behavior: "smooth" });
        }
        if (foco === this.referencia) this.referencia.classList.add("is-invalid");
        // Con el punto del formulario a la vista, el botón que abre el mapa es «Cambiar».
        if (foco === this.botonAbrir && this.botonAbrir.classList.contains("d-none")) foco = this.botonCambiar;
        foco?.focus({ preventScroll: true });
    }

    quitarFalta(donde) {
        if (!donde) return;
        donde.textContent = "";
        donde.classList.add("d-none");
        if (donde === this.faltaCasa) this.referencia.classList.remove("is-invalid");
        if (donde === this.faltaPunto) this.faltaEspera = false;
    }

    alBuscar() {
        clearTimeout(this.relojBuscar);
        const texto = this.buscar.value.trim();
        if (texto.length < 2) {
            this.lista.textContent = "";
            return;
        }
        this.relojBuscar = setTimeout(async () => {
            let r;
            try {
                r = await this.waitFor(rpc("/tienda/ubicacion/buscar", { texto }));
            } catch {
                r = { lugares: [], red: true };
            }
            this.lista.textContent = "";
            const lugares = r.lugares || [];
            if (!lugares.length) {
                const li = document.createElement("li");
                li.className = "text-muted";
                li.textContent = r.red || r.error ? "📶 Sin señal. Pruebe otra vez." : "No lo encontramos. Pruebe otro nombre.";
                this.lista.appendChild(li);
                return;
            }
            for (const lugar of lugares) {
                const li = document.createElement("li");
                const b = document.createElement("button");
                const s = document.createElement("small");
                b.type = "button";
                b.className = "o_dcasa_ubic_opcion";
                b.textContent = lugar.nombre;
                s.textContent = lugar.zona;
                b.appendChild(s);
                this.addListener(b, "click", () => {
                    // La lista va sobre el mapa: se quita, y el teclado del teléfono se guarda, para que se vea el pin.
                    this.lista.textContent = "";
                    this.buscar.value = lugar.nombre;
                    this.buscar.blur();
                    this.mapa.centrar(lugar.lat, lugar.lon, 17, "busqueda");
                });
                li.appendChild(b);
                this.lista.appendChild(li);
            }
        }, 400);
    }
}

registry.category("public.interactions").add("dcasa_ubicacion.checkout", CheckoutUbicacion);
