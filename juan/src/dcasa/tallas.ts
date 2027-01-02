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

/**
 * El combo que trae esta talla (o este producto de una sola presentación) como su parte principal, con el precio de Odoo con ella
 * (`combo_sugerido`, 2026-12-19: «precios con un solo dueño»). El Worker lo dice junto al precio de la caja (`combo-sugerido.ts`).
 */
export interface ComboSugerido {
  nombre: string;
  codigo: string;
  precio: number | null;
  /** Tal cual Odoo («$85.00»; con «+ ITBMS» si el negocio lo cobra). */
  precioTexto: string;
}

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
  /** Su `precio_texto` tal cual la herramienta («$45.00», «$45.00 + ITBMS»): con eso se arma el dato correcto (`hechoDeLaTalla`). */
  precioTexto?: string | null;
  /** El combo de esta talla (ver `ComboSugerido`). */
  combo?: ComboSugerido | null;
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
  /** Lo que trae la caja de un producto de UNA sola presentación (las toallitas: «caja de 600 toallitas (6 paquetes de 100)»). */
  presentacion?: string | null;
  /** El combo de un producto de una sola presentación (con tallas, va en cada talla). */
  comboSugerido?: ComboSugerido | null;
  /** Hoy no hay: un producto de una sola presentación sin existencias, o uno que Odoo ya no da (archivado o sin publicar). */
  agotado?: boolean;
}

