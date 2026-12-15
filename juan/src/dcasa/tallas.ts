// Las tallas (o variantes: medida, color) que devolvieron las herramientas del catálogo EN ESTE TURNO, y cómo se reconocen en un texto.
//
// Incidente del 2026-12-15: Caleb dijo dos veces «Nateen de cierre talla XL, caja de 112 a $50.00» cuando la XL cuesta $45 ($50 es el
// precio general, el de RN, S y M), y «talla S a $50.00 y cada paquete trae 60 pañales» cuando la caja de la S trae 160. La guardia lo
// dejaba pasar porque $50 existe en el catálogo: miraba la cifra, no de qué talla era. Con esto (`revisarTallasPorOracion` en
// salvaguardas.ts), lo que se dice de UNA talla —el precio, cuántas unidades trae su caja y si hay— tiene que ser de ESA talla.
//
// Solo cuenta lo que se reconoce sin dudas: la oración nombra UN producto que devolvió la herramienta (o habla del último que nombró el
// mensaje, o del único con tallas que trajo el turno) y alguna de SUS tallas. Dos productos en la misma oración, «otra marca», una talla
// de una letra en minúscula sin «talla» delante, una talla de número sin «talla» delante («caja de 112», «6x100») o un producto que se
// distingue por dos cosas (color y talla): no se revisa, como antes. Un falso positivo que frena una respuesta buena es peor que lo de hoy.
//
// Aquí no hay dinero (lo lee salvaguardas.ts con `extraerMontos`): así este archivo no depende de la guardia ni la guardia de él en ciclo.

import { escaparRegex, normalizar, oraciones, sinAcentos } from "./texto";

export type Etiqueta = "disponible" | "pocas" | "agotado";

export interface TallaDelCatalogo {
  /** Lo que la distingue, tal cual la herramienta («XL», «Talla 1», «Gris»). */
  opcion: string;
  /** El precio que cobra el carrito por esta talla (con la campaña si rige). */
  precio: number | null;
  /** Otros precios que también son de esta talla: el normal durante una campaña, el del par, los que trae su `precio_texto`. */
  otros: number[];
  /** El precio del par (la promoción «2 por…» de esta talla). */
  par: number | null;
  disponibilidad: Etiqueta | null;
  /** Lo que trae su caja, tal cual la ficha («Pañal … — caja de 160 pañales (8 paquetes de 20)»). */
  presentacion: string | null;
}

export interface ProductoDelCatalogo {
  nombre: string;
  codigo: string;
  /** Todos sus precios: los de cada talla y el del producto (el general o el «desde»). Un precio de OTRA talla se reconoce por estar aquí. */
  precios: number[];
  /** El precio del combo del producto: vale con cualquier talla. */
  combo: number[];
  /** Sus tallas; vacío si tiene una sola presentación o si la herramienta no las trajo (un Odoo de antes en buscar_productos). */
  tallas: TallaDelCatalogo[];
}

export interface CatalogoDelTurno {
  /** Lo que devolvieron buscar_productos y ver_producto en este turno, con o sin tallas (los sin tallas sirven para saber si se nombran dos). */
  productos: readonly ProductoDelCatalogo[];
  /** Los precios de los kits vistos (kits_vigentes o «kits» de ver_producto): valen con cualquier talla. */
  kits: readonly number[];
  /** Los totales que calculó Odoo en este turno (cotización, envío, pago): una de esas cifras no es «el precio de otra talla». */
  cuentas: readonly number[];
}

/** Un pedazo de una oración que nombra un producto con tallas y alguna de esas tallas. */
export interface Tramo {
  texto: string;
  producto: ProductoDelCatalogo;
  tallas: TallaDelCatalogo[];
  /** El producto no se nombra en esta oración: se toma el de antes (o el único con tallas del turno). Solo se revisan precio y caja. */
  heredado: boolean;
}

// ── El producto ──────────────────────────────────────────────────────────────

/** Palabras que no dicen qué producto es («Pañales Nateen de cierre»: lo que lo distingue es «Nateen» y «cierre»). */
const GENERICAS = [
  "pañal", "panal", "pañales", "panales", "toallita", "toallitas", "de", "del", "la", "las", "el", "los", "con", "sin", "para", "por", "en",
  "tipo", "talla", "tallas", "caja", "cajas", "paquete", "paquetes", "unidad", "unidades", "producto", "productos", "bebe", "bebes", "y",
];

/** «pañal» y «pañales», «cierre» y «cierres» son la misma palabra. */
const mismaPalabra = (a: string, b: string) => a === b || a === `${b}s` || b === `${a}s` || a === `${b}es` || b === `${a}es`;
const generica = (p: string) => GENERICAS.some((g) => mismaPalabra(g, p));

