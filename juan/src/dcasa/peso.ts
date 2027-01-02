// El peso del bebé: la ÚNICA forma de escoger la talla de un pañal (decisión del dueño, docs/BABY_CALEB.md: «tallas solo por peso»).
//
// Casos reales (2026-12-17, sin datos de las clientas): en la conversación 402 la clienta dijo «tiene 3 meses» y el asistente le
// recomendó la talla S «para esa edad»; en otras, «16 libras» se leyó como kilos, y un seguimiento ofreció la RN para 8 lb cuando en la
// conversación ya se había dicho la S. Con esto:
//   · se reconoce el peso que da la clienta (número + lb/libras/lbs/kg/kilos, o un número solo cuando contesta a «¿cuánto pesa?»; un
//     número solo son LIBRAS, salvo que diga kilos; «3 cajas» no es un peso) y se convierte;
//   · con el catálogo que ya se consultó en la conversación (motor/catalogo.ts), se calcula qué tallas le sirven por su rango de peso,
//     tal cual la ficha («caja de 144 (8–19 lbs / 4–9 kg)»), y va al turno como una nota corta;
//   · la edad sin peso («3 meses», «1 año») va como nota: preguntar el peso, nunca la talla por la edad.
//
// Aquí no se inventa ningún rango: sale solo de la presentación que devolvió Odoo. Sin rango en la ficha, esa talla no se calcula.

import { familiaDeInteres, familiaPrincipal } from "./familia";
import { cajaDeLaPresentacion, tallaDeLaOpcion, type CatalogoDelTurno, type ProductoDelCatalogo, type TallaDelCatalogo } from "./tallas";
import { sinAcentos } from "./texto";

export const KG_POR_LB = 0.45359237;

export interface Peso {
  lb: number;
  kg: number;
  /** En qué lo dijo la clienta (un número solo cuenta como libras). */
  unidad: "lb" | "kg";
}

/** Un rango de peso en libras (`max` infinito = «más de…»; `min` 0 = «hasta…»). */
export interface RangoDePeso {
  min: number;
  max: number;
  /**
   * El mismo rango en kilos, tal cual la ficha si los trae («4–9 kg»; si solo trae libras, convertido). Con él, un peso dicho en kilos se
   * compara en kilos (2026-12-19, auditoría: «9 kg» son 19.84 lb y se quedaba sin la M de cierre, «8–19 lbs / 4–9 kg»).
   */
  kg?: { min: number; max: number };
}

const redondear = (n: number, decimales = 1) => Math.round(n * 10 ** decimales) / 10 ** decimales;
const numeroDe = (t: string) => Number(t.replace(",", "."));

/** «16 lb (7.3 kg)» o, si lo dijo en kilos, «7 kg (15.4 lb)». */
export function pesoLegible(p: Peso): string {
  // La otra unidad se calcula de la que dijo la clienta (sin redondear dos veces: 76.6 lb son 34.7 kg, no 34.8).
  const lb = `${redondear(p.unidad === "kg" ? p.kg / KG_POR_LB : p.lb)} lb`;
  const kg = `${redondear(p.unidad === "kg" ? p.kg : p.lb * KG_POR_LB)} kg`;
  return p.unidad === "kg" ? `${kg} (${lb})` : `${lb} (${kg})`;
}

const conLibras = (lb: number): Peso => ({ lb, kg: redondear(lb * KG_POR_LB, 2), unidad: "lb" });
const conKilos = (kg: number): Peso => ({ lb: redondear(kg / KG_POR_LB, 2), kg, unidad: "kg" });
/** Un peso suelto en libras (lo de antes) o el peso con su unidad. */
export const comoPeso = (p: number | Peso): Peso => (typeof p === "number" ? conLibras(p) : p);

// Pesos posibles de un bebé que todavía usa pañal: fuera de eso no es un peso (es una cantidad, un precio, un año…).
const LB_MIN = 3;
const LB_MAX = 90;

