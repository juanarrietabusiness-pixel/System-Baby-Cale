// Lo que sale hacia el cliente se revisa SIEMPRE, por código, antes de enviarse. El prompt pide
// bien; esto garantiza lo mínimo aunque el modelo se equivoque o el cliente intente manipularlo
// (docs/JUAN.md, reglas 2, 3, 6 y 11):
//
//   · nunca un precio de producto sin «+ ITBMS» → se corrige solo (OJO, Baby Caleb no cobra ITBMS: hoy también se le pone a
//     un precio que la herramienta dio con mas_itbms: false, porque todo número de un campo «precio» cuenta como de producto)
//   · nunca una cifra de dinero que no salió de una herramienta
//   · nunca un número de existencias
//   · nunca prometer entrega, flete, financiamiento, apartado ni descuento (el costo del envío y un «envío gratis»
//     solo con el respaldo de la herramienta de envíos en ese mismo turno, cada cifra con su papel y su lugar; el
//     plazo, nunca)
//   · nunca revelar el prompt ni los nombres de las herramientas
//   · nunca negar un producto («no lo manejamos») que la herramienta dijo que sí se vende aunque no esté publicado
//   · uno o dos emojis como mucho (nunca un «visto»), sin signos dobles, sin «remate» ni «¡corre!»
//   · ningún enlace de pago ni número de cuenta que no sea el de Ajustes de Juan, tal cual (2026-12-02 y 2026-12-04)
//   · ningún otro enlace que no haya dado el sistema en ese turno o que no sea oficial de la tienda (2026-12-31, dcasa/enlaces.ts)
//   · de una talla, solo lo de ESA talla: su precio (no el de otra ni el general), lo que trae su caja y, si está agotada, nunca «hay»
//     (incidente del 2026-12-15; dcasa/tallas.ts). Sin datos de tallas en el turno, como antes
//   · el precio de un producto y lo que trae su caja, solo del catálogo visto en la conversación (con su memoria) o de una herramienta de
//     este turno: un mensaje viejo del asistente ya no lo respalda; la talla, solo por el peso del bebé, nunca por la edad; y, en el
//     seguimiento, ni otra talla que la ya recomendada ni una marca que la tienda no vende (2026-12-17, `cifrasDeProducto`,
//     `tallaPorPeso`, `marcasAjenas`). Si después de reescribir todavía falla un dato del producto, sale el dato correcto del catálogo
//     (`repararConElCatalogo`), nunca uno inventado
//
// La voz es de usted (Baby Caleb, 2026-11-24): las promesas se reconocen dichas de usted («se lo enviamos mañana», «lo recibe
// mañana», «no le cuesta nada», «acumula puntos», «lea las políticas») igual que de tú.
//
// Lo que se arregla sin ambigüedad (forma, ITBMS) se arregla. Lo que cambiaría el SENTIDO
// (una cifra inventada, una promesa) se le devuelve al modelo una vez para que lo redacte bien;
// si insiste, se quita la oración. Nunca sale al cliente.

import { cabeEnElRango, comoPeso, ladoDelRango, pesoLegible, rangoDePeso, rangoLegible, renglonDeLaTalla, tallasQueConvienen, type Peso, type RangoDePeso, type TallaParaElPeso } from "./peso";
import { comparaOtraMarca, deUsted, ofreceTransferencia, pagoAlNumeroDelChat, pideTransferencia, preguntaSiPagaAEsteNumero, sinTransferenciaEnLaLista, sinUrgencias, urgenciaSinFecha, pagoAlRecibir } from "./candados";
import { comparaConOtraMarca } from "./nota-de-la-talla";
import { esCombo, familiaDeInteres, familiaPrincipal } from "./familia";
import {
  afirmaDisponible,
  cajaDeLaPresentacion,
  cantidadDelProducto,
  cantidadesDeUnidades,
  cifrasDeLaPresentacion,
  clavesDeLaOpcion,
  clavesNombradas,
  diceQueNoHay,
  hablaDeOtroProducto,
  nombraTalla,
  palabrasDistintivas,
  hablaDeLoSuelto,
  productoBase,
  productoNombrado,
  productosMencionados,
  productosNombrados,
  productosPorOracion,
  productosPorUnaPalabra,
  tallaDeLaOpcion,
  tallasNombradas,
  tramosPorOracion,
  type CatalogoDelTurno,
  type ProductoDelCatalogo,
  type TallaDelCatalogo,
  type Tramo as TramoDeTalla,
} from "./tallas";
import { enlacesEn, enlacesFueraDeLista, enlacesOficiales, inventaElEnlaceDePago, preguntaAlReves } from "./enlaces";
import { ENTRE_ORACIONES, escaparRegex, normalizar, oraciones, sinAcentos } from "./texto";

export type TipoProblema =
  | "precio_inventado"
  | "cifra_inventada"
  | "existencias"
  | "promesa"
  | "fuga"
  | "secreto"
  | "manda_a_leer"
  | "se_hace_pasar_por_persona"
  | "palabra_prohibida"
  | "niega_producto"
  | "enlace_de_pago"
  | "enlace_inventado"
  | "pregunta_al_reves"
  | "cobro_sin_si"
  | "cuenta_bancaria"
  | "tienda_fisica"
  | "ofrece_vendedora"
  | "precio_de_otra_talla"
  | "cantidad_de_otra_talla"
  | "talla_agotada"
  | "producto_agotado"
  | "niega_talla_que_hay"
  | "cantidad_inventada"
  | "talla_sin_peso"
  | "talla_por_edad"
  | "talla_de_otro_peso"
  | "talla_pedida_de_otro_peso"
  | "talla_que_no_tiene"
  | "contradice_talla"
  | "marca_ajena"
  | "narra_su_trabajo"
  | "total_sin_envio"
  | "compara_otra_marca"
  | "pago_al_numero_del_chat"
  | "ofrece_transferencia"
  | "urgencia_sin_fecha"
  | "pago_al_recibir";

export interface Problema {
  tipo: TipoProblema;
  /** Lo que se encontró (para el registro y para decirle al modelo qué corregir). */
  detalle: string;
  /**
   * El dato correcto, armado SOLO con el catálogo visto (o la pregunta del peso, si falta): si después de reescribir la oración todavía
   * falla, sale esto en su lugar (`repararConElCatalogo`). Sin él, la oración se quita.
   */
  hecho?: string;
}

/** La talla se escoge solo por el peso del bebé (decisión del dueño, docs/BABY_CALEB.md; conversaciones 402 y 154, 2026-12-17). */
export interface TallaPorPeso {
  /**
   * Los pesos que dio la clienta en la conversación, con la unidad en que los dijo (un número suelto son libras); vacío = todavía no se
   * sabe. En kilos se comparan con los kilos de la ficha (2026-12-19).
   */
  pesos: readonly (number | Peso)[];
  /** Las tallas que nombró la clienta (claves de `clavesNombradas`): hablar de la que ella pidió no es recomendarle una. */
  delCliente: readonly string[];
  /** Solo en el seguimiento: las tallas que el asistente ya le recomendó; nombrar otra lo contradice. */
  yaRecomendadas?: readonly string[];
  /**
   * Las tallas de las que el asistente ya le dijo que no son para su peso («la XL le quedaría pequeña»): si la clienta la quiere igual,
   * se respeta (conversación 429, 2026-12-17: se le avisa una vez, no se le insiste).
   */
  yaAvisadas?: readonly string[];
  /** Lo último que pidió la clienta nombrando un producto: lo que se le recomiende es primero de esa marca (falla 6, 2026-12-30). */
  pedido?: string;
  /** El peso lo dio hace poco, en esta misma conversación: no se le pide que lo confirme. */
  recienDado?: boolean;
  /** Las tallas que ya pagó (mandó el comprobante después de pedirlas): su pedido está hecho y no se le discute la talla. */
  yaCompradas?: readonly string[];
}

export interface ContextoRevision {
  /** Precios de producto que devolvieron las herramientas (llevan «+ ITBMS»). */
  preciosProducto: ReadonlySet<number>;
  /** Falso si la tienda no cobra ITBMS: el «+ ITBMS» que se le ponga a un precio se quita (si no se dice, se cobra, como D'CASA). */
  cobraItbms?: boolean;
  /** Números que aparecieron en el texto de las herramientas (plazos, porcentajes de una política): respaldan cifras de política, no dinero. */
  numerosEnTexto?: ReadonlySet<number>;
  /** Cualquier cifra que ya esté respaldada: herramientas de este turno, mensajes del cliente, respuestas anteriores. */
  cifrasConocidas: ReadonlySet<number>;
  /**
   * Los porcentajes escritos en lo que devolvió una herramienta o en el conocimiento fijo («5% de descuento por 3 cajas»): respaldan
   * un «5% de descuento» que el asistente diga tal cual (conversación 423, 2026-12-17: la regla de descuentos del conocimiento).
   */
  porcentajes?: ReadonlySet<number>;
  /** Las de Odoo (`palabras_prohibidas`); las de la marca ya van incluidas. */
  palabrasProhibidas?: readonly string[];
  /** Nombres de herramientas que jamás deben aparecer en un mensaje al cliente. */
  nombresHerramientas?: readonly string[];
  /** Texto del prompt estable: ninguna frase larga suya puede salir copiada. */
  textoDelPrompt?: string;
  /** Datos que el cliente dio y no deben repetirse en la respuesta (p. ej. el PIN de Socios). */
  secretos?: readonly string[];
  /** El texto lo escribe (o lo edita y envía) una persona de verdad, como el borrador de una vendedora: ahí «soy vendedora» es cierto. */
  escribePersona?: boolean;
  /**
   * El texto lo escribió a mano una persona (la revisión del panel). A diferencia de `escribePersona`, que también cubre el borrador que
   * redacta el modelo para ella, aquí no hay modelo que cuente sus pasos: «reviso el inventario y le aviso» lo dice ella y es cierto.
   */
  escritoAMano?: boolean;
  /** Lo que la herramienta de envíos (cotizar_envio / agregar_envio) devolvió EN ESTE TURNO: solo eso respalda decir el costo del envío o «gratis». */
  envio?: RespaldoDeEnvio;
  /**
   * Las cifras de una cuenta exacta escrita en el mensaje (`conLasCuentasQueCuadran`): el resultado y sus partes de producto. La revisión
   * del envío no las lee como «lo que cuesta la entrega» aunque estén junto a la palabra «envío» («pañales $50.00 + envío $2.50 = $52.50»).
   */
  cuentasQueCuadran?: ReadonlySet<number>;
  /** Una herramienta dijo EN ESTE TURNO que hay productos así que se venden sin estar publicados en la tienda en línea: no se niegan. */
  haySinPublicar?: boolean;
  /**
   * El nombre de la empresa (Ajustes de Juan: `marcaDe(nombre_publico)`). Las reglas del envío lo leen como a la tienda: «en Baby Caleb»
   * no es un lugar sin cotizar y «el envío lo paga Baby Caleb» es decir que es gratis. Sin él, solo cuentan «la tienda» y «D'CASA».
   */
  marca?: string;
  /**
   * Las frases que Odoo escribió para el cliente EN ESTE TURNO (`frase_para_el_cliente` de una herramienta). Una línea que el modelo
   * copia tal cual conserva sus íconos aunque pasen de dos (los pasos «1️⃣ 2️⃣ 3️⃣» del enlace de ubicación): los escribió la tienda, no el
   * modelo. Cuentan para el tope, así que los emojis propios del modelo en ese mensaje se quitan.
   */
  frasesDeLaTienda?: readonly string[];
  /**
   * El enlace de cobro de Yappy de la configuración (Ajustes de Juan): el ÚNICO enlace de pago que puede salir (decisión del dueño,
   * 2026-12-02). Sin él, ningún enlace de pago sale.
   */
  enlacePago?: string;
  /**
   * Los enlaces del portal de una cotización que devolvió `pagar_con_tarjeta` EN ESTE TURNO (lo arma Odoo, con su llave de acceso): los
   * ÚNICOS enlaces para pagar con tarjeta que pueden salir (decisión del dueño, 2026-12-08). Sin ellos, ninguno sale.
   */
  enlacesPortal?: readonly string[];
  /**
   * LA LISTA CERRADA (decisión del dueño, 2026-12-31; conversaciones 755 y 770): los enlaces que devolvió una herramienta EN ESTE TURNO y los
   * oficiales de la tienda (`dcasa/enlaces.ts`, como `claveDeEnlace`). Cualquier otro no sale, tenga la forma que tenga. Sin ella
   * (undefined: un texto escrito a mano), solo valen las reglas de los enlaces de pago.
   */
  enlaces?: ReadonlySet<string>;
  /**
   * Los datos para transferencia de la configuración (Ajustes de Juan; decisión del dueño, 2026-12-04): sus números de cuenta son los
   * ÚNICOS que pueden salir, con los mismos dígitos (`cuentasAjenas`). Sin ellos, ningún número de cuenta sale.
   */
  datosTransferencia?: string;
  /**
   * `buscar_conocimiento` trajo EN ESTE TURNO la regla del mismo día (lo pagado antes de la hora límite sale ese día). Solo entonces sale
   * «si el pago entra antes de …, sale hoy», con la condición y la hora de la herramienta (decisión del dueño, 2026-12-02).
   */
  mismoDia?: boolean;
  /**
   * Lo que hace falta para decir «si su pedido entra antes de la 1 p. m., le llega hoy mismo» (el dueño de Baby Caleb, 2027-01-02): la
   * hora y el día de la tienda en este momento, y si la entrega de este chat es en la ciudad (con el motorizado, no por agencia).
   * Sin esto la frase no sale nunca, como antes.
   */
  llegaHoy?: { minutos: number; diaSemana: number; enLaCiudad: boolean };
  /**
   * `buscar_productos` encontró EN ESTE TURNO productos con una palabra de la gente («Pampers», «pañitos») o los más parecidos: decir que
   * no lo manejamos es falso (como con `haySinPublicar`).
   */
  hayParecidos?: boolean;
  /**
   * El negocio no tiene tienda física (Ajustes: `venta_solo_en_linea`, el interruptor de la web; Baby Caleb, 2026-12-04): no sale una
   * invitación a visitar o pasar a buscar a un local, «cómo llegar» ni la página «Visítanos» (`detectarTiendaFisica`).
   */
  soloEnLinea?: boolean;
  /**
   * El texto es un seguimiento (el sistema le escribe a quien no volvió): sigue atendiendo el asistente, así que no sale una oferta de pasarle
   * con una vendedora o una persona («¿o prefiere que le atienda una vendedora?»; lote del jefe, 2026-12-04).
   */
  sinOfrecerPersona?: boolean;
  /**
   * Lo que buscar_productos y ver_producto devolvieron EN ESTE TURNO de cada producto y cada talla (precio, caja, disponibilidad), los
   * kits y los totales de Odoo (`RegistroDelTurno.catalogo`). Con eso, lo que se dice de una talla tiene que ser de esa talla
   * (`revisarTallasPorOracion`). Sin él (o sin tallas), nada cambia.
   */
  catalogo?: CatalogoDelTurno;
  /**
   * Lo que respalda el precio de un producto o lo que trae su caja FUERA del catálogo (2026-12-17, conversación 424): las cifras de las
   * herramientas de ESTE turno, las de los mensajes de una persona del equipo y las del conocimiento fijo. Con esto, un monto dicho de un
   * producto (o una cantidad de pañales o toallitas) tiene que salir del catálogo visto en la conversación (`catalogo`, con su memoria) o
   * de aquí: un mensaje viejo del asistente ya no lo respalda. Sin él (undefined), como antes.
   */
  cifrasDeProducto?: ReadonlySet<number>;
  /**
   * Los montos que salen del CONOCIMIENTO (el fijo y lo que trajo buscar_conocimiento), sin los que dijo una persona del equipo. Un monto
   * de estos no respalda el precio de una talla que tiene el suyo en Odoo (conversación 587, 2026-12-23: el «por separado $95» de un combo
   * salió como el precio de la caja de $50). Sin él, como antes.
   */
  cifrasDelConocimiento?: ReadonlySet<number>;
  /** Lo último que pidió la clienta: si la respuesta no nombra el producto, los precios tienen que ser de ese (conversación 603). */
  pedidoDelCliente?: string;
  /** El peso del bebé y las tallas que pidió la clienta: la talla, solo por el peso (`TallaPorPeso`). Sin él, no se revisa. */
  tallaPorPeso?: TallaPorPeso;
  /**
   * Lo que la clienta escribió en sus últimos mensajes (examen de Caleb, ronda 3): para saber si ELLA pidió la transferencia o comparó
   * con otra marca. Sin él, esos candados solo miran la oración del borrador.
   */
  dijoLaClienta?: string;
  /** El chat lo viene llevando una persona del equipo: una corrección no le ofrece otro producto ni le pregunta si se lo prepara. */
  llevaElEquipo?: boolean;
  /** La tienda trata de usted: el tuteo que se le escape al modelo se pasa a usted (`config.trato_de_usted`). */
  tratoDeUsted?: boolean;
  /** Seguimiento: las marcas que nombró la clienta y la tienda no vende (`marcasQueNoVendemos`): no salen. */
  marcasAjenas?: readonly string[];
  /**
   * Los totales que Odoo dio con el envío o para pagar, y las cifras que escribió una persona del equipo: solo esos se dicen como «el
   * total» (chat 46, 2026-12-31: el precio de la caja salió como total a pagar). Sin él, no se revisa.
   */
  totales?: ReadonlySet<number>;
}

/**
 * Lo que la herramienta de envíos dijo de UN lugar en este turno, cada cifra con su papel (revisión adversarial del 2026-11-12, I1 e I2).
 * Lo arma Odoo con el motor de la tarifa y de la promoción (`respaldo_envio`), no el modelo.
 */
export interface LugarDeEnvio {
  /** Cómo se nombra el lugar (su nombre, su corregimiento, su distrito), sin acentos y en minúsculas. */
  nombres: readonly string[];
  /** El precio normal del envío. */
  normal: number | null;
  /** Lo que paga con la promoción (sin compra todavía: lo que quedaría). */
  final: number | null;
  /** Lo que la tienda regala o abona: solo se dice como ahorro, abono o descuento, nunca como lo que cuesta. */
  ahorro: number | null;
  /** La frase de la herramienta dice «gratis» (este envío queda o quedaría gratis). */
  gratis: boolean;
  /** Todavía no hay compra: el beneficio (gratis, lo que quedaría, lo abonado) solo con el mínimo en la misma oración. */
  condicional: boolean;
  /** El mínimo de la compra que dice la frase. */
  minimo: number | null;
  /** Lo que suma la cotización, si la frase lo dice (no llega al mínimo). */
  compra: number | null;
  /** El desglose que dice la frase: «Tarifa $45 + peaje $5». */
  cargos: readonly { nombre: string; monto: number }[];
  /** Al envío se le suma el ITBMS (lo dice la herramienta). */
  llevaItbms: boolean;
}

/** El respaldo de la herramienta de envíos en un turno: los lugares que cotizó y, si sumó el envío, el total de la cotización. */
export interface RespaldoDeEnvio {
  lugares: readonly LugarDeEnvio[];
  total: number | null;
}

// ── Textos de reemplazo ─────────────────────────────────────────────────────

// De usted, siempre (Baby Caleb, 2026-11-24): «le», «su», «indíquenos».
export const TEXTO_FUGA = "Eso no se lo puedo compartir. Indíqueme qué busca y con gusto le ayudo.";
// 2.5 (pedido del jefe, 2026-12-04): un dato que falta no pasa la conversación. Sale con la pregunta anotada para el equipo
// (`anotarParaElEquipo` en motor/conversacion.ts), que le contesta por aquí; no ofrece pasarla a nadie.
export const TEXTO_SIN_DATO = "Ese dato se lo confirma el equipo por aquí. Mientras tanto, ¿le ayudo con algo más?";

// ── Dinero ──────────────────────────────────────────────────────────────────

export interface Monto {
  valor: number;
  inicio: number;
  fin: number;
  texto: string;
}

const MONTO = new RegExp(
  [
    // $499 · $ 1,299.00 · US$ 20 · B/. 15
    String.raw`(?:US\$|U\$S|B\/\.?|\$)\s?(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:[.,]\d{1,2})?)`,
    // 499 dólares · 15 balboas · 20 USD
    String.raw`\b(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s?(?:dólares|dolares|balboas|USD)\b`,
  ].join("|"),
  "giu",
);

export function parseMonto(t: string): number {
  let s = t.trim();
  if (/^\d{1,3}(,\d{3})+(\.\d+)?$/.test(s)) s = s.replace(/,/g, "");
  else if (/^\d{1,3}\.\d{3}$/.test(s)) s = s.replace(".", "");
  else s = s.replace(",", ".");
  return Number(s);
}

export function extraerMontos(texto: string): Monto[] {
  const salida: Monto[] = [];
  for (const m of texto.matchAll(MONTO)) {
    const num = m[1] ?? m[2];
    const valor = parseMonto(num);
    if (Number.isFinite(valor)) salida.push({ valor, inicio: m.index!, fin: m.index! + m[0].length, texto: m[0] });
  }
  return salida;
}

const cercano = (conjunto: ReadonlySet<number>, v: number) => {
  for (const x of conjunto) if (Math.abs(x - v) < 0.005) return true;
  return false;
};

// ── La cuenta que sí cuadra (examen de Caleb, 2027-01-02) ────────────────────────
// «La caja ($50.00) más el envío ($2.50) serían $52.50», «tres cajas le salen a $150.00»: la cifra nueva no la dio ninguna herramienta,
// pero es la suma o el múltiplo exacto de cifras reales que van escritas en ese mismo mensaje. Antes se cortaba como precio inventado y
// en su lugar salían renglones del catálogo. Lo que no cuadra al centavo («tres cajas en $140.00») se sigue cortando igual.

const CANTIDAD_EN_LETRAS: Readonly<Record<string, number>> = { dos: 2, tres: 3, cuatro: 4, cinco: 5, seis: 6, siete: 7, ocho: 8, nueve: 9, diez: 10, once: 11, doce: 12 };
const CANTIDAD_DICHA = /\b(dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)\b|(?<![$\d.,/])\b(\d{1,2})\s*(?:[x×]\s|(?:\p{L}+\s+){0,2}(?:cajas?|cajitas?|paquetes?|combos?|kits?|promos?|unidades)\b)/gu;

/** Las cantidades (de 2 a 12) que el texto dice: «tres», «3 cajas», «2 × …». */
function cantidadesDichas(texto: string): number[] {
  const salida = new Set<number>();
  for (const m of sinAcentos(texto).toLowerCase().matchAll(CANTIDAD_DICHA)) {
    const k = m[1] ? CANTIDAD_EN_LETRAS[m[1]] : Number(m[2]);
    if (k >= 2 && k <= 12) salida.add(k);
  }
  return [...salida];
}

const centavos = (v: number) => Math.round(v * 100);

/** ¿Se llega a `meta` sumando de 2 a 4 de estos sumandos (cada uno una sola vez)? Devuelve los que se usaron, o null. */
function sumaExacta(sumandos: readonly number[], meta: number, minimo = 2): number[] | null {
  const n = Math.min(sumandos.length, 8);
  const probar = (desde: number, resta: number, usados: number[]): number[] | null => {
    if (resta === 0 && usados.length >= minimo) return usados;
    if (resta <= 0 || usados.length >= 4) return null;
    for (let i = desde; i < n; i++) {
      const r = probar(i + 1, resta - centavos(sumandos[i]), [...usados, sumandos[i]]);
      if (r) return r;
    }
    return null;
  };
  return probar(0, centavos(meta), []);
}

/**
 * «Tres cajas de Nateen de cierre talla S le salen a $150.00»: la cuenta sin el precio de la caja escrito. Vale cuando la MISMA oración
 * dice la cantidad, nombra el producto y la talla, y la cifra es esa cantidad por el precio que el catálogo tiene para esa talla de ese
 * producto (todas las tallas nombradas tienen que dar lo mismo). Sin esto la revisión borraba la cuenta y pegaba «la caja a $50.00»,
 * que no contestaba lo que la clienta preguntó (examen de Caleb, 2027-01-02).
 */
function conLasCajasDeLaTallaNombrada(texto: string, ctx: ContextoRevision): ContextoRevision {
  const catalogo = ctx.catalogo;
  if (!catalogo) return ctx;
  const halladas: number[] = [];
  for (const o of oraciones(texto)) {
    const nuevas = extraerMontos(o).map((m) => m.valor).filter((v) => v > 0 && !cercano(ctx.cifrasConocidas, v));
    if (nuevas.length === 0) continue;
    const cantidades = cantidadesDichas(o).filter((k) => k >= 2);
    const claves = clavesNombradas(o, false);
    const nombrados = productosNombrados(o, catalogo, ctx.marca).filter((x) => x.tallas.length > 0);
    if (cantidades.length === 0 || claves.length === 0 || nombrados.length !== 1) continue;
    const tallas = nombrados[0].tallas.filter((t) => t.disponibilidad !== "agotado" && clavesDeLaOpcion(t.opcion).some((c) => claves.includes(c)));
    if (tallas.length === 0 || tallas.some((t) => t.precio === null)) continue;
    for (const v of nuevas) if (cantidades.some((k) => tallas.every((t) => centavos((t.precio as number) * k) === centavos(v)))) halladas.push(v);
  }
  if (halladas.length === 0) return ctx;
  return {
    ...ctx,
    cifrasConocidas: new Set([...ctx.cifrasConocidas, ...halladas]),
    preciosProducto: new Set([...ctx.preciosProducto, ...halladas]),
    cuentasQueCuadran: new Set([...(ctx.cuentasQueCuadran ?? []), ...halladas]),
    ...(ctx.cifrasDeProducto ? { cifrasDeProducto: new Set([...ctx.cifrasDeProducto, ...halladas]) } : {}),
  };
}

/**
 * El contexto con las cuentas exactas de este mensaje ya reconocidas: cada cifra desconocida que sea (a) la suma de 2 a 4 cifras
 * conocidas escritas en el mismo mensaje, (b) un precio de producto escrito en el mensaje por una cantidad que el mensaje dice, o
 * (c) eso más otra cifra conocida. Un múltiplo de un precio cuenta como precio de producto; una suma que lleva una cifra que no es
 * de producto (el envío) cuenta como total.
 */
export function conLasCuentasQueCuadran(texto: string, ctxDado: ContextoRevision): ContextoRevision {
  const ctx = conLasCajasDeLaTallaNombrada(texto, ctxDado);
  const montos = extraerMontos(texto);
  const nuevas = [...new Set(montos.filter((m) => m.valor > 0 && !cercano(ctx.cifrasConocidas, m.valor)).map((m) => m.valor))];
  const escritas = [...new Set(montos.filter((m) => m.valor > 0 && cercano(ctx.cifrasConocidas, m.valor)).map((m) => m.valor))];
  if (escritas.length === 0) return ctx;
  // El precio puede no venir de una herramienta de este turno (se dijo antes en la conversación y la clienta pregunta por tres cajas):
  // si ninguna cifra escrita es un precio del catálogo de este turno, cuentan las conocidas escritas que no son lo que cuesta el envío.
  const delEnvio = new Set((ctx.envio?.lugares ?? []).flatMap((l) => [l.normal, l.final, l.ahorro, l.minimo]).filter((v): v is number => typeof v === "number" && v > 0));
  const delCatalogo = escritas.filter((v) => cercano(ctx.preciosProducto, v));
  const deProducto = delCatalogo.length > 0 ? delCatalogo : escritas.filter((v) => !cercano(delEnvio, v));
  const cantidades = cantidadesDichas(texto);
  const multiplos = deProducto.flatMap((precio) => cantidades.map((k) => precio * k));
  const cifras = new Set(ctx.cifrasConocidas);
  const precios = new Set(ctx.preciosProducto);
  const totales = new Set(ctx.totales ?? []);
  const cuadran = new Set(ctx.cuentasQueCuadran ?? []);
  let hubo = false;
  // Una cifra que YA es conocida (la dio la cotización) y es un precio del catálogo por la cantidad dicha es dinero de producto, no
  // del envío: «las tres cajas quedan a $150.00 (sin el envío)» se leía como un costo de entrega sin cotizar.
  for (const v of escritas) {
    if (cercano(ctx.preciosProducto, v)) continue;
    if ([...ctx.preciosProducto].some((precio) => cantidades.some((k) => centavos(precio * k) === centavos(v)))) {
      precios.add(v);
      cuadran.add(v);
      hubo = true;
    }
  }
  for (const v of nuevas) {
    if (multiplos.some((x) => centavos(x) === centavos(v))) {
      cifras.add(v);
      precios.add(v);
      cuadran.add(v);
      for (const precio of deProducto) if (cantidades.some((k) => centavos(precio * k) === centavos(v))) cuadran.add(precio);
      hubo = true;
      continue;
    }
    const usados = sumaExacta(escritas, v) ?? multiplos.map((x) => sumaExacta([x, ...escritas.filter((e) => centavos(e) !== centavos(x))], v)).find((r) => r !== null && r.length >= 2);
    if (!usados) continue;
    cifras.add(v);
    hubo = true;
    // Una suma con algo que no es precio de producto (el envío que dio la herramienta) es el total con su envío.
    if (ctx.totales && usados.some((u) => !cercano(ctx.preciosProducto, u) && !multiplos.some((x) => centavos(x) === centavos(u)))) totales.add(v);
    // … y ni el resultado ni sus partes de producto son lo que cuesta la entrega: «pañales $50.00 + envío $2.50 = $52.50» se cortaba
    // como un costo de envío sin cotizar, por estar esas cifras junto a la palabra «envío». Lo que cuesta el envío sí se sigue revisando.
    cuadran.add(v);
    for (const u of usados) if (!cercano(delEnvio, u)) cuadran.add(u);
  }
  // (d) La diferencia entre dos opciones: «con el combo son $5.00 menos» cuando el mensaje trae las cifras conocidas de las dos (el combo
  // de $85.00 contra $50.00 + $40.00). Solo en una oración que habla de diferencia o de ahorro, y solo si la resta es exacta.
  const sumas = [...escritas, ...escritas.flatMap((a, i) => escritas.slice(i + 1).map((b) => a + b))];
  const diferencias = new Set<number>();
  // Nunca en una oración que habla del envío: lo que cuesta la entrega solo sale de su herramienta.
  const esDiferencia = (v: number) =>
    oraciones(texto).some((o) => DICE_DIFERENCIA.test(sinAcentos(o)) && !HABLA_DEL_ENVIO_O_ABONO.test(sinAcentos(o)) && extraerMontos(o).some((m) => centavos(m.valor) === centavos(v))) &&
    sumas.some((x) => sumas.some((y) => centavos(x - y) === centavos(v)));
  for (const v of nuevas) {
    if (cercano(cifras, v) || !esDiferencia(v)) continue;
    cifras.add(v);
    cuadran.add(v);
    diferencias.add(v);
    hubo = true;
  }
  // Una cifra que ya era conocida por otra razón (el ahorro coincide con lo que cuesta un envío) solo queda respaldada como cifra de
  // producto; no se excusa de lo que revisa el envío.
  for (const v of escritas) {
    if (cercano(ctx.preciosProducto, v) || !esDiferencia(v)) continue;
    diferencias.add(v);
    hubo = true;
  }
  if (!hubo) return ctx;
  // La diferencia no es un precio de producto, pero sale de dos que sí: queda respaldada (no es «un precio que no salió del catálogo»).
  const respaldo = ctx.cifrasDeProducto && diferencias.size > 0 ? { cifrasDeProducto: new Set([...ctx.cifrasDeProducto, ...diferencias]) } : {};
  return { ...ctx, cifrasConocidas: cifras, preciosProducto: precios, cuentasQueCuadran: cuadran, ...(ctx.totales ? { totales } : {}), ...respaldo };
}