function palabras(texto: string): string[] {
  return normalizar(texto).split(" ").filter(Boolean);
}

/** Lo que distingue al producto en su nombre: sus palabras de 3 letras o más (o con números) que no son genéricas. */
function distintivas(producto: ProductoDelCatalogo): string[] {
  const todas = [...new Set(palabras(producto.nombre).filter((p) => p.length >= 3 || /\d/.test(p)))];
  const propias = todas.filter((p) => !generica(p));
  return propias.length ? propias : todas;
}

/** Las palabras distintivas del producto que aparecen en el texto, o null si no lo nombra (hacen falta dos, o todas si tiene menos). */
function nombra(texto: string, producto: ProductoDelCatalogo, sinMarca: string): string[] | null {
  const codigo = normalizar(producto.codigo);
  if (codigo && ` ${sinMarca} `.includes(` ${codigo} `)) return ["#codigo", ...distintivas(producto)];
  const del_texto = sinMarca.split(" ").filter(Boolean);
  const propias = distintivas(producto);
  const dichas = propias.filter((p) => del_texto.some((t) => mismaPalabra(t, p)));
  return propias.length > 0 && dichas.length >= Math.min(2, propias.length) ? dichas : null;
}

/**
 * El producto (de los que devolvió la herramienta) que nombra el texto: `unico` si es uno solo, `ambiguo` si son dos o más (salvo que uno
 * quede contenido en otro: «water wipes Nateen» nombra las de Nateen, aunque «water wipes» también esté en las de otra marca). El nombre de
 * la empresa no cuenta («Baby Caleb» no nombra un producto que lleve «Baby»).
 */
export function productoNombrado(texto: string, catalogo: CatalogoDelTurno, marca?: string): { unico: ProductoDelCatalogo | null; ambiguo: boolean } {
  let sinMarca = ` ${normalizar(texto)} `;
  const m = marca ? normalizar(marca) : "";
  if (m) sinMarca = sinMarca.split(` ${m} `).join(" ");
  sinMarca = sinMarca.trim();
  const hallados = catalogo.productos.flatMap((p) => {
    const dichas = nombra(texto, p, sinMarca);
    return dichas ? [{ p, dichas }] : [];
  });
  const contenido = (a: string[], b: string[]) => a.length < b.length && a.every((x) => b.includes(x));
  const quedan = hallados.filter((h) => !hallados.some((o) => o !== h && contenido(h.dichas, o.dichas)));
  // El mismo producto dos veces (por su código y por su nombre) es uno.
  const distintos = [...new Map(quedan.map((h) => [`${h.p.codigo}|${h.p.nombre}`, h.p])).values()];
  if (distintos.length === 0) return { unico: null, ambiguo: false };
  if (distintos.length > 1) return { unico: null, ambiguo: true };
  return { unico: distintos[0], ambiguo: false };
}

// ── La talla ─────────────────────────────────────────────────────────────────

/**
 * ¿El texto nombra esa talla? «talla XL», «la XL», «XL»; de una letra (S, M, L, P, G) solo en MAYÚSCULA y sola (o con «talla» delante:
 * «talla m»), nunca dentro de una palabra, de «XL» ni de «P.M.»; de número (1, 2, 3) solo con «talla» delante, para no confundirla con
 * «caja de 112», «6x100» o «8–19 lbs».
 */
export function nombraTalla(texto: string, opcion: string): boolean {
  const v = normalizar(opcion).replace(/^tallas?\s+/, "");
  if (!v) return false;
  const bajo = ` ${normalizar(texto)} `;
  if (new RegExp(`\\stallas?\\s+${escaparRegex(v)}\\s`).test(bajo)) return true;
  if (/^\d/.test(v)) return false;
  if (v.length === 1) {
    const letra = opcion.trim().replace(/^tallas?\s+/i, "").toUpperCase();
    return new RegExp(`(?<![\\p{L}\\p{N}])${escaparRegex(letra)}(?![\\p{L}\\p{N}]|\\.\\s?\\p{Lu}\\.)`, "u").test(texto.normalize("NFC"));
  }
  return bajo.includes(` ${v} `);
}

/** Las tallas del producto que nombra el texto. Un producto que se distingue por dos cosas («Rosado, M») no se revisa. */
export function tallasNombradas(texto: string, producto: ProductoDelCatalogo): TallaDelCatalogo[] {
  if (producto.tallas.some((t) => t.opcion.includes(","))) return [];
  return producto.tallas.filter((t) => nombraTalla(texto, t.opcion));
}