const NUM = String.raw`(\d{1,3}(?:[.,]\d{1,2})?)`;
const MEDIA = String.raw`(?:\s*y\s+medi[oa]|\s*½|\s+1\/2)`;
const LIBRAS = String.raw`(?:lbs?\.?|libras?|lib\.?)`;
// «6kh» es «6kg» mal tecleado (la h está junto a la g; conversación 581, 2026-12-22).
const KILOS = String.raw`(?:kgs?\.?|kh|kilos?|kilogramos?)`;
// «16 libras», «7 libras y media», «7 y media libras», «16lb», «7,5 kg».
const PESO_CON_UNIDAD = new RegExp(String.raw`(?<![\d.,$])${NUM}(${MEDIA})?\s*(${LIBRAS}|${KILOS})(?![\p{L}])(${MEDIA})?`, "gu");
// Gemelos con la unidad una sola vez: «8 y 10 libras», «7,5 o 9 kg». El primero lleva la unidad del segundo.
const PAR_CON_UNIDAD = new RegExp(String.raw`(?<![\d.,$])${NUM}\s*(?:y|e|o|,)\s*\d{1,3}(?:[.,]\d{1,2})?${MEDIA}?\s*(${LIBRAS}|${KILOS})(?![\p{L}])`, "gu");
// Lo que va después de un número que NO es un peso: cajas, meses, dinero, pañales…
const NO_ES_PESO =
  /^\s*(?:y\s+medi[oa]\s+)?(?:cajas?|paquetes?|bolsas?|packs?|unidades|panales?|pañales?|toallitas?|meses|mes|anos?|años?|semanas?|dias?|horas?|\$|dolares|balboas|onzas?|oz|cm|centimetros?|pulgadas?|%|de\s+(?:la|las|los|el)\b|x\b)/;
// Un número solo como respuesta a «¿cuánto pesa?»: «16», «como 16», «pesa 16 y medio», «16 aprox».
const SOLO_EL_NUMERO = new RegExp(
  String.raw`^(?:(?:pesa(?:ndo)?|peso|tiene|esta(?:\s+en)?|como|unas?|unos|aprox\w*|mas\s+o\s+menos|casi|ya|ahorita|ahora|en|de|el|la|mi|bebe|ella)\s+)*${NUM}(${MEDIA})?(?:\s+(?:aprox\w*|mas\s+o\s+menos))?\s*[.!]*$`,
  "u",
);
// «pesa 16», «está pesando 16 y medio» dentro de una frase más larga.
const PESA_NUMERO = new RegExp(String.raw`\bpesa(?:ba|ndo)?\s+(?:como\s+|unas?\s+|unos\s+|casi\s+|mas\s+o\s+menos\s+|aprox\w*\s+)?${NUM}(${MEDIA})?`, "gu");

// «No llega ni a 45 libras», «menos de 30 lb», «no pasa de 20»: es un tope, no lo que pesa. Leído como su peso, la guardia le cambiaba la
// talla (examen de Caleb, caso no-llega-ni-a-45-libras, 2027-01-01).
const ES_UN_TOPE = /(?:\bno (?:llega|pasa|alcanza|sube)(?: ni| todavia| aun)*(?: a| de| los| las)*|\bmenos de|\bpor debajo de|\bni a)(?: l[oa]s| un[oa]s)?\s*$/;

// «Uso otra marca talla 7, que es para más de 39.5 lb»: ese peso describe la talla de la otra marca (con número: aquí van con letra), no
// al bebé. Leído como su peso, el código le cambiaba las 41 lb que ya había dicho (examen de Caleb, caso otra-marca-talla-7, 2027-01-02).
const ES_DE_OTRA_TALLA = /\b(?:talla|etapa|size|numero)\s*#?\s*\d{1,2}\b[^.;:\n]{0,30}\bpara(?: bebes?| ninos?)?(?: de)?(?: mas de| hasta| desde| entre)?(?: l[oa]s| un[oa]s)?\s*$/i;

function pesoValido(p: Peso): boolean {
  return p.lb >= LB_MIN && p.lb <= LB_MAX;
}