export interface CatalogoDelTurno {
  /** Lo que devolvieron buscar_productos y ver_producto en este turno, con o sin tallas (los sin tallas sirven para saber si se nombran dos). */
  productos: readonly ProductoDelCatalogo[];
  /** Los precios de los kits vistos (kits_vigentes o «kits» de ver_producto): valen con cualquier talla. */
  kits: readonly number[];
  /** Los totales que calculó Odoo en este turno (cotización, envío, pago): una de esas cifras no es «el precio de otra talla». */
  cuentas: readonly number[];
  /** De esos, los totales que ya llevan el envío (o que Odoo da para pagar): los únicos que se dicen como «el total» (chat 46, 2026-12-31). */
  totales?: readonly number[];
  /** Solo de este turno: las cotizaciones abiertas que Odoo dio para que la clienta escoja («S00041 (total $60.00)»). Alguna puede no llevar envío. */
  abiertas?: readonly { numero: string; total: number }[];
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
export function palabrasDistintivas(producto: ProductoDelCatalogo): string[] {
  const todas = [...new Set(palabras(producto.nombre).filter((p) => p.length >= 3 || /\d/.test(p)))];
  const propias = todas.filter((p) => !generica(p));
  return propias.length ? propias : todas;
}

/** Las palabras distintivas del producto que aparecen en el texto, o null si no lo nombra (hacen falta dos, o todas si tiene menos). */
function nombra(texto: string, producto: ProductoDelCatalogo, sinMarca: string): string[] | null {
  const codigo = normalizar(producto.codigo);
  if (codigo && ` ${sinMarca} `.includes(` ${codigo} `)) return ["#codigo", ...palabrasDistintivas(producto)];
  const del_texto = sinMarca.split(" ").filter(Boolean);
  const propias = palabrasDistintivas(producto);
  const dichas = propias.filter((p) => del_texto.some((t) => mismaPalabra(t, p)));
  return propias.length > 0 && dichas.length >= Math.min(2, propias.length) ? dichas : null;
}

/**
 * El producto (de los que devolvió la herramienta) que nombra el texto: `unico` si es uno solo, `ambiguo` si son dos o más (salvo que uno
 * quede contenido en otro: «water wipes Nateen» nombra las de Nateen, aunque «water wipes» también esté en las de otra marca). El nombre de
 * la empresa no cuenta («Baby Caleb» no nombra un producto que lleve «Baby»).
 */
export function productoNombrado(texto: string, catalogo: CatalogoDelTurno, marca?: string): { unico: ProductoDelCatalogo | null; ambiguo: boolean } {
  const distintos = productosNombrados(texto, catalogo, marca);
  if (distintos.length === 0) return { unico: null, ambiguo: false };
  if (distintos.length > 1) return { unico: null, ambiguo: true };
  return { unico: distintos[0], ambiguo: false };
}

interface Hallado {
  p: ProductoDelCatalogo;
  dichas: string[];
}

/**
 * Los productos que nombra el texto. Con todas las palabras de un producto dichas, no cuenta el que comparte esas mismas palabras pero
 * lleva otras que no se dijeron: «Nateen de cierre» son los pañales, no el «Combo Nateen Cierre + Wipes» (conversación 603, 2026-12-24).
 */
function hallar(texto: string, catalogo: CatalogoDelTurno, marca?: string): Hallado[] {
  let sinMarca = ` ${normalizar(texto)} `;
  const m = marca ? normalizar(marca) : "";
  if (m) sinMarca = sinMarca.split(` ${m} `).join(" ");
  sinMarca = sinMarca.trim();
  const hallados = catalogo.productos.flatMap((p) => {
    const dichas = nombra(texto, p, sinMarca);
    return dichas ? [{ p, dichas }] : [];
  });
  const entero = (h: Hallado) => h.dichas.length >= palabrasDistintivas(h.p).length;
  return hallados.filter((h) => entero(h) || !hallados.some((o) => o !== h && entero(o) && h.dichas.every((x) => o.dichas.includes(x))));
}

/** Todos los productos que el texto menciona, también los que van dentro de otro («Pants + Water Wipes»: los dos y su combo). */
export function productosMencionados(texto: string, catalogo: CatalogoDelTurno, marca?: string): ProductoDelCatalogo[] {
  return hallar(texto, catalogo, marca).map((h) => h.p);
}

/**
 * Los productos con tallas de los que el texto dice UNA palabra distintiva. La gente (y el modelo) casi nunca dice la marca: «el Pants
 * XXL», «pañales de cierre talla L». Sirve cuando `productosNombrados` no halla ninguno (pide dos palabras). Trae también los combos que
 * llevan esa palabra: el que llama decide (`productoBase` deja el que no lleva palabras de más).
 */
export function productosPorUnaPalabra(texto: string, catalogo: CatalogoDelTurno): ProductoDelCatalogo[] {
  const dichas = palabras(texto);
  return catalogo.productos.filter((p) => p.tallas.length > 0 && palabrasDistintivas(p).some((w) => dichas.some((d) => mismaPalabra(d, w))));
}

/** De varios candidatos, los «base»: los que no llevan todas las palabras de otro y algunas más (el combo lleva las de sus partes). */
export function productoBase(candidatos: readonly ProductoDelCatalogo[]): ProductoDelCatalogo[] {
  const deMas = (p: ProductoDelCatalogo, o: ProductoDelCatalogo) => {
    const [a, b] = [palabrasDistintivas(o), palabrasDistintivas(p)];
    return a.length < b.length && a.every((x) => b.some((y) => mismaPalabra(x, y)));
  };
  return candidatos.filter((p) => !candidatos.some((o) => o !== p && deMas(p, o)));
}

/** Todos los productos que nombra el texto (los de `productoNombrado`, sin decidir si es uno solo). */
export function productosNombrados(texto: string, catalogo: CatalogoDelTurno, marca?: string): ProductoDelCatalogo[] {
  const hallados = hallar(texto, catalogo, marca);
  const contenido = (a: string[], b: string[]) => a.length < b.length && a.every((x) => b.includes(x));
  const quedan = hallados.filter((h) => !hallados.some((o) => o !== h && contenido(h.dichas, o.dichas)));
  // El mismo producto dos veces (por su código y por su nombre) es uno.
  return [...new Map(quedan.map((h) => [`${h.p.codigo}|${h.p.nombre}`, h.p])).values()];
}

// ── La talla ─────────────────────────────────────────────────────────────────

/**
 * Los nombres de una misma talla (2026-12-17, conversaciones 396, 420 y 423): la gente y el modelo dicen «recién nacido», «la grande» o
 * «XG» de la que el catálogo llama RN, G o XL, y cada marca la nombra a su modo (Velvee: P, M y G; Nateen: RN, S, M, L, XL y XXL). Cada
 * grupo junta los nombres de una talla; la clave es solo para compararlas.
 *   · abreviaturas: de una letra, solo en MAYÚSCULA y sola (o con «talla» delante), como siempre; de dos o más, como palabra suelta.
 *   · palabras: «recién nacido» y «newborn» donde sea; las demás («grande», «mediana») solo con «talla» delante, porque «una caja
 *     grande» no es una talla.
 */
const GRUPOS_DE_TALLA: readonly { clave: string; abreviaturas: readonly string[]; palabras: readonly string[]; sueltas: readonly string[] }[] = [
  { clave: "RN", abreviaturas: ["rn"], palabras: [], sueltas: ["recien nacido", "recien nacida", "newborn"] },
  { clave: "S", abreviaturas: ["s", "p"], palabras: ["pequeña", "pequeño", "small", "chica"], sueltas: [] },
  { clave: "M", abreviaturas: ["m"], palabras: ["mediana", "mediano", "medium"], sueltas: [] },
  { clave: "L", abreviaturas: ["l", "g"], palabras: ["grande", "large"], sueltas: [] },
  { clave: "XL", abreviaturas: ["xl", "xg"], palabras: ["extra grande", "extragrande", "extra large"], sueltas: [] },
  { clave: "XXL", abreviaturas: ["xxl", "xxg", "2xl"], palabras: ["extra extra grande"], sueltas: [] },
];

/**
 * «L · 9–14 kg · 160 pañales» → «L». En Odoo la talla lleva su peso y lo que trae la caja en el mismo nombre (así la ve la clienta en la
 * web); para reconocerla en un mensaje cuenta solo lo de antes del «·». Sin «·», tal cual. Sin esto ninguna talla de Baby Caleb se
 * reconocía: ni el combo junto al precio, ni la talla de otro peso, ni la que no existe (conversaciones 568, 577 y 581, 2026-12-22).
 */
export function tallaDeLaOpcion(opcion: string): string {
  const primera = opcion.split(/\s*[·|]\s*/)[0]?.trim();
  return primera || opcion.trim();
}

/** Las claves de talla de una opción del catálogo: «XL» → XL, «G» → L, «P (S)» → S, «Talla XL» → XL; un color o un número, ninguna. */
export function clavesDeLaOpcion(opcion: string): string[] {
  const v = normalizar(tallaDeLaOpcion(opcion)).replace(/^tallas?\s+/, "");
  if (!v) return [];
  const claves = new Set<string>();
  for (const g of GRUPOS_DE_TALLA) {
    if ([...g.palabras, ...g.sueltas].some((p) => v === p)) claves.add(g.clave);
    // «P (S)», «G (L)»: cada pedazo por su lado, pero solo si TODOS son nombres de talla (así «Gris» o «Rosado, M» no cuentan).
    const pedazos = v.split(" ").filter(Boolean);
    if (pedazos.every((x) => GRUPOS_DE_TALLA.some((o) => o.abreviaturas.includes(x))) && pedazos.some((x) => g.abreviaturas.includes(x))) claves.add(g.clave);
  }
  return [...claves];
}

const LETRA_SOLA = (letra: string) => new RegExp(`(?<![\\p{L}\\p{N}])${escaparRegex(letra)}(?![\\p{L}\\p{N}]|\\.\\s?\\p{Lu}\\.)`, "u");

/**
 * ¿El texto nombra la talla de esa clave por alguno de sus nombres? Con las mismas cautelas que `nombraTalla`. `conApodos: false` no cuenta
 * «recién nacido» ni «newborn» (dichos de la edad del bebé, no de la talla: «para un recién nacido le recomiendo la S» no nombra la RN).
 */
function nombraClave(texto: string, bajo: string, clave: string, conApodos = true): boolean {
  const g = GRUPOS_DE_TALLA.find((x) => x.clave === clave);
  if (!g) return false;
  for (const a of g.abreviaturas) {
    if (new RegExp(`\\stallas?\\s+${escaparRegex(a)}\\s`).test(bajo)) return true;
    if (a.length === 1 ? LETRA_SOLA(a.toUpperCase()).test(texto.normalize("NFC")) : bajo.includes(` ${a} `)) return true;
  }
  for (const p of g.palabras) if (new RegExp(`\\stallas?\\s+${escaparRegex(p)}\\s`).test(bajo)) return true;
  return conApodos && g.sueltas.some((p) => bajo.includes(` ${p} `));
}

/**
 * Las claves de talla que nombra un texto (de la clienta o del asistente), por cualquiera de sus nombres: «la XG», «talla grande»,
 * «recién nacido», «S». Lo que no se reconoce sin dudas («la m», «una caja grande») no cuenta.
 */
export function clavesNombradas(texto: string, conApodos = true): string[] {
  const bajo = ` ${normalizar(texto)} `;
  return GRUPOS_DE_TALLA.filter((g) => nombraClave(texto, bajo, g.clave, conApodos)).map((g) => g.clave);
}

/**
 * ¿El texto nombra esa talla? «talla XL», «la XL», «XL»; de una letra (S, M, L, P, G) solo en MAYÚSCULA y sola (o con «talla» delante:
 * «talla m»), nunca dentro de una palabra, de «XL» ni de «P.M.»; de número (1, 2, 3) solo con «talla» delante, para no confundirla con
 * «caja de 112», «6x100» o «8–19 lbs».
 */
export function nombraTalla(texto: string, opcionCompleta: string, conApodos = true): boolean {
  const opcion = tallaDeLaOpcion(opcionCompleta);
  const v = normalizar(opcion).replace(/^tallas?\s+/, "");
  if (!v) return false;
  const bajo = ` ${normalizar(texto)} `;
  if (new RegExp(`\\stallas?\\s+${escaparRegex(v)}\\s`).test(bajo)) return true;
  if (/^\d/.test(v)) return false;
  // Por otro de sus nombres: «la G» de Velvee es la «L» de Nateen; «recién nacido» es la RN; la «XG», la XL (2026-12-17).
  if (clavesDeLaOpcion(opcion).some((c) => nombraClave(texto, bajo, c, conApodos))) return true;
  if (v.length === 1) {
    const letra = opcion.trim().replace(/^tallas?\s+/i, "").toUpperCase();
    return LETRA_SOLA(letra).test(texto.normalize("NFC"));
  }
  return bajo.includes(` ${v} `);
}

/** Las tallas del producto que nombra el texto. Un producto que se distingue por dos cosas («Rosado, M») no se revisa. */
export function tallasNombradas(texto: string, producto: ProductoDelCatalogo): TallaDelCatalogo[] {
  if (producto.tallas.some((t) => tallaDeLaOpcion(t.opcion).includes(","))) return [];
  return producto.tallas.filter((t) => nombraTalla(texto, t.opcion));
}

// ── Oraciones, renglones de una lista y tramos ──────────────────────────────

const VINETA = /^\s*(?:[-•*·▪◦–—►✓✔]|\p{Extended_Pictographic}|\d{1,2}[.)]\s)/u;
const SOLO_VINETA = /^\s*(?:[-•*·▪◦–—►✓✔]|\d{1,2}[.)])\s*$/u;

