// Intenciones del cliente que se resuelven SIN esperar al modelo: son reglas del contrato
// (docs/JUAN.md, reglas 1 y 10) y no pueden depender de que la IA obedezca.

import { normalizar, sinAcentos } from "./texto";

const QUIEN = "(?:persona|vendedora|vendedor|humano|humana|asesor|asesora|agente|ejecutiva|ejecutivo|representante|alguien)";
const ARTICULO = "(?:una |un |la |el )?";
const COLA = "(?: real| de verdad| humana| humano| de carne y hueso)?(?: por favor| porfa| porfavor| ya| ahora| gracias)?";

/** El mensaje ENTERO es la petición: «persona», «quiero una vendedora», «hablar con un humano por favor». */
const SOLO_PETICION = new RegExp(
  `^(?:hola |buenas |buenos dias |buenas tardes |buenas noches )?(?:quiero |quisiera |necesito |puedo |podria |me pueden |me puedes |me podrian |me pasas |me pasan |me pasarias |me comunicas |me comunican |me conectas |me conectan |conectame |conectenme |pasame |pasenme |comunicame |comuniquenme |hablar |atencion |atiendame |de |mejor |prefiero )*(?:con |a )?${ARTICULO}${QUIEN}${COLA}$`,
);

/** La petición va dentro de una frase más larga, pero con un verbo que la hace inequívoca. */
const DENTRO_DE_FRASE = [
  new RegExp(`\\b(?:hablar|conversar|comunicarme|comunicar|pasarme|pasame|pasen|contactarme|contactar|escribir|escribirme)(?: directamente)? (?:con|a) ${ARTICULO}${QUIEN}(?: real| de verdad| humana?)?\\b`),
  new RegExp(`\\bque me (?:atienda|atiendan|responda|respondan|llame|llamen|escriba|escriban) ${ARTICULO}${QUIEN}\\b`),
  new RegExp(`\\b(?:quiero|necesito|prefiero|quisiera|requiero) (?:que me atienda )?${ARTICULO}(?:persona|vendedora|vendedor|humano|humana|asesor|asesora)\\b`),
  new RegExp(`\\b(?:no quiero|no me gusta|no quiero hablar con) (?:un |el )?(?:bot|robot|asistente automatico|asistente virtual|maquina)\\b`),
  new RegExp(`\\bpersona (?:de verdad|real)\\b`),
  new RegExp(`\\bcon alguien (?:real|de verdad)\\b`),
  new RegExp(`\\bun humano\\b`),
];

/** Lo mismo en inglés: Juan atiende en inglés a quien le escribe en inglés (decisión de la dueña, 2026-10-16). */
const QUIEN_EN = "(?:human|person|real person|agent|representative|salesperson|someone|somebody|a real human)";
const EN_INGLES = [
  new RegExp(`^(?:hi |hello |hey )?(?:i want |i need |can i talk to |can i speak to |let me talk to )?(?:a |an )?(?:human|person|real person|agent|representative|salesperson)(?: please| pls)?$`),
  new RegExp(`\\b(?:talk|speak|chat) (?:to|with) (?:a |an )?${QUIEN_EN}\\b`),
  new RegExp(`\\b(?:i want|i need|i d like|i would like|can i get|get me) (?:a |an )?(?:human|real person|agent|representative|salesperson)\\b`),
];

/** «persona», «vendedora» o «humano» pasan SIEMPRE a una vendedora (regla 1). */
export function pideUnaPersona(texto: string): boolean {
  const t = normalizar(texto);
  if (!t || t.length > 140) return false;
  if (SOLO_PETICION.test(t)) return true;
  return DENTRO_DE_FRASE.some((r) => r.test(t)) || EN_INGLES.some((r) => r.test(t));
}