// ── Oraciones, renglones de una lista y tramos ──────────────────────────────

const VINETA = /^\s*(?:[-•*·▪◦–—►✓✔]|\p{Extended_Pictographic}|\d{1,2}[.)]\s)/u;
const SOLO_VINETA = /^\s*(?:[-•*·▪◦–—►✓✔]|\d{1,2}[.)])\s*$/u;

/** Un renglón de una lista que cuelga del producto de arriba: «- XL: $45», «• Talla S: caja de 160», «XL: $45». */
function deLista(oracion: string, producto: ProductoDelCatalogo): boolean {
  if (VINETA.test(oracion)) return true;
  const primera = palabras(oracion)[0] ?? "";
  return primera === "talla" || primera === "tallas" || producto.tallas.some((t) => normalizar(t.opcion).replace(/^tallas?\s+/, "") === primera);
}

/** «otra marca», «otro modelo», «otra opción»: la oración ya no habla del producto de antes. */
const OTRO_PRODUCTO = /(?<![\p{L}])otr[oa]s?\s+(?:marcas?|modelos?|productos?|opcion(?:es)?|referencias?|tipos?|pañal(?:es)?|panal(?:es)?|toallitas?)(?![\p{L}])/u;

/**
 * Por cada oración de `oraciones(texto)` (en el mismo orden: la guardia quita las que fallan), los tramos que nombran un producto con
 * tallas y alguna de sus tallas. Una oración con «;» se mira por partes («RN, S y M a $50; XL y XXL a $45»).
 *
 * Una oración que no nombra producto habla del último que se nombró en el mensaje («Los Nateen de cierre vienen en S, M y XL. La talla S
 * está a…»); si el mensaje no nombró ninguno y en el turno hay UN solo producto con tallas, de ese («La talla S está a…», contestando
 * «¿y la S?»). Dos productos en una oración, o «otra marca», «otro modelo»…, cortan esa herencia. Lo heredado solo revisa precio y caja;
 * el «hay» de una talla agotada, solo si se nombra el producto o en un renglón de la lista que cuelga de él (`heredado: false`).
 */
export function tramosPorOracion(texto: string, catalogo: CatalogoDelTurno, marca?: string): Tramo[][] {
  const conTallas = catalogo.productos.filter((p) => p.tallas.length > 0);
  let anterior: ProductoDelCatalogo | null = conTallas.length === 1 ? conTallas[0] : null;
  let encabezado: ProductoDelCatalogo | null = null;
  return oraciones(texto).map((o) => {
    // «1.» suelto (la lista numerada «1. XL: $45» se parte ahí en dos oraciones): ni nombra nada ni corta la lista.
    if (SOLO_VINETA.test(o)) return [];
    const n = productoNombrado(o, catalogo, marca);
    let producto: ProductoDelCatalogo | null = null;
    let heredado = false;
    if (n.unico) {
      producto = encabezado = n.unico;
      if (n.unico.tallas.length > 0) anterior = n.unico;
    } else if (n.ambiguo || OTRO_PRODUCTO.test(sinAcentos(o))) {
      anterior = encabezado = null;
    } else if (encabezado && deLista(o, encabezado)) {
      producto = encabezado;
    } else {
      encabezado = null;
      producto = anterior;
      heredado = true;
    }
    const tramos: Tramo[] = [];
    for (const parte of o.split(";")) {
      const np = o.includes(";") ? productoNombrado(parte, catalogo, marca) : n;
      if (np.ambiguo) continue;
      const delTramo = np.unico ?? producto;
      if (!delTramo || delTramo.tallas.length === 0) continue;
      let tallas = tallasNombradas(parte, delTramo);
      // Una parte sin talla toma las de la oración entera, solo si habla del mismo producto.
      if (tallas.length === 0 && delTramo === producto) tallas = tallasNombradas(o, delTramo);
      if (tallas.length > 0) tramos.push({ texto: parte, producto: delTramo, tallas, heredado: heredado && !np.unico });
    }
    return tramos;
  });
}

// ── Cuántas unidades trae la caja ────────────────────────────────────────────

export interface Cantidad {
  valor: number;
  texto: string;
  /** De qué: pañales, toallitas, unidades sueltas (cualquier producto) o «caja de N» (lo que trae la caja). */
  de: "pañal" | "toallita" | "unidad" | "caja";
}