/** Un renglón de una lista que cuelga del producto de arriba: «- XL: $45», «• Talla S: caja de 160», «XL: $45». */
function deLista(oracion: string, producto: ProductoDelCatalogo): boolean {
  if (VINETA.test(oracion)) return true;
  const primera = palabras(oracion)[0] ?? "";
  return primera === "talla" || primera === "tallas" || producto.tallas.some((t) => normalizar(tallaDeLaOpcion(t.opcion)).replace(/^tallas?\s+/, "") === primera);
}

/** «otra marca», «otro modelo», «otra opción»: la oración ya no habla del producto de antes. */
const OTRO_PRODUCTO = /(?<![\p{L}])otr[oa]s?\s+(?:marcas?|modelos?|productos?|opcion(?:es)?|referencias?|tipos?|pañal(?:es)?|panal(?:es)?|toallitas?)(?![\p{L}])/u;

/** «otra marca», «otro modelo»…: la oración ya no habla de un producto del catálogo de la conversación. */
export const hablaDeOtroProducto = (oracion: string): boolean => OTRO_PRODUCTO.test(sinAcentos(oracion));

// «La caja sola de RN es $50.00», «por separado», «comparado con lo que cotizó»: la oración compara con lo que se vende suelto, así que
// no habla del combo que se nombró antes (examen de Caleb, caso combo-de-85-contra-cotizacion-suelta, 2027-01-02).
const LO_SUELTO = /(?<![\p{L}])(?:cajas? solas?|por separado|suelt[oa]s?|sin el combo|lo que (?:ya )?(?:le )?(?:cotiz\p{L}*|habia\p{L}* cotizado)|comparad[oa] con|en lugar de comprar)(?![\p{L}])/u;
/** ¿La oración habla de lo que se vende suelto, en contraste con el combo nombrado antes? (no hereda ese producto) */
export const hablaDeLoSuelto = (oracion: string): boolean => LO_SUELTO.test(sinAcentos(oracion));