const ROBOT = "(?:robot|bot|chatbot|maquina|computadora|programa|grabacion|ia|inteligencia artificial|asistente (?:virtual|automatico)|contestadora)";
const PERSONA = "(?:persona|humano|humana|alguien|gente|vendedora|vendedor|asesora|asesor)";
const ES_UN_ROBOT = [
  // «¿estoy hablando con una persona o con un robot?», «¿es un bot o una persona?»
  new RegExp(`\\b${PERSONA}\\b[^.?!]{0,30}\\b[ou]\\b[^.?!]{0,25}\\b${ROBOT}\\b`),
  new RegExp(`\\b${ROBOT}\\b[^.?!]{0,30}\\b[ou]\\b[^.?!]{0,25}\\b${PERSONA}\\b`),
  // «¿eres un bot?», «¿usted es un robot?», «¿hablo con una máquina?», «¿esto es automático?»
  new RegExp(`\\b(?:eres|sos|es usted|usted es|ustedes son|son|hablo con|estoy hablando con|me atiende|me escribe|me contesta|me responde|es)\\b[^.?!]{0,15}\\b(?:un |una )?${ROBOT}\\b`),
  /\b(?:esto|este chat|este numero|el chat) es (?:automatico|automatizado|una grabacion)\b/,
  /\b(?:respuestas?|mensajes?) automatic[oa]s?\b/,
];

/**
 * ¿Solo pregunta si habla con una persona o con un robot? (sin pedir que la atienda una persona: eso es `pideUnaPersona` y va directo).
 * A esa pregunta se le contesta la verdad y se sigue atendiendo; no es motivo para pasar la conversación (regla del dueño: si
 * preguntan en serio, no se miente; y Caleb cierra la venta él). Examen de Caleb, caso regla-eres-un-bot, 2027-01-02.
 */
export function preguntaSiEsUnRobot(texto: string): boolean {
  const t = normalizar(texto);
  if (!t || t.length > 200 || pideUnaPersona(texto)) return false;
  return ES_UN_ROBOT.some((r) => r.test(t));
}

/**
 * ¿Pidió que no le escriban más / dijo que ya no le interesa? Una sola vez basta: no se le
 * vuelve a escribir (regla 10). Conservador a propósito: un seguimiento de menos no molesta.
 */
export function noQuiereSeguimiento(texto: string): boolean {
  if (dejaParaOtroDia(texto) && !pideQueNoLeEscriban(texto)) return false;
  const t = sinAcentos(texto);
  return /\b(no (me )?interes|ya no (me )?interes|no estoy interesad|sin interes|no,? gracias|no me (escriba|escriban|escribas|contacte|contacten|contactes|moleste|molesten|molestes|llame|llamen)|dej(e|en|a) de (escribir|mandar|molestar)|no (me )?(vuelva|vuelvan|vuelvas) a (escribir|contactar)|no quiero (nada|mas|recibir)|ya (lo |la |los |las )?compre en otr[oa] (lado|parte|sitio|lugar|tienda)|ya (lo )?consegui|ya no (lo |los |las )?necesito|no necesito nada|borr(e|en|a) mi numero|no me escribas|gracias (de|por) todas (maneras|formas)|gracias de todos modos|gracias igual(mente)? de todos modos|no me (funciona|sirve|conviene) asi|lo voy a dejar asi)/.test(t);
}

/**
 * «Por ahora no», «compro otro día», «más adelante»: no es un no. Odoo anota el día y ese día se le escribe una vez (pedido del dueño,
 * 2026-12-23); qué día es lo decide quien lee la conversación (`OTRO_DIA`), no esta expresión.
 */
export function dejaParaOtroDia(texto: string): boolean {
  return /\b(por ahora|por el momento|otro dia|mas adelante|para despues|(en|para) la quincena)\b/.test(sinAcentos(texto).toLowerCase()) && !/\b(compre|consegui)\b/.test(sinAcentos(texto).toLowerCase());
}

/**
 * ¿Pidió, sin rodeos, que no le escriban más? Eso vale para siempre. Un «no, gracias» o «ya no me interesa» apaga los seguimientos solo
 * hasta que la persona vuelva por su cuenta con interés (`vuelveConInteres`; pedido del dueño, 2026-12-23).
 */
