// @ts-check
// Los códigos con los que el contenedor se apaga A PROPÓSITO (2026-12-10).
//
// Un contenedor que sale con 137 murió de un golpe (sin memoria, o lo mató la plataforma) y uno
// que sale con 0 cerró con orden tras un SIGTERM. Estos dos son otra cosa: el propio puente
// decidió reiniciarse porque seguir era peor. El Durable Object los reconoce en `onStop()`, los
// cuenta aparte y los dice con palabras en /api/estado, y la vigilancia lo vuelve a levantar
// con una época nueva y la sesión guardada (sin QR).
//
// Se eligieron del rango de `sysexits.h` (75 = «falla temporal, reintenta»): no chocan con los
// de Node (1 error, 134 sin memoria en el heap) ni con los de las señales (128 + n).

/**
 * Una escritura de la sesión no se pudo guardar (tras reintentar) o el Worker dijo que este
 * contenedor ya no es el escritor vigente (409): la memoria del contenedor y lo guardado ya no
 * coinciden. Quedarse «conectado» así es quedarse sordo; volver a arrancar relee lo guardado.
 */
export const SALIDA_LLAVES = 75;

/** La memoria pasó el umbral: reinicio ordenado, en un momento sin envíos, antes de que la plataforma lo mate con 137. */
export const SALIDA_MEMORIA = 76;

/** @type {Readonly<Record<number, string>>} */
export const MOTIVOS_DE_SALIDA = Object.freeze({
  [SALIDA_LLAVES]: "salida propia: la sesión no se pudo guardar (se reinicia para releer las llaves guardadas)",
  [SALIDA_MEMORIA]: "salida propia: memoria alta (reinicio ordenado antes de quedarse sin memoria)",
});

/**
 * La explicación de un código de salida propio, o null si no es uno de estos.
 * @param {number} codigo
 */
export function motivoDeSalida(codigo) {
  return MOTIVOS_DE_SALIDA[codigo] ?? null;
}