/**
 * Los pesos que dice el texto de la clienta. `contestaAlPeso`: el último mensaje del asistente preguntó el peso, así que un número solo
 * («16») es la respuesta, en libras. Sin unidad y sin esa pregunta, solo «pesa 16». Un número solo nunca son kilos (decisión del dueño:
 * aquí se pesa en libras). Hasta tres pesos distintos (gemelos), en el orden en que los dijo.
 */
export function pesosDelTexto(texto: string, contestaAlPeso = false): Peso[] {
  const t = sinAcentos(texto).replace(/\s+/g, " ").trim();
  const salida: Peso[] = [];
  const agregar = (p: Peso) => {
    if (pesoValido(p) && !salida.some((x) => Math.abs(x.lb - p.lb) < 0.05)) salida.push(p);
  };
  for (const m of t.matchAll(PAR_CON_UNIDAD)) agregar(/^(?:kg|kh|kilo)/.test(m[2]) ? conKilos(numeroDe(m[1])) : conLibras(numeroDe(m[1])));
  for (const m of t.matchAll(PESO_CON_UNIDAD)) {
    if (ES_UN_TOPE.test(t.slice(0, m.index!)) || ES_DE_OTRA_TALLA.test(t.slice(0, m.index!))) continue;
    const base = numeroDe(m[1]) + (m[2] || m[4] ? 0.5 : 0);
    agregar(/^(?:kg|kh|kilo)/.test(m[3]) ? conKilos(base) : conLibras(base));
  }
  if (salida.length === 0) {
    for (const m of t.matchAll(PESA_NUMERO)) {
      if (NO_ES_PESO.test(t.slice(m.index! + m[0].length))) continue;
      agregar(conLibras(numeroDe(m[1]) + (m[2] ? 0.5 : 0)));
    }
  }
  if (salida.length === 0 && contestaAlPeso) {
    const m = SOLO_EL_NUMERO.exec(t);
    if (m) agregar(conLibras(numeroDe(m[1]) + (m[2] ? 0.5 : 0)));
  }
  return salida.slice(0, 3);
}

// «Eso es en kilos», «son libras», «en kg»: aclara la unidad de un número que dijo antes.
const ACLARA_LA_UNIDAD = new RegExp(String.raw`(?:^|\s)(?:es|son|era|eran|en|digo|decir)\s+(${LIBRAS}|${KILOS})(?![\p{L}])`, "u");

/**
 * La clienta dio un número solo («6.92») y en otro mensaje aclaró la unidad («pero eso es en kilos»): ese es el peso. Sin esto la guardia
 * creía que no había peso y pegaba «¿cuánto pesa su bebé?» justo después de que lo dijo (examen de Caleb, caso peso-en-kilos, 2027-01-01).
 * Una pregunta («¿cuánto sería en libras?») no aclara nada.
 */
export function pesoAclarado(numeroDeAntes: string, aclaracion: string): Peso[] {
  const a = sinAcentos(aclaracion).toLowerCase().replace(/\s+/g, " ").trim();
  if (/\?|\bcuanto|\bno se\b/.test(a)) return [];
  const unidad = ACLARA_LA_UNIDAD.exec(a);
  const m = SOLO_EL_NUMERO.exec(sinAcentos(numeroDeAntes).toLowerCase().replace(/\s+/g, " ").trim());
  if (!unidad || !m) return [];
  const base = numeroDe(m[1]) + (m[2] ? 0.5 : 0);
  const peso = /^(?:kg|kh|kilo)/.test(unidad[1]) ? conKilos(base) : conLibras(base);
  return pesoValido(peso) ? [peso] : [];
}

/** ¿El mensaje del asistente le preguntó el peso del bebé? Entonces un número solo en la respuesta es el peso. */
export function preguntaElPeso(textoDelAsistente: string): boolean {
  const t = sinAcentos(textoDelAsistente);
  return /\bcuanto pesa\b|\bque peso\b|\bpeso (?:de su|del|de la) beb|\bpeso tiene\b|\bsu peso\b|\bel peso\b|\bhow much does .{0,20}weigh/.test(t);
}

