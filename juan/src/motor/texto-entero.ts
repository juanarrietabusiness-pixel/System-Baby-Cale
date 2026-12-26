// Ningún emoji partido llega al modelo.
//
// Un emoji ocupa dos unidades en un texto de JavaScript: un `slice` que cae en medio deja la mitad suelta. Esa mitad viaja en el JSON
// como «\ud83d» sin su pareja; Meta rechaza la petición entera («unexpected end of hex escape») y los reintentos mandan lo mismo, así
// que la clienta se queda sin respuesta. Los recortes usan `recortar` (dcasa/texto.ts) y aquí, en la última puerta, se quita cualquier
// mitad que venga de otro lado (Odoo, la página, un resultado viejo guardado).

import { wrapLanguageModel, type LanguageModel } from "ai";
import { sinMitadesDeEmoji } from "../dcasa/texto";

/** Limpia todos los textos de un valor, a cualquier profundidad. Lo que no cambia se devuelve tal cual (las imágenes no se copian). */
export function limpiarTextos<T>(v: T): T {
  if (typeof v === "string") return sinMitadesDeEmoji(v) as T;
  if (Array.isArray(v)) {
    const copia = v.map((x) => limpiarTextos(x));
    return copia.some((x, i) => x !== v[i]) ? (copia as T) : v;
  }
  if (v && typeof v === "object" && Object.getPrototypeOf(v) === Object.prototype) {
    const pares = Object.entries(v);
    const limpios = pares.map(([k, x]) => [k, limpiarTextos(x)] as const);
    return limpios.some(([, x], i) => x !== pares[i][1]) ? (Object.fromEntries(limpios) as T) : v;
  }
  return v;
}

/** El mismo modelo, con cada petición limpia: el prompt, la conversación y lo que devuelvan las herramientas en cada paso. */
export function conTextoEntero(modelo: LanguageModel): LanguageModel {
  if (typeof modelo === "string") return modelo;
  return wrapLanguageModel({
    model: modelo,
    middleware: { transformParams: async ({ params }) => ({ ...params, prompt: limpiarTextos(params.prompt) }) },
  });
}