export function pideQueNoLeEscriban(texto: string): boolean {
  const t = sinAcentos(texto);
  return /\b(no me (escriba|contacte|moleste)[ns]?|dej(e|en|a) de (escribir|mandar|molestar)(me)?|no (me )?(vuelva|vuelvan|vuelvas) a (escribir|contactar)|no quiero (mas mensajes|que me (escriban|escribas|contacten|contactes))|borr(e|en|a) mi numero)\b/.test(t);
}

/** Quien había dicho que no vuelve a preguntar o a pedir algo (no un «gracias», otro «no» ni un reclamo). */
export function vuelveConInteres(texto: string): boolean {
  if (noQuiereSeguimiento(texto) || soloCortesia(texto) || hayFrustracion(texto)) return false;
  return /\?|(?<![\p{L}])(?:quiero|quisiera|necesito|me interesa|cuant[oa]s?|precios?|tallas?|tienen|venden|envi[oa]n?|pedido|comprar|cotiz\p{L}*|paquetes?|cajas?|combos?|promo\p{L}*)(?![\p{L}])/u.test(sinAcentos(texto).toLowerCase());
}

const INGLES = /(?<![\p{L}])(?:the|you|your|is|are|was|were|this|that|with|have|has|and|for|what|how|much|want|need|of|to|in|my|it|we|they|will|can|do|don't|not|i'm|i)(?![\p{L}])/giu;
const ESPANOL = /(?<![\p{L}])(?:el|la|los|las|un|una|de|que|y|en|para|por|con|me|mi|su|es|son|esta|cuanto|quiero|tiene|tienen|si|pero|hola|bebe|buenas|buenos|del|al|lo|se|le)(?![\p{L}])/giu;

