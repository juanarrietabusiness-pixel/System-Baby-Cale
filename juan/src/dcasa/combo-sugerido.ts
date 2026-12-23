// El combo de la talla junto al precio de la caja (auditoría del 2026-12-19, pedido del dueño: «precios con un solo dueño»).
//
// Antes, los combos y la promo de las toallitas se ofrecían porque el conocimiento los traía escritos con su precio (entradas 11, 33, 53 y
// 61): dos lugares con la misma cifra, y el modelo los leía como «datos, no órdenes», así que casi nunca los ofrecía. Ahora el precio vive
// solo en Odoo: cada talla que es la parte principal de un combo trae `combo_sugerido` (su nombre y su precio con esa talla), y cuando la
// respuesta da el precio de esa caja, aquí se le suma una línea con el combo, tal cual Odoo. Para las toallitas, la promo.
//
// No se suma si la respuesta ya habla de un combo o una promo, si ese combo ya se le dijo hace poco, ni en el turno en que se armó la
// cotización (ya escogió). Una sola línea por respuesta.

import { extraerMontos } from "./salvaguardas";
import { productoNombrado, tramosPorOracion, type CatalogoDelTurno, type ComboSugerido } from "./tallas";
import { normalizar, oraciones, sinAcentos } from "./texto";

/** La respuesta ya habla de un combo o una promoción: no se repite. */
const HABLA_DE_COMBO = /\b(?:combos?|promos?|promocion(?:es)?)\b/;
/** Un renglón de una lista («- Talla M: $50», «1. Talla S…»). */
const RENGLON_DE_LISTA = /^\s*(?:[-•*·]|\d{1,2}[.)])\s/;
const PALABRAS_MENORES = new Set(["de", "del", "y", "con", "para", "la", "el", "en"]);

/** «COMBO NATEEN CIERRE + WIPES» → «Combo Nateen Cierre + Wipes» (un nombre que ya trae minúsculas queda igual). */
export function nombreLegible(nombre: string): string {
  const letras = nombre.replace(/[^\p{L}]/gu, "");
  if (!letras || letras !== letras.toUpperCase()) return nombre;
  return nombre
    .toLowerCase()
    .split(/(\s+)/)
    .map((w, i) => (i > 0 && PALABRAS_MENORES.has(w) ? w : w.charAt(0).toUpperCase() + w.slice(1)))
    .join("");
}

/** «También lo tenemos en el Combo Nateen Cierre + Wipes, a $85.00.» (con la promo: «en la Promo…»). */
export function fraseDelCombo(c: ComboSugerido): string {
  const nombre = nombreLegible(c.nombre);
  return `También lo tenemos en ${/^promo/i.test(nombre) ? "la" : "el"} ${nombre}, a ${c.precioTexto}.`;
}

const mismoMonto = (a: number, b: number) => Math.abs(a - b) < 0.005;

/** El combo de la caja cuyo precio da la oración (la talla nombrada con su precio, o el producto de una sola presentación con el suyo). */
function comboDeLaOracion(o: string, tramos: ReturnType<typeof tramosPorOracion>[number], catalogo: CatalogoDelTurno, marca?: string): ComboSugerido | null {
  const montos = extraerMontos(o).map((m) => m.valor);
  if (montos.length === 0) return null;
  for (const t of tramos) {
    if (t.tallas.length !== 1) continue;
    const talla = t.tallas[0];
    const suyos = [...(talla.precio !== null ? [talla.precio] : []), ...talla.otros];
    if (talla.combo && extraerMontos(t.texto).some((m) => suyos.some((p) => mismoMonto(p, m.valor)))) return talla.combo;
  }
  const n = productoNombrado(o, catalogo, marca);
  const p = n.unico;
  if (p && p.tallas.length === 0 && p.comboSugerido && montos.some((m) => p.precios.some((x) => mismoMonto(x, m)))) return p.comboSugerido;
  return null;
}

/**
 * La respuesta con la línea del combo puesta justo después de la oración que da el precio de la caja (después de la lista, si el precio va
 * en un renglón), o la misma respuesta si no toca. `recientesDelBot`: lo último que dijo el asistente (si ya nombró ese combo, no se repite).
 */
export function conElComboDeLaTalla(texto: string, catalogo: CatalogoDelTurno | undefined, recientesDelBot: readonly string[], marca?: string): string {
  if (!catalogo || !texto.trim()) return texto;
  // «¿Le preparo la promoción?» sin la promo dicha no cuenta como hablar de ella (conversación 565, 2026-12-22): solo se deja de sumar si
  // la respuesta ya habla de un combo o una promo Y trae un monto de combo del catálogo (su precio ya está dicho).
  const hablaDeCombo = HABLA_DE_COMBO.test(sinAcentos(texto).toLowerCase());
  const preciosDeCombos = catalogo.productos.flatMap((p) => p.combo);
  if (hablaDeCombo && extraerMontos(texto).some((m) => preciosDeCombos.some((x) => mismoMonto(x, m.valor)))) return texto;
  const lista = oraciones(texto);
  const tramos = tramosPorOracion(texto, catalogo, marca);
  let cursor = 0;
  for (let i = 0; i < lista.length; i++) {
    const o = lista[i];
    const inicio = texto.indexOf(o, cursor);
    if (inicio < 0) return texto;
    cursor = inicio + o.length;
    const combo = comboDeLaOracion(o, tramos[i] ?? [], catalogo, marca);
    if (!combo) continue;
    const yaDicho = normalizar(nombreLegible(combo.nombre));
    if (recientesDelBot.some((r) => normalizar(r).includes(yaDicho))) return texto;
    const frase = fraseDelCombo(combo);
    const inicioDeLinea = texto.lastIndexOf("\n", inicio) + 1;
    const enLista = RENGLON_DE_LISTA.test(texto.slice(inicioDeLinea, inicio + 1)) || /:\s*$/.test(o);
    if (!enLista && /[.!?…]$/.test(o)) return `${texto.slice(0, cursor)} ${frase}${texto.slice(cursor)}`;
    // En una lista (o sin punto final): un renglón aparte al terminar la lista.
    let fin = texto.indexOf("\n", cursor);
    while (fin >= 0) {
      const siguiente = texto.indexOf("\n", fin + 1);
      const renglon = texto.slice(fin + 1, siguiente < 0 ? texto.length : siguiente);
      if (!RENGLON_DE_LISTA.test(renglon)) break;
      fin = siguiente;
    }
    return fin < 0 ? `${texto}\n${frase}` : `${texto.slice(0, fin)}\n${frase}${texto.slice(fin)}`;
  }
  return texto;
}
