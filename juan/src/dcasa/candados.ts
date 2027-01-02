/**
 * Candados de la ronda 3 del examen de Caleb (pedido del dueño, 2027-01-02). Son reglas de la tienda que el modelo económico a veces
 * se salta; aquí las hace cumplir el código, sin otra llamada a la IA cuando se puede:
 *
 *   · `deUsted`: siempre de usted. Lo más común del tuteo se pasa a usted (no todo verbo: lo que quede, lo dice el prompt).
 *   · `sinUrgencias`: «por tiempo limitado», «promoción especial hoy», «solo por hoy»: la urgencia sin fecha se quita de la oración.
 *   · `sinTransferenciaEnLaLista`: la transferencia no se ofrece por cuenta propia: sale de la lista de formas de pago.
 *   · `ofreceTransferencia`, `pagoAlNumeroDelChat`, `comparaOtraMarca`, `urgenciaSinFecha`: lo que la oración todavía dice mal
 *     después de eso (la guardia la rehace o la quita).
 *
 * Puro texto: sin Odoo, sin el modelo. Todo se prueba en `test/dcasa/candados.test.ts`.
 */
import { sinAcentos } from "./texto";

// ── De usted, siempre ─────────────────────────────────────────────────────────

/** Conserva la mayúscula inicial de lo que se reemplaza. */
const comoEstaba = (original: string, nuevo: string) => (/^\p{Lu}/u.test(original) ? nuevo.charAt(0).toUpperCase() + nuevo.slice(1) : nuevo);

// Verbos en «tú» que Caleb usa de verdad (presente e imperativo): su forma de usted. No es un conjugador: es la lista de lo que se vio.
const VERBOS: Readonly<Record<string, string>> = {
  quieres: "quiere", necesitas: "necesita", puedes: "puede", tienes: "tiene", prefieres: "prefiere", deseas: "desea", gustas: "gusta",
  buscas: "busca", estás: "está", vives: "vive", sabes: "sabe", dices: "dice", avisas: "avisa", confirmas: "confirma", compartes: "comparte",
  escribes: "escribe", mandas: "manda", envías: "envía", pagas: "paga", recibes: "recibe", llevas: "lleva", usas: "usa",
  decides: "decide", piensas: "piensa", ves: "ve", vas: "va", quedas: "queda", retiras: "retira", pides: "pide", eliges: "elige", escoges: "escoge",
  dime: "dígame", avísame: "avíseme", cuéntame: "cuénteme", mándame: "mándeme", envíame: "envíeme", escríbeme: "escríbame", confírmame: "confírmeme",
  pásame: "páseme", indícame: "indíqueme", compárteme: "compártame", regálame: "regáleme", déjame: "déjeme", permíteme: "permítame", cuéntanos: "cuéntenos",
  dinos: "díganos", escríbenos: "escríbanos", avísanos: "avísenos", indícanos: "indíquenos", mira: "mire", fíjate: "fíjese",
  preocupes: "preocupe", olvides: "olvide", dudes: "dude",
};
const VERBO = new RegExp(String.raw`(?<![\p{L}])(${Object.keys(VERBOS).join("|")})(?![\p{L}])`, "giu");

/**
 * Pasa a usted lo más común del tuteo: «te aviso» → «le aviso», «te los envío» → «se los envío», «tu bebé» → «su bebé», «contigo» →
 * «con usted», «¿quieres…?» → «¿quiere…?», «no te preocupes» → «no se preocupe». Lo que va entre comillas (lo que dijo la clienta) no
 * se toca. En inglés no cambia nada (esas palabras no existen).
 */