const NUM_PALABRA = "(?:un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|\\d{1,2})";
const EDAD = new RegExp(String.raw`(?<![\p{L}\d])(${NUM_PALABRA}(?:\s+y\s+medio)?\s+(?:mes|meses|año|años|semana|semanas|dias))(?![\p{L}])|(?<![\p{L}])(mes\s+y\s+medio)(?![\p{L}])`, "u");

/** La edad del bebé que dice el texto («3 meses», «un año», «mes y medio»), o null. */
export function edadDelTexto(texto: string): string | null {
  const m = EDAD.exec(sinAcentos(texto).replace(/\s+/g, " "));
  return m ? (m[1] ?? m[2]).trim() : null;
}

const R_LIBRAS = String.raw`(?:lbs?|libras?)`;
const R_KILOS = String.raw`(?:kgs?|kilos?)`;
const R_NUM = String.raw`(\d+(?:[.,]\d+)?)`;
const rangoCon = (u: string) => new RegExp(String.raw`${R_NUM}\s*(?:${u}\.?)?\s*(?:–|—|-|a|al)\s*~?\s*${R_NUM}\s*${u}(?![\p{L}])`, "u");
const masDeCon = (u: string) => new RegExp(String.raw`(?:\+\s*(?:de\s+)?|mas\s+de\s+)${R_NUM}\s*${u}(?![\p{L}])`, "u");
const hastaCon = (u: string) => new RegExp(String.raw`hasta\s*~?\s*${R_NUM}\s*${u}(?![\p{L}])`, "u");

function rangoEn(t: string, u: string, factor: number): RangoDePeso | null {
  const r = rangoCon(u).exec(t);
  if (r) {
    const a = numeroDe(r[1]) * factor;
    const b = numeroDe(r[2]) * factor;
    if (a < b) return { min: redondear(a, 2), max: redondear(b, 2) };
  }
  const mas = masDeCon(u).exec(t);
  if (mas) return { min: redondear(numeroDe(mas[1]) * factor, 2), max: Number.POSITIVE_INFINITY };
  const hasta = hastaCon(u).exec(t);
  if (hasta) return { min: 0, max: redondear(numeroDe(hasta[1]) * factor, 2) };
  return null;
}

/**
 * El rango de peso (en libras) que trae la presentación de una talla, tal cual la ficha: «(8–19 lbs / 4–9 kg)», «15 a 39 lb», «+55 lbs»,
 * «más de 33 lb», «hasta ~25 lbs». Primero las libras; si la ficha solo trae kilos, se convierten. En `kg`, los kilos de la ficha (o las
 * libras convertidas). Sin rango, null.
 */
export function rangoDePeso(presentacion: string | null | undefined): RangoDePeso | null {
  if (!presentacion) return null;
  const t = sinAcentos(presentacion);
  const enKilos = rangoEn(t, R_KILOS, 1);
  const lb = rangoEn(t, R_LIBRAS, 1) ?? rangoEn(t, R_KILOS, 1 / KG_POR_LB);
  if (!lb) return null;
  const kg = enKilos ?? { min: redondear(lb.min * KG_POR_LB, 2), max: Number.isFinite(lb.max) ? redondear(lb.max * KG_POR_LB, 2) : lb.max };
  return { min: lb.min, max: lb.max, kg: { min: kg.min, max: kg.max } };
}

function tramoLegible(min: number, max: number, unidad: string): string {
  if (!Number.isFinite(max)) return `más de ${redondear(min)} ${unidad}`;
  if (min <= 0) return `hasta ${redondear(max)} ${unidad}`;
  return `${redondear(min)}–${redondear(max)} ${unidad}`;
}

/** «8–19 lb / 4–9 kg», «más de 55 lb / más de 25 kg», «hasta 25 lb / hasta 11.3 kg» (sin kilos, solo las libras). */
export function rangoLegible(r: RangoDePeso): string {
  const lb = tramoLegible(r.min, r.max, "lb");
  return r.kg ? `${lb} / ${tramoLegible(r.kg.min, r.kg.max, "kg")}` : lb;
}

