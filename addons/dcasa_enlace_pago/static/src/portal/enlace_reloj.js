/**
 * La cuenta regresiva del enlace de pago en la página del pedido (views/portal_templates.xml).
 *
 * El servidor ya escribe cuánto falta y la hora en que vence; aquí solo se va restando cada 30 segundos para que la
 * clienta vea el tiempo bajar. Al llegar a cero la página se recarga: el servidor pinta «venció» y ya no ofrece pagar
 * (el navegador nunca decide si se puede pagar: eso lo revisa el servidor al abrir el pago).
 */
import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";

const CADA_MS = 30000;

/** «7 h 42 min», «25 min» o «menos de 1 min» (igual que ``cuanto_falta`` del servidor). */
export function cuantoFalta(segundos) {
    const minutos = Math.floor(Math.max(segundos, 0) / 60);
    if (minutos < 1) {
        return "menos de 1 min";
    }
    const horas = Math.floor(minutos / 60);
    const resto = minutos % 60;
    return horas ? `${horas} h ${resto} min` : `${resto} min`;
}

export class DcasaEnlaceReloj extends Interaction {
    static selector = ".o_dcasa_enlace_reloj[data-segundos]";

    start() {
        this.fin = Date.now() + Number(this.el.dataset.segundos || 0) * 1000;
        this.texto = this.el.querySelector(".o_dcasa_enlace_falta");
        this.intervalo = setInterval(() => this.pintar(), CADA_MS);
        this.registerCleanup(() => clearInterval(this.intervalo));
    }

    pintar() {
        const segundos = (this.fin - Date.now()) / 1000;
        if (segundos <= 0) {
            clearInterval(this.intervalo);
            window.location.reload();
            return;
        }
        if (this.texto) {
            this.texto.textContent = cuantoFalta(segundos);
        }
    }
}

registry.category("public.interactions").add("dcasa_enlace_pago.enlace_reloj", DcasaEnlaceReloj);
