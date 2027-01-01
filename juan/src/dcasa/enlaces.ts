// Los enlaces que salen hacia la clienta: LISTA CERRADA (decisión del dueño, 2026-12-31; conversaciones 755 y 770: el modelo escribió
// «…/checkout/S00209» sin pedirlo y salió, una vez en otro dominio y otra en el nuestro). Solo salen los que devolvió una herramienta EN
// ESTE TURNO (`RegistroDelTurno.enlaces`) y los oficiales de la tienda (`enlacesOficiales`), exactos. Cualquier otro no sale, tenga la
// forma que tenga: con o sin «https://», de la tienda o de otro sitio. Los de pago, además, tienen su propia regla (salvaguardas.ts).
import { normalizar, oraciones, sinAcentos } from "./texto";

/**
 * Lo que puede ir en una dirección: hasta un espacio, una comilla o cualquier signo que no sea de teclado (un emoji, una raya, «”»). Va en
 * positivo: con las banderas `iu`, excluir lo que no es ASCII también excluye la «s» y la «k» (son iguales a «ſ» y «K»).
 */
const LETRA = "[!#$%&()*+,\\-./0-9:;=?@A-Z\\[\\]\\\\^_a-z{|}~\\p{L}]";
/** Con «https://» delante (o cualquier otro «algo://», con una barra o dos, pegado o no a la palabra de antes): siempre es un enlace. */
const CON_ESQUEMA = new RegExp(`https?:/+${LETRA}+`, "giu");
const OTRO_ESQUEMA = new RegExp(`[a-z][a-z0-9+-]{1,12}:/+${LETRA}+`, "giu");
/** «www.» delante: es un enlace aunque la terminación sea rara. */
const NO_VIENE_DE_ALGO = "(?<![\\p{L}\\p{N}@-]|[\\p{L}\\p{N}]\\.)";
const CON_WWW = new RegExp(`${NO_VIENE_DE_ALGO}www\\.${LETRA}+`, "giu");
/** «[Pagar](/checkout/S1)»: lo de adentro es el enlace, aunque no lleve dominio. */
const EN_MARKDOWN = /\]\(([^()\s]{1,500})\)/g;
/**
 * Sin «https://»: WhatsApp también lo vuelve enlace. Con una terminación conocida, siempre, con todo lo que lleve detrás (puerto, ruta,
 * «?…», «#…»); con cualquier otra, solo si lleva una ruta. Un correo o un «@usuario» no cuentan, ni un punto sin espacio («Listo.Pa su casa»).
 */
