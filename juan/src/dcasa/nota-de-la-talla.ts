/**
 * Lo que el código ya sabe de la talla ANTES de que el modelo conteste, dicho en una nota corta que viaja pegada al mensaje de la
 * clienta (examen de Caleb, ronda 3, 2027-01-02). Regla del dueño: no se ofrece una talla ni se dice que «es ideal» sin saber el peso,
 * y no se compara con otras marcas sin dato.
 *
 * Cuatro casos, cada uno leído en lo que ella escribió y en el catálogo del turno (nada de memoria):
 *   · dio un tope («no llega ni a 45 libras») y no el peso;
 *   · compara con la talla de otra marca («uso talla 7 de otra marca», «talla 3, que vendría siendo M»);
 *   · la talla de que habla (o la de su peso, del producto que pidió) está agotada hoy;
 *   · buscaba pañales de adulto y la tienda no los vende.
 */
import { cabeEnElRango, pesoLegible, rangoDePeso, rangoLegible, renglonDeLaTalla, tallasQueConvienen, type Peso } from "./peso";
import { productoBase, productosNombrados, productosPorUnaPalabra, tallasNombradas, type CatalogoDelTurno, type ProductoDelCatalogo, type TallaDelCatalogo } from "./tallas";
import { sinAcentos } from "./texto";

const LIBRAS_O_KILOS = String.raw`(?:lbs?\.?|libras?|lib\.?|kgs?\.?|kilos?|kilogramos?)`;
const TOPE = new RegExp(
  String.raw`(?:\bno (?:llega|pasa|alcanza|sube)(?: ni| todavia| aun)*(?: a| de| los| las)*|\bmenos de|\bpor debajo de|\bni a)(?: l[oa]s| un[oa]s)?\s*\d{1,3}(?:[.,]\d{1,2})?\s*${LIBRAS_O_KILOS}(?![\p{L}])`,
  "u",
);

/** «no llega ni a 45 libras», «menos de 30 lb»: el tope que dio la clienta en vez del peso (tal como lo escribió), o null. */
export function topeDePeso(texto: string): string | null {
  const m = TOPE.exec(sinAcentos(texto).replace(/\s+/g, " "));
  return m ? m[0].trim() : null;
}

// Una talla con número («talla 7», «etapa 4», «el 5») es de otra marca: aquí las tallas van con letras. Y las palabras de comparar.
const OTRA_MARCA = /(?<![\p{L}])(?:otra|otras|esa|esta|la otra) marcas?(?![\p{L}])|(?<![\p{L}])(?:talla|etapa|numero|size)\s*#?\s*\d(?![\d.,]|\s*(?:lbs?|libras?|kgs?|kilos?|cajas?|meses|a[nñ]os?))/u;
const COMPARA = /(?<![\p{L}])(?:parecid[oa]s?|igual(?:es)?|similar(?:es)?|equivale\p{L}*|vendria siendo|seria como|mas grandes?|mas peque\p{L}*|mas chic\p{L}*|mismo tama[nñ]o|misma talla|como la de|como el de|que talla seria|cual seria)(?![\p{L}])/u;