const NUM = String.raw`\d{1,3}(?:[.,]\d{3})+|\d+`;
// Solo cifras pegadas a una unidad del producto: «160 pañales», «600 toallitas», «20 unidades», «caja de 160». Nunca libras, meses, una
// talla de número ni lo que pide la clienta («quiero 2 cajas»: «cajas» no es una unidad de lo que trae la caja).
const CANTIDAD = new RegExp(
  [
    String.raw`(?<![\d$.,/])(${NUM})\s*(pañal(?:it)?(?:es|os)?|panal(?:es)?|diapers?|toallitas?|wipes|unidades|unidad|units?|piezas?|pieces?)(?![\p{L}])`,
    String.raw`(?<![\p{L}])(?:caja|paquete|bolsa|empaque|pack|box)s?\s+(?:de|con|of)\s+(${NUM})(?!\d|[.,]\d|\s*(?:[x×*%]|lbs?|libras?|kg|kilos?|mes|meses|años?|dias?|semanas?)(?![\p{L}]))`,
  ].join("|"),
  "gu",
);

function numeroDe(t: string): number {
  return /^\d{1,3}(?:[.,]\d{3})+$/.test(t) ? Number(t.replace(/[.,]/g, "")) : Number(t);
}

export function cantidadesDeUnidades(texto: string): Cantidad[] {
  const t = sinAcentos(texto);
  const salida: Cantidad[] = [];
  for (const m of t.matchAll(CANTIDAD)) {
    const valor = numeroDe(m[1] ?? m[3]);
    if (!Number.isFinite(valor)) continue;
    const unidad = (m[2] ?? "").toLowerCase();
    const de = !m[1] ? "caja" : /^(?:pañ|pan|diaper)/.test(unidad) ? "pañal" : /^(?:toall|wipe)/.test(unidad) ? "toallita" : "unidad";
    salida.push({ valor, texto: m[0].trim(), de });
  }
  return salida;
}

/**
 * Las cifras que valen para esa presentación: todas las que trae su texto (160, 8 y 20 en «caja de 160 (8 paquetes de 20)») y, para
 * varias cajas, los múltiplos de lo que trae UNA caja (la cantidad más grande del texto: 2 cajas = 320 pañales). Nunca los múltiplos de un
 * paquete: 60 = 3 × 20 no es lo que trae la caja.
 */
export function cifrasDeLaPresentacion(presentacion: string): number[] {
  const todas = [...sinAcentos(presentacion).matchAll(/\d+(?:[.,]\d+)?/g)].map((m) => numeroDe(m[0].replace(",", ".")));
  const porCaja = Math.max(0, ...cantidadesDeUnidades(presentacion).map((c) => c.valor));
  const multiplos = porCaja > 0 ? Array.from({ length: 9 }, (_, i) => porCaja * (i + 2)) : [];
  return [...new Set([...todas, ...multiplos])];
}

/** ¿La cantidad es de este producto? «600 toallitas» no es de un pañal (aunque la oración lo nombre); «unidades» y «caja de N», de cualquiera. */
export function cantidadDelProducto(c: Cantidad, producto: ProductoDelCatalogo, talla: TallaDelCatalogo): boolean {
  if (c.de === "unidad" || c.de === "caja") return true;
  const dice = sinAcentos(`${producto.nombre} ${talla.presentacion ?? ""}`);
  return c.de === "pañal" ? /pañal|panal|diaper/.test(dice) : /toallit|wipe/.test(dice);
}

// ── «Hay» de una talla agotada ───────────────────────────────────────────────

const AFIRMA = /(?<![\p{L}])(?:disponibles?|tenemos|tengo|hay(?!\s+que)|en existencias?|en stock|contamos con|quedan pocas|available|in stock|we have)(?![\p{L}])/u;
const NIEGA =
  /(?<![\p{L}])(?:no|ni|agotad[oa]s?|se (?:nos )?acab\w*|acabad[oa]s?|sin (?:existencias?|stock|inventario)|ningun[oa]?|ya no|por llegar|cuando (?:llegue|lleguen|vuelva|vuelvan|haya)|proxim[oa]s?|reponer|repongamos|out of stock|sold out|not|none)(?![\p{L}])/u;
// «si hay», «si tenemos» (condicional, sin tilde): no afirma nada. «Sí, tenemos» lleva tilde o coma y sí afirma.
const CONDICIONAL = /(?<![\p{L}])si\s+(?:hay|tenemos|tengo|queda|quedan|est[aá])(?![\p{L}])/iu;

/** ¿El texto dice que hay (sin negarlo, sin condición y sin preguntar)? «Tenemos la M disponible» sí; «la M está agotada», «¿hay la M?» no. */
export function afirmaDisponible(texto: string): boolean {
  if (/[¿?]/.test(texto)) return false;
  const bajo = sinAcentos(texto);
  return AFIRMA.test(bajo) && !NIEGA.test(bajo) && !CONDICIONAL.test(texto.toLowerCase());
}