const DOMINIO = "[\\p{L}0-9-]{1,63}(?:\\.[\\p{L}0-9-]{1,63}){0,4}";
const TERMINACIONES = "com\\.[a-z]{2}|pe|mx|cl|cr|com|net|org|app|dev|shop|store|online|site|website|page|link|pay|io|xyz|click|pa|co|me|info|tienda|us|biz|ly|gl|gg|to|cc|top|live|vip";
const SIN_ESQUEMA = new RegExp(`${NO_VIENE_DE_ALGO}${DOMINIO}\\.(?:${TERMINACIONES})(?![\\p{L}\\p{N}@-]|\\.[\\p{L}\\p{N}])(?::\\d{1,5})?(?:[/?#]${LETRA}*)?`, "giu");
const SIN_ESQUEMA_CON_RUTA = new RegExp(`${NO_VIENE_DE_ALGO}${DOMINIO}\\.[a-z]{2,24}(?::\\d{1,5})?/${LETRA}+`, "giu");
/** Con una terminación cualquiera, si el nombre es de cobrar («yappy.xx», «pagos.xx»). Y «@tienda.com/checkout»: con ruta no es un usuario. */
const DE_COBRO = new RegExp(`${NO_VIENE_DE_ALGO}[a-z0-9-]{0,40}(?:pagos|yappy|babycale[bn])[a-z0-9-]{0,40}\\.[a-z]{2,3}(?![\\p{L}\\p{N}@.-])`, "giu");
const TRAS_ARROBA = new RegExp(`(?<![\\p{L}\\p{N}.@-])@${DOMINIO}\\.[a-z]{2,24}/${LETRA}+`, "giu");
/** Una ruta de cobro suelta («/checkout/S1»): no se toca, pero tampoco se le escribe a nadie. */
const RUTA_SUELTA = /(?<![\p{L}\p{N}/.])\/(?:checkout|pagar|pagos?|mi-compra|my\/orders)\/[\w/-]+/giu;
/** Caracteres que no se ven y parten una dirección en dos. */
const INVISIBLES = /[\u00AD\u200B-\u200F\u2060\uFEFF]/g;
const LO_QUE_CUELGA = /[.,;:!?)\]*_~]+$/;
/** «…domicilio.Lunes/viernes»: una oración pegada a la otra, no una dirección (nadie escribe así una terminación). */
const ORACION_PEGADA = /^[^/?#:]*\.\p{Lu}\p{Ll}+(?:[/?#:]|$)/u;

/** Los enlaces de un texto tal como están escritos (sin la puntuación que les cuelga), en orden y sin repetir. */
export function enlacesEn(crudo: string): string[] {
  const texto = crudo.replace(INVISIBLES, "");
  const hallados: { i: number; fin: number; url: string }[] = [];
  for (const patron of [CON_ESQUEMA, OTRO_ESQUEMA, EN_MARKDOWN, CON_WWW, SIN_ESQUEMA, SIN_ESQUEMA_CON_RUTA, DE_COBRO, TRAS_ARROBA, RUTA_SUELTA]) {
    for (const m of texto.matchAll(patron)) {
      const i = m.index;
      if (hallados.some((h) => i < h.fin && i + m[0].length > h.i)) continue;
      const url = (m[1] ?? m[0]).replace(LO_QUE_CUELGA, "");
      // Un dominio lleva al menos una letra antes de la terminación: «10.30/caja» no es un enlace.
      if ((patron === SIN_ESQUEMA || patron === SIN_ESQUEMA_CON_RUTA) && (!/\p{L}[\p{L}0-9-]*\.[a-z]/iu.test(url) || ORACION_PEGADA.test(url))) continue;
      if (url) hallados.push({ i, fin: i + m[0].length, url });
    }
  }
  return [...new Set(hallados.sort((a, b) => a.i - b.i).map((h) => h.url))];
}

/** Con qué se compara un enlace: sin «https://», sin «www.» y sin la barra del final; la ruta, exacta. `null` si no se entiende. */
export function claveDeEnlace(url: string): string | null {
  try {
    if (url.startsWith("/")) return null;
    const u = new URL(/^https?:/i.test(url) ? url : `https://${url}`);
    if (u.username || u.password) return null;
    return `${u.host.replace(/^www\./, "")}${u.pathname.replace(/\/+$/, "")}${u.search}${u.hash}`;
  } catch {
    return null;
  }
}

/** Las páginas de la tienda que se pueden nombrar siempre. No hay ninguna de pago: esas las da `enlace_de_pago`. */
const PAGINAS_OFICIALES = ["", "/shop", "/socios"];

/** Los oficiales: la tienda, sus páginas fijas y los que el dueño escribió en el conocimiento que siempre está a la vista. */
export function enlacesOficiales(sitio: string | undefined, textos: readonly string[] = []): Set<string> {
  const base = sitio?.replace(/\/+$/, "");
  const urls = [...(base ? PAGINAS_OFICIALES.map((p) => `${base}${p}`) : []), ...textos.flatMap((t) => enlacesEn(t))];
  return new Set(urls.map(claveDeEnlace).filter((c): c is string => c !== null));
}

/** Los enlaces del texto que no están en la lista (`claveDeEnlace`): los que no pueden salir. */
export function enlacesFueraDeLista(texto: string, lista: ReadonlySet<string>): string[] {
  return enlacesEn(texto).filter((u) => {
    const clave = claveDeEnlace(u);
    // Un enlace puede acabar en «_»: si con ella sí es de la lista, vale.
    return clave === null || !(lista.has(clave) || (texto.includes(`${u}_`) && lista.has(`${clave}_`)));
  });
}

const HABLA_DE_PAGAR = /(?:^|[^\p{L}])(?:pag[aou]|pague|cobr|yappy|tarjeta)/iu;
const RUTA_DE_PAGO = /checkout|\bpag(?:o|ar|ue)|\bpay(?:ment)?s?\b|\bcobr|\bcompra|\borden|\border|\bpedido|\bcart\b|\bS\d{4,}/i;

/** ¿La dirección es de cobrar («/checkout/…», «pagos….com», «…/S00209»)? */
export const esDeCobro = (url: string): boolean => RUTA_DE_PAGO.test(url);

/** El borrador trae un enlace inventado que es para pagar, por su dirección o por la oración donde va: quería dar el de su pedido. */
export function inventaElEnlaceDePago(texto: string, lista: ReadonlySet<string>): boolean {
  const frases = oraciones(texto);
  return frases.some((o, i) => {
    const malos = enlacesFueraDeLista(o, lista);
    if (malos.length === 0) return false;
    const sola = malos.reduce((t, u) => t.replace(u, " "), o);
    // «Pague aquí:» y el enlace en el renglón de abajo: cuenta la oración de antes.
    return malos.some((u) => RUTA_DE_PAGO.test(u)) || HABLA_DE_PAGAR.test(sola) || (/[:👇]\s*$/u.test(frases[i - 1] ?? "") && HABLA_DE_PAGAR.test(frases[i - 1]));
  });
}

/** ¿La oración es del cobro (el total, cómo se paga, el enlace)? Con la frase de Odoo al lado, sobra. */
export function hablaDelCobro(oracion: string): boolean {
  return nombraUnEnlace(oracion) || HABLA_DE_PAGAR.test(oracion) || /\btotal\b/i.test(oracion);
}

/** ¿El texto habla de un enlace? Si se le quitó el que traía, «en ese enlace marca su casa» ya no dice nada. */
export function nombraUnEnlace(oracion: string): boolean {
  return /\b(?:enlaces?|links?)\b/i.test(oracion);
}

// ── «Sí» al resumen ──
// Conservador a propósito, y con listas cerradas: Odoo solo comprueba que ella escribió algo después del resumen, no que dijo que sí. Un
// «listo, ya le pagué» o un «ok, le pago el 15» no pueden recibir el enlace de cobro. Lo que no esté aquí lo decide el modelo.
const RESTO_DE_LA_PREGUNTA = "(?: (?:en|producto|productos|talla|tallas|cantidad|envio|total|direccion|y|e|el|la|con|su|para|darle|enviarle|mandarle|pasarle|pago|enlace|de|pagar|poder|proceder|asi|todo|pedido))*";
const PREGUNTA_SI_ESTA_BIEN = new RegExp(
  `^(?:(?:me |nos )?confirma(?:n)? (?:que |si )?)?(?:(?:todo |el pedido |su pedido )?(?:esta |es |queda )?(?:todo )?(?:correcto|bien))${RESTO_DE_LA_PREGUNTA}$|^(?:le parece bien|confirmamos(?: (?:el|su) pedido)?|esta de acuerdo(?: con el total)?)$`,
);
const DICEN_SI: ReadonlySet<string> = new Set("si sii siii sip ok okay okey oki okis dale dele claro correcto perfecto listo exacto exactamente confirmo confirmado adelante excelente vale bien acuerdo yes".split(" "));
const RELLENO: ReadonlySet<string> = new Set("hola buenas buenos buen dia dias tarde tardes noche noches todo esta es muy asi por favor porfa porfavor gracias muchas mil que eso ese esa mismo misma pues de el mi pedido senora señora señor señorita amor entonces y super".split(" "));
const COMO_PAGAR = new RegExp(
  "^(?:y |entonces )?(?:" +
    [
      "como (?:le |les |lo |te )?(?:pago|pagar|puedo pagar|hago el pago|hago para pagar|cancelo)",
      "(?:por |a |en )?donde (?:le |les )?(?:pago|puedo pagar|yappeo|hago el yappy|hago el pago)",
      "(?:a )?(?:que|cual) (?:numero|yappy)(?: (?:le )?(?:yappeo|pago|hago el yappy|hago el pago|es))?",
      "(?:es )?a (?:este|ese) (?:mismo )?numero",
      "(?:para )?(?:enviar|pagar|mandar|hacer)(?:le)? ?(?:el dinero |el pago |el yappy )?(?:por|con) (?:yappy|tarjeta)",
      "para (?:pagar|enviar el dinero|enviar el pago|hacer el pago)",
      "(?:pago |le pago )?(?:por|con) (?:yappy|tarjeta)",
      "(?:mandeme|envieme|paseme|deme|mande|envie|pase|me manda|me envia|me pasa|me da) (?:el |un )?(?:enlace|link)(?: de pago| para pagar)?",
      "(?:el )?(?:enlace|link)(?: de pago| para pagar)?",
    ].join("|") +
    ")(?: por favor| porfa| gracias)*$",
);

/** Lo último que preguntó: «¿… ?» o la oración que acaba en «?». */
function preguntasDe(texto: string): string[] {
  return texto.split("?").slice(0, -1).map((p) => p.split(/[¿.!\n:;]/).at(-1) ?? "");
}

/** ¿El trozo dice que sí (y, si acaso, pregunta por dónde se paga)? `null` = dice otra cosa. */
function leerTrozo(t: string, esPregunta: boolean): "si" | "neutro" | null {
  if (COMO_PAGAR.test(t)) return "neutro";
  const palabras = t.split(" ");
  let n = 0;
  while (n < palabras.length && (DICEN_SI.has(palabras[n]) || RELLENO.has(palabras[n]))) n++;
  const hayUnSi = (hasta: number) => palabras.slice(0, hasta).some((p) => DICEN_SI.has(p));
  // «¿Está bien el total?» es una duda, no un sí.
  if (n === palabras.length) return esPregunta ? null : hayUnSi(n) ? "si" : "neutro";
  for (let i = n; i > 0; i--) if (hayUnSi(i) && COMO_PAGAR.test(palabras.slice(i).join(" "))) return "si";
  return null;
}

/**
 * La clienta le dijo que sí al resumen de su pedido: lo último que preguntó el asistente es si está correcto, con el total a la vista, y
 * ella solo contesta que sí (y, si acaso, pregunta por dónde se paga).
 */
export function confirmaElResumen(mensajes: readonly string[], ultimoDelBot: string): boolean {
  if (totalesDichos(ultimoDelBot).length === 0 || !preguntaSiEstaBien(ultimoDelBot)) return false;
  let dijoQueSi = false;
  for (const m of mensajes) {
    if (/[👎🙄😒😡😠🤔😕🙁]/u.test(m)) return false;
    for (const [parte] of m.matchAll(/[^\n,.;!?¿¡]+\s*\??/g)) {
      const t = normalizar(parte);
      if (/[👍👌✅]/u.test(parte)) dijoQueSi = true;
      if (!t || t === "no hay problema") continue;
      const que = leerTrozo(t, parte.trimEnd().endsWith("?"));
      if (que === null) return false;
      if (que === "si") dijoQueSi = true;
    }
  }
  return dijoQueSi;
}

/** Lo último que preguntó el asistente es si el pedido está bien. */
function preguntaSiEstaBien(ultimoDelBot: string): boolean {
  return PREGUNTA_SI_ESTA_BIEN.test(normalizar(preguntasDe(ultimoDelBot).at(-1) ?? ""));
}

/** Pregunta «¿todo está correcto?» sin repetir el monto: vale el total del último resumen. «¿Le parece bien?» a secas puede ser de otra cosa. */
export function conElTotalDelResumen(ultimoDelBot: string, ultimoTotal: number | undefined): string {
  const p = normalizar(preguntasDe(ultimoDelBot).at(-1) ?? "");
  if (ultimoTotal === undefined || totalesDichos(ultimoDelBot).length > 0 || !preguntaSiEstaBien(ultimoDelBot) || /parece|acuerdo/.test(p)) return ultimoDelBot;
  return `Total: $${ultimoTotal.toFixed(2)}\n${ultimoDelBot}`;
}

/** Los montos que dijo como total («*Total: $44.00*», «el total es $44»). Un «le paso el total» sin monto no es un resumen. */
export function totalesDichos(texto: string): number[] {
  return [...texto.matchAll(/\btotal\b[^\n$]{0,60}\$\s?([\d,]+(?:\.\d{1,2})?)/gi)].map((m) => Number(m[1].replace(/,/g, ""))).filter(Number.isFinite);
}

// ── ¿Se le puede dar el enlace de cobro? ──
// Cerrado de fábrica (revisión del 2026-12-31): se abre solo si dijo que sí al resumen, si pide pagar, o si ya había dicho que sí a ese mismo
// resumen y ahora no dice lo contrario. Odoo no lo comprueba: solo mira que ella escribió algo después. Con duda, se le pregunta: cuesta un
// mensaje más, y no cobrarle a quien no quiere ni dejar sin enlace a quien sí.
export type PermisoDeCobro = { ok: true; por: "si" | "pide" | "antes" | "compra" } | { ok: false; por: "ya_pago" | "no" | "falta" };

const DINERO = "(?:yappy|pago|transferencia|plata|dinero|comprobante|captura|deposito)";
const YA_PAGO = new RegExp(
  `\\b(?:ya|le|lo|la|recien) (?:se |le |les |lo |la |te )*(?:pague|pagamos|transferi|yappee|yappie|deposite)\\b|^(?:ya )?(?:pague|pagado|yappeado)\\b|\\bacabo de (?:pagar|yappear|transferir|depositar)|` +
    `\\b(?:hice|hicimos|hizo|mande|envie|acabo de hacer|acabo de mandar|acabo de enviar)\\b[^.!?\\n]{0,12}\\b${DINERO}\\b|\\bpago (?:hecho|realizado|enviado|listo)\\b|\\bya (?:esta|quedo) pag|\\blleg\\w+ (?:mi|el) ${DINERO}\\b|\\bya (?:lo |la )?cancele\\b`,
);
const DIA = "(?:manana|luego|despues|mas tarde|la tarde|la noche|un rato|al rato|lunes|martes|miercoles|jueves|viernes|sabado|domingo|quincena|fin de mes|proxim[oa]|cuando|apenas|el (?:dia )?\\d{1,2}|a las \\d{1,2}|esta noche)";
const PAGA = "(?:pag(?:o|a|ar|are|an|uen|ue)|yappeo|deposito|transfiero|cancelo)";
const PAGA_DESPUES = new RegExp(
  `\\b${PAGA}\\b(?:(?!para que|lleg|necesit)[^.!?,\\n]){0,25}\\b${DIA}\\b|\\b${DIA}\\b(?:(?!necesit)[^.!?,\\n]){0,14}\\b${PAGA}\\b|\\b(?:me paguen|me depositen|cobre|la quincena)\\b|` +
    `\\b(?:ahora|ahorita|todavia|aun) no\\b(?! me)|\\bno (?:puedo|tengo plata)(?: ahora)?\\s*(?:$|[.!?,\\n]| ahora)|\\bespere(?:me|n)?\\b|\\b(?:le|les|te) aviso\\b|\\bchance\\b|^(?:el )?${DIA}[.!]*$|^a fin de mes`,
);
const DE_OTRA_FORMA = /\b(?:transferencia|ach|efectivo|contra ?entrega|al recibir|cuando me llegue|banca en linea|partes|mitad|abon\w*|cuotas|plazos)\b/;
const DICE_QUE_NO = new RegExp(
  [
    "\\bno (?:me |le |nos )?(?:lo |la )?(?:manden?|mandes|(?:re)?envien?|(?:re)?envies|pasen?|pases|escriban?|escribas)\\b", "\\bdeje?n? de (?:mandar|enviar|escribir)", "\\bno quiero\\b", "\\bdesconfi", "\\bme da miedo", "\\bno me gustan?\\b",
    "\\b(?:pensar(?:lo)?|pienso|consult(?:ar|arlo|o))\\b", "\\b(?:ya no|no gracias|no me interesa|mejor no|pero no|no estoy segur[oa]|no se|para nada|nop|nel|negativo|stop)\\b(?! me (?:abre|carga|sale|deja))", "\\bno (?:lo |la |los |las )?(?:deseo|compro|necesito)\\b",
    "\\bya compre\\b", "\\bdeje(?:lo|me) (?:asi|pensar|ver)\\b", "\\b(?:mal|incorrect[oa]|equivocad[oa]|equivoque)\\b", "\\bno es (?:asi|lo que|una?)\\b", "\\bfalta (?:un|una|el|la)\\b", "\\bcancel(?:e|en|eme|ar|o)\\b[^.!?\\n]{0,12}\\b(?:pedido|orden|compra)\\b", "\\bcancele(?:lo|la|melo)\\b", "(?<!\\bno (?:le |lo |la )?)\\bcambi(?:ar|e|eme)\\b", "\\bno (?:esta|confirmo)\\b(?! mal)",
  ].join("|"),
);
/** El enlace que tiene no le sirve, no le llegó o no sabe usarlo: quiere pagar, aunque lo diga con un «no». */
const NO_LE_SIRVE_EL_ENLACE =
  /\b(?:enlace|link|pagina)\b[^.!?\n]{0,20}\b(?:no (?:me |se )?(?:abre|sirve|funciona|carga|llego|sale|deja|encuentro)|venc|expir|error)|\bno (?:me |lo |la |se )?(?:abre|sirve|funciona|carga|llego|sale|encuentro|veo)\b[^.!?\n]{0,12}\b(?:enlace|link|pagina)\b|\bya no (?:me |se )?(?:abre|sirve|funciona|carga|sale|deja)\b|\bno me aparece\b[^.!?\n]{0,12}\b(?:enlace|link|pagina)\b|\bno (?:me |lo |la )?(?:encuentro|veo|aparece|llego)\b[^.!?\n]{0,12}\b(?:(?:re)?(?:mand|envi)|repit|pas)[aei]\w*|\bno se (?:como |por donde |donde )?(?:se )?(?:pag|hacerlo|hago|entrar)/;
/** Dicho a secas solo puede ser del enlace si ya tenía uno («no me llegó» también se dice de un paquete). */
const NO_LE_SIRVE_A_SECAS = /^(?:es que )?no (?:me |lo |la |se )?(?:abre|carga|llego|sale|encuentro|veo|deja|funciona)(?: nada)?[ .!]*$/;
/** «Sí, pero…», «ok, luego», «espere»: empieza como un sí y no lo es. */
const NO_TAN_RAPIDO =
  /\besper(?:a|e|ate|ese|eme|en)\b|\bmomento\b|\bmas tarde\b|\b(?:le|te) escribo\b|\bcuando tenga\b|\botro lado\b|\bhabl(?:o|ar|arlo|e) con\b|\bluego\b|\bdespues\b|\bdej(?:a|e|ame|eme)\b|\btodavia\b|\baun\b|\bpregunt|\brevis|\bdecid|\bver(?:lo|la)?\b(?= (?:bien|con|si|primero|que))|\b(?:era|eran|son|seria|serian) (?:la |el |de |talla |un|dos|tres|\d)|\bpero (?!bueno|dale|si\b|ok|esta bien|todo bien|igual|ya)|^(?:ah|ay|uy|siempre|mejor|hoy|entonces) no\b|(?<!por que |como |porque )\bno[ .!]*$/;
/** Se parecen a un no y no lo son: ya le pagaron, o cambió de tarjeta o de teléfono. No cuentan al buscar los noes. */
const NO_ES_UN_NO =
  /\b(?:(?:ya|hoy|ayer|recien|por fin) cobre|cobre (?:hoy|ayer)|acabo de cobrar|(?:ya )?me (?:pagaron|depositaron))\b(?: (?:la|mi) quincena\b)?|\bya salio la quincena\b|\b(?:ya )?me (?:cayo|llego|entro|dieron) (?:la|mi|el) (?:quincena|plata|salario|sueldo)\b|\b(?:me )?(?:equivoque|cambie) de (?:tarjeta|celular|telefono|cel|numero)\b/g;
const CARO = /\bcar(?:o|a|os|as|ito|isimo)\b/;
const PIDE_PAGAR = new RegExp(
  [
    "\\b(?:mand|envi|pas|repit|comparta|deme|dame|da|quiero|necesito|cual|donde|lleg|falta)\\w*\\b[^.!?\\n]{0,30}\\b(?:enlace|link|yappy)\\b", "^(?:el )?(?:enlace|link|yappy|tarjeta)\\b[^.!?\\n]{0,14}$", "\\bmand\\w* para pagar\\b",
    "\\bvenci[od]\\w*|\\bno (?:me )?(?:abre|carga|funciona|deja)\\b|\\bsale error\\b",
    "\\b(?:como|donde|con que|a quien|a que (?:numero|yappy|cuenta)|cual)\\b[^.!?\\n]{0,30}\\b(?:pag\\w*|yappe\\w*|yappy|cancelo|deposit\\w*|plata)\\b",
    "\\b(?:quiero|voy a|vamos a|deseo|puedo|list[oa] para|se puede|me gustaria|numero para) (?:ya )?pagar", "\\b(?:hacer|hago|hacerle) el (?:pago|yappy)\\b", "\\bya (?:le |lo |la )?pago\\b", "\\bcobr[ea]me\\b", "\\bno me (?:ha )?(?:mando|mandado|envio|enviado|paso|pasado)\\b", "\\b(?:le |lo |la )?(?:pago|yappeo) (?:ya|ahora|de una)\\b(?! me)", "\\bpago (?:con|por|x) (?:yappy|tarjeta)\\b", "\\b(?:le )?yappeo\\b",
    "(?:^|[.,!?\\n] ?|\\b(?:mejor|entonces|ok|si) )(?:por|con|x) (?:yappy|tarjeta)\\b", "\\bcancelar\\b[^.!?\\n]{0,25}\\b(?:yappy|tarjeta|total)\\b", "\\bme (?:puede )?cobr(?:a|ar|e)\\b",
  ].join("|"),
);
/**
 * Dice que quiere comprar («quiero la caja talla S», «me la llevo», «envíemela», «voy a pedir dos»): con el producto, la talla y el lugar ya
 * dichos, el total y el enlace van en el mismo mensaje, sin pedirle otra confirmación (decisión del dueño, 2027-01-01). Quien solo pregunta
 * («quiero saber el precio», «mándeme información») no entra: a esa se le contesta y se le pregunta.
 */
const NO_ES_COMPRA = "(?:saber|ver|preguntar|consultar|conocer|informacion|info|precios?|costos?|catalogo|lista|cotizacion|detalles?|fotos?|videos?|imagen(?:es)?|ubicacion|direccion|que me|hablar|pensar)";
const SIN_PREGUNTAR = `(?! (?:\\w+ ){0,3}${NO_ES_COMPRA}\\b)`;
const QUIERE_COMPRAR = new RegExp(
  [
    `\\b(?:quiero|quisiera|deseo|necesito|me gustaria)\\b${SIN_PREGUNTAR} (?:(?:comprar|pedir|ordenar|encargar|llevar)(?:me|le|les)?(?:l[ao]s?)?|hacer (?:el|un|mi) pedido|una?|dos|tres|cuatro|cinco|\\d+|el|la|los|las|es[eao]s?|est[eao]s?|unos|unas|otr[oa]s?|mi|panales|toallitas|wipes|combo|caja|paquete|promo)\\b`,
    "\\b(?:la|lo|las|los) (?:quiero|compro|llevo|pido|voy a (?:querer|llevar|comprar|pedir))\\b",
    "\\bme (?:la|lo|las|los) (?:llevo|quedo)\\b",
    `\\b(?:voy|vamos) a (?:comprar|pedir|ordenar|encargar|llevar)(?:l[ao]s?)?\\b${SIN_PREGUNTAR}`,
    "\\b(?:hacer|hago|hagamos|realizar) (?:el|un|mi) pedido\\b",
    `\\b(?:envi|mand|prepar)[ea](?:me|nos)(?:l[ao]s?)?\\b${SIN_PREGUNTAR}`,
    "\\bme (?:la|lo|las|los) (?:envia|manda|prepara)n?\\b",
  ].join("|"),
);
const ACEPTA =
  /^(?:(?:hola|buen[oa]s?(?: dias?| tardes?| noches?)?|bueno|y|ay|mi amor|pues|no tengo dudas?)[ ,.]+|no(?:[,.]+ ?| (?=todo|asi|nada mas|hay problema)))*(?:s+i+|sip|ta bien|tabien|esta bn|asi es|hay problema|ok\w*|oki\w*|dale|dele|claro|correcto|perfecto|list[oa]|confirm\w+|de acuerdo|exact\w+|esta (?:bien|correcto|perfecto|todo)|tod[oa] (?:esta )?(?:muy )?(?:bien|correcto|ok|perfecto)|asi (?:esta|mismo)|hagale|proced\w+|aja|eso (?:mismo|es)|me l[oa] llevo|l[oa] (?:quiero|compro)|es[ea] es|nada mas|bien|vale|va|adelante)\b|\bpero (?:bueno|dale|si)\b/;
const PREGUNTA_POR_EL_SI = /\bconfirma|\bcorrecto|\benlace\b|\blink\b|\bpagar\b|\bproced/;
const PREGUNTA_OTRA_COSA = /\bagreg|\bsum[oa]\b|\bdireccion|\bubicacion|\bbarriada|\bavis[oe]\b|\botr[oa]s?\b|\btallas?\b| o /;

/** ¿Lo último que preguntó el asistente se contesta con un «sí, cóbreme»? */
function esperaElSi(ultimoDelBot: string): boolean {
  const p = normalizar(preguntasDe(ultimoDelBot).at(-1) ?? "");
  // Sin el monto a la vista, «¿le parece bien?» puede ser de cualquier cosa; «¿todo está correcto?» es del pedido.
  if (preguntaSiEstaBien(ultimoDelBot)) return totalesDichos(ultimoDelBot).length > 0 || !/parece|acuerdo/.test(p);
  return PREGUNTA_POR_EL_SI.test(p) && !PREGUNTA_OTRA_COSA.test(p);
}

/** ¿Se le puede dar el enlace de cobro a esta clienta ahora? `yaHabiaDichoQueSi`: a este mismo resumen, o ya tenía su enlace. */
export function permisoDeCobro(mensajes: readonly string[], ultimoDelBot: string, yaHabiaDichoQueSi: boolean): PermisoDeCobro {
  const dicho = mensajes.map((m) => sinAcentos(m.replace(/\(nota de voz\)/gi, " ")).replace(/ñ/g, "n").trim()).filter(Boolean);
  if (dicho.some((p) => YA_PAGO.test(p)) || YA_PAGO.test(dicho.join("\n"))) return { ok: false, por: "ya_pago" };
  const partes = dicho.map((p) => p.replace(NO_ES_UN_NO, " ").replace(/ {2,}/g, " ").replace(/^[\s,.;:!]+/, "")).filter(Boolean);
  const todo = partes.join("\n");
  const algo = (r: RegExp) => partes.some((p) => r.test(p)) || r.test(todo);
  if (algo(NO_LE_SIRVE_EL_ENLACE) || (yaHabiaDichoQueSi && partes.some((p) => NO_LE_SIRVE_A_SECAS.test(p)))) return { ok: true, por: "pide" };
  const enLinea = /\b(?:por|con|x|mejor) (?:yappy|tarjeta)\b/.test(todo);
  const cancelaPagando = /\bcancelar\b[^.!?\n]{0,30}\b(?:yappy|tarjeta|total)\b/.test(todo);
  if ((algo(DICE_QUE_NO) && !cancelaPagando) || algo(PAGA_DESPUES) || (algo(DE_OTRA_FORMA) && !enLinea && !/\b(?:no (?:puedo|tengo)|sin)\b[^.!?,\n]{0,8}\b(?:transferencia|efectivo)/.test(todo)) || /[👎🙄😒😡😠🙁]/u.test(todo)) return { ok: false, por: "no" };
  if (algo(PIDE_PAGAR)) return { ok: true, por: "pide" };
  // «Está caro, pero bueno, dale» sí es un sí.
  if (algo(NO_TAN_RAPIDO) || (CARO.test(todo) && !/\bpero (?:bueno|dale|si|ok|igual)\b/.test(todo))) return { ok: false, por: "no" };
  // «Quiero la caja talla S para Chitré»: ya dijo que compra. El enlace sale solo si Odoo tiene el pedido entero, con su envío.
  if (algo(QUIERE_COMPRAR)) {
    // «La quiero», «me la llevo» después del resumen es su sí a ese resumen; sin resumen delante, es que compra.
    const alResumen = partes.some((p) => ACEPTA.test(p)) && esperaElSi(ultimoDelBot) && !todo.includes("?");
    return { ok: true, por: alResumen ? "si" : "compra" };
  }
  // «Ok, ¿y a qué hora llega?»: pregunta algo; primero se le contesta. Con «todo correcto» dicho, sí es un sí.
  if (/\?|\b(?:cuanto|cuando|que hora|una duda|una pregunta)\b/.test(todo.replace(/\bno tengo (?:una |ninguna )?duda/g, "")) && !/\btodo (?:esta )?(?:bien|correct|ok|perfect)/.test(todo))
    return yaHabiaDichoQueSi ? { ok: true, por: "antes" } : { ok: false, por: "falta" };
  const acepta = partes.some((p) => ACEPTA.test(p)) || /[👍👌✅]/u.test(todo);
  // «Sí, todo correcto» habla del pedido aunque la pregunta haya quedado arriba.
  if (acepta && /\btodo (?:esta )?correct|\bconfirmo\b/.test(todo) && !todo.includes("?")) return { ok: true, por: "si" };
  if (acepta && esperaElSi(ultimoDelBot)) return { ok: true, por: "si" };
  if (partes.some((p) => /^no\b(?! hay problema)/.test(p)) && !acepta) return { ok: false, por: "no" };
  return yaHabiaDichoQueSi ? { ok: true, por: "antes" } : { ok: false, por: "falta" };
}

/** Un mensaje de la conversación, como lo necesita `yaDijoQueSi`. */
export interface Dicho {
  rol: string;
  texto: string;
}

/** ¿Ya le había dicho que sí al último resumen, o ya tiene su enlace? Un resumen nuevo empieza de cero. */
export function yaDijoQueSi(historial: readonly Dicho[], enlaceFijo?: string): boolean {
  let si = false;
  let bot = "";
  let clienta: string[] = [];
  const cierra = () => {
    if (clienta.length > 0) {
      const p = permisoDeCobro(clienta, bot, si);
      // «Quiero dos» no es un sí a lo que ya se le mostró: vale solo en su turno, con la cotización armada con eso.
      if (p.ok && p.por !== "antes" && p.por !== "compra") si = true;
      if (!p.ok && p.por === "no" && clienta.some((t) => DICE_QUE_NO.test(sinAcentos(t)))) si = false;
      bot = "";
    }
    clienta = [];
  };
  for (const f of historial) {
    if (f.rol === "cliente") {
      clienta.push(f.texto);
      continue;
    }
    cierra();
    bot += `${f.texto}\n`;
    if (enlacesEn(f.texto).some((u) => u === enlaceFijo || /\/(?:mi-compra|my\/orders)\//.test(u))) si = true;
    else if (totalesDichos(f.texto).length > 0 && preguntaSiEstaBien(f.texto)) si = false;
  }
  cierra();
  return si;
}

/** «¿Cómo le pago?»: eso lo pregunta la clienta. Dicho por el asistente, está al revés (conversación 755). */
const AL_REVES =
  /\b(?:como|con que|donde|a (?:que|cual) (?:numero|cuenta|yappy)) (?:(?:le|les|te|puedo|debo|quiere que|desea que|prefiere que) )*(?:pago|pague|pagar|pagarle|pagarles|transfiero|transferirle|deposito|depositarle|yappeo|(?:hago|haga|hacerle|envio|envie|mando|mande) (?:el |la )?(?:pago|yappy|dinero|transferencia|deposito))\b/;
export function preguntaAlReves(texto: string): boolean {
  return preguntasDe(texto).some((p) => {
    const t = normalizar(p.replace(/pagó/gi, " "));
    // «¿Cómo desea pagar?» y «¿cómo prefiere pagar?» están bien: no entran, llevan otro verbo en medio.
    return AL_REVES.test(t);
  });
}
