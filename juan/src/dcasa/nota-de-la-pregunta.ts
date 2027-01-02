/**
 * Notas cortas del turno para lo que la clienta PREGUNTA (examen de Caleb, ronda 3, 2027-01-02; pedido del dueño): contestar solo lo
 * que preguntó, sin listar todo el catálogo; explicar la diferencia entre el combo y lo que ya se le cotizó suelto; y que el pago no
 * se manda al número del chat. El código lo lee en lo que ella escribió; el dato lo pone el catálogo o la nota de la tienda.
 */
import { preguntaSiPagaAEsteNumero } from "./candados";
import { sinAcentos } from "./texto";

/** ¿Pide la lista (qué tienen, qué tallas, los precios, el catálogo)? Entonces sí va la lista. */
const PIDE_LA_LISTA =
  /(?<![\p{L}])(?:(?:que|cuales?) (?:tallas|precios|productos|marcas|opciones|pa[nñ]ales|combos|promociones|presentaciones)|que (?:tienen|tiene|venden|vende|manejan|maneja|ofrecen|ofrece|hay)|lista|catalogo|todos los precios|todas las tallas|los precios|precios de|mas informacion|informacion de|info)(?![\p{L}])/u;
/** Una pregunta de verdad: con signo, o con palabra de preguntar. */
const PREGUNTA = /[?¿]|(?<![\p{L}])(?:cuantos?|cuantas?|cuanto|como|cual|cuales|que trae|para cuanto|de que|donde|cuando)(?![\p{L}])/u;

/** ¿La clienta hizo una pregunta concreta (no pidió la lista)? */
export function preguntaAlgoConcreto(texto: string): boolean {
  const t = sinAcentos(texto).replace(/\s+/g, " ");
  return PREGUNTA.test(t) && !PIDE_LA_LISTA.test(t);
}

/** «Contesta solo lo que preguntó»: sin el catálogo entero. `conPeso`: ya se sabe el peso (no se vuelve a preguntar). */
export function notaDeSoloLoQuePregunto(conPeso: boolean): string {
  return (
    "La clienta hizo una pregunta concreta: contéstale SOLO eso, en dos a cuatro líneas, y al final una sola pregunta para avanzar. No le listes el catálogo ni todas las tallas con sus precios si no los pidió: " +
    "si el dato cambia según la talla, dilo en una línea (el de la talla de que hablan, o de cuánto a cuánto va)" +
    (conPeso ? "." : " y pregúntale cuánto pesa su bebé para darle el de su talla.") +
    " Lo que no salga del catálogo ni de la nota de la tienda no lo inventes ni digas que «el equipo se lo confirma»: di lo que sí se sabe."
  );
}

const HABLA_DE_COMBO = /(?<![\p{L}])(?:combos?|paquetes? con|con toallitas|con wipes)(?![\p{L}])/u;
/** Un resumen de pedido o una cotización con montos en lo que ya se le escribió. */
const COTIZADO = /(?:su pedido|cotizaci[oó]n|subtotal|total)[^\n]{0,240}\$\s?\d/iu;

/**
 * Pregunta por un combo y ya tiene una cotización armada: además de decir lo que trae el combo, se le explica la diferencia con lo que
 * ya se le cotizó (qué trae y cuánto cuesta cada opción). `textosDeAntes`: lo que le escribieron el asistente, el equipo o el sistema.
 */
export function notaDelComboYLoCotizado(loQueDijo: string, textosDeAntes: readonly string[]): string {
  if (!HABLA_DE_COMBO.test(sinAcentos(loQueDijo))) return "";
  if (!textosDeAntes.some((t) => COTIZADO.test(t))) return "";
  return (
    "La clienta pregunta por un combo y ya tiene una cotización armada (está arriba, con sus productos y su monto). Dile lo que trae el combo, tal como sale en el catálogo, con una sola cifra por producto " +
    "(no le sumes regalos de otra promoción), y en una línea la diferencia con lo que ya se le cotizó: qué trae cada opción y cuánto cuesta cada una. Termina preguntándole cuál de las dos prefiere. No le mandes enlace de pago por esta pregunta."
  );
}

/** El envío como tal («envíos», «delivery», «entregan en…», «llegan hasta…»); «¿me envía el enlace?» o «¿se manda a este número?» no. */
const PREGUNTA_POR_EL_ENVIO =
  /(?<![\p{L}])(?:envios?|delivery|domicilio|flete|encomienda|(?:envian|entregan|llegan|llevan|mandan|despachan|reparten) (?:a|al|hasta|para|en|por))(?![\p{L}])/u;

/**
 * Pregunta por el envío (si llegan a un lugar, cuánto sale): el costo sale SOLO de `cotizar_envio`. Sin esta nota el modelo decía la
 * tarifa de memoria, la revisión se la quitaba (un costo de envío sin cotizar no sale) y la clienta se quedaba sin el dato (examen de
 * Caleb, caso envio-a-santiago-sin-total, 2027-01-02).
 */
export function notaDelEnvioPreguntado(loQueDijo: string): string {
  const t = sinAcentos(loQueDijo).replace(/\s+/g, " ");
  if (!PREGUNTA.test(t) || !PREGUNTA_POR_EL_ENVIO.test(t) || preguntaSiPagaAEsteNumero(loQueDijo)) return "";
  return (
    "La clienta pregunta por el envío: ANTES de contestar llama a cotizar_envio con el lugar que dijo. Lo que cuesta el envío sale SOLO de esa herramienta en este turno: " +
    "no lo digas de memoria ni lo tomes de una nota. Si no ha dicho el lugar, pregúntaselo."
  );
}

/** Pregunta si el pago (o el Yappy) se manda a este número: no. */
export function notaDelNumeroDelChat(loQueDijo: string): string {
  if (!preguntaSiPagaAEsteNumero(loQueDijo)) return "";
  return (
    "La clienta pregunta si el pago se manda a este número del chat: NO. Díselo claro: el pago no va a este número; se hace desde el enlace de pago del sistema (ahí escoge cómo pagar). " +
    "No escribas ningún número de teléfono como dato de pago y no contestes «sí» a esa pregunta."
  );
}
