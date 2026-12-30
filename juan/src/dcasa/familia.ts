// La marca principal de la tienda, sacada del catálogo (lote de Caleb, 2026-12-30): ninguna marca se escribe en el código.
//
// La «familia» de un producto son los que comparten con él la palabra de su nombre que más se repite en el catálogo (su marca). La familia
// de la tienda es la de la palabra que más se repite entre todos. Con eso, para un peso se ofrece primero lo de la marca que la clienta
// pidió (o, si no pidió ninguna, la principal), y otra marca solo si de esa no hay ninguna que le sirva.

import { palabrasDistintivas, type CatalogoDelTurno, type ProductoDelCatalogo } from "./tallas";

/** Un producto «Combo» o una promoción: lo dice su nombre en Odoo. */
export const esCombo = (p: Pick<ProductoDelCatalogo, "nombre">): boolean => /^\s*(?:combo|promo)/i.test(p.nombre);

const NO_SON_MARCA = new Set(["combo", "combos", "promo", "promocion", "wipe", "wipes", "water"]);

function marcas(p: ProductoDelCatalogo): string[] {
  return palabrasDistintivas(p).filter((x) => !NO_SON_MARCA.has(x) && !/^\d/.test(x));
}

function cuantas(catalogo: CatalogoDelTurno): Map<string, number> {
  const salida = new Map<string, number>();
  for (const p of catalogo.productos) for (const x of marcas(p)) salida.set(x, (salida.get(x) ?? 0) + 1);
  return salida;
}

/** Los productos de la marca principal, o null si ninguna palabra se repite más que las demás (no se adivina). */
export function familiaPrincipal(catalogo: CatalogoDelTurno): ProductoDelCatalogo[] | null {
  const orden = [...cuantas(catalogo)].sort((a, b) => b[1] - a[1]);
  if (orden.length === 0 || orden[0][1] < 2) return null;
  const con = (palabra: string) => catalogo.productos.filter((p) => marcas(p).includes(palabra));
  const familia = con(orden[0][0]);
  // Dos palabras empatadas valen si nombran a los mismos productos («Zumo» y «cierre» en el pañal y su combo).
  const empatadas = orden.filter(([x, n]) => n === orden[0][1] && x !== orden[0][0]);
  return empatadas.every(([x]) => con(x).every((p) => familia.includes(p))) ? familia : null;
}

/** Los productos de la misma marca que `p` (él incluido). */
export function familiaDe(p: ProductoDelCatalogo, catalogo: CatalogoDelTurno): ProductoDelCatalogo[] {
  const veces = cuantas(catalogo);
  const suya = marcas(p).sort((a, b) => (veces.get(b) ?? 0) - (veces.get(a) ?? 0))[0];
  return catalogo.productos.filter((x) => x === p || (suya !== undefined && marcas(x).includes(suya)));
}

/** La familia de lo que se nombró o, si no se nombró nada, la principal; null = no se sabe (valen todos). */
export function familiaDeInteres(nombrados: readonly ProductoDelCatalogo[], catalogo: CatalogoDelTurno): ProductoDelCatalogo[] | null {
  if (nombrados.length === 0) return familiaPrincipal(catalogo);
  const suyos = new Set(nombrados.flatMap((p) => familiaDe(p, catalogo)));
  return catalogo.productos.filter((p) => suyos.has(p));
}