const TOLERANCIA_LB = 0.05;
const TOLERANCIA_KG = 0.05;

/**
 * Dónde queda el peso respecto al rango, en la unidad en que lo dijo la clienta (2026-12-19): en kilos contra los kilos de la ficha, en
 * libras contra sus libras. Un número suelto son libras.
 */
export function ladoDelRango(peso: number | Peso, r: RangoDePeso): "debajo" | "dentro" | "encima" {
  const p = comoPeso(peso);
  const [valor, min, max, tol] = p.unidad === "kg" && r.kg ? [p.kg, r.kg.min, r.kg.max, TOLERANCIA_KG] : [p.lb, r.min, r.max, TOLERANCIA_LB];
  if (valor < min - tol) return "debajo";
  if (valor > max + tol) return "encima";
  return "dentro";
}

export const cabeEnElRango = (peso: number | Peso, r: RangoDePeso) => ladoDelRango(peso, r) === "dentro";

export interface TallaParaElPeso {
  producto: ProductoDelCatalogo;
  talla: TallaDelCatalogo;
  rango: RangoDePeso;
}

/** Las tallas (de productos con tallas y con rango de peso en su ficha) en las que cabe ese peso (en la unidad en que lo dijo). */
export function tallasParaElPeso(peso: number | Peso, catalogo: CatalogoDelTurno | undefined): TallaParaElPeso[] {
  const salida: TallaParaElPeso[] = [];
  for (const producto of catalogo?.productos ?? []) {
    for (const talla of producto.tallas) {
      const rango = rangoDePeso(talla.presentacion);
      if (rango && cabeEnElRango(peso, rango) && talla.disponibilidad !== "agotado") salida.push({ producto, talla, rango });
    }
  }
  return salida;
}

/**
 * Las tallas para ese peso en el orden en que se ofrecen: primero las de la marca que pidió la clienta (o, si no pidió ninguna, la principal
 * de la tienda: `familiaDeInteres`); las de otra marca, aparte. Si de la primera no hay ninguna que le sirva, van las otras.
 */
export function tallasQueConvienen(peso: number | Peso, catalogo: CatalogoDelTurno | undefined, nombrados: readonly ProductoDelCatalogo[] = []): { primero: TallaParaElPeso[]; otras: TallaParaElPeso[] } {
  const sirven = tallasParaElPeso(peso, catalogo);
  const familia = catalogo ? familiaDeInteres(nombrados, catalogo) : null;
  const suyas = familia ? sirven.filter((s) => familia.includes(s.producto)) : sirven;
  // El producto que pidió, antes que los demás de su marca.
  const orden = [...suyas].sort((a, b) => Number(nombrados.includes(b.producto)) - Number(nombrados.includes(a.producto)));
  return suyas.length > 0 ? { primero: orden, otras: sirven.filter((s) => !suyas.includes(s)) } : { primero: sirven, otras: [] };
}

/** Las tallas agotadas en las que cabe ese peso (para decir que se agotó, nunca para ofrecerla). */
export function agotadasParaElPeso(peso: number | Peso, catalogo: CatalogoDelTurno | undefined): TallaParaElPeso[] {
  const salida: TallaParaElPeso[] = [];
  for (const producto of catalogo?.productos ?? []) {
    for (const talla of producto.tallas) {
      const rango = rangoDePeso(talla.presentacion);
      if (rango && cabeEnElRango(peso, rango) && talla.disponibilidad === "agotado") salida.push({ producto, talla, rango });
    }
  }
  return salida;
}

/** ¿El catálogo trae algún rango de peso? Sin eso no se puede calcular nada (y no se adivina). */
export function hayRangosDePeso(catalogo: CatalogoDelTurno | undefined): boolean {
  return !!catalogo?.productos.some((p) => p.tallas.some((t) => rangoDePeso(t.presentacion) !== null));
}

