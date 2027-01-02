// La nota de la tienda junto al mensaje de la clienta (examen de Caleb, ronda 2, 2027-01-02).
// El modelo rápido casi nunca busca en el conocimiento por su cuenta y no siempre usa lo que va arriba, entre miles de letras: ante «le
// pago cuando me lo entreguen» repetía la regla a secas en vez de la respuesta que la tienda tiene escrita. Aquí el código busca con lo
// que ella dijo y deja pasar SOLO las notas que tienen una etiqueta de dos palabras o más escrita en su mensaje: la dueña decide, con
// las etiquetas, cuándo sale cada nota. El texto de la nota viaja pegado al mensaje de la clienta, que es donde el modelo sí lo lee.
// Las etiquetas de una sola palabra («precio», «gracias», «tienen») no cuentan: saldría una nota en casi todos los turnos.
import { sinAcentos } from "./texto";

export interface NotaDeLaTienda {
  titulo: string;
  contenido: string;
}

const MIN_PALABRAS = 2;
const MIN_LETRAS = 5;
const MAX_PALABRAS_EN_MEDIO = 3;
const MIN_PARA_EMPEZAR_IGUAL = 4;

/** La palabra de la etiqueta está en la del mensaje: igual, o como su comienzo si mide cuatro letras o más («pagar» en «pagarle»). */
const esLaPalabra = (deLaEtiqueta: string, delMensaje: string): boolean =>
  delMensaje === deLaEtiqueta || (deLaEtiqueta.length >= MIN_PARA_EMPEZAR_IGUAL && delMensaje.startsWith(deLaEtiqueta));

const palabrasDe = (t: string): string[] => sinAcentos(t).toLowerCase().replace(/ñ/g, "n").match(/[a-z0-9]+/g) ?? [];

/** ¿Están las `buscadas` en `palabras`, en ese orden y con hasta tres palabras entre una y otra? */
function enOrden(buscadas: readonly string[], palabras: readonly string[], desde = 0): boolean {
  if (buscadas.length === 0) return true;
  const primera = desde === 0;
  const hasta = primera ? palabras.length : Math.min(palabras.length, desde + MAX_PALABRAS_EN_MEDIO + 1);
  for (let i = primera ? 0 : desde; i < hasta; i++) if (esLaPalabra(buscadas[0], palabras[i]) && enOrden(buscadas.slice(1), palabras, i + 1)) return true;
  return false;
}

/**
 * El largo de la etiqueta más larga que está escrita en el texto; 0 si ninguna. Solo cuentan las etiquetas de dos palabras o más, con
 * sus palabras en orden y hasta tres en medio («pago cuando retire» está en «le pago cuando yo lo retire»). Sin acentos ni mayúsculas,
 * y una palabra de cuatro letras o más vale también como comienzo («pagar al motorizado» está en «¿puedo pagarle al motorizado?»).
 * La misma regla que usa Odoo al buscar (`conocimiento_texto.etiqueta_en`).
 */
export function etiquetaEn(texto: string, etiquetas: string): number {
  const palabras = palabrasDe(texto);
  let mejor = 0;
  for (const etiqueta of etiquetas.split(",")) {
    const buscadas = palabrasDe(etiqueta);
    const largo = buscadas.join(" ").length;
    if (buscadas.length < MIN_PALABRAS || largo < MIN_LETRAS || largo <= mejor) continue;
    if (enOrden(buscadas, palabras)) mejor = largo;
  }
  return mejor;
}

const esObjeto = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const sinMas = (t: string) => sinAcentos(t).toLowerCase().trim();

/**
 * De lo que devolvió `buscar_conocimiento`, las notas que tienen una etiqueta escrita en lo que dijo la clienta (`etiquetaEn`), primero
 * la de la etiqueta más larga. Hasta `max` notas y `tope` letras en total; una que no cabe entera no entra (nada se corta). Las que ya
 * van siempre a la vista (`yaALaVista`, por su título) no se repiten: el modelo ya las tiene arriba.
 */
export function notasQueTocan(loQueDijo: string, resultado: unknown, yaALaVista: readonly string[] = [], max = 2, tope = 1800): NotaDeLaTienda[] {
  const lista = esObjeto(resultado) && Array.isArray(resultado.resultados) ? resultado.resultados : [];
  const fijas = new Set(yaALaVista.map(sinMas));
  const candidatas: { nota: NotaDeLaTienda; largo: number }[] = [];
  for (const r of lista) {
    if (!esObjeto(r) || typeof r.contenido !== "string" || !r.contenido.trim() || typeof r.etiquetas !== "string") continue;
    const titulo = typeof r.titulo === "string" ? r.titulo.trim() : "";
    if (titulo && fijas.has(sinMas(titulo))) continue;
    const largo = etiquetaEn(loQueDijo, r.etiquetas);
    if (largo > 0) candidatas.push({ nota: { titulo, contenido: r.contenido.trim() }, largo });
  }
  candidatas.sort((a, b) => b.largo - a.largo);
  const salida: NotaDeLaTienda[] = [];
  let usadas = 0;
  for (const c of candidatas) {
    if (salida.length >= max) break;
    if (usadas + c.nota.contenido.length > tope) continue;
    usadas += c.nota.contenido.length;
    salida.push(c.nota);
  }
  return salida;
}

/** Lo que se le dice al modelo, pegado al mensaje de la clienta. Vacío si no hay nota. */
export function textoDeLasNotasDeLaTienda(notas: readonly NotaDeLaTienda[]): string {
  if (notas.length === 0) return "";
  const cuerpo = notas.map((n) => `«${n.titulo ? `${n.titulo}: ` : ""}${n.contenido.replace(/\s*\n\s*/g, " ")}»`).join(" ");
  return `La tienda tiene escrito esto y puede tocar lo que ella acaba de decir. Si trata de lo que preguntó u objetó, contéstale con eso primero, en tu mensaje final, y eso manda sobre lo demás de esta nota; si trae una respuesta base, úsala con esas palabras o muy parecidas, sin agregarle promesas, excepciones ni datos que no estén ahí. Si no trata de lo que ella dijo, no lo uses ni lo menciones: ${cuerpo}`;
}