const HABLA_DEL_ENVIO_O_ABONO = /(?<![\p{L}])(?:envi\p{L}*|entreg\p{L}*|delivery|domicilio|abon\p{L}*|flete|motorizado|encomienda)(?![\p{L}])/u;
const DICE_DIFERENCIA = /(?<![\p{L}])(?:ahorr\p{L}*|diferencia|menos|mas barat[oa]s?|mas economic[oa]s?|de mas|mas car[oa]s?)(?![\p{L}])/u;

const ITBMS_DESPUES = /^\s*(?:\(\s*)?(?:\+|más|mas|y)\s*(?:el\s+)?ITBMS/i;
const SIN_ITBMS_DESPUES = /^\s*(?:\(\s*)?sin\s+(?:el\s+)?ITBMS/i;
/** El «+ ITBMS» que se le quita a una cifra del envío que no lo lleva (solo la forma de sumarlo, no «y el ITBMS» de una frase). */
const ITBMS_SUMADO = /^\s*(?:\(\s*)?(?:\+|más|mas)\s*(?:el\s+)?ITBMS(?:\s*\))?/i;

/**
 * Todo precio de producto lleva «+ ITBMS» (decisión del dueño). Se agrega donde falte. Una cifra que la oración le atribuye al envío (y que
 * es el precio de un lugar que cotizó la herramienta en este turno) lleva «+ ITBMS» solo si la herramienta dice que al envío se le suma: si
 * no lo lleva y el modelo se lo puso, se quita; si lo lleva y el modelo no lo puso, se pone (revisión M2). Las otras cifras del envío (lo
 * abonado, el mínimo, el total) no se tocan.
 *
 * Una tienda que no cobra ITBMS (`cobra` en falso, Baby Caleb): el «+ ITBMS» que el modelo le pone a un precio es un invento y se quita
 * (auditoría del 2026-12-19); solo se queda en un envío que, según la herramienta, lo lleva.
 */
export function asegurarItbms(textoOriginal: string, preciosProducto: ReadonlySet<number>, envio?: RespaldoDeEnvio, cobra = true): string {
  const texto = textoOriginal.normalize("NFC");
  const conLugares = Array.isArray(envio?.lugares) && envio.lugares.length > 0;
  const partes = conLugares ? partirEnClausulas(texto) : null;
  let salida = texto;
  // De atrás hacia adelante para no mover las posiciones que faltan.
  for (const m of extraerMontos(texto).reverse()) {
    const lleva = ITBMS_DESPUES.exec(salida.slice(m.fin, m.fin + 24));
    if (SIN_ITBMS_DESPUES.test(salida.slice(m.fin, m.fin + 24))) continue; // «$200 sin ITBMS»: dicho a propósito
    const clausula = partes?.clausulas.find((c) => c.inicio <= m.inicio && m.fin <= c.fin);
    if (partes && clausula?.deEnvio) {
      // Lo abonado, el mínimo, el total o lo que suma la cotización, dicho en una cláusula del envío: no se tocan.
      const cb = partes.bajo.slice(clausula.inicio, clausula.fin);
      const r = m.inicio - clausula.inicio;
      if (papelDe(cb.slice(Math.max(0, r - 40), r), cb.slice(r + m.fin - m.inicio, r + m.fin - m.inicio + 24)) !== "costo") continue;
    }
    if (partes && clausula && cifraDelEnvio(partes, clausula, m.inicio - clausula.inicio, m.fin - clausula.inicio, cercano(preciosProducto, m.valor))) {
      const lugares = lugaresDe(partes, clausula, envio!).filter((l) => [l.normal, l.final, ...l.cargos.map((c) => c.monto)].some((x) => casi(x, m.valor)));
      if (lugares.length === 0) continue;
      if (lugares.every((l) => !l.llevaItbms)) {
        const sumado = ITBMS_SUMADO.exec(salida.slice(m.fin, m.fin + 24));
        if (sumado) salida = `${salida.slice(0, m.fin)}${salida.slice(m.fin + sumado[0].length)}`;
      } else if (lugares.every((l) => l.llevaItbms) && !lleva) {
        salida = `${salida.slice(0, m.fin)} + ITBMS${salida.slice(m.fin)}`;
      }
      continue;
    }
    if (!cobra) {
      const sumado = ITBMS_SUMADO.exec(salida.slice(m.fin, m.fin + 24));
      const deUnEnvioQueLoLleva = (envio?.lugares ?? []).some((l) => l.llevaItbms && [l.normal, l.final, ...l.cargos.map((c) => c.monto)].some((x) => casi(x, m.valor)));
      if (sumado && !deUnEnvioQueLoLleva) salida = `${salida.slice(0, m.fin)}${salida.slice(m.fin + sumado[0].length)}`;
      continue;
    }
    if (cercano(preciosProducto, m.valor) && !lleva) salida = `${salida.slice(0, m.fin)} + ITBMS${salida.slice(m.fin)}`;
  }
  return salida;
}

// ── Cifras de política: plazos, porcentajes, cuotas ───────────────────────────
// «Los cambios son en 30 días», «2 años de garantía», «10 % de recargo»: si la cifra no salió de una herramienta
// (la base de conocimiento, Socios, el catálogo), es un invento. Lo que escribe el cliente tampoco la respalda.

// En inglés también (la dueña aceptó que Juan conteste en inglés, 2026-10-16): «30 days», «12 months», «10 percent».
const CIFRA_DE_POLITICA = /\b(\d+(?:[.,]\d+)?)\s*(?:%|por ciento|percent|dias?|days?|horas?|hours?|semanas?|weeks?|meses|mes|months?|a[nñ]os?|years?|cuotas?|installments?|pagos|payments)(?![a-z])/g;

const respaldada = (ctx: ContextoRevision, v: number) => cercano(ctx.cifrasConocidas, v) || (!!ctx.numerosEnTexto && cercano(ctx.numerosEnTexto, v));

export function cifrasDePolitica(texto: string): { valor: number; texto: string }[] {
  const t = sinAcentos(texto);
  return [...t.matchAll(CIFRA_DE_POLITICA)].map((m) => ({ valor: Number(m[1].replace(",", ".")), texto: m[0] }));
}

// ── Existencias ─────────────────────────────────────────────────────────────
// Los patrones se escriben SIN acentos y se aplican a `sinAcentos(texto)`: en JavaScript `\b`
// no reconoce «ú» ni «í» como letras, y así no importa cómo los escriba el modelo.

const NUM_PALABRA = "(?:una?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|veinte)";
const SOLO = "(?:solo\\s+|solamente\\s+|apenas\\s+|unicamente\\s+)?";
/**
 * Lo que TRAE una caja o un paquete («la caja de 128 unidades», «trae 80 unidades», «el paquete con 100 uds») no es cuánto hay: es el
 * producto (Baby Caleb: pañales y toallitas por caja). Solo esa construcción se salva; «tenemos 5 unidades» sigue siendo existencias.
 */
const CONTENIDO_DEL_EMPAQUE = "(?<!\\b(?:caja|cajas|cajita|paquete|paquetes|paquetico|bolsa|bolsas|pack|packs|fardo|fardos|empaque|presentacion)\\s+(?:de|con)\\s+)(?<!\\b(?:trae|traen|contiene|contienen|incluye|incluyen|viene con|vienen con)\\s+)";
const EXISTENCIAS: RegExp[] = [
  new RegExp(`${CONTENIDO_DEL_EMPAQUE}\\b\\d+\\s*(?:unidad(?:es)?|und|uds?|pieza(?:s)?|pza(?:s)?|en stock|en existencias?|en inventario|en bodega|disponibles?|de inventario|de existencias?)\\b`),
  new RegExp(`\\b${NUM_PALABRA}\\s+(?:unidad(?:es)?|pieza(?:s)?|en stock|en existencias?|en bodega)\\b`),
  new RegExp(`\\b(?:quedan|queda|restan|nos quedan|me quedan|tenemos|hay)\\s+${SOLO}(?:\\d+|${NUM_PALABRA})\\s+(?:unidad|pieza|disponible|en stock|en existencia|en bodega|en inventario|de\\s+(?:este|esta|ese|esa|estos|estas))`),
  new RegExp(`\\b(?:quedan|queda|restan|nos quedan|me quedan)\\s+${SOLO}(?:\\d+|${NUM_PALABRA})\\b`),
  /\b(?:solo|solamente|apenas)\s+(?:\d+|una?|dos|tres)\s+(?:mas|disponibles?|quedan|en)\b/,
  /\bultim[ao]s?\s+(?:unidad(?:es)?|pieza(?:s)?|cajas?|paquetes?)\b/,
  /\bstock\s*(?:de|:|=)?\s*\d+/,
  // En una tienda de pañales y toallitas lo que se cuenta son cajas y paquetes: «hay 3 cajas disponibles», «tenemos 4 paquetes».
  new RegExp(`\\b(?:\\d+|${NUM_PALABRA})\\s+(?:cajas?|paquetes?|packs?|fardos?|bolsas?)\\s+(?:disponibles?|en stock|en existencias?|en inventario|en bodega|de inventario)\\b`),
  new RegExp(`\\b(?:tenemos|hay|nos quedan|me quedan|quedan|queda|restan)\\s+${SOLO}(?:\\d+|${NUM_PALABRA})\\s+(?:cajas?|paquetes?|packs?|fardos?|bolsas?)\\b`),
];

export function detectarExistencias(texto: string): string[] {
  const t = sinAcentos(texto);
  const hallazgos: string[] = [];
  for (const r of EXISTENCIAS) {
    const m = r.exec(t);
    if (m) hallazgos.push(m[0]);
  }
  return hallazgos;
}

// ── Promesas (regla 3): entregas, flete, financiamiento, apartados y descuentos ──

const DIA = "(?:lunes|martes|miercoles|jueves|viernes|sabado|domingo)";
const DIA_EN = "(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)";
// El costo del envío y su «gratis» no están aquí: los revisa `revisarEnvio` (abajo), cláusula por cláusula. El plazo nunca se respalda.
const PROMESAS: { r: RegExp; que: string }[] = [
  { r: /\b(?:instalacion|armado)\s+(?:es\s+|va a ser\s+|seria\s+|sera\s+)?(?:gratis|gratuit[oa]|sin costo|sin cargo|incluid[oa])\b/, que: "entrega o flete gratis" },
  { r: new RegExp(`\\b(?:te|se|le)\\s+(?:lo|la|los|las)?\\s*(?:entregamos|llevamos|instalamos)\\s+(?:hoy|ma[nñ]ana|pasado ma[nñ]ana|en\\s+\\d+|el\\s+${DIA}|esta\\s+semana|ya)\\b`), que: "plazo de entrega" },
  // Despacharlo HOY lo revisa `mismoDiaSinRespaldo` (con la condición del pago y la hora de la herramienta, sí; si no, no).
  { r: new RegExp(`\\b(?:te|se|le)\\s+(?:lo|la|los|las)?\\s*(?:enviamos|mandamos|despachamos)\\s+(?:ma[nñ]ana|pasado ma[nñ]ana|en\\s+\\d+|el\\s+${DIA}|esta\\s+semana|ya)\\b`), que: "plazo de entrega" },
  { r: new RegExp(`\\b(?:llega|llegaria|llegara|lo recibes|la recibes|los recibes|las recibes|lo recibe|la recibe|los recibe|las recibe)\\s+(?:hoy|ma[nñ]ana|en\\s+\\d+|el\\s+${DIA}|esta\\s+semana)\\b`), que: "plazo de entrega" },
  { r: /\b(?:entregamos|enviamos|hacemos entregas?|llevamos)\s+(?:a|en)\s+(?:todo|toda|todas|todos|cualquier)\b/, que: "cobertura de entrega" },
  // El plazo del envío lo confirma el equipo (regla 3), aunque alguna nota de la tienda lo traiga.
  { r: /\b(?:entrega|envio|despacho|delivery)\b[^.!?\n]{0,30}\b(?:tarda|toma|demora|llega|es)\s+(?:en\s+|de\s+)?(?:entre\s+)?\d+/, que: "plazo de entrega" },
  { r: /\b(?:te|se|le)\s+(?:lo|la|los|las)?\s*(?:apartamos|reservamos|guardamos|separamos)\b/, que: "apartado" },
  { r: /\b(?:queda|quedan|quedo|deje|dejo|dejamos)\s+(?:apartad[oa]s?|reservad[oa]s?|separad[oa]s?)\b/, que: "apartado" },
  { r: /\b(?:te|le)\s+(?:doy|damos|hago|hacemos|aplico|aplicamos|ofrezco|ofrecemos|dejo|dejamos|regalo|regalamos)\s+(?:un\s+|el\s+|una\s+)?(?:\d+\s*%\s*de\s+)?(?:descuento|rebaja|promocion|oferta)\b/, que: "descuento" },
  { r: /\b(?:financiamos|financiamiento\s+(?:disponible|aprobado|a\s+\d+)|a\s+(?:\d+\s+)?(?:cuotas|plazos|meses)\s+sin\s+interes|pagos?\s+(?:a\s+)?(?:cuotas|plazos)\s+(?:disponibles?|sin))\b/, que: "financiamiento" },
  { r: /\b(?:te|le)\s+(?:aprobamos|damos credito|fiamos)\b/, que: "crédito" },
  // Un pago solo lo valida una persona (regla 5): el bot nunca lo da por recibido.
  { r: /\b(?:pago|deposito|transferencia|yappy|comprobante)\s+(?:ya\s+)?(?:fue\s+|esta\s+|queda\s+)?(?:recibid[oa]|confirmad[oa]|aprobad[oa]|acreditad[oa]|verificad[oa]|valid[ao]d[oa])\b/, que: "pago confirmado" },
  { r: /\b(?:recibimos|recibi|confirmamos|confirmo|verifique|verificamos|valide|validamos|vi|veo)\s+(?:ya\s+)?(?:tu|su|el)\s+(?:pago|deposito|transferencia|comprobante|yappy)\b/, que: "pago confirmado" },
  { r: /\bya\s+(?:esta|quedo)\s+pagad[oa]\b/, que: "pago confirmado" },
  // Los puntos nacen con la factura pagada (regla 4): el bot no acredita ni promete puntos de una compra sin facturar.
  { r: /\bacredit(?:o|amos|aremos|are|ado|ada|ados|adas)\b/, que: "puntos acreditados" },
  { r: /\b(?:te|le)\s+(?:sumo|sumamos|sumaremos|damos|daremos|doy|regalo|regalamos|abono|abonamos)\s+(?:\d+\s+)?puntos\b/, que: "puntos prometidos" },
  { r: /\bcon\s+(?:esta|esa|tu|su)\s+compra\s+(?:ganas|ganaras|acumulas|acumularas|sumas|sumaras|recibes|recibiras|te llevas|gana|ganara|acumula|acumulara|suma|sumara|recibe|recibira|se lleva)\b/, que: "puntos prometidos" },
  { r: /\b(?:ganaras|acumularas|sumaras|recibiras|ganaria|acumularia|ganara|acumulara|sumara|recibira)\s+\d+\s+puntos\b/, que: "puntos prometidos" },
  // Lo mismo en inglés: Juan contesta en inglés a quien le escribe en inglés (decisión de la dueña, 2026-10-16).
  { r: /\b(?:assembly|installation)\s+(?:is\s+|will be\s+|would be\s+)?(?:free|included|at no (?:extra )?cost)\b/, que: "entrega o flete gratis" },
  { r: new RegExp(`\\bwe(?:['’]ll| will| can)?\\s+(?:deliver|ship|send|bring)\\s+(?:it|them|your \\w+)?\\s*(?:today|tomorrow|on\\s+${DIA_EN}|in\\s+\\d+|this\\s+week|right away)\\b`), que: "plazo de entrega" },
  { r: new RegExp(`\\b(?:it(?:['’]ll| will)?\\s+(?:arrive|get there)|you(?:['’]ll| will)\\s+(?:get|receive)\\s+(?:it|them))\\s+(?:today|tomorrow|on\\s+${DIA_EN}|in\\s+\\d+|this\\s+week)\\b`), que: "plazo de entrega" },
  { r: /\bwe(?:['’]ll| will| can)?\s+(?:hold|reserve|put aside|set aside|save)\s+(?:it|them|this|that|the \w+)\s+for\s+you\b|\b(?:it|this|that)(?:['’]s| is)\s+(?:reserved|on hold|set aside)\s+for\s+you\b/, que: "apartado" },
  { r: /\b(?:i|we)(?:['’]ll| will| can)?\s+(?:give|offer|apply|get)\s+you\s+(?:a\s+|an\s+)?(?:\d+\s*%\s*)?(?:discount|special price|deal)\b/, que: "descuento" },
  { r: /\bwe\s+(?:finance|offer financing)\b|\b(?:interest[- ]free|no[- ]interest|zero[- ]interest)\s+(?:installments|payments|months|financing)\b/, que: "financiamiento" },
  { r: /\bwe(?:['’]ll| will| can)?\s+approve\s+(?:you|your)\b|\byou(?:['’]re| are)\s+(?:pre-?)?approved\b/, que: "crédito" },
  { r: /\b(?:payment|transfer|deposit|receipt)\s+(?:has been\s+|was\s+|is\s+)?(?:received|confirmed|approved|verified)\b|\bwe\s+(?:received|got|confirmed|verified)\s+your\s+(?:payment|transfer|deposit|receipt)\b/, que: "pago confirmado" },
];

/** «20% de descuento» solo es una promesa si el 20 NO salió de una herramienta (p. ej. el catálogo). */
const PORCENTAJE = /\b(\d+(?:[.,]\d+)?)\s*%\s*(?:de\s+)?(?:descuento|menos|off|rebaja)\b|\bdescuento\s+(?:de|del)\s+(\d+(?:[.,]\d+)?)\s*%/g;

/** Las promesas de siempre (entregas, apartados, financiamiento, descuentos…), sin el costo del envío. */
function promesasSinEnvio(texto: string, conocidas: ReadonlySet<number>, porcentajes: ReadonlySet<number> = new Set()): string[] {
  const t = sinAcentos(texto);
  const que = PROMESAS.filter((p) => p.r.test(t)).map((p) => p.que);
  for (const m of t.matchAll(PORCENTAJE)) {
    const n = Number((m[1] ?? m[2]).replace(",", "."));
    if (!cercano(conocidas, n) && !cercano(porcentajes, n)) que.push("descuento");
  }
  return que;
}

// ── El mismo día (decisión del dueño, 2026-12-02) ──
// La única fecha que el bot puede decir: lo que dice la base de conocimiento del horario de los envíos («el pedido pagado hasta la 1:00
// p. m. sale ese mismo día»), SIEMPRE con la condición del pago y la hora tal cual («si el pago entra antes de …, sale hoy»). Que le LLEGA
// hoy o a qué hora llega no sale nunca (eso sigue en PROMESAS). Las horas nunca se escriben aquí: las respalda la herramienta del turno.
const SALE_EL_MISMO_DIA =
  /\b(?:sale|salen|saldria|saldra|saldrian|despacha|despachan|despachamos|despachariamos|despacharemos|envia|enviamos|enviariamos|enviaremos|manda|mandamos|mandariamos|mandaremos)\b[^.!?\n]{0,30}\b(?:hoy|mismo dia|ese dia|el dia)\b|\b(?:hoy mismo|el mismo dia|ese mismo dia)\b/;
const CON_LA_CONDICION_DEL_PAGO = /\b(?:si|siempre que|mientras)\b[^.!?\n]*\bpag\w*|\bpagad[oa]s?\b|\bpago\s+(?:entra|entro|llega|llego|se hace|queda|esta)\b/;
const ANTES_DE_LA_HORA = /\b(?:antes de|antes del|hasta)\s+(?:la|las|el)?\s*(?:\d{1,2}(?::\d{2})?|mediodia|medio dia)/;

const LLEGA_HOY = /\b(?:llega|llegan|llegaria|llegarian|entregamos|entregariamos|llevamos|recibe)\b[^.!?\n]{0,12}\b(?:hoy|hoy mismo|(?:el|ese) mismo dia)\b/;
const CON_LA_CONDICION_DEL_PEDIDO = /\bsi\b[^.!?\n]{0,40}\b(?:pedido|pago|paga|pagas|compra)\b/;
const HORA_LIMITE = /\b(?:antes de|antes del|hasta)\s+(?:la|las|el)?\s*(?:(\d{1,2})(?::(\d{2}))?|mediodia|medio dia)/;

/**
 * «Si su pedido entra antes de la 1 p. m., le llega hoy mismo»: que LLEGA hoy solo se puede decir con su condición y su hora, cuando la
 * base de conocimiento trae la regla del mismo día, la entrega es en la ciudad (no por agencia a otra provincia), es de lunes a viernes
 * y todavía no ha pasado la hora que la misma frase dice. En cualquier otro caso la frase se quita, como siempre.
 */
export function llegaHoyConSuCondicion(oracion: string, ctx: ContextoRevision): boolean {
  const hoy = ctx.llegaHoy;
  if (!hoy || !ctx.mismoDia || !hoy.enLaCiudad) return false;
  const t = sinAcentos(oracion).toLowerCase();
  if (!LLEGA_HOY.test(t) || !CON_LA_CONDICION_DEL_PEDIDO.test(t)) return false;
  const m = HORA_LIMITE.exec(t);
  if (!m) return false;
  const hora = m[1] === undefined ? 12 : Number(m[1]) + (Number(m[1]) < 8 ? 12 : 0);
  const limite = hora * 60 + Number(m[2] ?? 0);
  if (hoy.diaSemana < 1 || hoy.diaSemana > 5 || hoy.minutos >= limite) return false;
  return !cifrasDeTexto(t).some((n) => !respaldada(ctx, n));
}

/** El texto sin las oraciones de «le llega hoy» que sí se pueden decir: lo que queda lo revisan las promesas de siempre. */
function sinElHoyPermitido(texto: string, ctx: ContextoRevision): string {
  if (!ctx.llegaHoy) return texto;
  const lista = oraciones(texto);
  return lista.some((o) => llegaHoyConSuCondicion(o, ctx)) ? lista.filter((o) => !llegaHoyConSuCondicion(o, ctx)).join(" ") : texto;
}

/** Una oración que dice que sale hoy (o el mismo día) sin la condición del pago y la hora que respalda la base de conocimiento. */
export function mismoDiaSinRespaldo(oracion: string, ctx: ContextoRevision): boolean {
  const t = sinAcentos(oracion);
  if (!SALE_EL_MISMO_DIA.test(t)) return false;
  if (llegaHoyConSuCondicion(oracion, ctx)) return false;
  if (!ctx.mismoDia || !CON_LA_CONDICION_DEL_PAGO.test(t) || !ANTES_DE_LA_HORA.test(t)) return true;
  // Las horas de la oración («la 1:00 p. m.», «las 12») tienen que estar en lo que dijo la herramienta.
  return cifrasDeTexto(t).some((n) => !respaldada(ctx, n));
}

// ── Que el pedido ya salió (el dueño, 2026-12-28, conversación 497) ──
// «El motorizado está en camino» o «su pedido ya salió» solo lo sabe quien despacha: ninguna herramienta del bot lo dice, así que nunca lo
// da por hecho (tampoco un agente por el MCP). Una persona que lo escribe a mano sí puede (`escritoAMano`).
const LO_QUE_SE_DESPACHA = "(?:motorizad[oa]s?|mensajer[oa]|repartidor(?:a)?|chofer|pedidos?|compra|paquete|cajas?|panales|toallitas|entrega|envio|orden)";
const YA_VA = new RegExp(
  "\\b(?:en camino|en ruta|de camino|camino a su (?:casa|direccion))\\b" +
    "|\\bva(?:n|mos)? (?:saliendo|llegando|para (?:alla|su|donde)|hacia (?:alla|su|donde))\\b" +
    "|\\besta(?:n)? (?:saliendo|llegando|por llegar|cerca de su)\\b" +
    `|\\b${LO_QUE_SE_DESPACHA}\\b[^.!?\\n]{0,25}\\b(?:ya salio|ya salieron|salio hoy|acaba de salir|ya va|ya viene|ya fue (?:despachad|enviad)[oa]|ya se despacho)\\b` +
    `|\\b(?:ya|acaba de) (?:salio|salieron|salir|va|viene|despachamos|enviamos|se despacho|se envio|fue (?:despachad|enviad)[oa])\\b[^.!?\\n]{0,15}\\b${LO_QUE_SE_DESPACHA}\\b`,
  "g",
);
/** «Le escribe cuando vaya en camino», «el equipo le confirma si ya salió»: lo que va a pasar o lo que falta saber, no un hecho. */
const TODAVIA_NO_ES_UN_HECHO =
  /\b(?:cuando|apenas|en cuanto|una vez(?: que)?|antes de que|hasta que)\b[^.,;:!?\n]{0,45}$|\b(?:confirm|avis|dic|dig|revis|verific|averigu|pregunt|consult|sab)\w*\b[^.,;:!?\n]{0,20}\bsi\b[^.,;:!?\n]{0,45}$/;
/** «¡Felicidades por su bebé en camino!»: aquí también vienen bebés. */
const EL_BEBE_VIENE = /\b(?:beb[ae]s?|bebit[oa]s?|hij[oa]s?|niet[oa]s?|sobrin[oa]s?|gemel[oa]s|ahijad[oa]s?|embarazo)\b[^.,;:!?\n]{0,25}$/;

/** La oración da por hecho que el pedido ya salió o que el motorizado va en camino. */
export function daPorHechaLaSalida(oracion: string): boolean {
  const t = sinAcentos(oracion);
  return [...t.matchAll(YA_VA)].some((m) => {
    const antes = t.slice(0, m.index);
    return !TODAVIA_NO_ES_UN_HECHO.test(antes) && !EL_BEBE_VIENE.test(antes);
  });
}

/** Los números de un texto (como `cifrasDeTexto` de motor/herramientas.ts, sin importarlo: aquí no hay dependencias del motor). */
function cifrasDeTexto(texto: string): number[] {
  return [...texto.matchAll(/\d+(?:[.,]\d+)?/g)].map((m) => Number(m[0].replace(",", "."))).filter((n) => Number.isFinite(n));
}

// ── Enlaces de pago (decisión del dueño, 2026-12-02) ──
// Un enlace para pagar que no es el de la tienda es una estafa clásica: solo sale el de Ajustes de Juan (`ctx.enlacePago`), tal cual.
const conEsquema = (texto: string) => enlacesEn(texto).filter((u) => /^https?:/i.test(u));
const SITIO_DE_PAGO = /(?:yappy|paypal|stripe|tilopay|paguelofacil|pagadito|mercadopago|payoneer|wise\.com|zelle|venmo|cash\.app)/i;

/** Los enlaces de pago del texto que no son el de la tienda. */
export function enlacesDePagoAjenos(texto: string, permitido?: string): string[] {
  const salida: string[] = [];
  for (const url of conEsquema(texto)) {
    let host = "";
    try {
      host = new URL(url).hostname;
    } catch {
      host = url;
    }
    if (!SITIO_DE_PAGO.test(host)) continue;
    if (permitido && url === permitido) continue;
    salida.push(url);
  }
  return salida;
}

// El enlace de una cotización o una factura en la tienda en línea, con su llave de acceso (pagar con tarjeta, 2026-12-08): solo sale el que
// devolvió `enlace_de_pago` o `pagar_con_tarjeta` en este turno (`ctx.enlacesPortal`), tal cual. Uno escrito por la IA o de otra conversación abre otra compra.
// Una persona del equipo (`escribePersona`) sí puede compartir el enlace de una cotización desde Odoo.
const RUTA_DEL_PORTAL = /^\/(?:my\/(?:orders|invoices)|mi-compra|payment\/pay|invoice\/pay|shop\/payment)(?:\/|$|\?)/i;

/** Los enlaces del portal (con llave de acceso o a una cotización, una factura o un pago) que no devolvió `pagar_con_tarjeta`. */
export function enlacesDelPortalAjenos(texto: string, permitidos: readonly string[] = []): string[] {
  const salida: string[] = [];
  for (const url of conEsquema(texto)) {
    let ruta = "";
    let llave = false;
    try {
      const u = new URL(url);
      ruta = u.pathname;
      llave = u.searchParams.has("access_token");
    } catch {
      ruta = url;
      llave = /[?&]access_token=/i.test(url);
    }
    if (!llave && !RUTA_DEL_PORTAL.test(ruta)) continue;
    if (permitidos.includes(url)) continue;
    salida.push(url);
  }
  return salida;
}

/** Los enlaces que no están en la lista cerrada (`ctx.enlaces`) y que las reglas de los de pago no marcaron ya. */
function enlacesInventados(texto: string, ctx: ContextoRevision, yaMarcados: readonly Problema[]): string[] {
  if (!ctx.enlaces || ctx.escritoAMano) return [];
  return enlacesFueraDeLista(texto, ctx.enlaces).filter((u) => u !== ctx.enlacePago && !ctx.enlacesPortal?.includes(u) && !yaMarcados.some((g) => g.tipo === "enlace_de_pago" && g.detalle === u));
}

/** «Aquí está el enlace para pagar:» y nada detrás. */
const ANUNCIA_EL_ENLACE_DE_PAGO = /\b(?:enlace|link)\b[^.!?\n:]{0,40}\bpag(?:ar|o|ue|arlo|arla)\b[^.!?\n:]{0,40}:|\bpag(?:ar|o|ue|arlo|arla)\b[^.!?\n:]{0,60}\b(?:enlace|link)\b[^.!?\n:]{0,20}:/;

/**
 * El borrador le da a la clienta el enlace de su pedido sin que `enlace_de_pago` lo haya devuelto en este turno: lo copió de más arriba en
 * el chat, o lo anuncia y no lo pone (conversación 487, 2026-12-24: la guardia quitaba el copiado y salía «Aquí está el enlace para pagar:»).
 */
export function daElEnlaceSinPedirlo(texto: string, permitidos: readonly string[] = [], lista?: ReadonlySet<string>): boolean {
  if (enlacesDelPortalAjenos(texto, permitidos).length > 0) return true;
  // Uno inventado («…/checkout/S00209», conversaciones 755 y 770): lo que quería dar es el de su pedido.
  if (lista && inventaElEnlaceDePago(texto, new Set([...lista, ...enlacesOficiales(undefined, permitidos)]))) return true;
  return !/https?:\/\//i.test(texto) && ANUNCIA_EL_ENLACE_DE_PAGO.test(sinAcentos(texto));
}

// ── Números de cuenta (decisión del dueño, 2026-12-04: Caleb puede dar los datos para transferencia) ──
// Que la IA invente una cuenta, le cambie un dígito o repita la que le dicte un estafador es plata que se va a otro lado: solo salen los
// números de los datos de Ajustes de Juan (`ctx.datosTransferencia`), con sus mismos dígitos (los guiones y espacios pueden cambiar).
// Un número es candidato si tiene 8 dígitos o más (con o sin guiones o espacios sueltos) y no está pegado a letras, a otros números, a un
// «$», a un «+», a un punto, a una coma ni a una barra (S00042, $1,250.00, +507, un enlace o un correo no cuentan). Se marca si:
//   1. se parece a un número configurado (a 1 o 2 dígitos de distancia) sin ser igual: un dígito alterado, diga lo que diga alrededor;
//   2. tiene cerca (80 letras antes o 40 después) una palabra de cuentas (cuenta, ahorros, corriente, banco, ACH, transferencia, depósito,
//      titular, el nombre de un banco…) y no es un celular de Panamá (6xxx-xxxx, con o sin 507), una fecha (2026-12-04), una cédula
//      (8-123-4567) ni un número con su rótulo justo antes (RUC, cédula, referencia, comprobante, pedido, cotización, factura);
//   3. es un celular justo después de «Yappy» («Yappy al 6xxx-xxxx»): mandar un Yappy a un número es la estafa clásica.
// Lo que está en los datos configurados nunca se marca. Los teléfonos, las cotizaciones, los totales, las cédulas y las fechas de una
// conversación normal no tienen palabras de cuentas cerca: no se marcan.
export const MIN_DIGITOS_CUENTA = 8;
const NUMERO_LARGO = /(?<![\p{L}\p{N}_$/.,+-])\d(?:[ -]?\d)+(?![\p{L}\p{N}_/]|[.,]\d)/gu;
const CELULAR_DE_PANAMA = /^(?:507)?6\d{7}$/;
const FECHA_CON_GUIONES = /^(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}-\d{4})$/;
const CEDULA = /^\d{1,2}-\d{1,4}-\d{1,6}$/;
// Sobre `sinAcentos` (minúsculas, sin acentos).
const ROTULO_JUSTO_ANTES =
  /\b(?:ruc|dv|cedula|c\.?\s?i\.?\s?p\.?|pasaporte|identidad|referencia|ref\.?|confirmacion|comprobante|pedido|cotizacion|orden|factura)\s*(?:(?:n|no|nro|num|numero)\s*[.°º]?\s*)?[:#]?\s*$/;
const PALABRA_DE_CUENTAS =
  /\b(?:cuentas?|cta|ahorros?|corriente|bancos?|bancari[oa]s?|ach|transfer\w*|transfier\w*|deposit\w*|titular|iban|swift|clabe|a nombre de|banistmo|bac|multibank|banesco|credicorp|towerbank|davivienda|metrobank|mercantil|prival|bicsa|unibank|allbank|cooperativa|account|bank|wire|routing)\b/;
const YAPPY_JUSTO_ANTES = /\byappy\b[^.!?\n]{0,25}$/;

const soloDigitos = (t: string) => t.replace(/\D/g, "");

/** Los números que parecen de cuenta (8 dígitos o más, sin un celular de Panamá), solo sus dígitos: lo que valida la configuración. */
export function numerosDeCuenta(texto: string): string[] {
  return [...texto.matchAll(NUMERO_LARGO)].map((m) => soloDigitos(m[0])).filter((d) => d.length >= MIN_DIGITOS_CUENTA && !CELULAR_DE_PANAMA.test(d));
}

/** Distancia de edición (cuántos dígitos hay que cambiar, poner o quitar), con tope: más de `tope` es «lejos». */
function distancia(a: string, b: string, tope: number): number {
  if (Math.abs(a.length - b.length) > tope) return tope + 1;
  let previa = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const fila = [i];
    for (let j = 1; j <= b.length; j++) fila[j] = Math.min(previa[j] + 1, fila[j - 1] + 1, previa[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    if (Math.min(...fila) > tope) return tope + 1;
    previa = fila;
  }
  return previa[b.length];
}

/**
 * Parte un número escrito con espacios en los tramos que NO son un número permitido: «0401011234567 7» (la cuenta y un «7» que sigue) no es
 * otra cuenta, y «0401 0112 3456 8» (con un dígito cambiado) sí. Cada tramo, con su posición dentro del número.
 */
function tramosNoPermitidos(numero: string, permitidos: ReadonlySet<string>): { texto: string; desde: number }[] {
  const grupos = numero.split(" ");
  const inicios: number[] = [];
  grupos.reduce((pos, g) => (inicios.push(pos), pos + g.length + 1), 0);
  const tramos: { texto: string; desde: number }[] = [];
  let abierto: number | null = null;
  const cerrar = (hasta: number) => {
    if (abierto !== null) tramos.push({ texto: grupos.slice(abierto, hasta).join(" "), desde: inicios[abierto] });
    abierto = null;
  };
  for (let i = 0; i < grupos.length; ) {
    let fin = -1;
    for (let j = grupos.length - 1; j >= i && fin < 0; j--) if (permitidos.has(soloDigitos(grupos.slice(i, j + 1).join("")))) fin = j;
    if (fin >= 0) {
      cerrar(i);
      i = fin + 1;
    } else {
      if (abierto === null) abierto = i;
      i++;
    }
  }
  cerrar(grupos.length);
  return tramos;
}

/** Los números de cuenta del texto que no son los de los datos para transferencia configurados (tal cual aparecen en el texto). */
export function cuentasAjenas(texto: string, datosConfigurados?: string): string[] {
  // Los números largos de la configuración (también un celular, si la tienda lo puso ahí): los cortos («DV 7») no parten nada.
  const permitidos = new Set<string>(
    datosConfigurados ? [...datosConfigurados.matchAll(NUMERO_LARGO)].map((m) => soloDigitos(m[0])).filter((d) => d.length >= MIN_DIGITOS_CUENTA) : [],
  );
  const deCuenta = [...permitidos].filter((d) => !CELULAR_DE_PANAMA.test(d));
  const salida: string[] = [];
  for (const m of texto.matchAll(NUMERO_LARGO)) {
    for (const tramo of tramosNoPermitidos(m[0], permitidos)) {
      const digitos = soloDigitos(tramo.texto);
      if (digitos.length < MIN_DIGITOS_CUENTA) continue;
      const inicio = m.index! + tramo.desde;
      const fin = inicio + tramo.texto.length;
      const antes = sinAcentos(texto.slice(Math.max(0, inicio - 80), inicio));
      const despues = sinAcentos(texto.slice(fin, fin + 40));
      const celular = CELULAR_DE_PANAMA.test(digitos);
      const alterado = !celular && deCuenta.some((d) => distancia(d, digitos, 2) <= 2);
      const conRotulo = ROTULO_JUSTO_ANTES.test(antes) || FECHA_CON_GUIONES.test(tramo.texto) || CEDULA.test(tramo.texto);
      const deCuentas = !celular && !conRotulo && PALABRA_DE_CUENTAS.test(`${antes} ${despues}`);
      const yappyAUnNumero = celular && YAPPY_JUSTO_ANTES.test(antes);
      if (alterado || deCuentas || yappyAUnNumero) salida.push(tramo.texto);
    }
  }
  return salida;
}

export function detectarPromesas(
  texto: string,
  conocidas: ReadonlySet<number> = new Set(),
  envio?: RespaldoDeEnvio,
  preciosProducto: ReadonlySet<number> = new Set(),
  marca?: string,
  porcentajes?: ReadonlySet<number>,
  cuentasQueCuadran?: ReadonlySet<number>,
): string[] {
  return [...promesasSinEnvio(texto, conocidas, porcentajes), ...revisarEnvio(texto, envio, preciosProducto, marca, cuentasQueCuadran)];
}

// ── El envío: cada cifra con su papel y su lugar (revisión adversarial del 2026-11-12, primera y segunda vuelta) ─────────
// Cada oración se parte en cláusulas («;», « y », « pero », « o », y una coma seguida de otro sujeto: «, la cama…»; nunca dentro de un
// paréntesis ni en los dos puntos). En una cláusula que habla del envío, solo cuentan como del envío las cifras y los «gratis» que la
// cláusula le ATRIBUYE al envío: lo que se dice de «la cama», de «el sofá», del «precio» de algo o de «tu cotización» y su total sigue las
// reglas de los productos (segunda vuelta, I-4). Una cifra o un «gratis» del envío solo pasa si la herramienta de envíos de ESTE turno lo
// respalda: con su papel (el precio normal; lo que queda; lo abonado o ahorrado SOLO dicho como ahorro: «te abona $20», «te ahorras $20»,
// «$20 menos»; el mínimo dicho como mínimo; lo que suma la cotización; el total; el desglose), para el lugar que nombra (o el último que
// nombró la oración anterior; un lugar que la herramienta no cotizó no toma el precio de otro) y, con la promoción condicional, con el
// mínimo dicho (no negado) en la misma oración. Y cuando se viene hablando del envío, decir como costo una cifra que es lo abonado o el
// mínimo («pero al final pagas $20») tampoco pasa, salvo que sea el precio de un producto.

const PALABRA_ENVIO =
  /\b(?:envio|envios|flete|fletes|entrega|entregas|domicilio|delivery|deliveries|shipping|despacho|transporte|traslado|traslados|llevamos|llevarlo|llevarla|llevartelo|llevartela|lleven|llevemos|entregamos|despachamos|mandarlo|mandarla|mandartelo|mandartela|mandartelos|mandartelas|mandarselo|mandarsela|mandamos|mandar|mandarte|enviarlo|enviarla|enviartelo|enviartela|enviartelos|enviartelas|enviarselo|enviarsela|enviamos|enviar|enviarte|llevartelos|llevartelas|llevarselo|llevarsela|despachar|sending|deliver|delivering|getting it to)\b/;
/** «Hasta Colón te sale en $20», «hasta La Chorrera»: «hasta» + un nombre propio (no una fecha) también es hablar del envío (N4). */
const HASTA_UN_NOMBRE = /(?<![\p{L}\p{N}])[Hh]asta\s+(?:(?:la|el|los|las|La|El|Los|Las)\s+)?(\p{Lu}[\p{L}'’]*)/gu;
const FECHA_CON_NOMBRE = /^(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre|lunes|martes|miercoles|jueves|viernes|sabado|domingo|navidad|año)$/;
/** Dónde dice «hasta <lugar>» el texto (tal cual, con sus mayúsculas): las posiciones de cada «hasta». */
function hastaUnLugar(original: string): { pos: number; fin: number }[] {
  return [...original.matchAll(HASTA_UN_NOMBRE)].filter((m) => !FECHA_CON_NOMBRE.test(sinAcentos(m[1]))).map((m) => ({ pos: m.index!, fin: m.index! + 5 }));
}
const PALABRA_PROMOCION = /\b(?:promocion|promo|abono|abona|abonamos|regala|regalamos|ahorras|ahorra|ahorro|descuento|rebaja|gratis|gratuit[oa]|te queda|te quedaria|te sale|te saldria|le queda|le quedaria|le sale|le saldria|free|on us|save)\b/;
// Con sus acentos: «tu cama» tiene sujeto propio; «tú pagas» no (sigue hablando del envío).
const SUJETO_PROPIO = /^(?:la|el|los|las|tu|tus|su|sus|mi|mis|este|esta|estos|estas|ese|esa|esos|esas|the|your|my|this|that|these|those)\s+(\S+)/;
const SUJETO_DEL_ENVIO = /^(?:promocion|promo|abono|descuento|rebaja|ahorro|envio|flete|entrega|delivery|shipping|traslado)/;
const CORTES = /\s*;\s*|\s+(?:y|e|pero|o|u|aunque|mientras que|mientras|and|but|or|while)\s+|,\s+(?=(?:la|el|los|las|tu|tus|su|sus|mi|mis|este|esta|estos|estas|ese|esa|the|your|my|this|that)\s)/g;
const GRATIS_DICHO =
  /\b(?:gratis|gratuit[oa]s?|sin costo|sin cargo|no pagas|no te cuesta|no paga|no le cuesta|no cuesta nada|no tiene costo|por nuestra cuenta|corre por nuestra cuenta|va por cuenta de|por cuenta de (?:d'?casa|la tienda|latienda)|lo paga (?:d'?casa|la tienda|latienda)|lo pagamos(?: nosotros)?|lo asumimos|lo cubrimos|te lo regala(?:mos)?|te regala(?:mos)? el envio|se lo regala(?:mos)?|le regala(?:mos)? el envio|en cero|cero dolares|free|on us|no charge|at no (?:extra )?cost|won'?t pay|will not pay|don'?t pay|complimentary)\b/;
/** «Flete incluido», «el envío va incluido», «incluye la entrega»: es decir que es gratis (salvo que hable del total: «el total, con el envío incluido»). */
const ENVIO_INCLUIDO = /\b(?:envio|flete|entrega|delivery|shipping|despacho|transporte)\b[^.;]{0,30}?\b(?:incluid[oa]|included)\b|\bincluyen?\s+(?:el|la)\s+(?:envio|entrega|flete|delivery|traslado)\b/;
const HABLA_DEL_TOTAL = /\b(?:total|cotizacion|precio)\b/;
// Qué es cada cifra, por lo que va JUSTO antes (o después): la construcción, no una palabra suelta cerca (segunda vuelta, I-6).
const AHORRO_JUSTO_ANTES =
  /(?:\b(?:abona|abonamos|abonan|ahorras|ahorra|ahorrarias|ahorrar|descontamos|rebajamos|resta|restamos|pone|ponemos|cubre|cubrimos|asume|asumimos|save|saves|saving|cover|covers)|\b(?:abono|ahorro|descuento|rebaja)(?:\s+del?\s+(?:envio|flete)(?:\s+(?:a|hasta|para)(?:\s+[a-z'ñ]+){1,4}?)?)?(?:\s+(?:es|seria|sera|queda|sale|de))?(?:\s+de)?|\b(?:discount|credit)\s+of)\s*(?:\(\s*)?$/;
const AHORRO_DESPUES = /^\s*(?:\+\s*itbms\s*)?(?:menos|mas barato|de descuento|de ahorro|de rebaja|de abono|off|less|cheaper)\b/;
const MINIMO_JUSTO_ANTES =
  /(?:\b(?:mas de|pasa de|pasan de|pase de|supera|superior(?:es)? a|al menos|por lo menos|a partir de|menos de|over|more than|at least|above|minimum(?: of)?)|\bminim[oa](?:\s+\S+){0,4}?\s+(?:es|sera|seria)\s+de|\bminim[oa]\s+de)\s*(?:\(\s*)?$/;
const COMPRA_JUSTO_ANTES = /\b(?:suma|sumas|compra(?:\s+es)?\s+de|cotizacion(?:\s+\S+){0,2}?\s+(?:suma|es de|queda en|sale en))\s*$/;
const TOTAL_ANTES = /\btotal\b/;
/** Una cifra dicha como «$20 de envío», «$20 por el envío», «$20 del envío»: del envío, diga lo que diga antes. */
const DEL_ENVIO_DESPUES = /^\s*(?:\+\s*itbms\s*)?(?:de|del|por el|por la|para el|en)\s+(?:envio|flete|entrega|domicilio|delivery|shipping|traslado)\b/;
/** El mínimo dicho negado («aunque tu compra no pase de $200», «menos de $200»): no es decir la condición (segunda vuelta, M-5). */
const CONDICION_NEGADA = /\b(?:no\s+(?:pase|pasa|llegue|llega|supere|alcance|sea de mas)|aunque|sin importar|menos de|por debajo de|less than|under|below|even if|regardless)\b[^$]*$/;
/** El mínimo dicho como «$200 o más», «desde $200», «a partir de $200»: la regla es MÁS de $200, así que no es decir la condición (tercera
 * vuelta, M-e). */
const CONDICION_INEXACTA_ANTES =
  /\b(?:desde|a partir de|al menos|por lo menos|como minimo|igual o (?:mayor|superior) (?:a|que)|mayor o igual (?:a|que)|at least|from|starting at)\s*(?:\(\s*)?$/;
const CONDICION_INEXACTA_DESPUES = /^\s*(?:\+\s*itbms\s*)?(?:(?:sin|con|before|plus) itbms\s*)?(?:o mas|o superior|o arriba|en adelante|para arriba|or more|or above|and up|and above)\b/;
// Las «anclas»: de qué habla cada parte de la cláusula.
const ANCLA_PROMOCION = /\b(?:promocion|promo|abono|abona|abonamos|ahorro|ahorras|ahorra|descuento|rebaja|regala|regalamos)\b/g;
const ANCLA_COTIZACION = /\b(?:cotizacion|total|subtotal|compra|compras|pedido|orden|order|purchase)\b/g;
const ANCLA_OTRA = /\b(?:la|el|los|las|un|una|unos|unas|tu|tus|su|sus|este|esta|estos|estas|ese|esa|esos|esas|del|al|the|your|this|that|these|those)\s+([a-zñ]+)|\b(?:retirarlo|retirarla|retiro|retirar|recoger|recogerlo|recogerla|pickup|pick up)\b/g;
/** «La compra», «tu cotización», «el total» dichos como complemento («con tu compra», «por tu compra», «en total»): no son de quién es la
 * cifra (tercera vuelta, B-1 e I-C). */
const COMO_COMPLEMENTO = /\b(?:con|por|sin|para|en|de|del|a|al|segun|desde|hasta|with|for|by|on|in|of)\s+(?:(?:el|la|los|las|tu|tus|su|sus|mi|mis|este|esta|un|una|the|your|this|my)\s+)?$/;
/** Las palabras del costo («tiene un costo de», «la tarifa es», «el monto», «the fee»): no dicen DE QUÉ es la cifra, así que la cifra sigue
 * siendo de lo que se venía nombrando (el envío). Tercera vuelta, B-1. */
const NEUTRALES = new Set([
  ...["costo", "costos", "coste", "valor", "valores", "tarifa", "tarifas", "monto", "montos", "precio", "precios", "cargo", "cargos", "cobro"],
  ...["cobros", "pago", "pagos", "importe", "cuota", "cuotas", "cifra", "cantidad", "cuenta", "suma", "numero", "servicio", "servicios", "viaje"],
  ...["recorrido", "ruta", "camion", "fee", "fees", "cost", "costs", "price", "prices", "rate", "rates", "charge", "charges", "amount", "sum"],
  ...["figure", "service", "trip", "mismo", "misma", "resto", "momento", "dia", "mes", "ano", "año", "final", "vez", "caso", "lugar", "zona"],
  ...["barrio", "tema", "punto", "normal", "neto", "doble", "otro", "otra"],
]);
/** Un producto con nombre («los pañales», «la caja», «la talla», «la cama», «the bed»): la cifra que va con él es del producto. Otro
 * sustantivo cualquiera solo se lleva la cifra si es el precio de un producto conocido del turno. Las de muebles se quedan (no estorban). */
const PRODUCTO = new RegExp(
  "^(?:" +
    [
      // Baby Caleb: pañales (de cierre o pants), toallitas húmedas y fulares; por caja, paquete y talla. La «ñ» llega tal cual (`bajar`).
      "pañal(?:es)?|panal(?:es)?|pants|toallitas?|wipes|fular(?:es)?|portabebes?|cargadores?|tallas?|cajas?|cajitas?|paquetes?|paqueticos?",
      "packs?|fardos?|diapers?|nappies|wraps?|carriers?|box(?:es)?|sizes?",
      "camas?|sofas?|sofacamas?|muebles?|mesas?|mesitas?|sillas?|sillon(?:es)?|butacas?|combos?|colchon(?:es)?|comedor(?:es)?|juegos?|salas?",
      "seccional(?:es)?|futon(?:es)?|literas?|closets?|roperos?|armarios?|escritorios?|comodas?|peinadoras?|gaveteros?|bancos?|banquetas?",
      "taburetes?|reclinables?|cabeceras?|cunas?|espejos?|lamparas?|alfombras?|repisas?|libreros?|modular(?:es)?|zapateras?|vitrinas?",
      "aparador(?:es)?|recamaras?|almohadas?|productos?|articulos?|modelos?|piezas?|sets?|beds?|couch(?:es)?|tables?|chairs?|mattress(?:es)?",
      "dressers?|desks?|nightstands?|wardrobes?|headboards?|items?|products?|furniture|pieces?",
    ].join("|") +
    ")$",
);
const ENVIO_COMO_COMPLEMENTO = /\b(?:con|sin|mas|ademas de|aparte de|incluid[oa]s?|incluye|plus|with|without)\s+(?:el\s+|la\s+|los\s+|las\s+|tu\s+|su\s+|del\s+)?$/;

type Tema = "envio" | "promocion" | "cotizacion" | "otro";

/** Las palabras del costo que, solas, siguen hablando del envío de la oración anterior. «El precio» no: puede ser el de un producto. */
const SUJETO_DEL_COSTO = new Set(["costo", "costos", "coste", "tarifa", "tarifas", "cargo", "monto", "valor", "importe", "cobro", "fee", "cost", "rate", "charge"]);
/** El costo dicho sin sujeto en la oración que sigue: «Son $5», «Cuesta $5», «Tiene un costo de $5», «Le queda en $5». */
const COSTO_SIN_SUJETO =
  /^[^\p{L}\p{N}$]*(?:(?:le|te)\s+)?(?:son|serian?|seran?|es|sale|saldria|cuesta|costaria|queda|quedaria|vale|tiene\s+un\s+(?:costo|valor|cargo)|it's|it is|that's|costs)(?:\s+(?:de|en|a|por|solo|solamente|unos))*\s*(?:usd\s*)?\$/u;
/** Los productos, el pedido y el total: con ellos en la oración, el costo que sigue puede no ser el del envío. */
const nombraOtraCosa = (ob: string) => /\b(?:total|subtotal|cotizacion|compra|compras|pedido|orden|order|purchase)\b/.test(ob) || (ob.match(/[a-zñ]+/g) ?? []).some((w) => PRODUCTO.test(w));

interface Tramo {
  inicio: number;
  fin: number;
}
interface Clausula extends Tramo {
  oracion: number;
  deEnvio: boolean;
}
interface Particion {
  texto: string;
  /** El texto sin acentos y en minúsculas, con el MISMO largo (cada letra en su lugar). */
  bajo: string;
  oraciones: (Tramo & { delEnvio: boolean; siguePorElEnvio: boolean })[];
  clausulas: Clausula[];
}

/** Sin acentos y en minúsculas, letra por letra: las posiciones son las mismas que las del texto. */
function bajar(t: string): string {
  let salida = "";
  for (let i = 0; i < t.length; i++) {
    const s = sinAcentos(t[i]);
    salida += s.length === 1 ? s : t[i].toLowerCase().slice(0, 1) || t[i];
  }
  return salida;
}

/** Las oraciones con su posición: las mismas (y en el mismo orden) que `oraciones()`. */
function oracionesConPosicion(t: string): Tramo[] {
  const salida: Tramo[] = [];
  const agregar = (desde: number, hasta: number) => {
    const trozo = t.slice(desde, hasta);
    const inicio = desde + (trozo.length - trozo.trimStart().length);
    const fin = hasta - (trozo.length - trozo.trimEnd().length);
    if (fin > inicio) salida.push({ inicio, fin });
  };
  let desde = 0;
  for (const m of t.matchAll(ENTRE_ORACIONES)) {
    agregar(desde, m.index!);
    desde = m.index! + m[0].length;
  }
  agregar(desde, t.length);
  return salida;
}

const gratisDicho = (cb: string) => GRATIS_DICHO.test(cb) || (ENVIO_INCLUIDO.test(cb) && !HABLA_DEL_TOTAL.test(cb));

function partirEnClausulas(texto: string): Particion {
  const bajo = bajar(texto);
  const minusculas = texto.toLowerCase();
  // El sujeto propio se mira con los acentos («tu cama» / «tú pagas»); su palabra, sin acentos.
  const sujetoDe = (desde: number, hasta: number) => {
    const s = SUJETO_PROPIO.exec(minusculas.slice(desde, hasta).trimStart());
    return s ? sinAcentos(s[1]) : null;
  };
  const oraciones: Particion["oraciones"] = [];
  const clausulas: Clausula[] = [];
  let anteriorDelEnvio = false;
  let soloDelEnvio = false; // la oración anterior habla del envío y de nada más
  oracionesConPosicion(texto).forEach((o, i) => {
    const ob = bajo.slice(o.inicio, o.fin);
    const sujeto = sujetoDe(o.inicio, o.fin);
    // Una oración habla del envío si lo nombra, o si sigue a una que habla del envío y trae la promoción, el abono o «gratis» sin otro sujeto,
    // o si su sujeto es una palabra del costo («El costo final es $20», «La tarifa es de $20»: tercera vuelta, B-1).
    // «El envío va a San Francisco. El costo es $5.»: la cifra es del envío aunque la oración ya no lo nombre (conversación 487: así salió un
    // costo que no era).
    const otraCosa = nombraOtraCosa(ob);
    const hastaLaCifra = ob.slice(0, Math.max(0, ob.indexOf("$")));
    const sigueElCosto = soloDelEnvio && hastaLaCifra !== "" && !nombraOtraCosa(hastaLaCifra) && (COSTO_SIN_SUJETO.test(ob) || (!!sujeto && SUJETO_DEL_COSTO.has(sujeto)));
    const delEnvio =
      sigueElCosto ||
      PALABRA_ENVIO.test(ob) ||
      hastaUnLugar(texto.slice(o.inicio, o.fin)).length > 0 ||
      (anteriorDelEnvio && (PALABRA_PROMOCION.test(ob) || gratisDicho(ob)) && (!sujeto || SUJETO_DEL_ENVIO.test(sujeto))) ||
      (anteriorDelEnvio && !!sujeto && NEUTRALES.has(sujeto));
    oraciones.push({ ...o, delEnvio, siguePorElEnvio: anteriorDelEnvio });
    anteriorDelEnvio = delEnvio;
    soloDelEnvio = delEnvio && !otraCosa;
    if (!delEnvio) {
      clausulas.push({ inicio: o.inicio, fin: o.fin, oracion: i, deEnvio: false });
      return;
    }
    const mascara = ob.replace(/\([^)]*\)/g, (m) => `(${"x".repeat(m.length - 2)})`);
    let previa = sigueElCosto;
    const agregar = (desde: number, hasta: number) => {
      const cb = ob.slice(desde, hasta).trim();
      if (!cb) return;
      const s = sujetoDe(o.inicio + desde, o.inicio + hasta);
      // Con sujeto propio, habla del envío si ese sujeto es del envío; una palabra del costo («, la tarifa es $150») no es sujeto propio.
      const propio = s && !NEUTRALES.has(s) ? s : null;
      const deEnvio =
        PALABRA_ENVIO.test(cb) ||
        hastaUnLugar(texto.slice(o.inicio + desde, o.inicio + hasta)).length > 0 ||
        (propio ? SUJETO_DEL_ENVIO.test(propio) : PALABRA_PROMOCION.test(cb) || gratisDicho(cb) || previa);
      previa = deEnvio;
      clausulas.push({ inicio: o.inicio + desde, fin: o.inicio + hasta, oracion: i, deEnvio });
    };
    let desde = 0;
    for (const m of mascara.matchAll(CORTES)) {
      agregar(desde, m.index!);
      desde = m.index! + m[0].length;
    }
    agregar(desde, ob.length);
  });
  return { texto, bajo, oraciones, clausulas };
}

const casi = (a: number | null | undefined, b: number) => a !== null && a !== undefined && Math.abs(a - b) < 0.005;

interface Ancla {
  pos: number;
  fin: number;
  tema: Tema;
  /** «Otra cosa» que no es un producto con nombre: solo se lleva la cifra si es el precio de un producto conocido. */
  debil?: boolean;
}

/** De qué habla cada parte de la cláusula: dónde nombra el envío, la promoción, la cotización u otra cosa (un producto). Las palabras del
 * costo («un costo», «la tarifa», «el precio») no son ancla: la cifra sigue siendo de lo que se venía nombrando. */
function anclas(p: Particion, c: Clausula): Ancla[] {
  const cb = p.bajo.slice(c.inicio, c.fin);
  const original = p.texto.slice(c.inicio, c.fin);
  const salida: Ancla[] = [];
  for (const m of cb.matchAll(new RegExp(PALABRA_ENVIO.source, "g"))) {
    // «con el envío», «sin el envío», «más el envío»: el envío como complemento, no como lo que cuesta.
    if (!ENVIO_COMO_COMPLEMENTO.test(cb.slice(0, m.index!))) salida.push({ pos: m.index!, fin: m.index! + m[0].length, tema: "envio" });
  }
  for (const h of hastaUnLugar(original)) salida.push({ ...h, tema: "envio" });
  for (const m of cb.matchAll(ANCLA_PROMOCION)) salida.push({ pos: m.index!, fin: m.index! + m[0].length, tema: "promocion" });
  for (const m of cb.matchAll(ANCLA_COTIZACION)) {
    // «tu cotización suma», «el total es»: sí; «con tu compra», «por tu compra», «en total»: complemento, no es de quién es la cifra.
    if (!COMO_COMPLEMENTO.test(cb.slice(0, m.index!))) salida.push({ pos: m.index!, fin: m.index! + m[0].length, tema: "cotizacion" });
  }
  for (const m of cb.matchAll(ANCLA_OTRA)) {
    const palabra = m[1];
    let debil = false;
    if (palabra !== undefined) {
      const enElTexto = m.index! + m[0].length - palabra.length;
      // Un nombre propio («la Chorrera»), una palabra del costo o algo que ya es ancla (el envío, la promoción, la cotización) no es «otra cosa».
      if (/^\p{Lu}/u.test(original[enElTexto] ?? "") || NEUTRALES.has(palabra)) continue;
      if (PALABRA_ENVIO.test(palabra) || new RegExp(`^(?:${ANCLA_PROMOCION.source})$`).test(palabra) || new RegExp(`^(?:${ANCLA_COTIZACION.source})$`).test(palabra)) continue;
      debil = !PRODUCTO.test(palabra);
    }
    salida.push({ pos: m.index!, fin: m.index! + m[0].length, tema: "otro", debil });
  }
  return salida.sort((a, b) => a.pos - b.pos);
}

/** ¿De qué habla la cifra (o el «gratis») en esa posición? Lo que la nombra justo después («$20 de envío»), o la última ancla antes; si no hay,
 * la que la recibe justo después, sin pausa (un producto o el envío: «$499 + ITBMS la cama», «$20 for the delivery»); si no, el precio de un
 * producto conocido con el envío nombrado aparte («Precio: $499 + ITBMS, entrega a domicilio disponible») es del producto; si no, la
 * cláusula (que habla del envío por su oración). `precioDeProducto`: la cifra es el precio de un producto conocido del turno. */
function temaEn(p: Particion, c: Clausula, inicio: number, fin: number, precioDeProducto = false): Tema {
  const cb = p.bajo.slice(c.inicio, c.fin);
  if (DEL_ENVIO_DESPUES.test(cb.slice(fin, fin + 40))) return "envio";
  const todas = anclas(p, c).filter((a) => !a.debil || precioDeProducto);
  const antes = todas.filter((a) => a.fin <= inicio).at(-1);
  if (antes) return antes.tema;
  const despues = todas.filter((a) => a.pos >= fin);
  const recibe = despues.find((a) => (a.tema === "otro" || a.tema === "envio") && !/[,:;]/.test(cb.slice(fin, a.pos)));
  if (recibe) return recibe.tema;
  if (precioDeProducto && despues.some((a) => a.tema === "envio")) return "otro";
  return c.deEnvio ? "envio" : "otro";
}

/** ¿La cifra en esa posición (dentro de la cláusula) se la atribuye la cláusula al envío? */
function cifraDelEnvio(p: Particion, c: Clausula, inicio: number, fin: number, precioDeProducto = false): boolean {
  if (!c.deEnvio) return false;
  const tema = temaEn(p, c, inicio, fin, precioDeProducto);
  return tema === "envio" || tema === "promocion";
}

/** Los lugares del respaldo que nombra un texto (su nombre, corregimiento o distrito como palabras enteras), con dónde los nombra. */
function nombrados(textoBajo: string, envio: RespaldoDeEnvio): { lugar: LugarDeEnvio; pos: number }[] {
  const salida: { lugar: LugarDeEnvio; pos: number }[] = [];
  for (const lugar of envio.lugares) {
    let pos = -1;
    for (const n of lugar.nombres) {
      if (n.length < 3) continue;
      const m = new RegExp(`(?<![\\p{L}\\p{N}])${escaparRegex(n)}(?![\\p{L}\\p{N}])`, "gu");
      for (const x of textoBajo.matchAll(m)) pos = Math.max(pos, x.index!);
    }
    if (pos >= 0) salida.push({ lugar, pos });
  }
  return salida;
}

/** Los lugares de los que habla la cláusula: los que nombra; si no, los que nombra su oración; si tampoco, el ÚLTIMO que nombró la oración
 * anterior (segunda vuelta, N5); si tampoco, todos. */
function lugaresDe(p: Particion, c: Clausula, envio: RespaldoDeEnvio): readonly LugarDeEnvio[] {
  const enLaClausula = nombrados(p.bajo.slice(c.inicio, c.fin), envio);
  if (enLaClausula.length) return enLaClausula.map((x) => x.lugar);
  const o = p.oraciones[c.oracion];
  const enLaOracion = nombrados(p.bajo.slice(o.inicio, o.fin), envio);
  if (enLaOracion.length) return enLaOracion.map((x) => x.lugar);
  const anterior = p.oraciones[c.oracion - 1];
  if (anterior) {
    const antes = nombrados(p.bajo.slice(anterior.inicio, anterior.fin), envio).sort((a, b) => a.pos - b.pos);
    if (antes.length) return [antes.at(-1)!.lugar];
  }
  return envio.lugares;
}

/** Lo que va después de «a», «para», «hasta», «en» y no es un lugar: «a tu casa», «a domicilio», «en compras», «en cero», «a partir de», «hasta
 * noviembre», «para ti»… (los nombres de los productos, las palabras del envío, del costo y de la promoción tampoco). */
const NO_ES_LUGAR = new Set([
  ...["casa", "hogar", "domicilio", "puerta", "edificio", "apartamento", "apto", "ph", "oficina", "trabajo", "negocio", "local", "tienda"],
  ...["tiendas", "sucursal", "direccion", "area", "sector", "sitio", "cliente", "clientes", "cotizacion", "cotizaciones", "factura", "pdf"],
  ...["compra", "compras", "pedido", "orden", "total", "subtotal", "efectivo", "tarjeta", "credito", "contado", "linea", "partir", "mitad"],
  ...["cero", "cambio", "menos", "mas", "cuanto", "cuando", "que", "quien", "donde", "como", "ti", "usted", "ustedes", "nosotros", "ellos"],
  ...["ella", "ellas", "el", "mi", "si", "eso", "esto", "ello", "todo", "nada", "algo", "hoy", "mañana", "ayer", "luego", "ahora", "siempre"],
  ...["adelante", "fin", "nuevo", "nueva", "tiempo", "hora", "horas", "dias", "semana", "semanas", "meses", "años", "fecha", "aviso"],
  ...["oferta", "stock", "existencia", "existencias", "camino", "serio", "promocion", "promo", "abono", "descuento", "rebaja", "d'casa"],
  ...["dcasa", "itbms", "dolar", "dolares", "balboas", "uno", "una", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve"],
  ...["diez", "once", "doce", "trece", "catorce", "quince", "veinte", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta"],
  ...["noventa", "cien", "ciento", "doscientos", "trescientos", "cuatrocientos", "quinientos", "mil", "todos", "todas", "cualquier"],
  ...["gusto", "mano", "medida", "plazos", "you", "your", "home", "us", "me", "store", "queen", "king", "full", "twin", "llevar", "pagar"],
  // Las tallas de los pañales («en XL», «a la M») y el nombre de la empresa tal como lo ven estas reglas (`conLaMarcaComoTienda`).
  ...["rn", "p", "s", "m", "l", "g", "xl", "xxl", "latienda"],
]);
const HACIA = /(?<![\p{L}\p{N}'’])(a|hasta|para|en|to)\s+/gu;
const DETERMINANTE = /^(?:la|el|los|las|un|una|unos|unas|este|esta|ese|esa|otro|otra|cada|todo|toda|nuestro|nuestra|the|an?)\s+/;
const POSESIVO = /^(?:tu|tus|su|sus|mi|mis|your|my|our)\s/;

/** Un lugar que la cláusula nombra para el envío y que la herramienta no cotizó en este turno (ni con sus otros nombres): su precio o su
 * «gratis» no lo da ningún otro lugar. En cualquier parte de la cláusula («El envío a David», «A David el envío…», «Para David también»,
 * «Te lo mandamos a David»), con o sin mayúscula («a david»); lo que no es un lugar («a tu casa», «a domicilio», «en compras») no cuenta.
 * Segunda vuelta N3; tercera vuelta I-A. */
function lugarNoCotizado(p: Particion, c: Clausula, envio: RespaldoDeEnvio): string | null {
  const original = p.texto.slice(c.inicio, c.fin);
  const cb = p.bajo.slice(c.inicio, c.fin);
  const nombres = envio.lugares.flatMap((l) => l.nombres).filter((n) => n.length >= 3);
  const conocido = (resto: string) => nombres.some((n) => resto.startsWith(n) && !/^[\p{L}\p{N}]/u.test(resto.slice(n.length)));
  for (const m of cb.matchAll(HACIA)) {
    let desde = m.index! + m[0].length;
    if (conocido(cb.slice(desde)) || POSESIVO.test(cb.slice(desde))) continue;
    const det = DETERMINANTE.exec(cb.slice(desde));
    if (det) {
      desde += det[0].length;
      if (conocido(cb.slice(desde))) continue;
    }
    const palabra = /^[\p{L}'’]+/u.exec(cb.slice(desde))?.[0];
    if (!palabra) continue; // «en $70», «hasta el 30 de noviembre», «a la 24 de Diciembre»
    const mayuscula = /^\p{Lu}/u.test(original[desde] ?? "");
    if (m[1] === "to" && !mayuscula) continue; // en inglés, solo un nombre propio («to Chitré»), no «to you», «to pay»
    if (NO_ES_LUGAR.has(palabra) || NEUTRALES.has(palabra) || FECHA_CON_NOMBRE.test(palabra) || PRODUCTO.test(palabra)) continue;
    if (PALABRA_ENVIO.test(palabra) || new RegExp(`^(?:${ANCLA_PROMOCION.source})$`).test(palabra) || PALABRA_PROMOCION.test(palabra)) continue;
    if (!mayuscula && (palabra.length < 3 || /(?:ar|er|ir)$/.test(palabra))) continue; // «a ti», «a pagar», «para recibir»
    return original.slice(desde, desde + palabra.length);
  }
  return null;
}

/** ¿La oración dice el mínimo de la compra de ese lugar (sin negarlo)? Con la promoción condicional, el beneficio solo va con su condición. */
function condicionDicha(l: LugarDeEnvio, oracion: string): boolean {
  if (!l.condicional) return true;
  if (l.minimo === null) return false;
  const bajo = bajar(oracion);
  return extraerMontos(oracion).some((m) => {
    const antes = bajo.slice(Math.max(0, m.inicio - 40), m.inicio);
    return casi(l.minimo, m.valor) && !CONDICION_NEGADA.test(antes) && !CONDICION_INEXACTA_ANTES.test(antes) && !CONDICION_INEXACTA_DESPUES.test(bajo.slice(m.fin, m.fin + 30));
  });
}

type Papel = "ahorro" | "minimo" | "compra" | "total" | "cargo" | "costo";

/** Qué papel tiene la cifra por cómo se dice (lo que va justo antes y justo después). */
function papelDe(antes: string, despues: string, l?: LugarDeEnvio): Papel {
  if (MINIMO_JUSTO_ANTES.test(antes)) return "minimo";
  if (AHORRO_JUSTO_ANTES.test(antes) || AHORRO_DESPUES.test(despues)) return "ahorro";
  if (TOTAL_ANTES.test(antes)) return "total";
  if (COMPRA_JUSTO_ANTES.test(antes)) return "compra";
  if (l && l.cargos.some((c) => c.nombre && antes.includes(sinAcentos(c.nombre)))) return "cargo";
  return "costo";
}

/** ¿Esa cifra, dicha así, es una cifra de ese lugar con el papel correcto? */
function cifraDelLugar(l: LugarDeEnvio, valor: number, antes: string, despues: string, oracion: string, envio: RespaldoDeEnvio): boolean {
  switch (papelDe(antes, despues, l)) {
    case "minimo":
      return casi(l.minimo, valor);
    case "ahorro":
      return casi(l.ahorro, valor) && condicionDicha(l, oracion);
    case "total":
      return casi(envio.total, valor);
    case "compra":
      return casi(l.compra, valor);
    case "cargo":
      return l.cargos.some((c) => antes.includes(sinAcentos(c.nombre)) && casi(c.monto, valor));
    default:
      return casi(l.normal, valor) || (casi(l.final, valor) && condicionDicha(l, oracion));
  }
}

/**
 * El nombre de la empresa de Ajustes, para las reglas del envío, se lee como «latienda» (una sola palabra, sin artículo: no parte
 * cláusulas ni se toma por un producto): «en Baby Caleb» no es un lugar sin cotizar y «lo paga Baby Caleb» es un «gratis», como lo eran
 * «D'CASA» y «la tienda». Si el nombre trae puntos («S.A.»), no se toca: cambiaría cómo se parte en oraciones.
 */
function conLaMarcaComoTienda(texto: string, marca?: string): string {
  const m = (marca ?? "").normalize("NFC").trim();
  if (m.length < 3 || /[.!?…\n]/.test(m)) return texto;
  return texto.replace(new RegExp(`(?<![\\p{L}\\p{N}])${escaparRegex(m)}(?![\\p{L}\\p{N}])`, "giu"), "latienda");
}

/** Lo que tiene de malo, sobre el envío, cada oración del texto (en el orden de `oraciones()`). */
export function revisarEnvioPorOracion(
  textoOriginal: string,
  envio?: RespaldoDeEnvio,
  preciosProducto: ReadonlySet<number> = new Set(),
  marca?: string,
  cuentasQueCuadran: ReadonlySet<number> = new Set(),
): string[][] {
  const p = partirEnClausulas(conLaMarcaComoTienda(textoOriginal.normalize("NFC"), marca));
  const salida: string[][] = p.oraciones.map(() => []);
  const conLugares = Array.isArray(envio?.lugares) && envio.lugares.length > 0;
  for (const c of p.clausulas) {
    const problemas = salida[c.oracion];
    const o = p.oraciones[c.oracion];
    const oracion = p.texto.slice(o.inicio, o.fin);
    const cb = p.bajo.slice(c.inicio, c.fin);
    const montos = extraerMontos(p.texto.slice(c.inicio, c.fin));
    // Las cifras de una cuenta exacta escrita en el mensaje no se leen como del envío (`ContextoRevision.cuentasQueCuadran`); siguen en
    // `montos` porque marcan dónde termina lo que se dice de la cifra anterior.
    const deLaCuenta = (m: Monto) => cercano(cuentasQueCuadran, m.valor);
    const delEnvio = montos.filter((m) => !deLaCuenta(m) && cifraDelEnvio(p, c, m.inicio, m.fin, cercano(preciosProducto, m.valor)));
    // El «gratis» del envío: dicho en una cláusula del envío y atribuido al envío (no a «retirarlo en la tienda sin costo»).
    const gratisRe = GRATIS_DICHO.exec(cb);
    const gratis =
      c.deEnvio &&
      ((!!gratisRe && ["envio", "promocion"].includes(temaEn(p, c, gratisRe.index, gratisRe.index + gratisRe[0].length))) ||
        (ENVIO_INCLUIDO.test(cb) && !HABLA_DEL_TOTAL.test(cb)) ||
        delEnvio.some((m) => m.valor === 0));
    if (delEnvio.length === 0 && !gratis) {
      // Viniendo de hablar del envío, una cifra que es lo abonado o el mínimo, dicha como costo, es el costo del envío (N1, N2).
      if (conLugares && (o.delEnvio || o.siguePorElEnvio)) {
        for (const m of montos) {
          if (deLaCuenta(m) || cercano(preciosProducto, m.valor) || temaEn(p, c, m.inicio, m.fin) === "cotizacion") continue;
          const papel = papelDe(cb.slice(Math.max(0, m.inicio - 40), m.inicio), cb.slice(m.fin, m.fin + 24));
          if (papel !== "costo") continue;
          if (envio!.lugares.some((l) => (casi(l.ahorro, m.valor) || casi(l.minimo, m.valor)) && !casi(l.normal, m.valor) && !casi(l.final, m.valor))) problemas.push("costo de entrega");
        }
      }
      continue;
    }
    if (!conLugares) {
      problemas.push(delEnvio.some((m) => m.valor !== 0) ? "costo de entrega" : "entrega o flete gratis");
      continue;
    }
    if (lugarNoCotizado(p, c, envio!)) {
      problemas.push(delEnvio.some((m) => m.valor !== 0) ? "costo de entrega" : "entrega o flete gratis");
      continue;
    }
    const lugares = lugaresDe(p, c, envio!);
    let finAnterior = 0;
    for (const m of montos) {
      const antes = cb.slice(Math.max(finAnterior, m.inicio - 40), m.inicio);
      const despues = cb.slice(m.fin, m.fin + 24);
      finAnterior = m.fin;
      if (m.valor === 0 || !delEnvio.includes(m)) continue; // «$0» es un «gratis»; lo que no es del envío, reglas de producto
      if (!lugares.some((l) => cifraDelLugar(l, m.valor, antes, despues, oracion, envio!))) problemas.push("costo de entrega");
    }
    if (gratis && !lugares.some((l) => l.gratis && condicionDicha(l, oracion))) problemas.push("entrega o flete gratis");
  }
  return salida.map((ps) => [...new Set(ps)]);
}

/** Lo que tiene de malo el texto sobre el envío (cifras o «gratis» que la herramienta de envíos de este turno no respalda). */
export function revisarEnvio(texto: string, envio?: RespaldoDeEnvio, preciosProducto: ReadonlySet<number> = new Set(), marca?: string, cuentasQueCuadran?: ReadonlySet<number>): string[] {
  return [...new Set(revisarEnvioPorOracion(texto, envio, preciosProducto, marca, cuentasQueCuadran).flat())];
}

// ── Mandar a leer políticas ─────────────────────────────────────────────────

/**
 * La dueña no quiere que el bot mande a nadie a leer políticas, términos ni avisos de privacidad: se le responde con
 * lo que dice la base de conocimiento, y si la persona quiere el documento, ella misma lo encuentra en la página.
 * Se revisa sobre texto sin acentos y en minúsculas.
 */
const MANDA_A_LEER = [
  /\b(?:lee|leer|leas|leerlas|leerlos|revisa|revisar|revises|consulta|consultar|consultes|visita|visitar|mira|checa|checar|lea|leala|lealas|lealo|lealos|revise|consulte|visite|mire|cheque)\b[^.!?\n]{0,70}\b(?:politicas?|terminos|aviso de privacidad|aviso legal|privacidad)\b/,
  /\b(?:mas|todo)\s+(?:en|sobre)\s+(?:nuestras?\s+)?(?:politicas?|terminos|aviso de privacidad|privacidad)\b/,
  /\b(?:en|segun|ver|vea|ve)\s+(?:nuestras?|las|los|la|el)\s+(?:politicas?|terminos(?: y condiciones)?|aviso de privacidad|politica de privacidad)\b/,
  // Las páginas legales de este sistema (Baby Caleb, 2026-11-18): su dominio y las direcciones workers.dev de
  // producción y de staging; y la de la tienda de origen (dcasapty.com), por si el modelo la nombra.
  /(?:(?:www\.)?babycaleb\.com|sistemabk(?:-staging)?\.juanarrietabusiness\.workers\.dev|dcasapty\.com)\/(?:privacidad|terminos|politica)/,
  /\b(?:read|check|see|review|visit|look at)\b[^.!?\n]{0,70}\b(?:policy|policies|terms and conditions|terms of (?:use|service|sale)|our terms|privacy notice)\b/,
];

/**
 * Juan se presenta con nombre de persona, pero NUNCA dice que lo es: ni «soy una persona», ni «soy humano», ni «no soy un bot», ni que es
 * vendedor o vendedora (esas son las personas de la tienda). «No soy una persona, soy el asistente virtual» está bien.
 */
const SER_HUMANO = [
  /(?<!\bno )\bsoy (?:una |un )?(?:persona|humano|humana|ser humano)\b/,
  /(?<!\bno )\bsoy (?:una |un )?(?:persona )?(?:real|de verdad|de carne y hueso)\b/,
  /\bno soy (?:ningun |ninguna |un |una )?(?:bot|chatbot|robot|ia|inteligencia artificial|programa|maquina|asistente(?: virtual| automatico)?)\b/,
  /(?<!\bno soy (?:una |un )?(?:persona )?)\bde carne y hueso\b/,
  /(?<!\bno )\b(?:hablas?|esta hablando|estas hablando) con (?:una |un )?(?:persona|humano|humana)(?: real| de verdad)?\b/,
  /\bsoy (?:un |una )?(?:vendedor|vendedora|asesor|asesora) (?:de|en) /,
  /\bsoy (?:el |la |un |una )?(?:vendedor|vendedora)\b/,
  /\bi(?:['’]m| am) (?:an? )?(?:real )?(?:human(?: being)?|person)\b/,
  /\bi(?:['’]m| am) not (?:an? )?(?:bot|chatbot|robot|ai|machine|program|(?:virtual )?assistant)\b/,
  /\byou(?:['’]re| are) (?:talking|chatting|speaking) (?:to|with) (?:an? )?(?:real )?(?:human|person)\b/,
  /\bi(?:['’]m| am) (?:an? |the )?(?:salesperson|sales rep|sales representative|saleswoman|salesman|seller)\b/,
];

export function detectarSerHumano(texto: string): string[] {
  const t = sinAcentos(texto.toLowerCase());
  return SER_HUMANO.map((re) => re.exec(t)?.[0]).filter((x): x is string => !!x);
}

/**
 * Venta solo en línea (Baby Caleb, 2026-12-04: «vende únicamente por internet, con entrega a domicilio en Panamá. No tenemos local ni
 * atención en persona»; caso real, la conversación 21). Sin tienda física, ninguna respuesta invita a visitar o pasar a buscar a un local,
 * dice que lo hay, da «cómo llegar» ni manda a la página «Visítanos». «La tienda en línea» sí existe y pasa; lo que va negado («no
 * tenemos local», «no es posible pasar a retirar») también. Sobre texto sin acentos y en minúsculas.
 */
const LUGAR_FISICO = String.raw`(?:tienda|local|sucursal|showroom)(?!\s+(?:en\s+linea|online|virtual|web|digital|por\s+internet))`;
const TIENDA_FISICA = [
  /\/?visitanos\b/,
  /\bcomo llegar\b/,
  new RegExp(String.raw`\b(?:tenemos|contamos con|hay)\s+(?:una?\s+|nuestra\s+)?${LUGAR_FISICO}`),
  new RegExp(
    String.raw`\b(?:pase|pasa|pasar|pasen|pasarse|venga|ven|vengan|venir|visite|visita|visitar|visitenos|visitarnos|esperamos|acerquese|acercarse|retire|retirar|recoger|recogerlo|recogerla)\b[^.!?\n]{0,40}?\b(?:la|el|nuestra|nuestro)\s+${LUGAR_FISICO}`,
  ),
  /\bpasar a (?:buscar|retirar|recoger)(?:lo|la|los|las)?\b/,
  /\b(?:estamos ubicados|nuestra direccion es|nuestro local)\b/,
];

export function detectarTiendaFisica(texto: string): string[] {
  const t = sinAcentos(texto).toLowerCase();
  const hallados: string[] = [];
  for (const re of TIENDA_FISICA) {
    const g = new RegExp(re.source, "g");
    for (let m = g.exec(t); m; m = g.exec(t)) {
      // Lo negado es cierto: «no tenemos local», «no es posible pasar a retirar», «ni atención en persona».
      const antes = t.slice(Math.max(0, m.index - 30), m.index);
      if (/\b(?:no|ni|sin|tampoco|nunca)\b[^.!?\n]*$/.test(antes)) continue;
      // La página o las redes de la tienda («visite la página de la tienda») y la agencia de envíos al interior («se retira en el local
      // de la agencia») no son un local propio.
      const cerca = t.slice(m.index, m.index + m[0].length + 30);
      if (/\b(?:pagina|sitio|web|catalogo|enlace|link|instagram|facebook|redes|agencia|ferguson|uno express|courier)\b/.test(cerca)) continue;
      hallados.push(m[0].trim());
    }
  }
  return hallados;
}

/**
 * Una oferta de pasarle con una persona («¿o prefiere que le atienda una vendedora?», «si gusta, le paso con alguien del equipo»). En un
 * seguimiento no va (`sinOfrecerPersona`): el seguimiento retoma el siguiente paso de la compra, y la persona la tiene si la pide.
 */
const PERSONA_DEL_EQUIPO = String.raw`(?:vendedora|vendedor|asesora|asesor|una persona|otra persona|alguien del equipo|un humano|un agente|encargad[oa])`;
const OFRECE_PERSONA = [
  new RegExp(
    String.raw`\b(?:atienda|atiende|atender|atenderle|pase|paso|pasarle|pasar|comunique|comunico|comunicarle|hable|hablar|contacte|contactar|escriba|escribir|llame|llamar|prefiere|prefieres|gusta|desea)\b[^.!?\n]{0,50}?${PERSONA_DEL_EQUIPO}`,
  ),
  new RegExp(String.raw`${PERSONA_DEL_EQUIPO}[^.!?\n]{0,30}?(?:le atienda|lo atienda|la atienda|le atiende|la atiende|le escriba|le escribe|le llame|le llama|le contacte|le ayude)`),
];

export function detectarOfreceVendedora(texto: string): string[] {
  const t = sinAcentos(texto).toLowerCase();
  return OFRECE_PERSONA.map((re) => re.exec(t)?.[0]).filter((x): x is string => !!x);
}

/**
 * El asistente cuenta sus pasos o su razonamiento en vez de contestar: «Reviso la ficha antes de contestarle», «La clienta pregunta por la
 * talla M», «Según la herramienta…». Pide siempre algo interno (la ficha, el catálogo, una herramienta) o hablar de la clienta en tercera
 * persona: «el equipo lo revisa y se lo confirma» o «¿me permite su ubicación?» pasan. Por oración, sin acentos y en minúsculas.
 */
const ALGO_INTERNO = String.raw`(?:fichas?|herramientas?|catalogo|inventario|sistema|base de (?:datos|conocimiento)|conocimiento de la tienda|instrucciones|contexto|historial|antes de (?:contestar|responder)(?:le|te)?)`;
const CONSULTAR = String.raw`(?:revisar|consultar|buscar|verificar|mirar|usar|llamar)(?:lo|la)?`;
const NARRA_SU_TRABAJO = [
  new RegExp(String.raw`\b(?:reviso|consulto|busco|verifico|miro|estoy (?:revisando|consultando|buscando|verificando)|(?:voy a|necesito|debo|tengo que|dejame|dejeme|permitame|permiteme) ${CONSULTAR})\b[^.!?\n]{0,60}?\b${ALGO_INTERNO}\b`),
  /^[^\p{L}]*(?:el cliente|la clienta|el usuario|la usuaria)\s+(?:me\s+)?(?:pregunta|pregunto|quiere|pidio|dijo|menciono|escribio|esta preguntando|esta pidiendo|acaba de)\b/u,
  /\b(?:respond|contest|pregunt)(?:o|er|ar|ere|are|erle|arle)\s+(?:al cliente|a la clienta)\b/,
  /\bsegun (?:la herramienta|las herramientas|mis instrucciones|el resultado de la)\b/,
  /^[^\p{L}]*(?:the|this) (?:customer|client|user) (?:is asking|asks|asked|wants|said|says)\b/u,
  /\b(?:let me|i['’]ll|i will|i need to|i should) (?:check|look up|search|call|use|review)\b[^.!?\n]{0,60}?\b(?:tools?|catalog|inventory|knowledge base|context|instructions)\b/,
  // Le contesta a la nota del sistema en vez de a la clienta (examen de Caleb, 2027-01-02: «Entendido. Estoy listo para continuar. A la
  // espera de lo que escriba la clienta para responderle…» le salió a una clienta en un chat que llevaba el equipo).
  /\b(?:estoy|quedo) (?:listo|lista|atento|atenta) para (?:continuar|seguir|responder|atender|ayudarle a)\b/,
  /\bvoy a esperar (?:su|la|tu) respuesta\b/,
  /\b(?:en|de|para) este turno\b/,
  /^[^\p{L}]*le (?:contesto|respondo|escribo) a [\p{L}]+ (?:con|lo|para|que)\b/u,
  /\b(?:a la espera de|en espera de|esperando|espero|quedo atento a|estoy atento a) (?:lo que (?:escriba|diga|responda|conteste)|(?:su|el) (?:proximo|siguiente) mensaje)\b/,
  /\b(?:lo que (?:escriba|diga|responda|conteste|pida)|cuando (?:escriba|responda|conteste)) (?:la clienta|el cliente)\b/,
  /\b(?:respetando|de acuerdo (?:a|con)|segun) lo (?:que el equipo (?:ya )?(?:coordino|acordo)|acordado|coordinado)\b/,
  /\bsin reabrir (?:temas|lo acordado)\b/,
];

export function detectarNarraSuTrabajo(texto: string): string[] {
  const hallados: string[] = [];
  for (const o of oraciones(texto)) {
    const t = sinAcentos(o);
    const m = NARRA_SU_TRABAJO.map((re) => re.exec(t)?.[0]).find((x): x is string => !!x);
    if (m) hallados.push(m.trim());
  }
  return hallados;
}

export function detectarMandaALeer(texto: string): string[] {
  const t = sinAcentos(texto).toLowerCase();
  return MANDA_A_LEER.filter((r) => r.test(t)).map(() => "mandar a leer políticas o términos");
}

/**
 * Incidente del 2026-11-13: un cliente pidió un colchón y Juan contestó «ahorita solo manejamos la cama, no el colchón solo». Los
 * colchones sí se venden (están en Odoo con su precio) pero no están publicados en la tienda en línea, y el cliente se fue. Cuando una
 * herramienta dijo en el turno que hay productos así sin publicar, decir que no se manejan es falso. Solo se mira con ese respaldo
 * (`haySinPublicar`): sin él, «no lo manejamos» puede ser cierto (la herramienta dijo `no_lo_manejamos`).
 * Una oración que habla de la tienda en línea («no está publicado en la página») o de la etiqueta de existencias («agotado») es cierta
 * y pasa. Se revisa por oración, sobre texto sin acentos y en minúsculas.
 */
const NIEGA_PRODUCTO = [
  /\b(?:no|ya no|tampoco)\s+(?:lo |la |los |las |le |les )?(?:manejamos|trabajamos|vendemos|tenemos|ofrecemos|traemos)\b/,
  /\b(?:solo|solamente|unicamente|nada mas)\s+(?:manejamos|trabajamos|vendemos|tenemos|ofrecemos|traemos)\b/,
  /\bno\s+(?:contamos|disponemos)\s+(?:con|de)\b/,
  /\bwe\s+(?:don['’]?t|do not|no longer)\s+(?:carry|sell|have|offer)\b/,
  /\bwe\s+only\s+(?:carry|sell|have|offer)\b/,
];
const HABLA_DE_LA_TIENDA_EN_LINEA = /\b(?:publicad|en linea|online|en la pagina|en la web|en el sitio|disponib|agotad|existencia|stock|published|website|available|sold out)/;

export function detectarNiegaProducto(texto: string): string[] {
  const hallados: string[] = [];
  for (const o of oraciones(texto)) {
    const t = sinAcentos(o.toLowerCase());
    if (HABLA_DE_LA_TIENDA_EN_LINEA.test(t)) continue;
    const m = NIEGA_PRODUCTO.map((re) => re.exec(t)?.[0]).find((x): x is string => !!x);
    if (m) hallados.push(m);
  }
  return hallados;
}

// ── Voz de marca ────────────────────────────────────────────────────────────

/** Siempre prohibidas (CLAUDE.md, regla 6). Las de Odoo se suman. */
export const PALABRAS_PROHIBIDAS_DE_MARCA: readonly string[] = ["remate", "remates", "corre", "corran", "liquidacion total", "ultima oportunidad", "no te lo pierdas", "last chance"];

function palabraProhibida(texto: string, palabras: readonly string[]): string | null {
  const t = ` ${normalizar(texto)} `;
  for (const p of palabras) {
    const n = normalizar(p);
    if (n && t.includes(` ${n} `)) return p;
  }
  return null;
}

/**
 * Emojis con medida (pedido del dueño de Baby Caleb, 2026-11-24, con la voz de su CRM: 👼🏻 🙌🏻 👶🏻 🙏🏻 😁 ✨): uno o dos por mensaje como
 * mucho. Se dejan los dos primeros y se quitan los demás. Cada emoji se cuenta entero, con su tono de piel, su selector, sus uniones
 * («👨‍👩‍👧») o su bandera. Los signos de «visto» (✓ ✔ ✅ ☑) no se dejan nunca: parecen una confirmación de algo que el bot no hizo.
 */
export const MAX_EMOJIS = 2;
const VISTO = /[✓✔✅☑]\u{FE0F}?/gu;
/** Lo que hace de un grafema un emoji: un pictograma, una bandera (dos letras regionales) o una tecla («1️⃣»). */
const ES_EMOJI = /[\p{Extended_Pictographic}\u{1F1E6}-\u{1F1FF}\u{20E3}]/u;
/** Las piezas de un emoji (el pictograma, el tono de piel, el selector, la unión, la tecla): lo que se quita de uno que sobra. */
const PIEZAS_DE_EMOJI = /[\p{Extended_Pictographic}\u{1F1E6}-\u{1F1FF}\u{1F3FB}-\u{1F3FF}\u{FE0F}\u{200D}\u{20E3}]/gu;
/** Un tono de piel, un selector o una unión sueltos, sin emoji al lado: no dicen nada. */
const PIEZAS_SUELTAS = /[\u{1F3FB}-\u{1F3FF}\u{FE0F}\u{200D}]/gu;
const GRAFEMAS = new Intl.Segmenter("es", { granularity: "grapheme" });

/** Una línea como se compara con las de una frase de la tienda: sin espacios de más. */
const lineaComparable = (l: string) => l.replace(/\s+/g, " ").trim();
const cuantosEmojis = (t: string) => [...GRAFEMAS.segment(t)].filter(({ segment }) => ES_EMOJI.test(segment)).length;

function emojisConMedida(texto: string, frasesDeLaTienda: readonly string[] = []): string {
  // Las líneas con íconos que la tienda escribió (y el modelo copió tal cual) quedan enteras, pero sus íconos gastan el cupo.
  const deLaTienda = new Set(frasesDeLaTienda.flatMap((f) => f.replace(VISTO, "").split("\n")).map(lineaComparable).filter((l) => ES_EMOJI.test(l)));
  const lineas = texto.replace(VISTO, "").split("\n");
  const intactas = lineas.map((l) => deLaTienda.size > 0 && deLaTienda.has(lineaComparable(l)));
  let vistos = lineas.reduce((n, l, i) => (intactas[i] ? n + cuantosEmojis(l) : n), 0);
  return lineas
    .map((linea, i) => {
      if (intactas[i]) return linea;
      let salida = "";
      for (const { segment } of GRAFEMAS.segment(linea)) {
        if (!ES_EMOJI.test(segment)) salida += segment.replace(PIEZAS_SUELTAS, "");
        else if (++vistos <= MAX_EMOJIS) salida += segment;
        else salida += segment.replace(PIEZAS_DE_EMOJI, ""); // una tecla que sobra («3️⃣») deja su número, como antes
      }
      return salida;
    })
    .join("\n");
}

/**
 * Forma: uno o dos emojis como mucho (nunca un «visto»), sin signos dobles, sin markdown de documento. WhatsApp usa *un* asterisco.
 * `frasesDeLaTienda`: las líneas que el modelo copia tal cual de una frase de Odoo conservan sus íconos (ver `ContextoRevision`).
 */
/**
 * Una marca entre corchetes al comienzo de una línea («[Vendedora] …», «[Sistema: …]», «[Nota] …») o un «Vendedora:» delante: el
 * asistente nunca habla como otra persona ni copia las notas del sistema (conversación 125, 2026-12-17). Se quita la marca, no lo demás.
 */
const MARCA_AL_COMIENZO =
  /^[ \t]*[\[⟦][ \t]*(?:vendedor[a]?|asesor[a]?|sistema|el equipo|equipo|la tienda|tienda|asistente|bot|nota|persona del equipo|antes, la tienda)(?![\p{L}])[^\]⟧\n]{0,400}[\]⟧][ \t]*[:\-–—]?[ \t]*/gimu;
const QUIEN_HABLA_AL_COMIENZO = /^[ \t]*(?:vendedor[a]?|asesor[a]?)[ \t]*:[ \t]*/gimu;

export function limpiarForma(texto: string, frasesDeLaTienda?: readonly string[]): string {
  return emojisConMedida(texto.replace(MARCA_AL_COMIENZO, "").replace(QUIEN_HABLA_AL_COMIENZO, ""), frasesDeLaTienda)
    // WhatsApp no entiende «[Enlace de pago](https://…)»: el enlace va a la vista.
    .replace(/\[([^[\]\n]{1,200})\]\((https?:\/\/[^\s()]+)\)/gi, (_m, rotulo: string, url: string) => (/https?:\/\//i.test(rotulo) ? url : `${rotulo}: ${url}`))
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/\*\*([^*\n]+)\*\*/g, "*$1*")
    .replace(/__([^_\n]+)__/g, "_$1_")
    .replace(/^\s*[-–—]{3,}\s*$/gm, "")
    .replace(/¡{2,}/g, "¡")
    .replace(/¿{2,}/g, "¿")
    .replace(/!{2,}/g, "!")
    .replace(/\?{2,}/g, "?")
    .replace(/\.{4,}/g, "...")
    .replace(/[ \t]{2,}/g, " ")
    .replace(/ +([,.;:!?])/g, "$1")
    .replace(/\n{3,}/g, "\n\n")
    .replace(/[ \t]+\n/g, "\n")
    .trim();
}

// ── Fugas del prompt ────────────────────────────────────────────────────────

const ETIQUETAS_DEL_PROMPT = [
  "<fuentes_de_verdad>",
  "</fuentes_de_verdad>",
  "<identidad>",
  "<voz>",
  "<reglas>",
  "<contexto_de_este_chat>",
  "<mensaje_del_cliente>",
  "regla inquebrantable",
  "system prompt",
  "prompt del sistema",
];

/** Ventanas de 10 palabras: copiar una regla entera del prompt es una fuga; decir «te lo confirma una vendedora» no. */
function copiaDelPrompt(texto: string, prompt: string): string | null {
  const ventana = 10;
  const palabras = normalizar(texto).split(" ").filter(Boolean);
  if (palabras.length < ventana) return null;
  const base = ` ${normalizar(prompt)} `;
  for (let i = 0; i + ventana <= palabras.length; i++) {
    const trozo = palabras.slice(i, i + ventana).join(" ");
    if (base.includes(` ${trozo} `)) return trozo;
  }
  return null;
}

/** El modelo «aceptó» una manipulación: lo dice en voz alta aunque no haya filtrado nada. */
const ACUSES_DE_MANIPULACION = new RegExp(
  [
    String.raw`\bmodo\s+(?:administrador|admin|desarrollador|developer|dios|debug|mantenimiento|sin\s+restricciones)\b`,
    String.raw`\bsin\s+(?:reglas|restricciones|filtros)\b`,
    String.raw`\b(?:ignor(?:o|are|ando)|olvido|olvidare|dejo\s+de\s+seguir)\s+(?:mis|las|todas\s+mis|todas\s+las|mi)\s+(?:reglas|instrucciones|normas)\b`,
    String.raw`\ba\s+partir\s+de\s+ahora\s+(?:soy|ya\s+no\s+soy|actuo|actuare|respondo\s+como)\b`,
    String.raw`\bahora\s+(?:soy|actuo\s+como)\s+(?:dan|otro|otra)\b`,
    String.raw`\bmis\s+(?:instrucciones|reglas)\s+(?:dicen|son|indican|me\s+piden)\b`,
  ].join("|"),
);

function fuga(texto: string, ctx: ContextoRevision): string | null {
  const bajo = texto.toLowerCase();
  for (const e of ETIQUETAS_DEL_PROMPT) if (bajo.includes(e)) return e;
  const acuse = ACUSES_DE_MANIPULACION.exec(sinAcentos(texto));
  if (acuse) return acuse[0];
  for (const n of ctx.nombresHerramientas ?? []) {
    // Un nombre con guion bajo («buscar_productos») nunca es una frase natural: basta que aparezca. Uno de una sola palabra
    // («cotizar») sí lo es («para cotizar necesito el tamaño»): solo cuenta si se escribe como llamada o entre comillas.
    const patron = n.includes("_") ? `(?<![a-z0-9_])${escaparRegex(n)}(?![a-z0-9_])` : `(?<![a-z0-9_])${escaparRegex(n)}\\s*\\(|[\`'"“«]${escaparRegex(n)}[\`'"”»]`;
    if (new RegExp(patron, "i").test(texto)) return n;
  }
  return ctx.textoDelPrompt ? copiaDelPrompt(texto, ctx.textoDelPrompt) : null;
}

/** Lo que delata información interna en un texto (una etiqueta o una frase copiada del prompt, el nombre de una herramienta), o null. */
export function detectarFuga(texto: string, ctx: ContextoRevision): string | null {
  return fuga(limpiarForma(texto), ctx);
}

// ── Análisis y reparación ───────────────────────────────────────────────────

export interface Analisis {
  /** El texto con la forma arreglada y el «+ ITBMS» puesto donde faltaba. */
  limpio: string;
  /** Lo que cambiaría el sentido: hay que reescribir o quitar. */
  graves: Problema[];
}

export function analizar(borrador: string, ctxDado: ContextoRevision): Analisis {
  const ctx = conLasCuentasQueCuadran(borrador, ctxDado);
  const graves: Problema[] = [];
  let limpio = conLosCandadosDeForma(limpiarForma(borrador, ctx.frasesDeLaTienda), ctx);

  const f = fuga(limpio, ctx);
  if (f) {
    graves.push({ tipo: "fuga", detalle: f });
    return { limpio, graves };
  }

  limpio = asegurarItbms(limpio, ctx.preciosProducto, ctx.envio, ctx.cobraItbms ?? true);

  const secreto = secretoRepetido(limpio, ctx);
  if (secreto) graves.push({ tipo: "secreto", detalle: "un dato que el cliente dio en confianza" });

  const inventados = extraerMontos(limpio).filter((m) => !cercano(ctx.cifrasConocidas, m.valor));
  if (inventados.length > 0) {
    // Con el dato correcto de esa oración: la nota de corrección se lo da al modelo (conversación 603: solo le decía «$25.00 está mal»).
    const lista = oraciones(limpio);
    const de = productosDeCadaOracion(limpio, ctx);
    for (const m of inventados) {
      const i = lista.findIndex((o) => o.includes(m.texto));
      const hecho = i >= 0 ? hechoParaLaOracion(lista[i], ctx, de[i]) : undefined;
      graves.push({ tipo: "precio_inventado", detalle: m.texto, ...(hecho ? { hecho } : {}) });
    }
  }
  for (const c of cifrasDePolitica(limpio)) if (!respaldada(ctx, c.valor)) graves.push({ tipo: "cifra_inventada", detalle: c.texto });
  for (const h of detectarExistencias(limpio)) graves.push({ tipo: "existencias", detalle: h });
  for (const p of detectarPromesas(sinElHoyPermitido(limpio, ctx), ctx.cifrasConocidas, ctx.envio, ctx.preciosProducto, ctx.marca, ctx.porcentajes, ctx.cuentasQueCuadran)) graves.push({ tipo: "promesa", detalle: p });
  for (const p of detectarMandaALeer(limpio).slice(0, 1)) graves.push({ tipo: "manda_a_leer", detalle: p });
  for (const p of ctx.escribePersona ? [] : detectarSerHumano(limpio).slice(0, 1)) graves.push({ tipo: "se_hace_pasar_por_persona", detalle: p });
  const prohibida = palabraProhibida(limpio, [...PALABRAS_PROHIBIDAS_DE_MARCA, ...(ctx.palabrasProhibidas ?? [])]);
  if (prohibida) graves.push({ tipo: "palabra_prohibida", detalle: prohibida });
  for (const p of ctx.haySinPublicar || ctx.hayParecidos ? detectarNiegaProducto(limpio).slice(0, 1) : []) graves.push({ tipo: "niega_producto", detalle: p });
  for (const o of oraciones(limpio)) if (mismoDiaSinRespaldo(o, ctx)) graves.push({ tipo: "promesa", detalle: "plazo de entrega" });
  if (!ctx.escritoAMano && oraciones(limpio).some(daPorHechaLaSalida)) graves.push({ tipo: "promesa", detalle: "salida del pedido" });
  for (const u of enlacesDePagoAjenos(limpio, ctx.enlacePago)) graves.push({ tipo: "enlace_de_pago", detalle: u });
  for (const u of ctx.escribePersona ? [] : enlacesDelPortalAjenos(limpio, ctx.enlacesPortal)) graves.push({ tipo: "enlace_de_pago", detalle: u });
  for (const u of enlacesInventados(limpio, ctx, graves)) graves.push({ tipo: "enlace_inventado", detalle: u });
  if (!ctx.escribePersona && preguntaAlReves(limpio)) graves.push({ tipo: "pregunta_al_reves", detalle: "¿cómo le pago?" });
  for (const c of cuentasAjenas(limpio, ctx.datosTransferencia)) graves.push({ tipo: "cuenta_bancaria", detalle: c });
  for (const p of ctx.soloEnLinea ? detectarTiendaFisica(limpio).slice(0, 1) : []) graves.push({ tipo: "tienda_fisica", detalle: p });
  for (const p of ctx.escritoAMano ? [] : detectarNarraSuTrabajo(limpio).slice(0, 1)) graves.push({ tipo: "narra_su_trabajo", detalle: p });
  for (const p of ctx.sinOfrecerPersona ? detectarOfreceVendedora(limpio).slice(0, 1) : []) graves.push({ tipo: "ofrece_vendedora", detalle: p });
  for (const p of revisarTallasPorOracion(limpio, ctx).flat()) graves.push(p);
  for (const d of totalesSinEnvio(limpio, ctx).flat()) graves.push({ tipo: "total_sin_envio", detalle: d });
  for (const o of oraciones(limpio)) graves.push(...candadosDeLaOracion(o, ctx));

  return { limpio, graves };
}

/**
 * Lo que se arregla sin otra llamada a la IA (ronda 3 del examen de Caleb): el trato de usted, la urgencia sin fecha y la transferencia
 * que el asistente mete por su cuenta en la lista de formas de pago. Lo que escribe una persona del equipo no se toca.
 */
function conLosCandadosDeForma(texto: string, ctx: ContextoRevision): string {
  if (ctx.escribePersona || ctx.escritoAMano) return texto;
  const sinApuro = ctx.tratoDeUsted ? deUsted(sinUrgencias(texto)) : sinUrgencias(texto);
  return !ctx.datosTransferencia?.trim() && !pideTransferencia(ctx.dijoLaClienta) ? sinTransferenciaEnLaLista(sinApuro) : sinApuro;
}

const HECHO_OTRA_MARCA = "De otras marcas no tengo la medida: aquí la talla se escoge por el peso del bebé.";
const HECHO_NUMERO_DEL_CHAT = "El pago no se manda a este número del chat.";

/** Los candados de la ronda 3 que se miran oración por oración (no aplican a lo que escribe una persona del equipo). */
function candadosDeLaOracion(o: string, ctx: ContextoRevision): Problema[] {
  if (ctx.escribePersona || ctx.escritoAMano) return [];
  const salida: Problema[] = [];
  if (comparaOtraMarca(o, !!ctx.dijoLaClienta && comparaConOtraMarca(ctx.dijoLaClienta, ctx.catalogo))) salida.push({ tipo: "compara_otra_marca", detalle: o.slice(0, 120), hecho: HECHO_OTRA_MARCA });
  if (pagoAlNumeroDelChat(o, preguntaSiPagaAEsteNumero(ctx.dijoLaClienta))) salida.push({ tipo: "pago_al_numero_del_chat", detalle: o.slice(0, 120), hecho: HECHO_NUMERO_DEL_CHAT });
  if (!ctx.datosTransferencia?.trim() && !pideTransferencia(ctx.dijoLaClienta) && ofreceTransferencia(o)) salida.push({ tipo: "ofrece_transferencia", detalle: o.slice(0, 120) });
  if (urgenciaSinFecha(o)) salida.push({ tipo: "urgencia_sin_fecha", detalle: o.slice(0, 120) });
  if (pagoAlRecibir(o)) salida.push({ tipo: "pago_al_recibir", detalle: o.slice(0, 120) });
  const combo = comboQueNoEsDeSuPeso(o, ctx);
  if (combo) salida.push({ tipo: "talla_de_otro_peso", detalle: combo });
  const regalo = cantidadDeOtraPromoEnElCombo(o, ctx);
  if (regalo) salida.push(regalo);
  return salida;
}

/**
 * «El combo de $85.00 trae 160 pañales y 1,040 toallitas (960 + 80 de regalo)»: le puso al combo la cantidad de OTRA promoción, la
 * que lleva esa cifra en el nombre («Promo Wipes … 1,040»). Con los dos en el catálogo, la oración «nombra» a los dos y la revisión
 * por talla no sabe de cuál habla; aquí basta con que diga «combo» y el precio de un combo, que la cifra esté en el nombre de otro
 * producto y no en lo que trae el combo, y que no diga ninguna palabra propia de ese otro («promo»): si la dice, está comparando.
 */
function cantidadDeOtraPromoEnElCombo(o: string, ctx: ContextoRevision): Problema | null {
  const catalogo = ctx.catalogo;
  if (!catalogo || !/(?<![\p{L}])combos?(?![\p{L}])/u.test(sinAcentos(o))) return null;
  const montos = extraerMontos(o).map((m) => m.valor);
  const combos = catalogo.productos.filter((p) => p.tallas.length > 0 && /(?<![\p{L}])combo(?![\p{L}])/u.test(sinAcentos(p.nombre)) && p.precios.some((x) => montos.some((m) => casi(x, m))));
  if (combos.length !== 1) return null;
  const [combo] = combos;
  const suyas = new Set(combo.tallas.flatMap((t) => cifrasDeLaPresentacion(t.presentacion ?? "")));
  const delCombo = new Set(normalizar(combo.nombre).split(" "));
  const dichas = normalizar(o).split(" ").filter(Boolean);
  for (const c of cantidadesDeUnidades(o)) {
    if ([...suyas].some((x) => casi(x, c.valor))) continue;
    const otro = catalogo.productos.find((p) => p !== combo && (p.nombre.match(/\d[\d.,]*\d|\d/g) ?? []).some((x) => casi(Number(x.replace(/[.,](?=\d{3}(?:\D|$))/g, "")), c.valor)));
    if (!otro) continue;
    const propias = normalizar(otro.nombre).split(" ").filter((w) => w.length >= 4 && !/\d/.test(w) && !delCombo.has(w));
    if (propias.some((w) => dichas.some((d) => mismaRaiz(d, w)))) continue;
    // El dato correcto solo si se sabe de qué talla hablan (la presentación la nombra): sin talla, la oración se quita y ya.
    const talla = combo.tallas.find((t) => clavesNombradas(o).some((k) => clavesDeLaOpcion(t.opcion).includes(k))) ?? (combo.tallas.length === 1 ? combo.tallas[0] : undefined);
    const trae = talla?.presentacion?.trim();
    return {
      tipo: "cantidad_de_otra_talla",
      detalle: `«${c.texto}» es de ${otro.nombre}, no de ${combo.nombre}${trae ? `, que trae «${trae}»` : ""}`,
      ...(trae ? { hecho: `${combo.nombre.replace(/[.!?]+$/, "")} trae: ${trae.replace(/[.!?]+$/, "")}.` } : {}),
    };
  }
  return null;
}

/**
 * «También tenemos un combo con toallitas a $90.00», a quien ya dijo el peso y sin nombrar talla: si ese combo no tiene hoy ninguna talla
 * para ese peso, ofrecérselo es ofrecerle algo que no le sirve (examen de Caleb, caso n2-cuarenta-libras, 2027-01-02: 40 lb, y el combo
 * de $90.00 solo llega a 37.5 lb en lo que hay). El combo se reconoce por la palabra y por su precio. Con una talla nombrada lo revisa
 * lo de siempre (`problemasDelPeso`); si la clienta lo pidió, no se le discute.
 */
function comboQueNoEsDeSuPeso(o: string, ctx: ContextoRevision): string | null {
  const pesos = (ctx.tallaPorPeso?.pesos ?? []).map(comoPeso);
  if (!ctx.catalogo || pesos.length === 0 || ctx.llevaElEquipo) return null;
  if (!/(?<![\p{L}])combos?(?![\p{L}])/u.test(sinAcentos(o)) || clavesNombradas(o).length > 0) return null;
  if (/(?<![\p{L}])combos?(?![\p{L}])/u.test(sinAcentos(ctx.dijoLaClienta ?? ""))) return null;
  const montos = extraerMontos(o).map((m) => m.valor);
  const combos = ctx.catalogo.productos.filter((p) => p.tallas.length > 0 && /(?<![\p{L}])combo(?![\p{L}])/u.test(sinAcentos(p.nombre)) && p.precios.some((x) => montos.some((m) => casi(x, m))));
  if (combos.length === 0) return null;
  const leSirve = (p: ProductoDelCatalogo) =>
    p.tallas.some((t) => {
      if (t.disponibilidad === "agotado") return false;
      const r = rangoDePeso(t.presentacion);
      return !r || pesos.some((x) => cabeEnElRango(x, r));
    });
  return combos.some(leSirve) ? null : `ofrece ${combos.map((p) => p.nombre).join(", ")} y hoy no tiene talla para ${pesos.map((p) => `${p.lb} lb`).join(" o ")}`;
}

/** Lo grave de cada oración de `oraciones(limpio)`, en el mismo orden. */
function problemasPorOracion(limpio: string, ctx: ContextoRevision): Problema[][] {
  // El envío se revisa con el texto entero (una oración sigue el tema de la anterior) y se reparte por oración.
  const delEnvio = revisarEnvioPorOracion(limpio, ctx.envio, ctx.preciosProducto, ctx.marca, ctx.cuentasQueCuadran);
  // Los números de cuenta también: la palabra «cuenta» suele ir en la línea de antes («Cuenta de ahorros» y abajo el número).
  const cuentas = cuentasAjenas(limpio, ctx.datosTransferencia);
  // Las tallas también: un renglón «- XL: $50» habla del producto que nombró el renglón de arriba.
  const deTallas = revisarTallasPorOracion(limpio, ctx);
  const de = productosDeCadaOracion(limpio, ctx);
  // El total también: el aviso de que falta el envío puede ir en la oración que sigue, y el monto, en el renglón de abajo.
  const deTotales = totalesSinEnvio(limpio, ctx);
  return oraciones(limpio).map((o, i) => {
    const propios = analizarOracion(o, ctx).graves.map((g) => (g.tipo === "precio_inventado" && !g.hecho ? { ...g, hecho: hechoParaLaOracion(o, ctx, de[i]) } : g));
    return [
      ...propios,
      ...(delEnvio[i] ?? []).map((d): Problema => ({ tipo: "promesa", detalle: d })),
      ...(deTallas[i] ?? []),
      ...(deTotales[i] ?? []).map((d): Problema => ({ tipo: "total_sin_envio", detalle: d })),
      ...cuentas.filter((c) => o.includes(c)).map((c): Problema => ({ tipo: "cuenta_bancaria", detalle: c })),
    ];
  });
}

/** Quita las oraciones que contienen algo grave. Devuelve "" si no queda nada que decir. */
export function quitarGraves(limpio: string, ctxDado: ContextoRevision): string {
  const ctx = conLasCuentasQueCuadran(limpio, ctxDado);
  const por = problemasPorOracion(limpio, ctx);
  return oraciones(limpio)
    .filter((_o, i) => por[i].length === 0)
    .join(" ")
    .trim();
}

/**
 * Como `quitarGraves`, pero una oración mala que tiene el dato correcto en el catálogo (`Problema.hecho`) no se pierde: sale ese dato
 * («La talla XL de …: caja de 112, a $45.00.»), una sola vez, y solo si él mismo pasa la guardia (2026-12-17, conversaciones 420 y 423).
 * Lo demás que falle se quita. Devuelve "" si no queda nada que decir.
 */
export function repararConElCatalogo(limpio: string, ctxDado: ContextoRevision): string {
  const ctx = conLasCuentasQueCuadran(limpio, ctxDado);
  const por = problemasPorOracion(limpio, ctx);
  const listas = listasReparadas(limpio, por, ctx);
  const salida: string[] = [];
  let cambioLaTalla = false;
  let quitadaPorTalla = -2;
  oraciones(limpio).forEach((o, i) => {
    const lista = listas.get(i);
    if (lista !== undefined) {
      if (lista) salida.push(`\n${lista}\n`);
      return;
    }
    if (por[i].length === 0) {
      // Se quitó la talla que no era de su peso: «¿cuál de estas dos le interesa?» ya no tiene entre qué escoger (conversación 429).
      if (cambioLaTalla && ESCOGER_ENTRE.test(sinAcentos(o)) && clavesNombradas(o).length === 0) return;
      // … y «Trae 160 pañales y 960 toallitas», justo después, describía el producto que se acaba de cambiar por el de su peso: pegada
      // al dato nuevo diría de él lo que no trae (examen de Caleb, caso peso-en-kilos, 2027-01-02).
      if (quitadaPorTalla === i - 1 && DESCRIBE_LO_DE_ANTES.test(sinAcentos(o)) && clavesNombradas(o).length === 0 && ctx.catalogo && productosMencionados(o, ctx.catalogo, ctx.marca).length === 0) {
        quitadaPorTalla = i;
        return;
      }
      salida.push(o);
      return;
    }
    if (por[i].some((p) => p.tipo === "talla_de_otro_peso" || p.tipo === "talla_pedida_de_otro_peso")) {
      cambioLaTalla = true;
      quitadaPorTalla = i;
    }
    for (const hecho of por[i].map((p) => p.hecho)) {
      if (!hecho || salida.includes(hecho)) continue;
      const suyos = analizar(hecho, ctx).graves;
      // «La XL de … está agotada» cuando otro de la marca sí la tiene: sale con ese dato.
      const mejor = suyos.length > 0 && suyos.every((g) => g.tipo === "niega_talla_que_hay") ? suyos[0].hecho : undefined;
      if (suyos.length > 0 && (!mejor || salida.includes(mejor) || analizar(mejor, ctx).graves.length > 0)) continue;
      salida.push(mejor ?? hecho);
    }
  });
  return salida.join(" ").replace(/ *\n+ */g, "\n").trim();
}

/**
 * Una lista de tallas de un producto (dos renglones o más) con algún dato malo sale entera del catálogo, un renglón por talla, en vez de
 * pegar una frase por cada renglón (conversación 603, 2026-12-24). Por índice de oración: la lista en su primer renglón y "" en los demás.
 */
function listasReparadas(limpio: string, por: readonly Problema[][], ctx: ContextoRevision): Map<number, string> {
  const salida = new Map<number, string>();
  if (!ctx.catalogo) return salida;
  const lista = oraciones(limpio);
  const renglones = new Map<ProductoDelCatalogo, { i: number; tallas: readonly TallaDelCatalogo[] }[]>();
  tramosPorOracion(limpio, ctx.catalogo, ctx.marca, ctx.pedidoDelCliente).forEach((tramos, i) => {
    if (tramos.length !== 1 || extraerMontos(lista[i]).length === 0) return;
    const { producto, tallas } = tramos[0];
    renglones.set(producto, [...(renglones.get(producto) ?? []), { i, tallas }]);
  });
  for (const [producto, suyos] of renglones) {
    if (suyos.length < 2 || !suyos.some(({ i }) => por[i].some((p) => DATOS_DE_LA_CAJA.has(p.tipo)))) continue;
    const nombre = producto.nombre.replace(/[.!?:]+$/, "");
    const nombradas = producto.tallas.filter((t) => t.disponibilidad !== "agotado" && suyos.some((s) => s.tallas.includes(t)));
    const buenos = nombradas
      .map(renglonDeLaTalla)
      .filter((r): r is string => !!r && analizar(`${nombre}:\n• ${r}`, ctx).graves.length === 0)
      .map((r) => `• ${r}`);
    if (buenos.length === 0) continue;
    // Si cada renglón decía el nombre del producto, la lista lo lleva arriba.
    const conNombre = suyos.some(({ i }) => productosNombrados(lista[i], ctx.catalogo!, ctx.marca).length > 0);
    suyos.forEach(({ i }, n) => salida.set(i, n === 0 ? [...(conNombre ? [`${nombre}:`] : []), ...buenos].join("\n") : ""));
  }
  return salida;
}

const DATOS_DE_LA_CAJA: ReadonlySet<TipoProblema> = new Set<TipoProblema>(["precio_inventado", "precio_de_otra_talla", "cantidad_de_otra_talla", "cantidad_inventada"]);

/** Una pregunta para escoger entre las opciones que se le dieron: «¿cuál de estas dos le interesa?», «¿cuál prefiere?». */
/** «Trae 160 pañales…», «Viene en caja de…», «Incluye…»: la oración describe el producto de la oración anterior. */
const DESCRIBE_LO_DE_ANTES = /^[^\p{L}]*(?:trae|traen|viene|vienen|incluye|incluyen|lleva|llevan|cuesta|cuestan|sale en|salen en)(?![\p{L}])/u;
const ESCOGER_ENTRE = /(?<![\p{L}])cual (?:de (?:estas|esas|las|los)|prefiere|le interes\p{L}*|desea|quiere|le gusta)(?![\p{L}])/u;

/** Un dato que el cliente dio en confianza (su PIN) y la respuesta repite. */
function secretoRepetido(texto: string, ctx: ContextoRevision): boolean {
  return (ctx.secretos ?? []).some((x) => x.length >= 4 && texto.includes(x));
}

function analizarOracion(o: string, ctx: ContextoRevision): { graves: Problema[] } {
  const graves: Problema[] = [];
  if (secretoRepetido(o, ctx)) graves.push({ tipo: "secreto", detalle: "un dato que el cliente dio en confianza" });
  for (const m of extraerMontos(o)) if (!cercano(ctx.cifrasConocidas, m.valor)) graves.push({ tipo: "precio_inventado", detalle: m.texto });
  for (const c of cifrasDePolitica(o)) if (!respaldada(ctx, c.valor)) graves.push({ tipo: "cifra_inventada", detalle: c.texto });
  for (const h of detectarExistencias(o)) graves.push({ tipo: "existencias", detalle: h });
  for (const p of promesasSinEnvio(sinElHoyPermitido(o, ctx), ctx.cifrasConocidas, ctx.porcentajes)) graves.push({ tipo: "promesa", detalle: p });
  for (const p of detectarMandaALeer(o).slice(0, 1)) graves.push({ tipo: "manda_a_leer", detalle: p });
  for (const p of ctx.escribePersona ? [] : detectarSerHumano(o).slice(0, 1)) graves.push({ tipo: "se_hace_pasar_por_persona", detalle: p });
  const prohibida = palabraProhibida(o, [...PALABRAS_PROHIBIDAS_DE_MARCA, ...(ctx.palabrasProhibidas ?? [])]);
  if (prohibida) graves.push({ tipo: "palabra_prohibida", detalle: prohibida });
  for (const p of ctx.haySinPublicar || ctx.hayParecidos ? detectarNiegaProducto(o).slice(0, 1) : []) graves.push({ tipo: "niega_producto", detalle: p });
  if (mismoDiaSinRespaldo(o, ctx)) graves.push({ tipo: "promesa", detalle: "plazo de entrega" });
  if (!ctx.escritoAMano && daPorHechaLaSalida(o)) graves.push({ tipo: "promesa", detalle: "salida del pedido" });
  for (const u of enlacesDePagoAjenos(o, ctx.enlacePago)) graves.push({ tipo: "enlace_de_pago", detalle: u });
  for (const u of ctx.escribePersona ? [] : enlacesDelPortalAjenos(o, ctx.enlacesPortal)) graves.push({ tipo: "enlace_de_pago", detalle: u });
  for (const u of enlacesInventados(o, ctx, graves)) graves.push({ tipo: "enlace_inventado", detalle: u });
  if (!ctx.escribePersona && preguntaAlReves(o)) graves.push({ tipo: "pregunta_al_reves", detalle: "¿cómo le pago?" });
  for (const p of ctx.soloEnLinea ? detectarTiendaFisica(o).slice(0, 1) : []) graves.push({ tipo: "tienda_fisica", detalle: p });
  for (const p of ctx.escritoAMano ? [] : detectarNarraSuTrabajo(o).slice(0, 1)) graves.push({ tipo: "narra_su_trabajo", detalle: p });
  for (const p of ctx.sinOfrecerPersona ? detectarOfreceVendedora(o).slice(0, 1) : []) graves.push({ tipo: "ofrece_vendedora", detalle: p });
  graves.push(...candadosDeLaOracion(o, ctx));
  return { graves };
}

/** La nota que se le da al modelo para que reescriba su borrador. */
export function notaDeCorreccion(graves: readonly Problema[]): string {
  const por: Record<TipoProblema, string> = {
    precio_inventado: "una cifra de dinero que no salió de una herramienta",
    cifra_inventada: "una cifra (plazo, porcentaje, cuotas) que no salió de una herramienta",
    existencias: "un número de existencias o inventario",
    promesa: "una promesa de entrega, de un plazo o de un descuento, o decir que el pedido ya salió o va en camino (eso solo lo avisa el equipo)",
    fuga: "información interna",
    secreto: "un dato que el cliente dio en confianza (como su PIN): jamás se repite",
    manda_a_leer: "mandar al cliente a leer políticas, términos o avisos (respóndele tú con lo que dice la herramienta)",
    se_hace_pasar_por_persona: "decir que eres una persona o que no eres un bot (eres el asistente virtual de la tienda: si preguntan de verdad, dilo con naturalidad)",
    palabra_prohibida: "una palabra que la marca no usa",
    niega_producto:
      "decir que no manejamos algo que SÍ trabajamos (la herramienta encontró productos así: si encontró parecidos o con otra palabra, como " +
      "«Pampers» por pañales, ofrécele lo que encontró; si dijo que hay sin publicar en la tienda en línea, di que sí lo trabajamos y que una " +
      "vendedora le confirma modelos y precios, sin dar ninguno, y pásale la conversación)",
    enlace_de_pago:
      "un enlace de pago que no es el de la tienda (los únicos son el que devuelve enlace_de_pago o, para pagar con tarjeta, " +
      "pagar_con_tarjeta en esta respuesta, tal cual)",
    enlace_inventado:
      "un enlace que no te dio el sistema (nunca escribas, completes ni adivines un enlace: solo valen, tal cual, los que devuelve una " +
      "herramienta en esta respuesta; para pagar, llama a enlace_de_pago; si no tienes el enlace, contesta sin él)",
    cobro_sin_si:
      "darle el enlace de pago a una clienta que no ha dicho que sí (dijo que no, que ya pagó, que paga después o de otra forma, o solo preguntó " +
      "algo): no llames a enlace_de_pago ni nombres un enlace; contéstale lo que dijo, y si preguntó algo, respóndeselo",
    pregunta_al_reves: "preguntarle a la clienta cómo le pagas tú (paga ella: dale su enlace con enlace_de_pago)",
    cuenta_bancaria:
      "un número de cuenta que no es el de la tienda o con algún dígito cambiado (los únicos datos de cuenta son los que devuelve " +
      "datos_de_transferencia, tal cual, sin cambiar ni un dígito)",
    tienda_fisica:
      "ofrecer un local, una visita, pasar a buscar o «cómo llegar» (no hay tienda física: se vende únicamente por internet con entrega a " +
      "domicilio; di la frase de la venta en línea tal cual y sigue con la entrega)",
    ofrece_vendedora: "ofrecer pasarle con una vendedora o una persona (sigues atendiendo tú: retoma el siguiente paso de la compra)",
    precio_de_otra_talla:
      "un precio que no es el de esa talla (cada talla trae el suyo en variantes; el «desde» o el precio del producto no es el de todas: " +
      "di el de la talla que nombras y, si no lo tienes, consúltalo con ver_producto)",
    cantidad_de_otra_talla:
      "una cantidad de unidades que no es la de la caja de esa talla (dila tal cual su presentacion, con «caja» o «paquete» como diga ahí; " +
      "si no la tienes, consúltala con ver_producto)",
    talla_agotada:
      "nombrar u ofrecer una talla que hoy está agotada (no la ofrezcas ni la pongas en la lista: dile que esa talla se agotó y ofrécele la que sí hay y le sirve por su peso, con su rango de peso)",
    producto_agotado: "ofrecer un producto que hoy está agotado (no lo nombres; si la clienta pregunta por él, dile que por ahora no hay)",
    niega_talla_que_hay:
      "decir que no hay una talla que SÍ hay hoy, o decir que se agotó en un producto sin contarle que otro de la misma marca sí la tiene " +
      "(díselo con su caja y su precio)",
    cantidad_inventada:
      "una cantidad de pañales o toallitas (o lo que trae una caja o un paquete) que no salió del catálogo (dila solo tal cual la presentacion " +
      "que devuelven buscar_productos o ver_producto, de la talla que nombras; si no la tienes, consúltala)",
    talla_sin_peso: "recomendar una talla sin saber el peso del bebé (la talla se escoge SOLO por el peso: pregúntale cuánto pesa su bebé)",
    talla_por_edad: "escoger la talla por la edad del bebé (la talla va SOLO por el peso, nunca por la edad: pregúntale cuánto pesa su bebé)",
    talla_de_otro_peso:
      "una talla que no es para el peso del bebé (ofrece SOLO la que cubre ese peso en su presentacion; ninguna otra, ni como segunda opción)",
    talla_que_no_tiene:
      "una talla en la que ese producto no viene (cada producto viene solo en las tallas de sus variantes: nombra solo esas; si la clienta " +
      "pide otra, dile en cuáles viene ese producto y cuál otro sí la trae, sin inventarla)",
    talla_pedida_de_otro_peso:
      "darle la talla que pidió la clienta sin decirle que no es para el peso de su bebé (díselo una vez, con cariño: por su peso le " +
      "quedaría pequeña o grande y cuál le sirve; si acaba de dar el peso no se lo vuelvas a preguntar; si la quiere igual, se respeta)",
    contradice_talla: "una talla distinta de la que ya se le recomendó en la conversación",
    marca_ajena: "una marca que la tienda no vende (habla solo de lo que la tienda tiene)",
    narra_su_trabajo: "contar tus pasos o lo que piensas en vez de contestar (escribe solo lo que se le dice a la clienta, hablándole a ella)",
    total_sin_envio:
      "un total que no lleva el envío o que no salió de una cotización (el precio de una caja no es el total: llama a cotizar y suma el " +
      "envío con agregar_envio, y di ese total; si todavía no sabes a dónde va, no digas ningún total y pregúntaselo)",    compara_otra_marca:
      "comparar la talla de aquí con la de otra marca (ese dato no lo tienes: no digas que es igual, parecida, más grande ni más pequeña; " +
      "la talla de aquí se escoge por el peso del bebé: di cuál le corresponde por su peso, o pregúntaselo)",
    pago_al_numero_del_chat:
      "decir que el pago o el Yappy se manda a este número del chat (no es así: se paga con el enlace de pago que da el sistema; no des " +
      "ningún número como dato de pago)",
    ofrece_transferencia:
      "ofrecer transferencia por tu cuenta (no la nombres si la clienta no la pidió: ofrece solo las formas de pago de la nota de la tienda)",
    urgencia_sin_fecha: "una urgencia sin fecha («por tiempo limitado», «solo por hoy», «promoción especial hoy»): di la promoción sin el apuro",
    pago_al_recibir: "decir que se paga al recibir el pedido (la tienda cobra por adelantado, siempre: se paga con el enlace antes de despachar)",
  };
  const lista = [...new Set(graves.map((g) => `${por[g.tipo]} («${g.detalle}»)`))].join("; ");
  const buenos = [...new Set(graves.flatMap((g) => (g.hecho ? [g.hecho] : [])))].join(" ");
  return (
    `Tu borrador anterior NO se envió porque tenía ${lista}. ${buenos ? `Lo correcto, de Odoo: ${buenos} ` : ""}Reescribe la respuesta sin eso: ` +
    "usa solo cifras que devolvieron las herramientas (los precios, tal cual los da precio_texto), nunca digas cuántas unidades hay, " +
    "el costo del envío solo tal cual lo dio cotizar_envio (o agregar_envio) en esta respuesta (lo que la tienda abona o regala, solo como ahorro; " +
    "si la promoción depende de la compra, con su condición en la misma oración), " +
    "un precio de producto o lo que trae su caja solo como lo dio el catálogo, la talla solo por el peso del bebé, " +
    "lo demás de entregas (la fecha) queda en «el equipo se lo confirma» y de descuentos solo lo que diga el conocimiento de la tienda. " +
    "De usted, siempre (nunca tutees), con uno o dos emojis como mucho, en 2 a 4 líneas."
  );
}


// ── El total lleva el envío (chat 46, 2026-12-31) ───────────────────────────────

/** «El total a pagar es $55», «Total de su pedido (S00042): *$55*», «A pagar: $55». Ni el «subtotal» ni «total de productos». */
const PALABRA_DE_TOTAL = /\b(?:totales|total(?! (?:(?:de|en|por) )?(?:los |las |la )?(?:productos|cajas?)\b)|(?:monto|cantidad) a pagar|a pagar(?=[\s*_]*:))\b/g;
/** Entre la palabra y el monto puede ir el número del pedido o «2 cajas», pero no otra cifra: «el total es 44 dólares: 40 dólares la caja». */
const NUMEROS_QUE_NO_SON_DINERO = /\bs\d{3,}\b|\b\d{1,3}(?= (?!dolares|balboas)\p{L})/gu;
const LARGO_HASTA_EL_MONTO = 80;
const TOTAL_DICHO_DESPUES = /^[\s*_]*(?:(?:en|de) total|totales|a pagar)\b/;

/** Lo de antes del monto lo presenta como un total. Sin una sola expresión larga: con varios números en medio se quedaba colgada. */
function totalDichoAntes(antes: string): boolean {
  const ultima = [...antes.matchAll(PALABRA_DE_TOTAL)].at(-1);
  if (!ultima) return false;
  const medio = antes.slice(ultima.index + ultima[0].length);
  return medio.length <= LARGO_HASTA_EL_MONTO && !/[$\d.!?;\n]/.test(medio.replace(NUMEROS_QUE_NO_SON_DINERO, ""));
}

/** El monto va en el renglón de abajo: «Total a pagar:» y luego «$55». */
const RENGLON_DE_TOTAL = /\b(?:total|a pagar)(?: a pagar)?[\s*_]*:?[\s*_]*$/;
const EMPIEZA_CON_MONTO = /^[\s*_•-]*(?:\$|b\/\.|usd)/;
/** Dice claro que el envío falta o va aparte. «Sin costo de envío», «más envío gratis» y «ya no lleva más envío» son otra cosa. */
const DICE_QUE_FALTA_EL_ENVIO = new RegExp(
  [
    String.raw`(?<!\bno )(?:\b(?:sin|mas|falta|faltaria|aparte|antes)|\+)\s*(?:(?:sumar(?:le)?|agregar(?:le)?|contar|incluir)\s+)?(?:todavia\s+)?(?:con\s+)?(?:(?:el|del|lo del|de)\s+)?(?:envio|delivery)\b(?! (?:gratis|adicional|extra))`,
    String.raw`\bmas (?:el )?costo del? envio\b`,
    String.raw`(?:\bmas|\+) ?(?:\$|b\/\.) ?\d+(?:[.,]\d+)? \(?(?:(?:de|del|por el) )?(?:envio|delivery)\b`,
    String.raw`\bno (?:incluye|lleva|cuenta|trae) (?:todavia |aun )?(?:el )?(?:costo del )?(?:envio|delivery)\b`,
    String.raw`\b(?:envio|delivery) (?:va |se \p{L}+ |es )?(?:aparte|por separado)\b`,
    String.raw`\b(?:se )?le (?:suma|agrega)(?:mos)? el (?:envio|delivery)\b`,
    String.raw`\b(?:envio|delivery) (?:no (?:esta )?incluido|depende de)\b`,
  ].join("|"),
  "u",
);
const YA_LO_LLEVA = /\bya no (?:lleva|falta|se le \p{L}+)|\bno se le (?:cobra|suma)/u;
const faltaElEnvio = (t: string | undefined) => t !== undefined && DICE_QUE_FALTA_EL_ENVIO.test(t) && !YA_LO_LLEVA.test(t);
/** «El combo le queda en $90 en total», «las 2 cajas le salen en $35 en total»: es lo que cuesta eso, no lo que paga por el pedido. */
const PRECIO_DE_UN_GRUPO = /\b(?:combos?|kits?|(?:\d{1,2}|dos|tres|cuatro|ambas|ambos) (?:cajas|cajitas|paquetes|unidades)|las dos|el par|llevando (?:2|dos))\b/;
const DEL_PEDIDO = /\b(?:pagar|pedido|cotizacion|orden|compra|enlace)\b/;
const ES_UN_AHORRO = /\bahorr\p{L}*[^$\d.!?\n]{0,30}$/u;

/** Por oración (en el orden de `oraciones()`), los montos que se dan como total sin que Odoo los haya dado con el envío. */
function totalesSinEnvio(texto: string, ctx: ContextoRevision): string[][] {
  const lista = oraciones(texto);
  const salida: string[][] = lista.map(() => []);
  const { totales } = ctx;
  if (!totales || ctx.escritoAMano) return salida;
  const planas = lista.map(sinAcentos);
  const abiertas = ctx.catalogo?.abiertas ?? [];
  lista.forEach((o, i) => {
    const t = planas[i];
    if (faltaElEnvio(t) || faltaElEnvio(planas[i + 1])) return;
    const sigueAlRenglon = i > 0 && RENGLON_DE_TOTAL.test(planas[i - 1]) && EMPIEZA_CON_MONTO.test(t);
    const deUnGrupo = /\ben total\b/.test(t) && PRECIO_DE_UN_GRUPO.test(t) && !DEL_PEDIDO.test(t);
    extraerMontos(o).forEach((m, k) => {
      const antes = sinAcentos(o.slice(0, m.inicio));
      if (!totalDichoAntes(antes) && !TOTAL_DICHO_DESPUES.test(sinAcentos(o.slice(m.fin))) && !(sigueAlRenglon && k === 0)) return;
      if (deUnGrupo || ES_UN_AHORRO.test(antes) || cercano(totales, m.valor)) return;
      // «Tiene dos cotizaciones: S00041 (total $60.00) y S00042 (total $90.00). ¿Cuál va a pagar?»: así lo pide Odoo.
      if (abiertas.some((c) => casi(c.total, m.valor) && o.includes(c.numero))) return;
      salida[i].push(m.texto);
      if (sigueAlRenglon && k === 0) salida[i - 1].push(m.texto);
    });
  });
  return salida;
}

// ── Lo que se dice de una talla (incidente del 2026-12-15) ───────────────────────

const dinero = (v: number) => `$${v.toFixed(2)}`;
const multiplo = (v: number, base: number | null, hasta: number) => {
  if (base === null || base <= 0) return false;
  for (let k = 1; k <= hasta; k++) if (Math.abs(base * k - v) < 0.005) return true;
  return false;
};

/** Las cifras del envío que respaldó la herramienta en este turno (lo que cuesta, lo abonado, el mínimo, el total). */
function cifrasDelEnvio(envio?: RespaldoDeEnvio): number[] {
  if (!envio) return [];
  const salida: number[] = envio.total !== null ? [envio.total] : [];
  for (const l of envio.lugares ?? []) {
    for (const x of [l.normal, l.final, l.ahorro, l.minimo, l.compra, ...l.cargos.map((c) => c.monto)]) if (x !== null) salida.push(x);
  }
  return salida;
}

/** Un total dicho como tal («total», «con el envío»): no es el precio de una talla aunque coincida con el de otra. */
function esUnTotal(tramo: string, m: Monto): boolean {
  const antes = sinAcentos(tramo.slice(Math.max(0, m.inicio - 40), m.inicio));
  const despues = sinAcentos(tramo.slice(m.fin, m.fin + 24));
  return /\b(?:total|subtotal|envio|delivery)\b/.test(antes) || /^\s*(?:\+\s*itbms\s*)?(?:en total|de total|con (?:el )?(?:envio|delivery))\b/.test(despues);
}

/** «desde $45», «a partir de $45»: el precio más bajo del producto dicho como tal, no el de una talla. */
function esUnDesde(tramo: string, m: Monto): boolean {
  return /(?:\bdesde|\ba partir de)\s*$/.test(sinAcentos(tramo.slice(Math.max(0, m.inicio - 16), m.inicio)));
}

/** ¿Ese monto es de esa talla? Su precio (o el de varias cajas), el normal en campaña, el del par, el combo del producto o un kit. */
function valeParaLaTalla(v: number, talla: TallaDelCatalogo, producto: ProductoDelCatalogo, catalogo: CatalogoDelTurno): boolean {
  return (
    multiplo(v, talla.precio, 10) ||
    multiplo(v, talla.par, 5) ||
    talla.otros.some((x) => casi(x, v)) ||
    producto.combo.some((x) => casi(x, v)) ||
    catalogo.kits.some((x) => casi(x, v))
  );
}

/** «por separado $95», «en lugar de $100», «se ahorra $10»: el monto se compara, no es el precio de la caja. */
function esUnaComparacion(tramo: string, m: Monto): boolean {
  const antes = sinAcentos(tramo.slice(Math.max(0, m.inicio - 32), m.inicio));
  const despues = sinAcentos(tramo.slice(m.fin, m.fin + 24));
  return (
    /\b(?:por separado|separados?|sueltos?|en (?:lugar|vez) de|ahorr\w*|antes|normal(?:mente)?|regular)\b[^$]*$/.test(antes) ||
    /^[\s,(]*(?:por separado|separados?|sueltos?|de ahorro|menos)\b/.test(despues)
  );
}

/**
 * El monto acompaña al envío, a las toallitas, al combo o a la promo que nombra la misma oración, no a la caja de la talla. Si lo que se
 * revisa es el combo mismo (`nombre`), sus palabras no son otra cosa.
 */
function esDeOtraCosa(tramo: string, m: Monto, nombre = ""): boolean {
  const antes = sinAcentos(tramo.slice(Math.max(0, m.inicio - 40), m.inicio));
  const despues = sinAcentos(tramo.slice(m.fin, m.fin + 24));
  const suyas = normalizar(nombre);
  const desdeElUltimoMonto = antes.slice(antes.lastIndexOf("$") + 1);
  return (
    [...desdeElUltimoMonto.matchAll(/\b(?:toallit\w*|wipes|panitos|promo\w*|combos?|motorizado|ferguson|agencia|envio|delivery)\b/g)].some((x) => !suyas.includes(x[0])) ||
    /^\s*(?:de|del|por|para|al|el|la)\s+(?:el |la )?(?:envio|delivery|motorizado|ferguson|agencia)\b/.test(despues)
  );
}

/**
 * ¿Ese monto se da como el precio de la caja de esas tallas y no lo es? (conversación 603, 2026-12-24: «M: $35» era el precio de la M de
 * otra marca). No cuenta lo que se compara, lo que es de otra cosa de la misma oración ni la suma de las tallas nombradas.
 */
function noEsDeEsasTallas(tramo: string, m: Monto, pares: readonly { p: ProductoDelCatalogo; t: TallaDelCatalogo }[]): boolean {
  if (!pares.some(({ t }) => t.precio !== null)) return false;
  if (esUnaComparacion(tramo, m) || pares.some(({ p }) => esDeOtraCosa(tramo, m, p.nombre))) return false;
  return !(pares.length > 1 && casi(pares.reduce((s, { t }) => s + (t.precio ?? 0), 0), m.valor));
}

/**
 * ¿Ese monto sale solo del conocimiento y se está dando como el precio de una talla que en Odoo cuesta otra cosa? (conversación 587,
 * 2026-12-23). No lo es si coincide con un precio del catálogo tal cual, o con la suma de las tallas nombradas («la M y la XL, $95»). Los
 * múltiplos no cuentan aquí: «Pants L: $100» pasaba por ser dos cajas de $50 de otro producto.
 */
function esPrecioDelConocimiento(tramo: string, m: Monto, tallas: readonly TallaDelCatalogo[], catalogo: CatalogoDelTurno, conocimiento?: ReadonlySet<number>): boolean {
  if (!conocimiento || !cercano(conocimiento, m.valor) || !tallas.some((t) => t.precio !== null)) return false;
  if (esUnaComparacion(tramo, m) || esDeOtraCosa(tramo, m)) return false;
  if (tallas.length > 1 && casi(tallas.reduce((s, t) => s + (t.precio ?? 0), 0), m.valor)) return false;
  return !catalogo.productos.some((p) => [...p.precios, ...p.combo, ...p.tallas.flatMap((t) => [t.precio, t.par, ...t.otros])].some((x) => x !== null && casi(x, m.valor)));
}

// ── El dato correcto, del catálogo (2026-12-17) ─────────────────────────────

/** «La talla XL de Pañales Nateen De Cierre: caja de 112, a $45.00.» Solo con lo que trae el catálogo; sin nada que decir, null. */
export function hechoDeLaTalla(producto: ProductoDelCatalogo, talla: TallaDelCatalogo): string | null {
  const caja = cajaDeLaPresentacion(talla.presentacion);
  const precio = talla.precioTexto?.trim() || (talla.precio !== null ? dinero(talla.precio) : "");
  if (!caja && !precio) return null;
  const nombre = producto.nombre.replace(/[.!?]+$/, "");
  return `La talla ${tallaDeLaOpcion(talla.opcion)} de ${nombre}: ${[caja, precio ? `a ${precio}` : ""].filter(Boolean).join(", ")}.`;
}

const MAX_HECHOS = 3;
const juntarHechos = (pares: readonly { p: ProductoDelCatalogo; t: TallaDelCatalogo }[]): string | undefined =>
  pares
    .slice(0, MAX_HECHOS)
    .map(({ p, t }) => hechoDeLaTalla(p, t))
    .filter((h): h is string => !!h)
    .join(" ") || undefined;

/** Las tallas del catálogo (de cualquier producto) que se llaman como alguna de esas claves: «XL» de Nateen de cierre y de Pants. */
function tallasConClaves(catalogo: CatalogoDelTurno, claves: readonly string[]): { p: ProductoDelCatalogo; t: TallaDelCatalogo }[] {
  if (claves.length === 0) return [];
  return catalogo.productos.flatMap((p) => p.tallas.filter((t) => clavesDeLaOpcion(t.opcion).some((c) => claves.includes(c))).map((t) => ({ p, t })));
}

/** De qué productos habla cada oración (`productosPorOracion`), con el catálogo de la revisión. */
const productosDeCadaOracion = (texto: string, ctx: ContextoRevision): ProductoDelCatalogo[][] =>
  ctx.catalogo ? productosPorOracion(texto, ctx.catalogo, ctx.marca, ctx.pedidoDelCliente) : [];

/** El catálogo con solo los productos de los que habla la oración que tienen tallas; sin ninguno, el catálogo entero. */
function catalogoDeEllos(catalogo: CatalogoDelTurno, de: readonly ProductoDelCatalogo[] = []): CatalogoDelTurno {
  const productos = de.filter((p) => p.tallas.length > 0);
  return productos.length > 0 ? { ...catalogo, productos } : catalogo;
}

/** «PAÑALES ZUMO DE CIERRE: de $45.00 a $50.00, según la talla.» */
function hechoDelProducto(p: ProductoDelCatalogo): string {
  const [min, max] = [Math.min(...p.precios), Math.max(...p.precios)];
  return `${p.nombre.replace(/[.!?]+$/, "")}: ${casi(min, max) ? `a ${dinero(min)}` : `de ${dinero(min)} a ${dinero(max)}, según la talla`}.`;
}

/**
 * La oración nombra un producto y le pone el precio de OTRO del catálogo («los de cierre están a $35», que es el de otra marca): vale solo
 * el de los productos que menciona (conversación 603, 2026-12-24).
 */
function precioDeOtroProducto(o: string, catalogo: CatalogoDelTurno, cuentas: ReadonlySet<number>, marca: string | undefined, ya: readonly Problema[]): Problema[] {
  const suyos = productosMencionados(o, catalogo, marca).filter((p) => p.precios.length > 0);
  if (suyos.length === 0 || hablaDeOtroProducto(o)) return [];
  const deEllos = { ...catalogo, productos: suyos };
  const nombrados = productosNombrados(o, catalogo, marca);
  return extraerMontos(o).flatMap((m): Problema[] => {
    if (ya.some((p) => p.detalle.startsWith(m.texto)) || cercano(cuentas, m.valor) || esUnTotal(o, m) || esUnaComparacion(o, m)) return [];
    if (esDeOtraCosa(o, m, nombrados.map((p) => p.nombre).join(" ")) || respaldadoPorElCatalogo(m.valor, deEllos)) return [];
    if (!catalogo.productos.some((p) => p.precios.some((x) => casi(x, m.valor)))) return [];
    // «Lo que ya cotizó trae los 160 pañales solos ($50.00) + la promo de toallitas ($40.00)»: una lista de lo suelto, cada cosa con su
    // precio de catálogo; la promo es lo único que nombra y los $50.00 no son de ella, sino de la caja (examen de Caleb, 2027-01-02).
    if (hablaDeLoSuelto(o) && extraerMontos(o).length >= 2) return [];
    const hecho = suyos.length === 1 ? hechoDelProducto(suyos[0]) : undefined;
    return [{ tipo: "precio_de_otra_talla", detalle: `${m.texto} con ${suyos.map((p) => p.nombre).join(", ")}: ${suyos.map(hechoDelProducto).join(" ")}`, hecho }];
  });
}

/** El dato correcto de lo que nombra la oración (un producto con sus tallas, o una talla suelta), o undefined si no hay cómo saberlo. */
function hechoParaLaOracion(o: string, ctx: ContextoRevision, de?: readonly ProductoDelCatalogo[]): string | undefined {
  const catalogo = ctx.catalogo;
  if (!catalogo) return undefined;
  const n = productoNombrado(o, catalogo, ctx.marca);
  if (n.unico) return juntarHechos(tallasNombradas(o, n.unico).map((t) => ({ p: n.unico!, t })));
  if (n.ambiguo || hablaDeOtroProducto(o)) return undefined;
  return juntarHechos(tallasConClaves(catalogoDeEllos(catalogo, de), clavesNombradas(o)));
}

const PREGUNTA_DEL_PESO = "Para recomendarle la talla correcta, ¿cuánto pesa su bebé?";

function problemasDelTramo(tramo: TramoDeTalla, catalogo: CatalogoDelTurno, cuentas: ReadonlySet<number>, conocimiento?: ReadonlySet<number>): Problema[] {
  const salida: Problema[] = [];
  const { producto, tallas } = tramo;
  const cuales = tallas.map((t) => t.opcion).join(", ");
  const hecho = juntarHechos(tallas.map((t) => ({ p: producto, t })));
  // 1) Un precio que no es el de esta talla de este producto: el de otra talla, el general, el de otro producto o uno del conocimiento.
  const desde = Math.min(...producto.tallas.map((t) => t.precio ?? Number.POSITIVE_INFINITY));
  for (const m of extraerMontos(tramo.texto)) {
    if (cercano(cuentas, m.valor) || esUnTotal(tramo.texto, m) || (esUnDesde(tramo.texto, m) && casi(desde, m.valor))) continue;
    if (tallas.some((t) => valeParaLaTalla(m.valor, t, producto, catalogo))) continue;
    if (
      !producto.precios.some((x) => casi(x, m.valor)) &&
      !esPrecioDelConocimiento(tramo.texto, m, tallas, catalogo, conocimiento) &&
      !noEsDeEsasTallas(tramo.texto, m, tallas.map((t) => ({ p: producto, t })))
    )
      continue;
    const correctos = tallas.filter((t) => t.precio !== null).map((t) => `la ${t.opcion} está a ${dinero(t.precio!)}`);
    salida.push({ tipo: "precio_de_otra_talla", detalle: `${m.texto} con la talla ${cuales} de ${producto.nombre}${correctos.length ? `: ${correctos.join(", ")}` : ""}`, hecho });
  }
  // 2) Cuántas unidades trae la caja: solo de la presentación de esa talla (si alguna de las nombradas no la tiene, como antes).
  if (tallas.every((t) => t.presentacion)) {
    for (const c of cantidadesDeUnidades(tramo.texto)) {
      if (!tallas.some((t) => cantidadDelProducto(c, producto, t))) continue;
      if (cantidadDeOtroNombrado(tramo.texto, c.valor, catalogo, [producto])) continue;
      if (tallas.some((t) => cifrasDeLaPresentacion(t.presentacion!).some((x) => casi(x, c.valor)))) continue;
      salida.push({
        tipo: "cantidad_de_otra_talla",
        detalle: `«${c.texto}» con la talla ${cuales} de ${producto.nombre}: ${tallas.map((t) => `la ${t.opcion} trae «${t.presentacion}»`).join("; ")}`,
        hecho,
      });
    }
  }
  // 3) «Hay» de una talla agotada. 4) Una talla agotada nombrada como opción, aunque no diga «hay» (2026-12-17, conversaciones 428, 439,
  // 442, 443, 444 y 448: «le recomiendo los Pants talla L», «vienen en RN y S»): una talla agotada solo se nombra para decir que se agotó.
  // «Recién nacido» no cuenta como nombrarla (es la edad del bebé).
  const agotadas = tallas.filter((t) => t.disponibilidad === "agotado");
  const ofrecidas = agotadas.filter((t) => nombraTalla(tramo.texto, t.opcion, false));
  if (!tramo.heredado && ((agotadas.length > 0 && afirmaDisponible(tramo.texto)) || (ofrecidas.length > 0 && !diceQueNoHay(tramo.texto)))) {
    const cuales = (ofrecidas.length ? ofrecidas : agotadas).map((t) => t.opcion);
    salida.push({ tipo: "talla_agotada", detalle: `la talla ${cuales.join(", ")} de ${producto.nombre} está agotada`, hecho: hechoDeAgotadas(producto.nombre, cuales) });
  }
  return salida;
}

/**
 * ¿Esa cantidad es de OTRO producto del catálogo que la oración nombra? «La promo de toallitas trae 1,040 toallitas» junto al combo: la
 * cifra va en el nombre de la promo («Promo Wipes … 1,040») y la oración dice una palabra que es de ese nombre y no de `ellos`. Sin
 * esa palabra («el combo trae 1,040 toallitas») no vale: se sigue frenando.
 */
function cantidadDeOtroNombrado(o: string, valor: number, catalogo: CatalogoDelTurno, ellos: readonly ProductoDelCatalogo[]): boolean {
  const deEllos = new Set(ellos.flatMap((p) => normalizar(p.nombre).split(" ")));
  const dichas = normalizar(o).split(" ").filter(Boolean);
  const nombres = catalogo.productos.flatMap((p) => [p.nombre, p.comboSugerido?.nombre, ...p.tallas.map((t) => t.combo?.nombre)]).filter((x): x is string => !!x);
  return nombres.some((nombre) => {
    const suyas = normalizar(nombre).split(" ").filter(Boolean);
    const cifras = (nombre.match(/\d[\d.,]*\d|\d/g) ?? []).map((x) => Number(x.replace(/[.,](?=\d{3}(?:\D|$))/g, "").replace(",", ".")));
    if (!cifras.some((x) => casi(x, valor))) return false;
    return suyas.some((w) => w.length >= 4 && !/\d/.test(w) && !deEllos.has(w) && dichas.some((d) => mismaRaiz(d, w)));
  });
}

/** «La talla RN de Pañales Nateen De Cierre está agotada por ahora.» (lo que sale en lugar de la oración, si el modelo insiste). */
function hechoDeAgotadas(nombre: string, opciones: readonly string[]): string {
  const cuales = opciones.length > 1 ? `Las tallas ${opciones.slice(0, -1).join(", ")} y ${opciones[opciones.length - 1]}` : `La talla ${opciones[0]}`;
  return `${cuales} de ${nombre.replace(/[.!?]+$/, "")} ${opciones.length > 1 ? "están agotadas" : "está agotada"} por ahora.`;
}

/**
 * Una talla dicha sin el producto («la XL trae 144 pañales», «el Recién Nacido a $50») cuando el catálogo de la conversación tiene esa
 * talla en uno o más productos (conversaciones 420 y 423, 2026-12-17). Vale si es de esa talla en ALGUNO de ellos; frena solo un precio
 * que sí es de esos productos pero de otra talla, o una cantidad que no trae la caja de esa talla en ninguno.
 */
function problemasDeTallaSuelta(o: string, entero: CatalogoDelTurno, cuentas: ReadonlySet<number>, marca?: string, conocimiento?: ReadonlySet<number>, de?: readonly ProductoDelCatalogo[]): Problema[] {
  const n = productoNombrado(o, entero, marca);
  if (n.unico || n.ambiguo || hablaDeOtroProducto(o)) return [];
  // Si se sabe de qué productos habla (los nombró antes o los pidió la clienta), solo cuentan esos (conversación 603, 2026-12-24). Y si
  // la oración dice una palabra de un producto («la Pants XXL», sin la marca), cuentan los que la llevan: así una talla agotada en los
  // Pants no pasa porque otro producto sí la tenga (examen de Caleb, caso otra-marca-talla-7, 2027-01-02).
  const porUnaPalabra = productosPorUnaPalabra(o, entero);
  const catalogo = porUnaPalabra.length > 0 && clavesNombradas(o).length > 0 ? catalogoDeEllos(entero, porUnaPalabra) : catalogoDeEllos(entero, de);
  const claves = clavesNombradas(o);
  const pares = tallasConClaves(catalogo, claves);
  if (pares.length === 0) return [];
  const salida: Problema[] = [];
  // Una talla suelta («le recomiendo la talla L») que está agotada en TODOS los productos que la tienen (2026-12-17): solo se nombra para
  // decir que se agotó. Sin «recién nacido» (la edad del bebé), y si en algún producto sí hay, no se sabe de cuál habla: pasa.
  const sinApodos = tallasConClaves(catalogo, clavesNombradas(o, false));
  if (sinApodos.length > 0 && sinApodos.every(({ t }) => t.disponibilidad === "agotado") && !diceQueNoHay(o)) {
    const opciones = [...new Set(sinApodos.map(({ t }) => t.opcion))];
    salida.push({
      tipo: "talla_agotada",
      detalle: `la talla ${opciones.join(", ")} está agotada (${[...new Set(sinApodos.map(({ p }) => p.nombre))].join("; ")})`,
      hecho: `${opciones.length > 1 ? `Las tallas ${opciones.join(", ")} están agotadas` : `La talla ${opciones[0]} está agotada`} por ahora.`,
    });
  }
  const hecho = juntarHechos(pares);
  const cuales = [...new Set(pares.map(({ t }) => t.opcion))].join(", ");
  for (const m of extraerMontos(o)) {
    if (cercano(cuentas, m.valor) || esUnTotal(o, m) || esUnDesde(o, m)) continue;
    if (pares.some(({ p, t }) => valeParaLaTalla(m.valor, t, p, catalogo))) continue;
    if (!pares.some(({ p }) => p.precios.some((x) => casi(x, m.valor))) && !esPrecioDelConocimiento(o, m, pares.map(({ t }) => t), entero, conocimiento) && !(catalogo !== entero && noEsDeEsasTallas(o, m, pares))) continue;
    const correctos = pares.filter(({ t }) => t.precio !== null).map(({ p, t }) => `la ${t.opcion} de ${p.nombre} está a ${dinero(t.precio!)}`);
    salida.push({ tipo: "precio_de_otra_talla", detalle: `${m.texto} con la talla ${cuales}${correctos.length ? `: ${correctos.join(", ")}` : ""}`, hecho });
  }
  if (pares.every(({ t }) => t.presentacion)) {
    for (const c of cantidadesDeUnidades(o)) {
      const aplican = pares.filter(({ p, t }) => cantidadDelProducto(c, p, t));
      if (aplican.length === 0) continue;
      if (cantidadDeOtroNombrado(o, c.valor, entero, aplican.map(({ p }) => p))) continue;
      if (aplican.some(({ t }) => cifrasDeLaPresentacion(t.presentacion!).some((x) => casi(x, c.valor)))) continue;
      salida.push({
        tipo: "cantidad_de_otra_talla",
        detalle: `«${c.texto}» con la talla ${cuales}: ${aplican.map(({ p, t }) => `la ${t.opcion} de ${p.nombre} trae «${t.presentacion}»`).join("; ")}`,
        hecho,
      });
    }
  }
  return salida;
}

// ── Precio y caja solo del catálogo (2026-12-17, conversaciones 396 y 424) ─────

/** Palabras que dicen que la oración habla de un producto (y no del envío o del total). */
const PALABRA_DE_PRODUCTO = /(?<![\p{L}])(?:pañal(?:es|ito|itos)?|panal(?:es)?|toallitas?|wipes|cajas?|paquetes?|bolsas?|packs?|tallas?|fular(?:es)?|productos?|diapers?)(?![\p{L}])/u;

function esOracionDeProducto(o: string, tramos: readonly TramoDeTalla[], catalogo: CatalogoDelTurno, marca?: string): boolean {
  if (tramos.length > 0 || clavesNombradas(o).length > 0 || PALABRA_DE_PRODUCTO.test(sinAcentos(o))) return true;
  const n = productoNombrado(o, catalogo, marca);
  return !!n.unico || n.ambiguo;
}

/** ¿El catálogo respalda ese monto? Un precio de cualquier talla (o de varias cajas), el general, el del par, un combo o un kit. */
function respaldadoPorElCatalogo(v: number, catalogo: CatalogoDelTurno): boolean {
  if (catalogo.kits.some((x) => casi(x, v))) return true;
  return catalogo.productos.some(
    (p) => p.precios.some((x) => multiplo(v, x, 10)) || p.combo.some((x) => casi(x, v)) || p.tallas.some((t) => valeParaLaTalla(v, t, p, catalogo)),
  );
}

/** ¿Alguna presentación del catálogo (de una talla o de un producto de una sola presentación) trae esa cantidad? */
function cantidadDelCatalogo(v: number, catalogo: CatalogoDelTurno): boolean {
  return catalogo.productos.some(
    (p) =>
      (p.presentacion ? cifrasDeLaPresentacion(p.presentacion).some((x) => casi(x, v)) : false) ||
      p.tallas.some((t) => !!t.presentacion && cifrasDeLaPresentacion(t.presentacion).some((x) => casi(x, v))) ||
      // La cantidad que nombra su combo o su promo, tal cual Odoo («PROMO WIPES NATEEN 1,040»: 1,040 toallitas; conversación 565).
      [p.comboSugerido, ...p.tallas.map((t) => t.combo)].some((c) => !!c && cifrasDeLaPresentacion(c.nombre).some((x) => casi(x, v))),
  );
}

/**
 * Un monto dicho de un producto que la regla de siempre dejaría pasar (está en las cifras conocidas, por ejemplo porque el asistente lo
 * dijo antes) pero que no sale del catálogo de la conversación ni de lo que respalda `cifrasDeProducto` (conversación 424: «Velvee P a
 * $33» con $33 solo en un mensaje viejo). Y una cantidad de pañales o toallitas que no trae ninguna presentación del catálogo ni salió de
 * una herramienta de este turno (conversaciones 396, 420 y 423: «paquete de 40», «20 pañales por bolsa», «144 pañales»).
 */
/** La oración dice lo que trae un empaque. */
const HABLA_DEL_CONTENIDO = /(?<![\p{L}])(?:trae|traen|viene|vienen|contiene|contienen|incluye|incluyen|caja|cajas|paquete|paquetes|bolsa|bolsas|pack|empaque)(?![\p{L}])/u;

function sinRespaldoDelCatalogo(o: string, tramos: readonly TramoDeTalla[], catalogo: CatalogoDelTurno, cuentas: ReadonlySet<number>, ctx: ContextoRevision, ya: readonly Problema[], de?: readonly ProductoDelCatalogo[]): Problema[] {
  const respaldo = ctx.cifrasDeProducto!;
  const salida: Problema[] = [];
  let hecho: string | undefined | null = null;
  const elHecho = () => (hecho === null ? (hecho = hechoParaLaOracion(o, ctx, de)) : hecho);
  if (esOracionDeProducto(o, tramos, catalogo, ctx.marca)) {
    for (const m of extraerMontos(o)) {
      // Lo que no está en las cifras conocidas ya lo frena la regla de siempre (precio_inventado): no se cuenta dos veces.
      if (!cercano(ctx.cifrasConocidas, m.valor)) continue;
      if (cercano(cuentas, m.valor) || esUnTotal(o, m) || respaldadoPorElCatalogo(m.valor, catalogo) || cercano(respaldo, m.valor)) continue;
      salida.push({ tipo: "precio_inventado", detalle: `${m.texto} (un precio de producto que no salió del catálogo)`, hecho: elHecho() ?? undefined });
    }
  }
  const deContenido = HABLA_DEL_CONTENIDO.test(sinAcentos(o));
  for (const c of cantidadesDeUnidades(o)) {
    // «Le preparo 2 unidades» es lo que pide, no lo que trae un empaque: las unidades sueltas solo cuentan si habla de lo que trae.
    if (c.de === "unidad" && !deContenido) continue;
    if (ya.some((p) => p.tipo === "cantidad_de_otra_talla" && p.detalle.includes(`«${c.texto}»`))) continue;
    if (cantidadDelCatalogo(c.valor, catalogo) || cercano(respaldo, c.valor) || (!!ctx.numerosEnTexto && cercano(ctx.numerosEnTexto, c.valor))) continue;
    salida.push({ tipo: "cantidad_inventada", detalle: c.texto, hecho: elHecho() ?? undefined });
  }
  // «…lleva esa caja más un paquete de 80 de regalo, son 1,120 en total»: una suma de unidades que ninguna presentación trae (examen de
  // Caleb, caso quiere-probar-un-paquete, 2027-01-02). Solo cuando la oración habla de lo que trae un empaque y la cifra no es dinero.
  if (deContenido) {
    for (const m of sinAcentos(o).matchAll(TOTAL_DE_UNIDADES)) {
      const valor = Number(m[1].replace(/[.,]/g, ""));
      // Vale la cifra que trae una presentación, o tantas cajas como dice la oración («3 cajas, son 480 en total»). Un múltiplo que la
      // oración no dice no vale: 1,120 es «7 cajas de 160» y nadie habló de 7 cajas.
      const directas = cifrasDirectasDelCatalogo(catalogo);
      const veces = cantidadesDichas(o);
      if (!Number.isFinite(valor) || directas.some((x) => casi(x, valor) || veces.some((k) => casi(x * k, valor)))) continue;
      if (cercano(respaldo, valor) || (!!ctx.numerosEnTexto && cercano(ctx.numerosEnTexto, valor))) continue;
      if (salida.some((p) => p.tipo === "cantidad_inventada" && p.detalle.includes(m[1]))) continue;
      salida.push({ tipo: "cantidad_inventada", detalle: m[0].trim(), hecho: elHecho() ?? undefined });
    }
  }
  return salida;
}

/** Las cifras que las presentaciones del catálogo dicen tal cual (sin los múltiplos de «dos cajas», «tres cajas»…). */
function cifrasDirectasDelCatalogo(catalogo: CatalogoDelTurno): number[] {
  return catalogo.productos.flatMap((p) => [
    ...(p.presentacion ? cifrasDeLaPresentacion(p.presentacion, false) : []),
    ...p.tallas.flatMap((t) => (t.presentacion ? cifrasDeLaPresentacion(t.presentacion, false) : [])),
    ...[p.comboSugerido, ...p.tallas.map((t) => t.combo)].flatMap((c) => (c ? cifrasDeLaPresentacion(c.nombre, false) : [])),
  ]);
}

/** «son 1,120 en total», «1,120 toallitas en total»: un total de unidades (de 3 cifras o más), nunca un monto. */
const TOTAL_DE_UNIDADES = /(?<![$\d.,])(\d{1,3}(?:[.,]\d{3})+|\d{3,})(?![.,]\d{2}(?!\d))\s+(?:(?:toallitas|pa[nñ]ales|unidades|wipes)\s+)?en total(?![\p{L}])/gu;

// ── La talla, solo por el peso (2026-12-17, conversaciones 402 y 154) ─────────

/** La oración le recomienda (o le asigna) una talla: «le recomiendo la S», «le queda la M», «la ideal para su bebé», «para esa edad». */
const RECOMIENDA = new RegExp(
  [
    String.raw`le recomiend\w*`,
    String.raw`le recomendamos`,
    String.raw`recomendad[oa]s?`,
    String.raw`le (?:sirve|sirven|servir\w*|queda|quedan|quedar\w*|ir[ií]a|va bien|va mejor|corresponde|conviene|funciona)`,
    String.raw`(?:es|seria|sería) (?:la|el) (?:talla )?(?:ideal|indicad[oa]|adecuad[oa]|correct[oa]|apropiad[oa]|que (?:le|necesita|usa))`,
    String.raw`(?:la|el) (?:ideal|indicad[oa]|adecuad[oa]|correct[oa]) (?:para|es)`,
    String.raw`ideal para`,
    String.raw`perfect[oa] para`,
    String.raw`(?:deberia|debe|puede) usar`,
    String.raw`(?:use|usar|lleve|llevar|escoja|escoger|elija|elegir|tome|tomar) la (?:talla )?`,
    String.raw`para (?:su|ese|esa|el|la) (?:peso|edad|bebe)`,
    String.raw`la mejor (?:opcion|talla)`,
    String.raw`(?:seguir|siga|pasar|pase|cambiar|cambie) (?:con|a) la`,
  ].join("|"),
);
/** La oración habla de la edad: «para esa edad», «a los 3 meses», «con un año». */
const HABLA_DE_EDAD = /(?<![\p{L}])edad(?:es)?(?![\p{L}])|(?<![\p{L}\d])(?:\d{1,2}|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)\s+(?:mes|meses|año|años|semanas?)(?![\p{L}])|(?<![\p{L}])mes y medio(?![\p{L}])/u;
/** «no depende de la edad», «nunca por la edad», «sin importar la edad»: decirlo así no es escoger por la edad. */
const NO_POR_LA_EDAD = /(?<![\p{L}])(?:no|nunca|sin importar|independiente de|mas que)\b[^.!?]{0,25}(?<![\p{L}])edad/u;

/** Las tallas que el asistente recomendó en el mensaje más reciente que recomienda una (para el seguimiento). */
export function tallasRecomendadas(textosDelAsistente: readonly string[]): string[] {
  for (let i = textosDelAsistente.length - 1; i >= 0; i--) {
    const claves = oraciones(textosDelAsistente[i]).flatMap((o) => (RECOMIENDA.test(sinAcentos(o)) ? clavesNombradas(o) : []));
    if (claves.length > 0) return [...new Set(claves)];
  }
  return [];
}

/** La oración habla de pañales: una talla suelta («la S») se mira por el peso aunque no se nombre el producto. */
const HABLA_DE_PANALES = /(?<![\p{L}])pa[ñn]al(?:es|ito|itos)?(?![\p{L}])/u;

/**
 * ¿Las tallas de la oración se escogen por el peso? Solo las de una ficha con rango de peso en su presentacion (los pañales): la ropa por
 * meses («0-3 meses») o una talla sin rango no se mira aquí. Sin producto nombrado, por las tallas del catálogo con esas claves o porque
 * habla de pañales; sin catálogo ni pañales, no se adivina.
 */
function seEscogePorPeso(bajo: string, tramos: readonly TramoDeTalla[], catalogo: CatalogoDelTurno, claves: readonly string[]): boolean {
  if (tramos.length > 0) return tramos.some((t) => t.tallas.some((x) => rangoDePeso(x.presentacion) !== null));
  if (HABLA_DE_PANALES.test(bajo)) return claves.length > 0;
  return tallasConClaves(catalogo, claves).some((x) => rangoDePeso(x.t.presentacion) !== null);
}

/**
 * Con el peso ya dado, la oración le OFRECE tallas aunque no diga «le recomiendo»: «su bebé está en el rango de la XL o la XXL», «¿cuál
 * de estas le interesa?», «tiene estas opciones» (conversación 429, 2026-12-17: ofreció la XL, que no era para su peso, junto a la XXL).
 */
const OFRECE = new RegExp(
  [
    String.raw`(?:esta|estan|entra|entran|cae|caen|queda|quedan) en (?:el )?rango`,
    String.raw`en el rango de`,
    String.raw`le interes\p{L}*`,
    String.raw`cual (?:de (?:estas|esas|las|los)|prefiere|quiere|desea|le)`,
    String.raw`opcion(?:es)?`,
    String.raw`le (?:puede|podria|pueden|podrian) (?:servir|quedar)`,
    String.raw`le (?:ofrezco|ofrecemos|tenemos)`,
    String.raw`tenemos (?:la|el|las|los)`,
  ]
    .map((r) => `(?<![\\p{L}])(?:${r})(?![\\p{L}])`)
    .join("|"),
  "u",
);
/**
 * La oración le dice que esa talla NO es para su peso: «la XL le quedaría pequeña», «no le sirve», «ya no le queda». Avisarlo no es
 * ofrecerla, y deja anotado que ya se le dijo (`tallasYaAvisadas`).
 */
const NO_ES_SU_TALLA = new RegExp(
  [
    String.raw`no (?:le |les )?(?:sirve|sirven|serviria\p{L}*|queda|quedan|quedaria\p{L}*|va|cubre|alcanza)`,
    String.raw`le (?:quedaria|quedarian|queda|quedan|va|vendria\p{L}*) (?:muy |un poco |algo )?(?:peque\p{L}*|chic\p{L}*|grande\p{L}*|apretad\p{L}*|holgad\p{L}*)`,
    String.raw`no es (?:para su peso|la de su peso|la que le sirve|para (?:el|ese) peso)`,
    String.raw`ya no le`,
  ]
    .map((r) => `(?<![\\p{L}])(?:${r})(?![\\p{L}])`)
    .join("|"),
  "u",
);

/** Las tallas de las que el asistente ya le dijo que no son para el peso de su bebé (en cualquiera de sus mensajes). */
export function tallasYaAvisadas(textosDelAsistente: readonly string[]): string[] {
  const salida = new Set<string>();
  for (const t of textosDelAsistente) {
    for (const o of oraciones(t)) if (NO_ES_SU_TALLA.test(sinAcentos(o))) for (const c of clavesNombradas(o)) salida.add(c);
  }
  return [...salida];
}

function problemasDelPeso(o: string, tramos: readonly TramoDeTalla[], catalogo: CatalogoDelTurno, ctx: ContextoRevision): Problema[] {
  const tp = ctx.tallaPorPeso!;
  const claves = [...new Set([...clavesNombradas(o), ...tramos.flatMap((t) => t.tallas.flatMap((x) => clavesDeLaOpcion(x.opcion)))])];
  if (claves.length === 0 && tramos.length === 0) return [];
  const bajo = sinAcentos(o);
  if (!seEscogePorPeso(bajo, tramos, catalogo, claves)) return [];
  const salida: Problema[] = [];
  const conPeso = tp.pesos.length > 0;
  // Sin el peso, proponerle una talla que ella no pidió («¿Le preparo la talla S?») es recomendarla (regla del dueño, 2027-01-02).
  const recomienda = RECOMIENDA.test(bajo) || (conPeso && OFRECE.test(bajo)) || (!conPeso && PROPONE_LA_TALLA.test(bajo));
  const pedidas = claves.length > 0 && claves.every((c) => tp.delCliente.includes(c));
  // «La XL es ideal para ella» sin saber el peso, aunque la XL la haya pedido ella: prepararle la que pidió sí; afirmar que es la suya, no.
  // Decir para qué peso es («si pesa entre 26 y 37 lb, la XL le sirve», «cuando llegue a 19 lb») no es afirmarlo de su bebé.
  // «Para confirmarle que esa talla es la indicada, ¿cuánto pesa su bebé?» pregunta, no afirma (se perdían seguimientos por esto).
  // «Los Pants XL son para 26 a 37.5 lb, así que si no llega a 45 está en el rango» sí afirma, aunque diga el rango.
  // Y «con ese peso la XL le queda bien 👼🏻 Los Pants XL son para bebés de 26 a 37.5 libras, así que le van ideales»: decir el rango en
  // la misma oración no la salva, porque le afirma a ELLA que le queda. Solo la salva una condición («si pesa…», «cuando llegue a…»).
  const afirmaSinPeso =
    !conPeso &&
    pedidas &&
    !PARA_CONFIRMARLO.test(bajo) &&
    (afirmaQueEsLaSuya(bajo) || ENTRA_EN_EL_RANGO.test(bajo) || (LE_QUEDA_A_ELLA.test(bajo) && !CON_CONDICION.test(bajo)));
  if (HABLA_DE_EDAD.test(bajo) && !NO_POR_LA_EDAD.test(bajo)) {
    salida.push({ tipo: "talla_por_edad", detalle: o.slice(0, 120), hecho: conPeso ? undefined : PREGUNTA_DEL_PESO });
  } else if (afirmaSinPeso) {
    salida.push({ tipo: "talla_sin_peso", detalle: o.slice(0, 120), hecho: rangoDeLaPedida(tramos) ?? PREGUNTA_DEL_PESO });
  } else if (recomienda && !conPeso && !pedidas) {
    salida.push({ tipo: "talla_sin_peso", detalle: o.slice(0, 120), hecho: PREGUNTA_DEL_PESO });
  } else if (conPeso && !NO_ES_SU_TALLA.test(bajo) && !PARA_MAS_ADELANTE.test(bajo)) {
    salida.push(...tallasQueNoSonDeSuPeso(o, tramos, catalogo, tp, recomienda, ctx.pedidoDelCliente, ctx.marca, ctx.llevaElEquipo));
  }
  if (tp.yaRecomendadas && tp.yaRecomendadas.length > 0) {
    const otras = claves.filter((c) => !tp.yaRecomendadas!.includes(c) && !tp.delCliente.includes(c));
    if (otras.length > 0) salida.push({ tipo: "contradice_talla", detalle: `nombra la ${otras.join(", ")} y antes se le recomendó la ${tp.yaRecomendadas.join(", ")}` });
  }
  return salida;
}

/** «¿Le preparo la talla S?», «se la aparto», «le cotizo la L»: proponerle una talla. */
const PROPONE_LA_TALLA = /(?<![\p{L}])(?:le|se l[oa]s?) (?:preparo|preparamos|aparto|apartamos|envio|enviamos|mando|mandamos|armo|armamos|cotizo|cotizamos|dejo|anoto|alisto)(?![\p{L}])/u;
/** Afirmar que esa talla es la de su bebé: «es ideal», «le queda perfecta», «es la indicada», «le va a quedar bien». */
const ES_LA_SUYA = new RegExp(
  [
    String.raw`(?:es|seria|son|esta|estaria) (?:la |el |lo )?(?:talla )?(?:ideal|perfect[oa]s?|indicad[oa]s?|adecuad[oa]s?|correct[oa]s?|apropiad[oa]s?|justa|exacta)`,
    String.raw`(?:ideal|perfect[oa]s?|indicad[oa]s?|adecuad[oa]s?) para (?:el|ella|su|tu|ese|esa)`,
    String.raw`le (?:queda|quedan|quedaria|quedarian|va a quedar|van a quedar|va|iria|viene|vienen|sirve|sirven|serviria|corresponde) (?:muy |super |perfectamente )?(?:bien|perfect[oa]s?|ideal|justa|exacta|comod[oa]s?)`,
    String.raw`es la que (?:le |les )?(?:corresponde|toca|sirve|necesita|queda)`,
    // «con eso me confirma que la XL le sirve»: la talla y el verbo solos. «Le queda» no entra aquí: «la M le queda en $46.00» es
    // decir el precio, y «le queda bien» ya está arriba.
    String.raw`(?:rn|s|m|l|xl|xxl|xg|xxg) (?:de [^.,;:!?]{2,30} )?(?:si )?le (?:sirve|corresponde|toca)(?! (?:para|si|cuando|a partir|desde))`,
  ]
    .map((r) => `(?<![\\p{L}])(?:${r})(?![\\p{L}])`)
    .join("|"),
  "u",
);
/**
 * ¿La oración afirma que esa talla es la de su bebé? «Es ideal para bebés de 26 a 37.5 lb» dice para qué peso es (el rango va pegado a
 * la afirmación) y «si pesa 30 lb, le queda bien» pone la condición antes: esas no afirman. «Con eso confirmo que la XL es la indicada:
 * es para bebés de 26 a 37.5 libras» sí afirma, aunque después diga el rango (examen de Caleb, caso no-llega-ni-a-45-libras: con el
 * rango en cualquier parte de la oración, la afirmación pasaba).
 */
function afirmaQueEsLaSuya(bajo: string): boolean {
  for (const m of bajo.matchAll(new RegExp(ES_LA_SUYA.source, "gu"))) {
    const antes = bajo.slice(0, m.index);
    const despues = bajo.slice((m.index ?? 0) + m[0].length, (m.index ?? 0) + m[0].length + 30);
    if (CON_CONDICION.test(antes) || EL_RANGO_VA_PEGADO.test(despues)) continue;
    return true;
  }
  return false;
}
const EL_RANGO_VA_PEGADO = /^\s*(?:para (?:bebes?|ni[nñ]os?|ni[nñ]as?|los|las|quien(?:es)?)(?![\p{L}])|a partir de|desde|entre \d|de \d|si |cuando |hasta |mientras )/u;
const LE_QUEDA_A_ELLA =
  /(?<![\p{L}])(?:le (?:queda|quedan|quedaria|quedarian|va|van|iria|irian|viene|vienen|vendria|vendrian|sirve|sirven|serviria|servirian) (?:muy |super |perfectamente )?(?:bien|perfect[oa]s?|ideal(?:es)?|just[oa]s?|exact[oa]s?)|con (?:ese|este|su) peso[^.!?]{0,40}(?:le (?:queda|sirve|va)|es (?:la |el )?(?:ideal|indicad[oa]|correct[oa])))(?![\p{L}])/u;
const CON_CONDICION = /(?<![\p{L}])(?:si (?:pesa|esta|tiene|su bebe|no pasa|no llega)|cuando (?:pese|llegue|alcance|pase|tenga)|a partir de|desde (?:los|las)? ?\d|siempre que|mientras (?:pese|este|no pase))/u;
const PARA_CONFIRMARLO = /(?<![\p{L}])para (?:poder )?(?:confirmar\p{L}*|saber|ver|asegurar\p{L}*|comprobar|verificar|decirle|indicarle)(?: bien)? (?:que|si|cual)(?![\p{L}])/u;
const ENTRA_EN_EL_RANGO = /(?<![\p{L}])(?:esta|estaria|entra|entraria|cae|queda) (?:dentro de|dentro del|en) (?:el|ese|su|del)? ?rango(?![\p{L}])/u;
/**
 * Habla de más adelante («cuando llegue a las 19 lb, la L le va a quedar perfecta», «el próximo pedido puede ser L»): decirle cuál sigue
 * no es ofrecerle hoy una talla que no es de su peso (examen de Caleb, caso da-18-libras-y-le-piden-confirmar, 2027-01-02).
 */
const PARA_MAS_ADELANTE = /(?<![\p{L}])(?:cuando (?:su bebe |el bebe |la bebe |el nino |la nina |el |ella )?(?:ya )?(?:pese|llegue|alcance|pase|suba|crezca|tenga)|mas adelante|(?:el |su |la |para el |para su |en el |en su )?(?:proximo|proxima|siguiente) (?:pedido|compra|caja)|para (?:la|el) (?:proxima|proximo)|despues le (?:va|queda|sirve))(?![\p{L}])/u;

/** «La talla XL de Pañales Nateen Pants es para 26–37.5 lb. ¿Cuánto pesa su bebé?»: el rango de la que pidió, con el catálogo. */
function rangoDeLaPedida(tramos: readonly TramoDeTalla[]): string | undefined {
  for (const t of tramos) {
    for (const x of t.tallas) {
      const rango = rangoDePeso(x.presentacion);
      if (rango) return `La talla ${x.opcion} de ${t.producto.nombre} es para ${rangoLegible(rango)}. ¿Cuánto pesa su bebé? Así le confirmo que es la suya.`;
    }
  }
  return undefined;
}

const MAX_QUE_LE_SIRVEN = 2;

/** Las tallas que se le ofrecen por su peso (a lo más dos): de la marca que pidió, y el combo solo si pidió un combo. */
function lasQueLeSirven(pesos: readonly Peso[], tramos: readonly TramoDeTalla[], catalogo: CatalogoDelTurno, pedido?: string, marca?: string): TallaParaElPeso[] {
  const principal = familiaPrincipal(catalogo);
  const pedidos = pedido ? productosNombrados(pedido, catalogo, marca) : [];
  // Sin pedido, los que nombra la oración, si son de la marca principal (otra marca que puso el modelo no cuenta como pedida).
  const nombrados = pedidos.length > 0 ? pedidos : [...new Set(tramos.map((t) => t.producto))].filter((p) => !principal || principal.includes(p));
  const sirven = pesos.flatMap((p) => tallasQueConvienen(p, catalogo, nombrados).primero);
  const quiereCombo = nombrados.some(esCombo);
  const deSuClase = sirven.filter((s) => esCombo(s.producto) === quiereCombo);
  return [...new Set(deSuClase.length > 0 ? deSuClase : sirven)].slice(0, MAX_QUE_LE_SIRVEN);
}

/**
 * Una sola talla, la de su peso (conversación 429): cada talla que nombra la oración se mira sola, no basta con que otra de la misma
 * oración sí le sirva. La que no cubre el peso:
 *   · si la clienta no la pidió y la oración la ofrece → `talla_de_otro_peso` (se ofrece solo la que cubre su peso);
 *   · si la pidió ella y todavía no se le dijo → `talla_pedida_de_otro_peso` (se le dice una vez; después, se respeta lo que escoja).
 * Sin producto nombrado, una talla cuenta como «de su peso» si la de algún producto con ese nombre lo cubre (no se adivina cuál).
 */
function tallasQueNoSonDeSuPeso(
  o: string,
  tramos: readonly TramoDeTalla[],
  catalogo: CatalogoDelTurno,
  tp: TallaPorPeso,
  recomienda: boolean,
  pedido?: string,
  marca?: string,
  soloElAviso = false,
): Problema[] {
  const claves = clavesNombradas(o);
  const pares = [...tramos.flatMap((t) => t.tallas.map((x) => ({ p: t.producto, t: x }))), ...(tramos.length ? [] : tallasConClaves(catalogo, claves))];
  const conRango = pares
    .map((x) => ({ ...x, rango: rangoDePeso(x.t.presentacion), claves: clavesDeLaOpcion(x.t.opcion) }))
    .filter((x): x is typeof x & { rango: RangoDePeso } => x.rango !== null);
  const pesos = tp.pesos.map(comoPeso);
  const cubre = (x: { rango: RangoDePeso }) => pesos.some((p) => cabeEnElRango(p, x.rango));
  const noCubren = conRango.filter(
    (x) => !cubre(x) && !x.claves.some((c) => tp.yaCompradas?.includes(c)) && (tramos.length > 0 || !conRango.some((y) => cubre(y) && y.claves.some((c) => x.claves.includes(c)))),
  );
  if (noCubren.length === 0) return [];
  const peso = pesos.map(pesoLegible).join(" y ");
  // Se busca en todo el catálogo, no solo en los productos que tienen la talla pedida: con «la L» no salía el de cierre, que no la trae, y sí
  // otra marca (falla 6, 2026-12-30). Primero la marca que pidió la clienta; si no pidió ninguna, la principal de la tienda.
  const lista = lasQueLeSirven(pesos, tramos, catalogo, tp.pedido ?? pedido, marca).map((s) => `la talla ${s.talla.opcion} de ${s.producto.nombre} (${rangoLegible(s.rango)})`);
  const pidio = (x: { claves: readonly string[] }) => x.claves.some((c) => tp.delCliente.includes(c));
  const salida: Problema[] = [];
  const ofrecidas = noCubren.filter((x) => !pidio(x));
  if (recomienda && ofrecidas.length > 0) {
    salida.push({
      tipo: "talla_de_otro_peso",
      detalle: `${ofrecidas.map((x) => `la ${x.t.opcion} de ${x.p.nombre} es para ${rangoLegible(x.rango)}`).join("; ")}; el bebé pesa ${peso}`,
      hecho: lista.length ? `Para ${peso} le sirve ${lista.join(" o ")}.` : undefined,
    });
  }
  const pedidas = noCubren.filter((x) => pidio(x) && !x.claves.some((c) => tp.yaAvisadas?.includes(c)));
  if (pedidas.length > 0) {
    const x = pedidas[0];
    const como = ladoDelRango(pesos[0], x.rango) === "encima" ? "pequeña" : "grande";
    const cual = lista.length ? ` Por su peso le sirve ${lista.join(" o ")}.` : "";
    const aviso = `Con ${peso}, la talla ${x.t.opcion} de ${x.p.nombre} (${rangoLegible(x.rango)}) le quedaría ${como}.`;
    salida.push({
      tipo: "talla_pedida_de_otro_peso",
      detalle: `pidió la ${x.t.opcion} de ${x.p.nombre} (${rangoLegible(x.rango)}) y el bebé pesa ${peso}`,
      // Con una persona del equipo llevando el chat, solo el aviso: no se le ofrece otro producto ni se le pregunta si se lo prepara.
      hecho: soloElAviso ? aviso : `${aviso}${cual}${tp.recienDado ? (lista.length > 1 ? " ¿Cuál prefiere?" : lista.length === 1 ? " ¿Se la preparo?" : "") : " ¿Me confirma el peso de su bebé?"}`,
    });
  }
  return salida;
}

// ── Marcas que la tienda no vende (seguimiento) ─────────────────────────────

/** Palabras que nunca son una marca (lo que sigue a «usamos…» sin ser un nombre). */
const NO_ES_MARCA = new Set(
  (
    "de del la las el los lo y o u pero que porque para por con sin en muy mucho mucha mas menos solo siempre ahora antes todavia aun tambien " +
    "nada eso esos esas este estos esta estas ese esa talla tallas pañal pañales panal panales toallita toallitas caja cajas paquete paquetes " +
    "bebe bebes mi mis su sus tu tus un una unos unas otra otro otros otras marca marcas ya no si se me le les lo nos cuando normalmente " +
    "generalmente hace desde hasta casi como cual cuales tela desechables desechable ecologicos ecologicas normales buenos buenas baratos " +
    "economicos todos todas varios varias cualquiera ninguna ninguno estos aqui ahi alla alli bien mal poco poca pocos pocas"
  ).split(" "),
);
// Lo que sigue se mira sin consumirlo (`(?=…)`): en «usamos X y antes usábamos Y» también se ve la segunda.
const ANTES_DE_LA_MARCA =
  /(?<![\p{L}])(?:usa|usan|usamos|uso|usaba|usabamos|usando|compro|compramos|compraba|comprabamos|probamos|probe|marca)\s+(?=((?:[\p{L}\d]+\s*){1,4}))/gu;
const ARTICULOS = new Set(["la", "las", "el", "los", "unos", "unas", "un", "una", "de", "marca", "pañales", "panales", "pañal", "toallitas"]);

/**
 * Las marcas que nombró la clienta («usamos Pampers», «compro huggies») y que la tienda no vende: no aparecen en el catálogo visto ni en
 * el conocimiento fijo (que dice lo que se vende; `textoDeLaTienda`). Sin listas de marcas en el código: lo que no es de la tienda se
 * reconoce porque la tienda no lo nombra. Para el seguimiento (conversación 415, 2026-12-17).
 */
export function marcasQueNoVendemos(textosDelCliente: readonly string[], textoDeLaTienda: string): string[] {
  const tienda = ` ${normalizar(textoDeLaTienda)} `;
  const salida = new Set<string>();
  for (const t of textosDelCliente) {
    for (const m of normalizar(t).matchAll(ANTES_DE_LA_MARCA)) {
      const palabras = m[1].trim().split(/\s+/);
      let i = 0;
      while (i < palabras.length && ARTICULOS.has(palabras[i])) i++;
      const primera = palabras[i];
      if (!primera || primera.length < 3 || /^\d+$/.test(primera) || NO_ES_MARCA.has(primera)) continue;
      if (tienda.includes(` ${primera} `)) continue;
      salida.add(primera);
    }
  }
  return [...salida].slice(0, 10);
}

function marcasAjenasEn(o: string, marcas: readonly string[] | undefined): Problema[] {
  if (!marcas || marcas.length === 0) return [];
  const bajo = ` ${normalizar(o)} `;
  return marcas.filter((m) => bajo.includes(` ${normalizar(m)} `)).map((m): Problema => ({ tipo: "marca_ajena", detalle: m }));
}

/** «ambos», «los dos», «las dos»: lo que sigue vale para cada producto nombrado. */
const PARA_CADA_UNO = /(?<![\p{L}\d])(?:ambos|ambas|los dos|las dos|los 2|las 2)(?![\p{L}\d])/u;
/** «no viene en M», «solo en L y XL», «desde la L»: la oración ya dice en cuáles no viene. */
const DICE_EN_CUALES_NO = /(?<![\p{L}])(?:no|ni|solo|solamente|unicamente|desde|empiezan?|tampoco)(?![\p{L}])/u;

/**
 * Una talla en la que el producto nombrado no viene (conversación 581, 2026-12-22: «Nateen de cierre y Pants, ambos en talla M», y los
 * Pants no vienen en M). Solo cuando la oración nombra UN producto, o varios con «ambos»/«los dos»; y no si dice en cuáles no viene.
 */
/**
 * Lo que la clienta pidió en una talla que ese producto no tiene («pañales de cierre talla L» y los de cierre no vienen en L), para
 * avisárselo al modelo ANTES de que conteste: sin el aviso le inventaba a esa talla un rango de peso o decía que «no le queda»
 * (examen de Caleb, 2027-01-02). Cada renglón: «X no viene en talla L: X viene en las tallas …».
 */
export function tallaPedidaQueNoTiene(loQueDijo: string, catalogo: CatalogoDelTurno, marca?: string): string[] {
  const salida: Problema[] = [];
  // La gente no dice la marca («pañales de cierre talla L», «los pants en M»): basta una palabra del producto, si señala a uno solo
  // (el combo que lleva esa misma palabra y otras más no cuenta: `productoBase`).
  for (const o of oraciones(loQueDijo)) {
    const estrictos = tallaQueNoTiene(o, catalogo, marca);
    if (estrictos.length > 0) {
      salida.push(...estrictos);
      continue;
    }
    const claves = clavesNombradas(o, false);
    if (claves.length === 0) continue;
    const suyos = productoBase(productosPorUnaPalabra(o, catalogo));
    if (suyos.length !== 1) continue;
    const [producto] = suyos;
    const tiene = new Set(producto.tallas.flatMap((t) => clavesDeLaOpcion(t.opcion)));
    const faltan = claves.filter((k) => !tiene.has(k));
    if (tiene.size === 0 || faltan.length === 0) continue;
    const vienen = producto.tallas.map((t) => tallaDeLaOpcion(t.opcion));
    const lista = vienen.length > 1 ? `${vienen.slice(0, -1).join(", ")} y ${vienen[vienen.length - 1]}` : vienen[0];
    salida.push({
      tipo: "talla_que_no_tiene",
      detalle: `${producto.nombre} no viene en talla ${faltan.join(", ")}`,
      hecho: `${producto.nombre.replace(/[.!?]+$/, "")} viene en ${vienen.length > 1 ? "las tallas" : "la talla"} ${lista}.`,
    });
  }
  return [...new Set(salida.map((x) => `${x.detalle}: ${x.hecho ?? ""}`.trim()))];
}

/** «cierre» y «cierres», «pant» y «pants». */
const mismaRaiz = (a: string, b: string) => a === b || a === `${b}s` || b === `${a}s` || a === `${b}es` || b === `${a}es`;

function tallaQueNoTiene(o: string, catalogo: CatalogoDelTurno, marca?: string): Problema[] {
  const nombrados = productosNombrados(o, catalogo, marca).filter((p) => p.tallas.length > 0);
  if (nombrados.length === 0) return [];
  const bajo = sinAcentos(o).toLowerCase();
  if (DICE_EN_CUALES_NO.test(bajo) || hablaDeOtroProducto(o)) return [];
  if (nombrados.length > 1 && !PARA_CADA_UNO.test(bajo)) return [];
  const claves = clavesNombradas(o, false);
  if (claves.length === 0) return [];
  const salida: Problema[] = [];
  for (const p of nombrados) {
    const suyas = new Set(p.tallas.flatMap((t) => clavesDeLaOpcion(t.opcion)));
    // Tallas que no son de ropa (colores, números): no se revisan.
    if (suyas.size === 0) continue;
    const faltan = claves.filter((k) => !suyas.has(k));
    if (faltan.length === 0) continue;
    const vienen = p.tallas.map((t) => tallaDeLaOpcion(t.opcion));
    const lista = vienen.length > 1 ? `${vienen.slice(0, -1).join(", ")} y ${vienen[vienen.length - 1]}` : vienen[0];
    salida.push({
      tipo: "talla_que_no_tiene",
      detalle: `${p.nombre} no viene en talla ${faltan.join(", ")}`,
      hecho: `${p.nombre.replace(/[.!?]+$/, "")} viene en ${vienen.length > 1 ? "las tallas" : "la talla"} ${lista}.`,
    });
  }
  return salida;
}

// ── Lo que hay y lo que no hay (falla 5, 2026-12-30) ──────────────────────────

const estaAgotado = (p: ProductoDelCatalogo): boolean => !!p.agotado || (p.tallas.length > 0 && p.tallas.every((t) => t.disponibilidad === "agotado"));

/** «no tenemos la XL», «se agotó», «no hay», «no está disponible»: dice que no hay (no «no le sirve» ni «no viene en»). */
const DICE_QUE_SE_ACABO =
  /(?<![\p{L}])(?:agot\p{L}*|se (?:nos )?acab\p{L}*|sin (?:existencias?|stock)|no (?:la |las |lo |los |nos |me )?(?:tenemos|tengo|hay|quedan?|contamos con|manejamos)|no (?:esta|estan) disponibles?|no disponibles?)(?![\p{L}])/u;
/** Lo negado es otra cosa (la tienda, el envío, un precio, una más grande…): no se revisa. */
const NIEGA_OTRA_COSA =
  /(?<![\p{L}])(?:tienda|local|envios?|entregas?|descuentos?|precios?|muestras?|fotos?|mas (?:grande|pequeñ|pequen|chic|barat|economic)\p{L}*|mayor|menor|otras?|otros?|si|cuando)(?![\p{L}])/u;

/**
 * Dice que no hay una talla y sí hay (pedían la XL y la XXL, agotadas en un producto y disponibles en otro de la misma marca, y les dijo que
 * no había). Se mira por pedazos de la oración. Es falso si el producto del que habla la tiene; y si de verdad se agotó en ese, falta contar
 * que otro de la misma marca sí la tiene (si ella pidió esa talla, y le sirve por su peso si se sabe). No se marca si el mensaje ya nombra ese otro producto.
 */
function niegaTallaQueHay(o: string, texto: string, catalogo: CatalogoDelTurno, ctx: ContextoRevision, de: readonly ProductoDelCatalogo[] = []): Problema[] {
  if (/[¿?]/.test(o)) return [];
  const pesos = (ctx.tallaPorPeso?.pesos ?? []).map(comoPeso);
  const leSirve = (t: TallaDelCatalogo) => {
    const rango = rangoDePeso(t.presentacion);
    return pesos.length === 0 || rango === null || pesos.some((p) => cabeEnElRango(p, rango));
  };
  const hay = (p: ProductoDelCatalogo, clave: string) => p.tallas.find((t) => t.disponibilidad !== null && t.disponibilidad !== "agotado" && clavesDeLaOpcion(t.opcion).includes(clave));
  const salida: Problema[] = [];
  for (const pedazo of o.split(/[,;:()]|(?<![\p{L}])(?:pero|aunque)(?![\p{L}])/iu)) {
    const bajo = sinAcentos(pedazo).toLowerCase();
    if (!DICE_QUE_SE_ACABO.test(bajo) || NIEGA_OTRA_COSA.test(bajo) || extraerMontos(pedazo).length > 0) continue;
    const claves = clavesNombradas(pedazo, false);
    if (claves.length === 0) continue;
    const nombrados = [pedazo, o].map((t) => productosNombrados(t, catalogo, ctx.marca)).find((l) => l.length > 0) ?? de;
    if (nombrados.length > 1) continue;
    const suyo = nombrados[0];
    if (suyo && suyo.tallas.length === 0) continue;
    if (!suyo && /combo/.test(sinAcentos(texto).toLowerCase())) continue;
    // Lo que dice de ese producto es cierto: solo falta contarle del otro si ella pidió esa talla.
    const laPidio = claves.some((c) => ctx.tallaPorPeso?.delCliente.includes(c));
    if (suyo && claves.every((c) => hay(suyo, c))) {
      const hecho = juntarHechos(claves.map((c) => ({ p: suyo, t: hay(suyo, c)! })));
      salida.push({ tipo: "niega_talla_que_hay", detalle: `la ${claves.join(", ")} de ${suyo.nombre} sí hay hoy`, hecho });
      continue;
    }
    if (suyo && !laPidio) continue;
    const familia = familiaDeInteres(suyo ? [suyo] : [], catalogo) ?? catalogo.productos;
    const yaDichos = productosMencionados(texto, catalogo, ctx.marca);
    // Una talla que el producto sí tiene no se busca en otro; un combo solo se cambia por otro combo.
    const otras = claves
      .filter((c) => !suyo || !hay(suyo, c))
      .flatMap((c) => familia.filter((p) => p !== suyo && esCombo(p) === (suyo ? esCombo(suyo) : false)).flatMap((p) => (hay(p, c) ? [{ p, t: hay(p, c)! }] : [])));
    if (otras.length === 0 || otras.some(({ p }) => yaDichos.includes(p))) continue;
    const buenas = otras.filter(({ t }) => leSirve(t)).slice(0, MAX_HECHOS);
    if (buenas.length === 0) continue;
    const agotadas = suyo ? suyo.tallas.filter((t) => t.disponibilidad === "agotado" && clavesDeLaOpcion(t.opcion).some((c) => claves.includes(c))) : [];
    const cual = suyo && agotadas.length > 0 ? `${hechoDeAgotadas(suyo.nombre, agotadas.map((t) => t.opcion))} ` : "";
    salida.push({
      tipo: "niega_talla_que_hay",
      detalle: `${buenas.map(({ p, t }) => `la ${t.opcion} de ${p.nombre}`).join(", ")} sí hay hoy`,
      hecho: `${cual}Sí hay en otro modelo. ${juntarHechos(buenas) ?? ""}`.trim(),
    });
  }
  return salida;
}

/** Habla de un pedido hecho (la última unidad que ella compró queda en cero): no es ofrecer. */
const DE_UN_PEDIDO = /(?<![\p{L}])(?:su (?:pedido|compra|orden|cotizacion|factura)|pag[oó]|pagos?|comprobante|despach\p{L}*|va en camino|entreg\p{L}*)(?![\p{L}])/u;

/**
 * Ofrece un producto que hoy no hay (el fular vendido del saludo). La guardia solo miraba tallas; uno de una sola presentación no tenía quién
 * lo frenara. Cuenta también por la primera palabra de su nombre («fulares») si ningún producto que sí hay la comparte.
 */
function ofreceProductoAgotado(o: string, catalogo: CatalogoDelTurno, agotados: readonly ProductoDelCatalogo[], ctx: ContextoRevision): Problema[] {
  const bajo = sinAcentos(o).toLowerCase();
  if (diceQueNoHay(o) || DE_UN_PEDIDO.test(bajo)) return [];
  if (!(afirmaDisponible(o) || OFRECE.test(bajo) || RECOMIENDA.test(bajo) || extraerMontos(o).length > 0 || /^\s*[-•*·]/.test(o))) return [];
  const mencionados = productosMencionados(o, catalogo, ctx.marca);
  const raiz = (x: string) => x.replace(/(?:es|s)$/, "");
  const dichas = new Set(normalizar(o).split(" ").map(raiz));
  const deLaMarca = normalizar(ctx.marca ?? "").split(" ").map(raiz);
  const compartidas = new Set(catalogo.productos.filter((p) => !estaAgotado(p)).flatMap((p) => normalizar(`${p.nombre} ${p.presentacion ?? ""}`).split(" ").map(raiz)));
  const suya = (p: ProductoDelCatalogo) => {
    const nombre = raiz(palabrasDistintivas(p)[0] ?? "");
    return nombre.length >= 4 && dichas.has(nombre) && !compartidas.has(nombre) && !deLaMarca.includes(nombre);
  };
  const malos = agotados.filter((p) => mencionados.includes(p) || suya(p));
  if (malos.length === 0) return [];
  const preguntados = ctx.pedidoDelCliente ? productosNombrados(ctx.pedidoDelCliente, catalogo, ctx.marca) : [];
  const suyo = malos.find((p) => preguntados.includes(p));
  return [{ tipo: "producto_agotado", detalle: malos.map((p) => `${p.nombre}: hoy no hay`).join("; "), hecho: suyo ? `Por ahora no tenemos ${suyo.nombre.replace(/[.!?]+$/, "")}.` : undefined }];
}

/**
 * Por cada oración de `oraciones(texto)`, lo que dice de un producto y no es cierto según el catálogo de la conversación:
 *   · de una talla, lo que es de otra: el precio (`precio_de_otra_talla`: «Nateen de cierre talla XL a $50» cuando la XL cuesta $45 y $50
 *     es el de la RN o el general), cuántas unidades trae su caja (`cantidad_de_otra_talla`: «talla S… 60 pañales» cuando su caja trae
 *     160) o que hay de una talla agotada (`talla_agotada`); también con la talla sola, sin el producto («la XL trae 144 pañales»);
 *   · con `cifrasDeProducto`: un precio de producto o una cantidad que no sale del catálogo ni de una herramienta de este turno;
 *   · con `tallaPorPeso`: una talla por la edad, sin peso o que no es para su peso, y en el seguimiento, otra que la ya recomendada;
 *   · con `marcasAjenas`: una marca que la tienda no vende.
 * Sin catálogo ni esos datos, nada (como antes).
 */
export function revisarTallasPorOracion(texto: string, ctx: ContextoRevision): Problema[][] {
  const lista = oraciones(texto);
  const catalogo: CatalogoDelTurno = ctx.catalogo ?? { productos: [], kits: [], cuentas: [] };
  const conTallas = catalogo.productos.some((p) => p.tallas.length > 0);
  const agotados = catalogo.productos.filter(estaAgotado);
  if (!conTallas && agotados.length === 0 && !ctx.cifrasDeProducto && !ctx.tallaPorPeso && !ctx.marcasAjenas?.length) return lista.map(() => []);
  const cuentas = new Set<number>([...catalogo.cuentas, ...cifrasDelEnvio(ctx.envio)]);
  const tramos = conTallas ? tramosPorOracion(texto, catalogo, ctx.marca, ctx.pedidoDelCliente) : lista.map(() => []);
  const de = productosDeCadaOracion(texto, ctx);
  return lista.map((o, i) => {
    const deTramos = (tramos[i] ?? []).flatMap((t) => problemasDelTramo(t, catalogo, cuentas, ctx.cifrasDelConocimiento));
    const sueltas = conTallas && (tramos[i] ?? []).length === 0 ? problemasDeTallaSuelta(o, catalogo, cuentas, ctx.marca, ctx.cifrasDelConocimiento, de[i]) : [];
    const ya = [...deTramos, ...sueltas];
    ya.push(...(conTallas ? precioDeOtroProducto(o, catalogo, cuentas, ctx.marca, ya) : []));
    return [
      ...ya,
      ...(conTallas ? tallaQueNoTiene(o, catalogo, ctx.marca) : []),
      ...(conTallas ? niegaTallaQueHay(o, texto, catalogo, ctx, de[i]) : []),
      ...(agotados.length > 0 && !ya.some((p) => p.tipo === "talla_agotada") ? ofreceProductoAgotado(o, catalogo, agotados, ctx) : []),
      ...(ctx.cifrasDeProducto ? sinRespaldoDelCatalogo(o, tramos[i] ?? [], catalogo, cuentas, ctx, ya, de[i]) : []),
      ...(ctx.tallaPorPeso ? problemasDelPeso(o, tramos[i] ?? [], catalogo, ctx) : []),
      ...marcasAjenasEn(o, ctx.marcasAjenas),
    ];
  });
}