/** ¿La clienta compara con la talla de otra marca? (nombra otra marca o una talla con número, y pregunta o da la equivalencia). */
export function comparaConOtraMarca(texto: string, catalogo?: CatalogoDelTurno): boolean {
  const t = sinAcentos(texto).replace(/\s+/g, " ");
  if (!OTRA_MARCA.test(t)) return false;
  // Una tienda cuyas tallas sí van con número no entra aquí por el número solo.
  const conNumero = (catalogo?.productos ?? []).some((p) => p.tallas.some((x) => /^\s*#?\d/.test(x.opcion)));
  if (conNumero && !/(?<![\p{L}])(?:otra|otras|esa|esta|la otra) marcas?(?![\p{L}])/u.test(t)) return false;
  return COMPARA.test(t) || /(?<![\p{L}])(?:uso|usa|usamos|usaba|le pongo|le compro|compro|compraba)(?![\p{L}])/u.test(t);
}

const DE_ADULTO = /(?<![\p{L}])(?:para|de|son para|eran para|es para) (?:un |una |el |la |mi |los |las )?(?:adult[oa]s?|adulto mayor|abuel[oa]s?|anciano|anciana|persona mayor|se[nñ]or(?:a)? mayor)(?![\p{L}])/u;

/** ¿Buscaba pañales de adulto y el catálogo no trae ninguno? */
export function buscaParaAdulto(texto: string, catalogo?: CatalogoDelTurno): boolean {
  if (!DE_ADULTO.test(sinAcentos(texto).replace(/\s+/g, " "))) return false;
  return !(catalogo?.productos ?? []).some((p) => /adult/.test(sinAcentos(p.nombre)));
}

const nombreDe = (p: ProductoDelCatalogo, t: TallaDelCatalogo) => `la talla ${t.opcion} de ${p.nombre}`.replace(/[<>«»]/g, "");

/** «la talla XL de Pañales Nateen de Cierre (XL (26–55 lb): caja de 112, a $45.00)»: lo que sí hay para ese peso, a lo más dos. */
function loQueSiHay(peso: Peso, catalogo: CatalogoDelTurno, nombrados: readonly ProductoDelCatalogo[]): string {
  return tallasQueConvienen(peso, catalogo, nombrados)
    .primero.slice(0, 2)
    .map((s) => {
      const renglon = renglonDeLaTalla(s.talla);
      return `${s.producto.nombre.replace(/[<>«»]/g, "")}, talla ${renglon ?? `${s.talla.opcion} (${rangoLegible(s.rango)})`}`;
    })
    .join("; ");
}

/**
 * Los productos de que habla el texto. La gente casi nunca dice la marca («el Pants XXL», «pañales de cierre»): si no nombra ninguno
 * entero, vale una palabra suya (`productosPorUnaPalabra`: el producto y el combo que lo lleva).
 */
function productosDeQueHabla(texto: string, catalogo: CatalogoDelTurno, marca?: string): ProductoDelCatalogo[] {
  const nombrados = productosNombrados(texto, catalogo, marca);
  if (nombrados.length > 0) return nombrados;
  // Por una palabra salen el producto y el combo que lo lleva: el combo solo cuenta si ella dijo «combo».
  const porPalabra = productosPorUnaPalabra(texto, catalogo);
  return DICE_COMBO.test(sinAcentos(texto)) ? porPalabra : productoBase(porPalabra);
}

const DICE_COMBO = /(?<![\p{L}])combos?(?![\p{L}])/iu;

export interface DatosDeLaTalla {
  /** Lo que la clienta escribió en este turno. */
  loQueDijo: string;
  /** Los pesos que ha dado en la conversación (vacío = no se sabe). */
  pesos: readonly Peso[];
  catalogo: CatalogoDelTurno | undefined;
  marca?: string;
  /** Lo último que pidió nombrando un producto (`ultimoPedido`). */
  pedido?: string;
  /** Lo que la clienta escribió antes en la conversación, lo más nuevo primero: de ahí sale el producto si hoy no lo nombra. */
  antes?: readonly string[];
}

/** Las notas de talla que tocan en este turno (cada una, una orden corta con el dato del catálogo). Sin nada que decir, lista vacía. */
export function notasDeLaTalla(d: DatosDeLaTalla): string[] {
  const { loQueDijo, pesos, catalogo } = d;
  const salida: string[] = [];
  if (!loQueDijo.trim()) return salida;

  if (buscaParaAdulto(loQueDijo, catalogo)) {
    return [
      "La clienta buscaba pañales de adulto y aquí solo se venden para bebé. Acláraselo con amabilidad en una o dos líneas y no sigas la venta como si nada: no le preguntes el peso ni le ofrezcas tallas. No digas que se los puedes conseguir. Si necesita algo para un bebé, que con gusto le ayudas.",
    ];
  }

  const compara = comparaConOtraMarca(loQueDijo, catalogo);
  // De qué producto habla: el que nombra hoy; si no, el del mensaje más reciente en que nombró uno (con la talla que dijo ahí).
  const nombradosAhora = catalogo ? productosDeQueHabla(loQueDijo, catalogo, d.marca) : [];
  const deAntes = nombradosAhora.length > 0 || !catalogo ? undefined : [d.pedido, ...(d.antes ?? [])].find((x): x is string => !!x && productosDeQueHabla(x, catalogo, d.marca).length > 0);
  const nombrados = nombradosAhora.length > 0 ? nombradosAhora : catalogo && deAntes ? productosDeQueHabla(deAntes, catalogo, d.marca) : [];

  // La talla de que habla (hoy; si no, la que dijo al pedirlo; si no, la de su peso) en ese producto: ¿está agotada hoy?
  const agotadas: string[] = [];
  for (const p of nombrados) {
    const dichasHoy = tallasNombradas(loQueDijo, p);
    const dichas = dichasHoy.length > 0 ? dichasHoy : deAntes ? tallasNombradas(deAntes, p) : [];
    const deSuPeso = dichas.length > 0 ? [] : p.tallas.filter((t) => pesos.some((x) => { const r = rangoDePeso(t.presentacion); return !!r && cabeEnElRango(x, r); }));
    for (const t of dichas.length > 0 ? dichas : deSuPeso) if (t.disponibilidad === "agotado") agotadas.push(nombreDe(p, t));
  }
  // Sin producto a la vista, la talla que ella nombra («sería M, creo»): en qué productos está agotada hoy.
  if (nombrados.length === 0 && catalogo) {
    const todos = catalogo.productos.filter((p) => p.tallas.length > 0);
    for (const p of DICE_COMBO.test(sinAcentos(loQueDijo)) ? todos : productoBase(todos)) for (const t of tallasNombradas(loQueDijo, p)) if (t.disponibilidad === "agotado") agotadas.push(nombreDe(p, t));
  }
  if (agotadas.length > 0 && catalogo) {
    const hay = pesos.length > 0 ? loQueSiHay(pesos[0], catalogo, nombrados) : "";
    salida.push(
      `Hoy está agotada ${[...new Set(agotadas)].slice(0, 3).join(" y ")}: díselo claro; no la ofrezcas, no la cotices y no digas cuándo llega.` +
        (pesos.length > 0
          ? hay
            ? ` Para ${pesoLegible(pesos[0])} hoy sí hay: ${hay}. Ofrécele eso, con su rango de peso y su precio.`
            : ` Para ${pesoLegible(pesos[0])} hoy no hay otra talla: no le propongas una que no cubra su peso.`
          : " Todavía no sabes el peso del bebé: no le propongas otra talla; pregúntale cuánto pesa para decirle cuál sí hay para ese peso."),
    );
  }

  if (compara) {
    salida.push(
      "La clienta compara con la talla de otra marca. No tienes el dato de cómo tallan otras marcas: no digas que la de aquí es igual, parecida, equivalente, más grande ni más pequeña, ni que «es la siguiente». Dile que aquí la talla se escoge por el peso del bebé" +
        (pesos.length > 0 ? ` y, con ${pesoLegible(pesos[0])}, cuál le corresponde con su rango de peso.` : ", dile el rango de peso de la talla de que hablan (si sale en el catálogo) y pregúntale cuánto pesa para confirmarla."),
    );
  }

  const tope = pesos.length === 0 ? topeDePeso(loQueDijo) : null;
  if (tope) {
    salida.push(
      `La clienta no dio el peso: dio un tope («${tope}»). Con eso no se sabe si una talla es la suya: no digas que es «ideal», «perfecta» ni que «le queda bien». Dile el rango de peso de la talla de que hablan, tal como sale en el catálogo, y pregúntale cuánto pesa exactamente para confirmarla.`,
    );
  }
  return salida;
}
