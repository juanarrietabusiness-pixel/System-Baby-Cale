// Los pocos textos que el SISTEMA (no el modelo) le dice al cliente. Voz de la marca (Baby Caleb, 2026-11-24): de usted,
// siempre, breve y sin emojis (son avisos fijos). Si Odoo manda su propio texto (p. ej. el de `pasar_a_vendedora`), ese gana.

import type { Horario } from "../config";
import { oraciones } from "./texto";

export const TEXTO_TOPE_DIARIO =
  "Gracias por escribirnos tanto. Por hoy ya le acompañé un buen rato; mañana seguimos con gusto. " +
  "Si prefiere, escríbame *persona* y le atiende una vendedora.";

export const TEXTO_FALLO_TECNICO = "Ahorita no puedo responderle yo, pero ya avisé: una vendedora le atiende por aquí en cuanto pueda.";

export const TEXTO_ARCHIVO_RECIBIDO = "Recibí su archivo. Una vendedora lo revisa y le confirma por aquí.";

/** «08:00» → «8:00 a. m.»; «17:00» → «5:00 p. m.» */
export function horaLegible(hhmm: string): string {
  const [h, m] = hhmm.split(":").map(Number);
  const sufijo = h >= 12 ? "p. m." : "a. m.";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${String(m).padStart(2, "0")} ${sufijo}`;
}

/** Solo si `pasar_a_vendedora` no trajo texto (o Odoo no contestó). */
export function textoPasoAVendedora(dentroDeHorario: boolean, horario: Horario): string {
  return dentroDeHorario
    ? "Listo, ya le pasé su consulta a una vendedora. Le escribe por aquí en un momento."
    : `Listo, dejé su consulta para una vendedora. Le escribe por aquí cuando abramos, a partir de las ${horaLegible(horario.inicio).replace(/\.$/, "")}.`;
}

/**
 * La frase con que se avisa que pasó la conversación a una vendedora, como la manda Odoo (`_pasar_a_vendedora`: «Listo, ya avisé a una
 * vendedora para que te atienda por aquí. Ella te escribe en cuanto pueda.»), como la pasa el modelo a «usted» o como la dice el Worker sin
 * Odoo (`textoPasoAVendedora`). Lo de fuera del horario («Ya dejé tu consulta anotada…») no entra: lleva la hora en que le escriben.
 */
const AVISO_DE_VENDEDORA =
  /listo,?\s+ya\s+(?:le\s+)?(?:avis[ée]|pas[ée]\s+su\s+consulta)\s+a\s+una\s+vendedora[^.!?\n]*[.!?]?(?:\s*(?:ella\s+)?(?:te|le)\s+escribe[^.!?\n]*[.!?]?)?/i;

/** Las otras formas de decir lo mismo, para no repetirle al cliente la misma frase (2026-12-02: la misma, tres veces en un chat). */
export const AVISOS_DE_VENDEDORA_SIN_REPETIR = [
  "Le volví a avisar a una vendedora: le escribe por aquí en cuanto pueda.",
  "Su consulta ya la tiene una vendedora: le escribe por aquí en cuanto pueda.",
] as const;

const comparable = (t: string) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/\s+/g, " ").trim();

/**
 * Si el texto que va a salir trae el aviso de «ya avisé a una vendedora» y ese aviso ya se le dijo en los últimos mensajes del asistente
 * (`recientes`), se cambia por otra forma que no se haya dicho (si ya se dijeron todas, la última). Lo demás del texto no se toca.
 */
export function sinRepetirElAvisoDeVendedora(texto: string, recientes: readonly string[]): string {
  const m = AVISO_DE_VENDEDORA.exec(texto);
  if (!m) return texto;
  const dichos = recientes.map(comparable);
  const yaSeDijo = (frase: string) => dichos.some((d) => d.includes(comparable(frase)));
  const antes = dichos.some((d) => AVISO_DE_VENDEDORA.test(d));
  if (!antes && !AVISOS_DE_VENDEDORA_SIN_REPETIR.some(yaSeDijo)) return texto;
  const otra = AVISOS_DE_VENDEDORA_SIN_REPETIR.find((f) => !yaSeDijo(f)) ?? AVISOS_DE_VENDEDORA_SIN_REPETIR[AVISOS_DE_VENDEDORA_SIN_REPETIR.length - 1];
  return `${texto.slice(0, m.index)}${otra}${texto.slice(m.index + m[0].length)}`.replace(/[ \t]{2,}/g, " ").trim();
}

/** El texto sin el aviso de «ya avisé a una vendedora» (cuando NO se avisó: `pasar_a_vendedora` no se hizo en ese turno). */
export function sinElAvisoDeVendedora(texto: string): string {
  return texto.replace(AVISO_DE_VENDEDORA, "").replace(/[ \t]{2,}/g, " ").trim();
}

// ── Lo que el modelo promete de una persona (auditoría del 2026-12-19, conversación 493) ──────────────────────────────────────────────
// «Una vendedora le escribirá aquí con los detalles» sin haber llamado `pasar_a_vendedora`: nadie se enteraba y la clienta esperaba en vano.
// Solo la promesa dicha como hecho (le escribe, le escribirá, le va a escribir); una oferta («¿quiere que una vendedora le escriba?») o
// una condición («si prefiere, le atiende una vendedora») no.

const QUIEN = String.raw`(?:una|la|nuestra|un|el|nuestro)\s+(?:vendedora|vendedor|asesora|asesor|persona|agente|ejecutiva|ejecutivo|companera|companero)(?:\s+del\s+equipo)?|alguien\s+del\s+equipo|el\s+equipo|nuestro\s+equipo`;
const OBJETO = String.raw`(?:se\s+(?:lo|la|los|las)\s+|le\s+|te\s+|l[oa]s?\s+)`;
const ESCRIBE = String.raw`(?:escribira|escribe|va\s+a\s+escribir|contactara|contacta|va\s+a\s+contactar|atendera|atiende|va\s+a\s+atender|llamara|llama|va\s+a\s+llamar|comunicara|va\s+a\s+comunicar)`;
const CONFIRMA = String.raw`(?:confirmara|confirma|confirme|va\s+a\s+confirmar|avisara|avisa|revisara|revisa|va\s+a\s+revisar|verificara|verifica|va\s+a\s+verificar)`;
const QUE_ESCRIBE = new RegExp(String.raw`\b(?:(?:${QUIEN})\s+(?:${OBJETO})?(?:${ESCRIBE})|(?:le|te)\s+(?:${ESCRIBE})\s+(?:${QUIEN}))\b`);
const QUE_CONFIRMA = new RegExp(String.raw`\b(?:(?:${QUIEN})\s+(?:${OBJETO})?(?:${CONFIRMA})|${OBJETO}(?:${CONFIRMA})\s+(?:${QUIEN}))\b`);

const promesas = (texto: string) =>
  oraciones(texto)
    .filter((o) => !o.includes("?") && !/(?:^|[\s,¡¿])si\s/i.test(o))
    .map((o) => o.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/\s+/g, " "));

/** El texto promete que una persona del equipo le escribe, la atiende o la llama (hace falta pasarla de verdad). */
export function prometeQueLeEscriben(texto: string): boolean {
  return promesas(texto).some((o) => QUE_ESCRIBE.test(o));
}

/** El texto promete que el equipo (o una vendedora) le confirma algo: el equipo tiene que saberlo para cumplirlo. */
export function prometeQueLeConfirman(texto: string): boolean {
  return promesas(texto).some((o) => QUE_CONFIRMA.test(o));
}