const MAX_TALLAS_EN_LA_NOTA = 6;

/**
 * La nota del turno con el peso (va al bloque dinámico, corta): el peso en las dos unidades y, con el catálogo que ya se consultó en la
 * conversación, qué tallas le sirven por el rango de su ficha. Sin catálogo, solo el peso y cómo escoger.
 */
export function notaDelPeso(pesos: readonly Peso[], catalogo: CatalogoDelTurno | undefined, nombrados: readonly ProductoDelCatalogo[] = []): string {
  if (pesos.length === 0) return "";
  const enPalabras = (l: readonly TallaParaElPeso[]) => l.map((s) => `${s.producto.nombre} talla ${s.talla.opcion} (${rangoLegible(s.rango)})`).join("; ");
  const partes = pesos.map((p) => {
    // Primero la marca que pidió (o la principal de la tienda); otra marca va aparte: antes iban juntas y el modelo ofrecía cualquiera.
    const { primero, otras } = tallasQueConvienen(p, catalogo, nombrados);
    const lista = enPalabras(primero.slice(0, MAX_TALLAS_EN_LA_NOTA));
    const deOtra = enPalabras(otras.slice(0, MAX_TALLAS_EN_LA_NOTA));
    // La que cubre su peso pero está agotada hoy (2026-12-17): se le dice que se agotó, nunca se le ofrece.
    const agotadas = agotadasParaElPeso(p, catalogo)
      .slice(0, MAX_TALLAS_EN_LA_NOTA)
      .map((s) => `${s.producto.nombre} talla ${s.talla.opcion} (${rangoLegible(s.rango)})`)
      .join("; ");
    return (
      `Peso del bebé que dio la clienta: ${pesoLegible(p)} (ya lo tienes: no se lo vuelvas a preguntar).` +
      (lista ? ` Por el rango de peso de la ficha, le sirven SOLO: ${lista}; ninguna otra talla.` : "") +
      (deOtra ? ` De otra marca también cubre ese peso: ${deOtra}; no la ofrezcas por tu cuenta: solo si la clienta la pide por su nombre o en el caso que diga el conocimiento de la tienda.` : "") +
      (agotadas ? ` Para ese peso, AGOTADAS hoy: ${agotadas}: no las ofrezcas; si la clienta pregunta por una, dile que se agotó.` : "") +
      (!lista && agotadas ? " Ninguna talla que haya hoy cubre ese peso: dile que se agotó; cuándo llega se lo confirma el equipo." : "")
    );
  });
  const como = hayRangosDePeso(catalogo)
    ? "Recomienda la talla SOLO por ese peso (la que lo cubre en su presentacion); nunca por la edad, y nunca otra talla como segunda opción."
    : "Para recomendar la talla, consulta el producto y escoge la que cubra ese peso en su presentacion; nunca por la edad.";
  // Conversación 429 (2026-12-17): la clienta pidió la XG y el asistente se la ofreció junto a la de su peso.
  const pidio =
    " Si la clienta pidió otra talla, dile una vez, con cariño, que por su peso le quedaría pequeña o grande y cuál le sirve; si la quiere igual, se respeta.";
  return `${partes.join(" ")} ${como}${pidio}`;
}

/** La nota del turno cuando la clienta dio la edad y en la conversación no hay peso. */
export function notaDeLaEdad(edad: string): string {
  return (
    `La clienta dijo la edad del bebé («${edad.replace(/[«»<>]/g, "")}»), no el peso. La talla se escoge SOLO por el peso: no recomiendes ` +
    "ninguna talla por la edad; pregúntale con calidez cuánto pesa su bebé y, con ese peso, le dices la talla."
  );
}