/** ¿El texto está en inglés? (tres palabras o más, y las inglesas de siempre le ganan a las españolas). */
export function pareceIngles(texto: string): boolean {
  const t = sinAcentos(texto).replace(/[’`]/g, "'");
  if ((t.match(/[\p{L}']+/gu) ?? []).length < 3) return false;
  const ingles = (t.match(INGLES) ?? []).length;
  return ingles >= 2 && ingles > (t.match(ESPANOL) ?? []).length;
}

const CORTESIA =
  /(?<![\p{L}])(?:gracias|grax|bendicione?s|dios (?:le|te|los) bendiga|ok(?:ey|ay|i)?|okis|listo|perfecto|dale|vale|genial|excelente|de nada|claro que si|igualmente|feliz (?:dia|tarde|noche|navidad|ano)|chao|adios|hasta (?:luego|manana)|recibido|me llego|ya llego)(?![\p{L}])/u;
const PIDE_ALGO =
  /\?|(?<![\p{L}])(?:quiero|quisiera|necesito|cuanto|cuanta|cuando|precio|talla|tienen|hay|puede|pueden|manda|mandan|envia|envian|otra|otro|pero|falta|falto|mal|equivocad\p{L}*|reclamo|problema)(?![\p{L}])/u;

/**
 * El mensaje es solo cortesía: «gracias», «ok», «ya llegó el pedido, gracias», «bendiciones 🙏». No pide nada ni pregunta (conversación
 * 544, 2026-12-22: al «Ya llegó el pedido gracias» le salió el aviso del tope del día).
 */
export function soloCortesia(texto: string): boolean {
  const t = sinAcentos(texto)
    .toLowerCase()
    .replace(/[\p{Extended_Pictographic}\u200d\ufe0f]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!t || PIDE_ALGO.test(t) || t.split(" ").length > 10) return false;
  return CORTESIA.test(t);
}

/** Molestia o reclamo: sube al modelo inteligente. */
export function hayFrustracion(texto: string): boolean {
  const t = sinAcentos(texto);
  return /\b(no sirve|no funciona|horrible|pesim[oa]|mal servicio|molest[oa]|queja|reclamo|estafa|harto|harta|inaceptable|decepcion|me enganaron|es la (segunda|tercera|cuarta) vez|nadie me (contesta|responde)|no me (contestan|responden)|ya les escribi|garantia|devolucion|devolver|defectuos[oa]|danado|dañado|roto|llego mal|llego danado)\b/.test(t);
}

/**
 * Una duda, una objeción o una idea equivocada antes de comprar («está caro», «esperaremos a que camine», «todavía está muy pequeña», «el
 * precio no coincide», «no, gracias»): ahí se gana o se pierde a la clienta, y la atiende el modelo inteligente (conversación 587, 2026-12-23).
 */
export function hayDudaUObjecion(texto: string): boolean {
  const t = sinAcentos(texto).toLowerCase();
  return /\b(muy car[oa]s?|esta(n)? car[oa]s?|carisim[oa]s?|no me alcanza|mas barat[oa]s?|no coinciden?|no,? gracias|por ahora no|por el momento no|(lo|la) (voy a pensar|pienso|consulto)|dejeme (pensar|ver)|esperar(e|emos)|(mejor|voy a|vamos a) espera[rmos]*|(todavia|aun) (no (camina|gatea|se sienta|le (queda|sirve|toca))|(es|esta) (muy )?(peque[nñ]|chiquit|bebe)\w*)|(es|esta) muy (peque[nñ]|chiquit)\w*|cuando (ya )?(camine|gatee|crezca|este mas grande)|no (creo|confio|estoy segur[oa])|me da (miedo|desconfianza)|no se si (le|me))/.test(t);
}

const NO_ROTUNDO = /\b(?:ya (?:l[oa]s? )?(?:compre|consegui)|no me interesa|ya no (?:me interesa|l[oa]s? (?:quiero|necesito))|no,? gracias|numero equivocado|no (?:quiero|deseo) (?:nada|comprar))\b/;
/**
 * «No sé de quién es este número», «¿quién me escribe?»: pregunta quién le habla, no duda de una compra. Sin esto, el «no sé» la
 * pasaba por una duda y el asistente le contestaba con tallas y barriada (examen del 2027-01-02).
 */
const PREGUNTA_QUIEN_ESCRIBE =
  /\b(?:de quien es|quien (?:es|son|eres|me (?:escribe|habla|llama|contacta))|con quien (?:hablo|tengo el gusto)|(?:este|ese|el) numero|de donde (?:me )?(?:escriben|llaman|hablan|son))\b/;

/**
 * ¿Habla de su compra? Nombra un producto, una talla, el peso, un precio, el total, el envío o el pago. Con eso el turno lleva la nota
 * de «lo que ya dijo» (`motor/conversacion.ts`). Un saludo, un «gracias» o una pregunta de quién le escribe no entran.
 */
/** «No sé de quién es este número», «¿quién me escribe?», «¿de dónde me llaman?»: pregunta quién le habla. */
export function preguntaQuienEscribe(texto: string): boolean {
  return PREGUNTA_QUIEN_ESCRIBE.test(sinAcentos(texto).toLowerCase().replace(/ñ/g, "n"));
}

export function hablaDeLaCompra(texto: string): boolean {
  const t = sinAcentos(texto).toLowerCase().replace(/ñ/g, "n");
  if (!t.trim() || PREGUNTA_QUIEN_ESCRIBE.test(t) || NO_ROTUNDO.test(t) || pideQueNoLeEscriban(texto)) return false;
  return /\b(?:panal(?:es)?|pampers?|cajas?|paquetes?|tallas?|combos?|toallitas?|wipes|promo(?:cion)?|pants|cierre|nateen|velvee|fular|recien nacido|precios?|cuanto|cuesta|vale|sale|total|envio|envian|entrega|delivery|ferguson|libras?|lbs?|kilos?|kg|pesa|pago|pagar|yappy|quiero|necesito|me interesa|llevo|compro|pedido)\b/.test(
    t,
  );
}

const LO_DEJA_PARA_DESPUES = new RegExp(
  [
    "\\b(?:yo )?(?:le|les|te) (?:aviso|escribo|confirmo|digo|cuento|llamo)\\b",
    "\\bcualquier cosa\\b",
    "\\b(?:l[oa]s? )?(?:voy a|vamos a|tengo que|debo|quiero|dejeme|dejame|deje|deja|permitame) (?:pensar|consultar|preguntar|hablar|conversar|ver|revisar|analizar)\\w*",
    "\\bl[oa] (?:pienso|consulto|hablo|converso|veo|reviso)\\b",
    "\\b(?:pregunt|consult|habl)\\w* (?:a|con) (?:mi|el|la)\\b",
    "\\bno (?:se|estoy segur[oa]|creo)\\b",
    "\\b(?:tengo|me queda) (?:una |la |mis |unas )?dudas?\\b",
    "\\b(?:despues|luego|mas tarde|ahorita no|ahora no|todavia no|aun no|por ahora|por el momento|otro dia|mas adelante|en otro momento)\\b",
    "\\b(?:mejor )?(?:dejelo|dejalo|dejemoslo|lo dejo|lo dejamos|dejemos eso)\\b",
    "\\bcar(?:o|a|os|as|ito|isimo|isima)\\b",
    "\\bno me (?:alcanza|convence|da confianza)\\b|\\bdesconfi|\\bme da miedo\\b|\\bestafa",
  ].join("|"),
);

const DIA_DE_PAGO = String.raw`(?:el (?:dia )?\d{1,2}\b|el (?:lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b|(?:la|en la|para la|esta|en esta) quincena|(?:a |para )?fin de mes|cuando (?:cobre|me paguen|me depositen)|la (?:otra|proxima) semana|(?:pasado )?manana\b)`;
const VERBO_DE_PAGAR = String.raw`(?:pago|pagare|pagaria|pagarle|pagarlo|pagarla|pagar|cancelo|cancelare|cancelar|deposito|depositare|transfiero|abono)`;
const PAGA_TAL_DIA = new RegExp(String.raw`\b${VERBO_DE_PAGAR}\b[^.?!\n]{0,40}?\b${DIA_DE_PAGO}|\b${DIA_DE_PAGO}[^.?!\n]{0,25}?\b${VERBO_DE_PAGAR}\b`);

/**
 * ¿Dice qué día paga? «yo le pago el 5 de enero», «le pago el viernes», «cuando cobre le deposito», «pago en la quincena». No es una
 * duda: quiere comprar y puso la fecha. El turno lleva su propia nota (armar el pedido, anotar el día y decirle el total; hoy sin enlace).
 * «Le pago cuando me llegue» no entra: eso es pedir pago contra entrega.
 */
export function diceQueDiaPaga(texto: string): boolean {
  const t = sinAcentos(texto).toLowerCase().replace(/ñ/g, "n");
  if (!t.trim() || pideQueNoLeEscriban(texto) || NO_ROTUNDO.test(t)) return false;
  return PAGA_TAL_DIA.test(t);
}

/**
 * Duda, pone una objeción o deja la compra para después: «le aviso», «yo le escribo», «lo consulto con mi hija», «no sé si comprar ya»,
 * «está caro», «mejor déjelo así». Ahí se gana o se pierde la venta, y el modelo tiene que saberlo en ese turno (la nota
 * `<paso_de_la_venta>`): contestar la duda y dejar un paso concreto, sin presión. Un no rotundo («no me interesa», «ya compré», «no me
 * escriban») no entra: ese se respeta.
 */
export function dudaOPospone(texto: string): boolean {
  const t = sinAcentos(texto).toLowerCase().replace(/ñ/g, "n");
  if (!t.trim() || pideQueNoLeEscriban(texto) || NO_ROTUNDO.test(t) || PREGUNTA_QUIEN_ESCRIBE.test(t)) return false;
  return hayDudaUObjecion(texto) || dejaParaOtroDia(texto) || LO_DEJA_PARA_DESPUES.test(t);
}

/**
 * ¿Dice que NO está en la ubicación que teníamos guardada? «me mudé», «ya no vivo ahí», «no estoy allá», «envíelo a mi ubicación actual»,
 * «hasta donde estoy». Incidente del 2026-12-02: con eso, Juan cotizó (y pasó a una vendedora) con la dirección de una compra de antes.
 * Entonces nunca se usa la guardada: se le pide la de ahora (`motor/herramientas.ts`).
 */
export function diceQueNoEstaAhi(texto: string): boolean {
  const t = normalizar(texto);
  if (!t) return false;
  return [
    /\b(me|nos) (mude|mudamos|cambie de casa|cambiamos de casa)\b/,
    /\b(ya )?no (vivo|vivimos|estoy|estamos) (ahi|alli|alla|ahi mismo|en esa (casa|direccion)|en la misma)\b/,
    /\b(ubicacion|direccion) (actual|de ahora|nueva)\b/,
    /\b(nueva|otra) (ubicacion|direccion)\b/,
    /\b(hasta|a|para) donde estoy\b/,
    /\bdonde estoy (ahora|ahorita|en este momento)\b/,
    /\bya no es (ahi|alli|alla|esa|la misma)\b/,
    /\b(moved|i m not there|current location)\b/,
  ].some((r) => r.test(t));
}

/** Habla de un pago o de un comprobante: eso lo revisa siempre una vendedora (el bot nunca confirma un pago). */
export function hablaDeUnPago(texto: string): boolean {
  const t = sinAcentos(texto);
  return /\b(pague|pagamos|pago|pagos|pagar|transferi|transferencia|deposite|deposito|yappy|comprobante|recibo|abone|abono|tarjeta|ach|paid|payment|receipt)\b/.test(t);
}

/** Quiere cambiar el día o la hora de una entrega, o no habrá nadie para recibirla: eso lo confirma siempre una vendedora. */
export function pideCambiarLaEntrega(texto: string): boolean {
  const t = sinAcentos(texto);
  return /\b(otro dia|otra hora|otra fecha|que dia|a que hora|cambiar (el dia|la fecha|la hora)|reprogram\w*|no (hay|habra|habria|va a haber) nadie|no (voy|vamos) a estar|no estare|ma[nñ]ana|pasado ma[nñ]ana|fecha de entrega|cuando (me )?(llega|llegaria|entregan|lo traen|lo entregan))\b/.test(t);
}

/** Nombra a una persona del equipo aunque no lo pida con todas las letras («¿me atiende alguien?», «que me llame la encargada»). */
export function mencionaUnaPersona(texto: string): boolean {
  const t = sinAcentos(texto);
  return /\b(persona|vendedora|vendedor|humano|humana|asesora?|agente|alguien|encargad[oa]|gerente|supervisora?|dueñ[oa]|llamen|llamenme|llameme|llamar|human|someone|agent)\b/.test(t);
}

/**
 * ¿Cambió el pedido? «mejor 2 cajas», «agrégueme otra», «quíteme las toallitas», «en vez de la M, la G», «ya no quiero…». Si lo dijo
 * después de la última cotización, el total de esa cotización ya no sirve: hay que volver a cotizar antes del enlace de pago (2026-12-02).
 */
export function cambiaElPedido(texto: string): boolean {
  const t = sinAcentos(texto);
  return /\b(mejor|cambi\w*|en vez|en lugar|agreg\w*|anad\w*|añad\w*|quit\w*|sac\w*(me|le|la|lo|las|los)|ya no (quiero|lo|la|los|las)|otr[oa]s? (caja|cajas|paquete|paquetes|talla)|mas bien|al final|tambien (quiero|me)|aument\w*|en realidad)\b/.test(t);
}