/**
 * Por cada oración de `oraciones(texto)` (en el mismo orden: la guardia quita las que fallan), los tramos que nombran un producto con
 * tallas y alguna de sus tallas. Una oración con «;» se mira por partes («RN, S y M a $50; XL y XXL a $45»).
 *
 * Una oración que no nombra producto habla del último que se nombró en el mensaje («Los Nateen de cierre vienen en S, M y XL. La talla S
 * está a…»); si el mensaje no nombró ninguno y en el turno hay UN solo producto con tallas, de ese («La talla S está a…», contestando
 * «¿y la S?»). Dos productos en una oración, o «otra marca», «otro modelo»…, cortan esa herencia. Lo heredado solo revisa precio y caja;
 * el «hay» de una talla agotada, solo si se nombra el producto o en un renglón de la lista que cuelga de él (`heredado: false`).
 * `pedido`: lo que pidió la clienta; si la respuesta no nombra producto, habla de ese (conversación 603, 2026-12-24).
 */
export function tramosPorOracion(texto: string, catalogo: CatalogoDelTurno, marca?: string, pedido?: string): Tramo[][] {
  const conTallas = catalogo.productos.filter((p) => p.tallas.length > 0);
  const delPedido = pedido ? productoNombrado(pedido, catalogo, marca).unico : null;
  let anterior: ProductoDelCatalogo | null = conTallas.length === 1 ? conTallas[0] : delPedido?.tallas.length ? delPedido : null;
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
      // Una oración que compara con lo suelto no hereda el combo de antes (lo demás del mensaje sí sigue hablando de él).
      producto = hablaDeLoSuelto(o) ? null : anterior;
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

/** De los últimos mensajes de la clienta (el más nuevo primero), el más reciente que nombra un producto del catálogo. */
export function ultimoPedido(textos: readonly string[], catalogo: CatalogoDelTurno, marca?: string): string | undefined {
  return textos.find((t) => productosNombrados(t, catalogo, marca).length > 0);
}

/**
 * De qué productos habla cada oración de `oraciones(texto)`: los que nombra; si no nombra ninguno, los últimos que se nombraron en el
 * mensaje; si tampoco, los que pidió la clienta. Vacío: no se sabe (o habla de «otra marca»). Así un precio solo vale si es de ellos.
 */
export function productosPorOracion(texto: string, catalogo: CatalogoDelTurno, marca?: string, pedido?: string): ProductoDelCatalogo[][] {
  let ultimos = pedido ? productosNombrados(pedido, catalogo, marca) : [];
  return oraciones(texto).map((o) => {
    const nombrados = productosNombrados(o, catalogo, marca);
    if (nombrados.length > 0) ultimos = nombrados;
    else if (hablaDeOtroProducto(o)) ultimos = [];
    else if (hablaDeLoSuelto(o)) return [];
    return ultimos;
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
    String.raw`(?<![\d$.,/])(${NUM})\s*(pañal(?:it)?(?:es|os)?|panal(?:es)?|diapers?|toallitas?|wipes|unidades|unidad|uds?\.?|units?|piezas?|pieces?)(?![\p{L}])`,
    String.raw`(?<![\p{L}])(?:caja|paquete|bolsa|empaque|pack|box)s?\s+(?:de|con|of)\s+(${NUM})(?!\d|[.,]\d|\s*(?:[x×*%]|lbs?|libras?|kg|kilos?|mes|meses|años?|dias?|semanas?)(?![\p{L}]))`,
    // «trae 20 por paquete», «20 en cada bolsa» (conversación 420, 2026-12-17): lo que trae un paquete, dicho al revés.
    String.raw`(?<![\d$.,/])(${NUM})\s+(?:por|en\s+cada|x|per)\s+(?:caja|paquete|bolsa|empaque|pack|box)(?![\p{L}])`,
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
    const valor = numeroDe(m[1] ?? m[3] ?? m[4]);
    if (!Number.isFinite(valor)) continue;
    const unidad = (m[2] ?? "").toLowerCase();
    const de = m[3] ? "caja" : m[4] ? "unidad" : /^(?:pañ|pan|diaper)/.test(unidad) ? "pañal" : /^(?:toall|wipe)/.test(unidad) ? "toallita" : "unidad";
    salida.push({ valor, texto: m[0].trim(), de });
  }
  return salida;
}

/**
 * Las cifras que valen para esa presentación: todas las que trae su texto (160, 8 y 20 en «caja de 160 (8 paquetes de 20)») y, para
 * varias cajas, los múltiplos de lo que trae UNA caja (la cantidad más grande del texto: 2 cajas = 320 pañales). Nunca los múltiplos de un
 * paquete: 60 = 3 × 20 no es lo que trae la caja.
 */
export function cifrasDeLaPresentacion(presentacion: string, conMultiplos = true): number[] {
  // Las libras y los kilos del rango de peso («26–55 lbs / 12–25 kg») no son lo que trae la caja: «25 pañales» no vale por ese 25.
  const sinPesos = sinAcentos(presentacion).replace(PESO_EN_LA_FICHA, " ");
  // «1,040» con su separador de miles es 1040 (antes quedaba en 1.04).
  const todas = [...sinPesos.matchAll(new RegExp(String.raw`${NUM}(?:[.,]\d+)?`, "g"))].map((m) => (/^\d{1,3}(?:[.,]\d{3})+$/.test(m[0]) ? numeroDe(m[0]) : Number(m[0].replace(",", "."))));
  const porCaja = Math.max(0, ...cantidadesDeUnidades(presentacion).map((c) => c.valor));
  const multiplos = conMultiplos && porCaja > 0 ? Array.from({ length: 9 }, (_, i) => porCaja * (i + 2)) : [];
  return [...new Set([...todas, ...multiplos])];
}

/** Un peso o un rango de peso de la ficha: «4–11 lbs», «(7.5 - 13 lb)», «+55 lbs», «+ de 15 kg», «hasta ~25 lbs», «12 kg - 17kg». */
const PESO_EN_LA_FICHA =
  /(?:\+\s*(?:de\s+)?|mas\s+de\s+|hasta\s+~?\s*|~\s*)?\d+(?:[.,]\d+)?\s*(?:(?:lbs?|libras?|kg|kilos?)\.?\s*)?(?:(?:–|—|-|a|al)\s*~?\s*\d+(?:[.,]\d+)?\s*)?(?:lbs?|libras?|kg|kilos?)(?![\p{L}])/gu;

/**
 * Lo que trae la caja dicho corto, de la ficha: «Pañal Nateen Talla XL de cierre — caja de 112 (26–55 lbs / 12–25 kg)» → «caja de 112»;
 * «Pañal Velvee Talla P (S): (7.5 - 13 lb) (3.5 - 6 kg) 150 pañales» → «150 pañales». Sin una cantidad reconocible, null.
 */
export function cajaDeLaPresentacion(presentacion: string | null | undefined): string | null {
  if (!presentacion) return null;
  const c = cantidadesDeUnidades(presentacion)[0];
  if (!c) return null;
  // El texto tal cual la ficha (con sus tildes), en la misma posición.
  const i = sinAcentos(presentacion).indexOf(c.texto);
  return i >= 0 ? presentacion.slice(i, i + c.texto.length) : c.texto;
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

/** «se agotó», «agotadas», «no la tenemos», «cuando llegue»…: el texto dice que NO hay (o que se acabó). */
const AGOTO = /(?<![\p{L}])agot\p{L}*/u;
export function diceQueNoHay(texto: string): boolean {
  const bajo = sinAcentos(texto);
  return NIEGA.test(bajo) || AGOTO.test(bajo);
}

/** ¿El texto dice que hay (sin negarlo, sin condición y sin preguntar)? «Tenemos la M disponible» sí; «la M está agotada», «¿hay la M?» no. */
export function afirmaDisponible(texto: string): boolean {
  if (/[¿?]/.test(texto)) return false;
  const bajo = sinAcentos(texto);
  return AFIRMA.test(bajo) && !NIEGA.test(bajo) && !CONDICIONAL.test(texto.toLowerCase());
}