/** «RN (4–11 lb / 2–5 kg): caja de 160, a $50.00»: una talla en un renglón, solo con lo que trae el catálogo; sin precio, null. */
export function renglonDeLaTalla(talla: TallaDelCatalogo): string | null {
  const precio = talla.precioTexto?.trim() || (talla.precio !== null ? `$${talla.precio.toFixed(2)}` : "");
  if (!precio) return null;
  const rango = rangoDePeso(talla.presentacion);
  const caja = cajaDeLaPresentacion(talla.presentacion);
  return `${tallaDeLaOpcion(talla.opcion)}${rango ? ` (${rangoLegible(rango)})` : ""}: ${caja ? `${caja}, ` : ""}a ${precio}`;
}

const MAX_PRODUCTOS_EN_LA_NOTA = 12;

/**
 * La nota del turno con los precios de HOY por producto y talla (conversación 603, 2026-12-24): el turno ya pedía tallas_de_hoy, pero al
 * modelo solo le pasaba las agotadas, y si no consultaba el catálogo escribía precios de memoria. Las agotadas no van.
 */
export function notaDePreciosDeHoy(catalogo: CatalogoDelTurno): string {
  const familia = familiaPrincipal(catalogo);
  const deOtraMarca = (p: ProductoDelCatalogo) => !!familia && p.tallas.length > 0 && !familia.includes(p);
  const ficha = (p: ProductoDelCatalogo): string[] => {
    const nombre = p.nombre.replace(/[<>«»]/g, "");
    if (p.tallas.length > 0) {
      const tallas = p.tallas.filter((t) => t.disponibilidad !== "agotado").map(renglonDeLaTalla).filter((r): r is string => !!r);
      return tallas.length ? [`${nombre}\n${tallas.map((r) => `• ${r}`).join("\n")}`] : [];
    }
    if (p.agotado || p.precios.length !== 1) return [];
    const promo = p.comboSugerido ? ` (${p.comboSugerido.nombre.replace(/[<>«»]/g, "")}: a ${p.comboSugerido.precioTexto})` : "";
    return [`${nombre}: ${p.presentacion ? `${p.presentacion.replace(/[<>«»]/g, "").slice(0, 120)}, ` : ""}a $${p.precios[0].toFixed(2)}${promo}`];
  };
  const fichas = catalogo.productos.filter((p) => !deOtraMarca(p)).flatMap(ficha).slice(0, MAX_PRODUCTOS_EN_LA_NOTA);
  const otras = catalogo.productos.filter(deOtraMarca).flatMap(ficha).slice(0, MAX_PRODUCTOS_EN_LA_NOTA - fichas.length);
  if (otras.length > 0) fichas.push("De otra marca (no la ofrezcas por tu cuenta: solo si la clienta la pide por su nombre o en el caso que diga el conocimiento de la tienda):", ...otras);
  if (fichas.length === 0) return "";
  return (
    "Precios de hoy, de Odoo. Cada precio es solo de ese producto y esa talla: no uses el de otro producto ni uno de memoria. Si das una " +
    `lista de tallas, copia los renglones de ese producto tal cual.\n${fichas.join("\n")}`
  );
}

const MAX_AGOTADAS_EN_LA_NOTA = 12;

/**
 * La nota del turno con las tallas agotadas HOY (2026-12-17, conversaciones 428, 439, 442, 443, 444 y 448: la RN de cierre y la L de
 * Pants salieron ofrecidas estando en 0). Sale de tallas_de_hoy, que el turno pide antes de responder; vacía si no hay ninguna agotada.
 */
export function notaDeTallasAgotadas(agotadas: readonly string[]): string {
  if (agotadas.length === 0) return "";
  const lista = agotadas
    .slice(0, MAX_AGOTADAS_EN_LA_NOTA)
    .map((a) => a.replace(/[<>«»]/g, ""))
    .join("; ");
  return (
    `Hoy están agotadas: ${lista}. No las ofrezcas, no las nombres como opción (tampoco en una lista de tallas) y no las cotices. ` +
    "Si la clienta pide una o por su peso le tocaría, dile que esa talla se agotó y ofrécele la que sí hay y le sirve por su peso, con " +
    "su rango de peso (sale de su presentacion). Si ninguna que haya le sirve, dile que se agotó; cuándo llega se lo confirma el equipo."
  );
}