export function deUsted(texto: string): string {
  const porPartes = texto.split(/(«[^»]*»|"[^"\n]*")/);
  return porPartes
    .map((parte, i) => {
      if (i % 2 === 1) return parte;
      return parte
        .replace(/(?<![\p{L}])no te (preocupes|olvides|dudes)(?![\p{L}])/giu, (m, v: string) => comoEstaba(m, `no se ${VERBOS[v.toLowerCase()]}`))
        .replace(/(?<![\p{L}])te (l[oa]s?)(?![\p{L}])/giu, (m, lo: string) => comoEstaba(m, `se ${lo.toLowerCase()}`))
        .replace(/(?<![\p{L}])te(?= \p{L})/giu, (m) => comoEstaba(m, "le"))
        .replace(/(?<![\p{L}])contigo(?![\p{L}])/giu, (m) => comoEstaba(m, "con usted"))
        .replace(/(?<![\p{L}])(para|a|de|por|en|con|sin) ti(?![\p{L}])/giu, (_m, prep: string) => `${prep} usted`)
        .replace(/(?<![\p{L}])tú(?![\p{L}])/gu, "usted")
        .replace(/(?<![\p{L}])Tú(?![\p{L}])/gu, "Usted")
        .replace(/(?<![\p{L}])tus(?= \p{L})/giu, (m) => comoEstaba(m, "sus"))
        .replace(/(?<![\p{L}])tu(?= \p{L})/giu, (m) => comoEstaba(m, "su"))
        .replace(/(?<![\p{L}])(?:tuy[oa]s?)(?![\p{L}])/giu, (m) => comoEstaba(m, m.toLowerCase().replace(/^tuy/, "suy")))
        .replace(VERBO, (m) => comoEstaba(m, VERBOS[m.toLowerCase()] ?? m))
        // «Disculpa, …» y «Perdona, …» al empezar la oración son la orden en tú («una disculpa» no se toca).
        .replace(/(^|[.!?¡¿]\s*|\n\s*)(Disculpa|Perdona)(?=[,. ])/gu, (_m, antes: string, v: string) => `${antes}${v === "Disculpa" ? "Disculpe" : "Perdone"}`);
    })
    .join("");
}

/** ¿Queda tuteo a la vista? (para las pruebas y para medir). */
export function tutea(texto: string): boolean {
  const t = texto.replace(/«[^»]*»|"[^"\n]*"/g, " ");
  return /(?<![\p{L}])(?:te|tu|tus|tú|contigo|ti)(?![\p{L}])/iu.test(t) || new RegExp(VERBO.source, "iu").test(t);
}

// ── Urgencias sin fecha ───────────────────────────────────────────────────────

const PROMO = String.raw`(promoci[oó]n(?:es)?|promo|oferta|precio|combo)((?: especial(?:es)?| exclusiv[oa]| [uú]nic[oa])?)`;
const CAMBIOS_DE_URGENCIA: readonly [RegExp, string][] = [
  [/,?\s*(?:solo |s[oó]lo |[uú]nicamente |v[aá]lid[oa]s? )?por tiempo limitado/giu, ""],
  [/,?\s*(?:solo|s[oó]lo|[uú]nicamente) por hoy/giu, ""],
  [/,?\s*(?:solo|s[oó]lo|[uú]nicamente) hoy(?![\p{L}])/giu, ""],
  [new RegExp(String.raw`${PROMO} (?:de |del d[ií]a de |para |por )?hoy(?![\p{L}])`, "giu"), "$1$2"],
  [new RegExp(String.raw`(?<![\p{L}])hoy (tenemos|hay|tengo|le tengo|le tenemos|contamos con) (una |un |la |el )?${PROMO}`, "gu"), "$1 $2$3$4"],
  [new RegExp(String.raw`(?<![\p{L}])Hoy (t)(enemos|engo)( una | un | la | el | )${PROMO}`, "gu"), "T$2$3$4$5"],
  [new RegExp(String.raw`(?<![\p{L}])Hoy (h)(ay)( una | un | la | el | )${PROMO}`, "gu"), "H$2$3$4$5"],
  [/,?\s*(?:antes de que se (?:acabe|acaben|agote|agoten|termine|terminen)|mientras dure(?:n)? (?:la promoci[oó]n|las existencias)?|hasta agotar existencias)/giu, ""],
  [/(?<![\p{L}])(?:aproveche|aprovecha|no se (?:la |lo )?pierda|no te (?:la |lo )?pierdas)(?: (?:hoy|ya|ahora|esta oportunidad|esta promoci[oó]n|esta oferta))+\s*[!.]*/giu, ""],
];

/** Lo que queda de una urgencia sin fecha después de limpiar (se mira sin acentos). */
const URGENCIA = /(?<![\p{L}])(?:por tiempo limitado|solo por hoy|unicamente por hoy|ultimos dias|ultimas horas|ultima oportunidad|se acaba hoy|termina hoy|promocion (?:especial )?(?:de |para |por )?hoy|oferta (?:especial )?(?:de |para |por )?hoy|no se la pierda|aproveche (?:hoy|ya|ahora))(?![\p{L}])/u;

/**
 * Quita de la oración la urgencia que no tiene fecha («por tiempo limitado», «promoción especial hoy», «solo por hoy»): queda la
 * promoción, que sí existe, sin el apuro inventado. Una fecha de verdad («hasta el 15 de enero») no se toca.
 */
export function sinUrgencias(texto: string): string {
  let t = texto;
  for (const [r, con] of CAMBIOS_DE_URGENCIA) t = t.replace(r, con);
  return t
    .replace(/[ \t]{2,}/g, " ")
    .replace(/ +([,.;:!?])/g, "$1")
    .replace(/([¡¿])\s+/g, "$1")
    .replace(/^[ \t]*[,;:][ \t]*/gm, "");
}

export const urgenciaSinFecha = (oracion: string): boolean => URGENCIA.test(sinAcentos(oracion));

// ── La transferencia no se ofrece por cuenta propia ─────────────────────────────

const TRANSFERENCIA = String.raw`(?:una |la |por |con |mediante |v[ií]a )?(?:transferencias?(?: bancarias?| ACH)?|ACH|dep[oó]sitos?(?: bancarios?)?)`;
const EN_LA_LISTA: readonly [RegExp, string][] = [
  // «Yappy, tarjeta o transferencia» → «Yappy o tarjeta»; «Yappy o transferencia» → «Yappy».
  [new RegExp(String.raw`(\p{L}+), (\p{L}[\p{L} ]*?),? [ou] ${TRANSFERENCIA}(?![\p{L}])`, "giu"), "$1 o $2"],
  [new RegExp(String.raw`,? [ouy] ${TRANSFERENCIA}(?![\p{L}])`, "giu"), ""],
  // «por transferencia o Yappy» → «por Yappy»: la preposición se queda.
  [new RegExp(String.raw`(?<![\p{L}])(?:una |la )?(?:transferencias?(?: bancarias?| ACH)?|ACH|dep[oó]sitos?(?: bancarios?)?),? [ou] (?=\p{L})`, "giu"), ""],
  [new RegExp(String.raw`, ${TRANSFERENCIA}(?=,| [ouy] )`, "giu"), ""],
  [new RegExp(String.raw`^[ \t]*(?:[-•*]|\d+[.)])[ \t]*${TRANSFERENCIA}[^\n]*\n?`, "gimu"), ""],
];

/** ¿La clienta pidió o preguntó por la transferencia? Entonces hablar de ella es contestarle, no ofrecerla. */
export const pideTransferencia = (dijoLaClienta: string | undefined): boolean => /(?<![\p{L}])(?:transfer\p{L}*|ach|deposit\p{L}*|numero de cuenta|cuenta bancaria|banco)(?![\p{L}])/u.test(sinAcentos(dijoLaClienta ?? ""));

/** Saca la transferencia de una lista de formas de pago («Yappy, tarjeta o transferencia» → «Yappy o tarjeta»). */
export function sinTransferenciaEnLaLista(texto: string): string {
  let t = texto;
  for (const [r, con] of EN_LA_LISTA) t = t.replace(r, con);
  return t.replace(/[ \t]{2,}/g, " ").replace(/ +([,.;:!?])/g, "$1");
}

const NIEGA = /(?<![\p{L}])(?:no|nunca|tampoco|ni)(?![\p{L}])[^.!?\n]{0,60}$/u;

/**
 * ¿La oración ofrece la transferencia por su cuenta? No cuenta decir que la coordina una vendedora ni negarla («no ofrecemos
 * transferencia»): eso es lo que dice la nota de la tienda.
 */
export function ofreceTransferencia(oracion: string): boolean {
  const t = sinAcentos(oracion);
  const m = /(?<![\p{L}])(?:transferencias?|ach|depositos? bancarios?)(?![\p{L}])/u.exec(t);
  if (!m) return false;
  if (NIEGA.test(t.slice(0, m.index))) return false;
  if (/(?<![\p{L}])(?:vendedor[a]?|persona del equipo|una compa[nñ]era|el equipo|asesor[a]?)(?![\p{L}])/u.test(t)) return false;
  return true;
}

// ── El pago no va al número del chat ───────────────────────────────────────────

const EL_NUMERO_DEL_CHAT = /(?<![\p{L}])(?:a|al|en|por) (?:este|ese|el) mismo numero|(?<![\p{L}])(?:a|al|en) (?:este|ese|mi|nuestro) (?:mismo )?(?:numero|whatsapp|celular|telefono|chat)(?![\p{L}])|(?<![\p{L}])al numero (?:de|del|desde) (?:esta|este|la|el|donde|que) (?:conversacion|chat|whatsapp|le escrib\p{L}*|nos escrib\p{L}*|me escrib\p{L}*)|(?<![\p{L}])(?:el|al) mismo numero (?:de|del|que)(?![\p{L}])/u;
const DE_PAGO = /(?<![\p{L}])(?:yappy|pago|pagos|pagar|pagarlo|pague|paga|transferir|transfiera|transferencia|deposit\p{L}*|envi\p{L}* el (?:pago|dinero|yappy)|mand\p{L}* el (?:pago|dinero|yappy)|el dinero)(?![\p{L}])/u;

/** ¿La clienta pregunta si el pago se manda a este número? (para la nota del turno y para juzgar un «sí» suelto). */
export const preguntaSiPagaAEsteNumero = (dijoLaClienta: string | undefined): boolean => {
  const t = sinAcentos(dijoLaClienta ?? "");
  return DE_PAGO.test(t) && /(?<![\p{L}])(?:(?:este|ese|el) mismo numero|(?:a|al) (?:este|ese|su|tu) (?:mismo )?(?:numero|whatsapp|celular|telefono)|a que numero|a cual numero|numero de yappy)(?![\p{L}])/u.test(t);
};

/**
 * ¿La oración dice que el pago (o el Yappy) va al número del chat? Negarlo («no se manda a este número») es lo correcto y no cuenta.
 * Con `preguntoPorElNumero` (ella acaba de preguntar «¿a este mismo número?»), un «Sí, …» al comienzo del mensaje también cuenta.
 */
export function pagoAlNumeroDelChat(oracion: string, preguntoPorElNumero = false): boolean {
  const t = sinAcentos(oracion);
  const m = EL_NUMERO_DEL_CHAT.exec(t);
  if (!m || !(DE_PAGO.test(t) || preguntoPorElNumero)) return false;
  // «el comprobante envíelo a este mismo chat» no es el pago; y «no se manda a este número» es lo correcto.
  if (/(?<![\p{L}])(?:comprobante|captura|foto|recibo)(?![\p{L}])/u.test(t) && !/(?<![\p{L}])(?:yappy|transfer\p{L}*|deposit\p{L}*)(?![\p{L}])[^.!?\n]{0,40}(?:a|al) (?:este|ese|el) (?:mismo )?numero/u.test(t)) return false;
  // «Sobre su pregunta de si el Yappy es a este mismo número, se lo aclaro»: repite lo que ella preguntó, no lo afirma.
  if (REPITE_LA_PREGUNTA.test(t.slice(0, m.index))) return false;
  return !NIEGA.test(t.slice(0, m.index));
}

const REPITE_LA_PREGUNTA = /(?<![\p{L}])(?:pregunt\p{L}*|duda|consulta|sobre|en cuanto a)(?![\p{L}])[^.!?\n]{0,40}(?<![\p{L}])si(?![\p{L}])[^.!?\n]{0,60}$/u;

// ── El pago es por adelantado: nunca «paga cuando reciba» ───────────────────────

const AL_RECIBIR = /(?<![\p{L}])(?:pag\p{L}*|cancel\p{L}*|abon\p{L}*)(?![\p{L}])[^.!?\n]{0,30}(?<![\p{L}])(?:cuando (?:reciba|recibas|le llegue|te llegue|llegue)|al recibir\p{L}*|al momento de (?:la entrega|recibir\p{L}*)|contra ?entrega|en la puerta|al motorizado|a la entrega)(?![\p{L}])/u;
const NIEGA_ANTES = /(?<![\p{L}])(?:no|nunca|tampoco|ni|sin|nada de)(?![\p{L}])/u;

/**
 * ¿La oración dice que se paga al recibir el pedido? La tienda cobra por adelantado, sin excepción (regla del dueño): «paga cuando
 * reciba su pedido en el enlace» salió en el examen del 2027-01-02 queriendo decir otra cosa, y así escrito promete contra entrega.
 * Negarlo («no se paga al recibir», «sin cobrarle nada en la puerta») es lo correcto y no cuenta.
 */
export function pagoAlRecibir(oracion: string): boolean {
  const t = sinAcentos(oracion);
  const m = AL_RECIBIR.exec(t);
  return !!m && !NIEGA_ANTES.test(t.slice(0, m.index + m[0].length));
}

// ── No se compara con otras marcas sin dato ─────────────────────────────────────

const OTRA_MARCA_EN_LA_ORACION = /(?<![\p{L}])(?:otra|otras|esa|esta|la otra|su|aquella) marcas?(?![\p{L}])|(?<![\p{L}])(?:talla|etapa|numero|size)\s*#?\s*\d(?![\d.,]|\s*(?:lbs?|libras?|kgs?|kilos?|cajas?|meses|a[nñ]os?))|(?<![\p{L}])(?:del|al|el|la) \d (?:que|de esa|de la otra)/u;
const COMPARACION = /(?<![\p{L}])(?:(?:el|la|un|una) (?:siguiente|proxim[oa]) (?:tama[nñ]o|talla|numero|medida)|(?:un|una) (?:tama[nñ]o|talla|numero|medida) (?:mas|menos)|(?:bastante |un poco |algo |mucho |ligeramente )?mas (?:grandes?|peque\p{L}*|chic\p{L}*|ampli[oa]s?|holgad[oa]s?|ajustad[oa]s?|anch[oa]s?)|no hay (?:gran |mucha |tanta )?diferencia|(?:es|son|seria|serian|vendria siendo|vendrian siendo|viene siendo|queda|quedan) (?:casi |practicamente |mas o menos )?(?:lo mismo|igual(?:es)?|parecid[oa]s?|similar(?:es)?|equivalentes?|del mismo tama[nñ]o)|equivale\p{L}*|el siguiente tama[nñ]o|la siguiente talla|mismo tama[nñ]o|tallan? (?:igual|parecido|similar|mas)|ambas son para|las dos son para)(?![\p{L}])/u;

const EQUIVALE_A_UNA_TALLA = /(?<![\p{L}])(?:[Ee]s[ao]|[Ee]st[ae]|[Ee]sa talla|la \d|el \d|talla \d)[^.!?\n]{0,25}(?<![\p{L}])(?:ser[ií]a|vendr[ií]a siendo|viene siendo|equivale a|corresponde a|es como)(?: la| el| a la| una| un)?(?: talla)? (?:RN|P|S|M|L|G|XL|XG|XXL|XXG)(?![\p{L}])/u;

/**
 * ¿La oración compara la talla de la tienda con la de otra marca («la talla 7 de esa marca es más grande», «no hay gran diferencia»)?
 * Ese dato no existe en el catálogo. Con `laClientaComparo` basta la comparación, aunque la oración no nombre la otra marca.
 */
export function comparaOtraMarca(oracion: string, laClientaComparo = false): boolean {
  const t = sinAcentos(oracion);
  // «Esa sería la M», «equivale a la L»: darle la equivalencia de la talla de la otra marca, cuando ella comparó.
  if (laClientaComparo && EQUIVALE_A_UNA_TALLA.test(oracion.normalize("NFC"))) return true;
  if (!COMPARACION.test(t)) return false;
  if (OTRA_MARCA_EN_LA_ORACION.test(t)) return true;
  // Sin nombrarla: solo si ella comparó y la oración no está comparando dos tallas de aquí («la XL es más grande que la L»).
  return laClientaComparo && !/(?<![\p{L}])(?:que|y) la (?:rn|p|s|m|l|g|xl|xg|xxl|xxg)(?![\p{L}])/u.test(t);
}
