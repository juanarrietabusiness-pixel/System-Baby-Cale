// Las herramientas del modelo = las de Odoo (docs/JUAN.md): el Worker pide la lista
// (`GET /herramientas`), se la pasa al modelo tal cual y ejecuta con `POST /herramienta`.
// Además, dos locales: `enviar_foto_producto(codigo)` y `enviar_video_producto(codigo)`.
//
// Todo lo que vuelve de Odoo pasa por `procesarResultado` antes de llegar al modelo:
//   · se quita cualquier número de existencias (el modelo solo conoce la etiqueta);
//   · se agrega `precio_texto` («$499.00 + ITBMS») para que copie el precio ya correcto;
//   · se anotan los precios y cifras conocidas (la guardia de salida las usa para rechazar inventos);
//   · se recuerdan las fotos que devolvió `ver_producto`, que son las únicas que `enviar_foto_producto` puede enviar;
//   · igual el `video` de un producto (2026-12-17, solo si tiene: `dcasa_video` en Odoo): su enlace se queda en el registro para
//     `enviar_video_producto` y el modelo solo recibe `tiene_video: true` (no lo pega en el chat ni lo inventa);
//   · de cualquier herramienta (`cotizar_envio`, `agregar_envio`, `envio_por_agencia`, `cotizar` y las de pago, que suman solas el envío ya
//     elegido: 2026-12-08) se toma su `respaldo_envio` (cada lugar con sus cifras y su papel, y el total de la cotización si se sumó el
//     envío): solo eso deja decir el costo del envío en este turno. El modelo no lo ve.
//   · de `enlace_de_ubicacion` se toma `boton_whatsapp` (Odoo lo pone en el WhatsApp de la API oficial): con él, la respuesta lleva
//     al final el botón nativo «Enviar ubicación» (`RegistroDelTurno.pedirUbicacion`). Es una señal para el Worker: el modelo no la ve.
//     Con `para_otra_casa` (un parámetro del Worker: el pedido va a otra persona u otro lugar) no hay botón.
//   · `cotizar_envio` sin lugar con un punto guardado de antes devuelve `confirmar_ubicacion` (Odoo, 2026-12-02): si en este turno el
//     cliente dijo que se mudó o pide «mi ubicación actual», el Worker quita `confirmada` y cambia esa respuesta por la de pedirle su
//     ubicación de ahora (`diceQueNoEstaAhi`): la de antes nunca se usa.
//   · `pasar_a_vendedora` justo después de que una persona devolvió la conversación (`OpcionesHerramientas.recienDevuelta`): sin un motivo
//     del cliente (pide una persona, se queja, un pago o un archivo, cambiar la entrega) ni de una herramienta, no se pasa otra vez y el
//     modelo recibe que la atienda él (`TRASPASO_FRENADO`). Un comprobante de pago siempre pasa (el pago lo valida una persona).
//   · `enlace_de_pago` (2026-12-02, cerrar la venta con Yappy): el enlace que devuelve Odoo tiene que ser el de la configuración
//     (`OpcionesHerramientas.enlacePago`); si no, no llega al modelo y el cobro lo hace una vendedora. El total lo calcula Odoo.
//   · `cotizar` y `agregar_envio` (2026-12-04, punto 1.1: el resumen en vez del PDF) traen, con el envío sumado, el enlace de pago en
//     `pago`: vale lo mismo que en `enlace_de_pago`. Si no es el de la configuración, se cambia solo `pago` por `sin_enlace`.
//   · `datos_de_transferencia` (2026-12-04, solo si no puede o no quiere Yappy, o pide transferencia): igual, los datos que devuelve Odoo
//     tienen que ser los de la configuración (`OpcionesHerramientas.datosTransferencia`); si no, no llegan al modelo. Con el pedido cambiado
//     después de cotizar, tampoco va hasta volver a cotizar (como el enlace: el total sería el de antes).
//   · `pagar_con_tarjeta` (2026-12-08, solo si pide tarjeta: Yappy va primero): el enlace del portal de SU cotización lo arma Odoo, con su
//     llave de acceso. Se anota en el registro (`enlacesPortal`): solo ese enlace del portal puede salir en este turno (la guardia de
//     salida rechaza cualquier otro). Si no es https con llave de acceso, no llega al modelo.
//   · `buscar_conocimiento` que trae el horario del mismo día (`RegistroDelTurno.mismoDia`): solo entonces la guardia deja decir «si el
//     pago entra antes de …, sale hoy», con la condición y la hora de la herramienta.
//   · `buscar_productos` y `ver_producto` (2026-12-15): cada talla con su precio, su caja y su disponibilidad (`RegistroDelTurno.catalogo`,
//     motor/catalogo.ts): la guardia frena el precio, la cantidad de la caja o el «hay» de una talla que es de otra (dcasa/tallas.ts).

import { jsonSchema, tool, type ToolSet } from "ai";
import type { DefHerramienta, OdooApi, ResultadoHerramienta } from "../odoo/cliente";
import type { MedioSaliente } from "../canales/tipos";
import { cambiaElPedido, diceQueNoEstaAhi, hablaDeUnPago, hayFrustracion, mencionaUnaPersona, pideCambiarLaEntrega, pideUnaPersona, preguntaSiEsUnRobot } from "../dcasa/intencion";
import { claveDeEnlace, enlacesEn } from "../dcasa/enlaces";
import { extraerMontos, parseMonto, type LugarDeEnvio } from "../dcasa/salvaguardas";
import { porcentajesDeTexto, sinAcentos } from "../dcasa/texto";
import { CatalogoVisto } from "./catalogo";

/** Lo que se aprende durante UN turno del modelo. */
export class RegistroDelTurno {
  /** Precios de producto vistos (llevan «+ ITBMS»). */
  readonly preciosProducto = new Set<number>();
  /** Toda cifra respaldada por una herramienta. */
  readonly cifras = new Set<number>();
  /** Los montos que trajo buscar_conocimiento: no respaldan el precio de una talla que tiene el suyo en Odoo (conversación 587). */
  readonly montosDelConocimiento = new Set<number>();
  /** Números que aparecen escritos dentro del texto de un resultado («cambios dentro de 8 días»): respaldan plazos y porcentajes. */
  readonly numerosEnTexto = new Set<number>();
  /** Los porcentajes escritos en el texto de un resultado («5% de descuento por 3 cajas»): respaldan ese porcentaje dicho tal cual. */
  readonly porcentajes = new Set<number>();
  readonly fotos = new Map<string, { url: string; nombre?: string }>();
  /** Las otras fotos (la galería) de cada producto que devolvió `ver_producto` en este turno: de ahí salen las «más fotos». */
  readonly galerias = new Map<string, { url: string; nombre?: string }[]>();
  /** El video (MP4) de cada producto que lo trae en este turno (`video` de Odoo): lo único que `enviar_video_producto` puede mandar. */
  readonly videos = new Map<string, { url: string; nombre?: string }>();
  readonly medios: MedioSaliente[] = [];
  readonly llamadas: { nombre: string; ok: boolean }[] = [];
  /**
   * Las escrituras repetibles (`SE_PUEDEN_REPETIR`) que Odoo hizo bien en este turno, por su clave (nombre + argumentos), con lo que
   * contestó: si el turno se bota para contestar todo junto, el que lo rehace reusa esa respuesta en vez de escribir otra vez.
   */
  readonly escrituras = new Map<string, unknown>();
  pasoAVendedora = false;
  textoDeVendedora: string | null = null;
  readonly pines: string[] = [];
  /** buscar_conocimiento sin respuesta (vacía o floja). */
  busquedasFlojas = 0;
  /** Consultas que SÍ trajeron algo útil (conocimiento, Socios, horario, catálogo con resultados). */
  consultasUtiles = 0;
  /** El modelo ya llamó registrar_pregunta_sin_respuesta en este turno. */
  preguntaRegistrada = false;
  /** Quería su cotización y Odoo no contestó: el equipo tiene que saberlo para mandársela. */
  cotizacionFallida = false;
  /** Ya hay una cotización en PDF en la respuesta de este turno (solo va una por respuesta). */
  cotizacionPreparada = false;
  /** Odoo dijo en este turno que hay productos así que se venden sin estar publicados en la tienda en línea: negarlos es falso. */
  haySinPublicar = false;
  /** Los enlaces del portal que devolvió `enlace_de_pago` o `pagar_con_tarjeta` en este turno: los únicos que la guardia deja salir. */
  readonly enlacesPortal: string[] = [];
  /** Todos los enlaces que devolvió cualquier herramienta en este turno (`claveDeEnlace`): la lista cerrada de la guardia (2026-12-31). */
  readonly enlaces = new Set<string>();
  /** Con qué paga la clienta, si una herramienta se lo dio en este turno: su enlace y la frase de Odoo. */
  cobro: { enlace: string; frase: string } | null = null;
  /** Lo que la herramienta de envíos respaldó en este turno: cada lugar con sus cifras y su papel, y el total si sumó el envío. */
  readonly envio: { lugares: LugarDeEnvio[]; total: number | null } = { lugares: [], total: null };
  /**
   * `enlace_de_ubicacion` devolvió `boton_whatsapp: true` en este turno: después del texto sale el botón «Enviar ubicación» (si el
   * canal lo tiene: `Capacidades.pedirUbicacion`).
   */
  pedirUbicacion = false;
  /**
   * Las `frase_para_el_cliente` que devolvieron las herramientas en este turno: las escribió Odoo para el cliente, así que la guardia de
   * salida deja sus íconos tal cual cuando el modelo las copia (`ContextoRevision.frasesDeLaTienda`).
   */
  readonly frases: string[] = [];
  /** Una herramienta de este turno dijo que se llame a `pasar_a_vendedora` (se cotiza aparte, las cotizaciones las hace una vendedora…). */
  herramientaPideVendedora = false;
  /** `pasar_a_vendedora` no se hizo: una persona acababa de devolver la conversación y no había motivo (`TRASPASO_FRENADO`). */
  traspasoFrenado = false;
  /**
   * `buscar_conocimiento` trajo en este turno la regla del mismo día (el horario de los envíos: lo pagado antes de la hora límite sale ese
   * mismo día). Solo con eso la guardia deja decir «si el pago entra antes de …, sale hoy» (decisión del dueño, 2026-12-02).
   */
  mismoDia = false;
  /**
   * `buscar_productos` encontró productos con una palabra de la gente («Pampers» = pañal, «pañitos» = toallitas: `sinonimos`) o los más
   * parecidos (`estado: parecidos`): decir «no lo manejamos» sería falso (análisis de 1.309 conversaciones, 2026-12-02).
   */
  hayParecidos = false;
  /**
   * Lo que buscar_productos y ver_producto dijeron de cada talla en este turno (precio, caja, disponibilidad), los kits y los totales de
   * Odoo: la guardia de salida no deja decir de una talla lo que es de otra (incidente del 2026-12-15, `ContextoRevision.catalogo`).
   */
  readonly catalogo = new CatalogoVisto();
}

/**
 * Un parámetro del WORKER (no de Odoo) en `enlace_de_ubicacion`: el pedido va a otra casa (un regalo, la abuela, el trabajo). Entonces no
 * sale el botón «Enviar ubicación» (mandaría la ubicación del teléfono, que no es la de esa casa) y el modelo le dice a la clienta que en la
 * página busque la barriada o mueva el mapa hasta esa casa. El Worker lo agrega al esquema de Odoo y lo quita antes de llamar, salvo que
 * Odoo ya lo declare (entonces le llega tal cual).
 */
export const PARAMETRO_OTRA_CASA = "para_otra_casa";
const INSTRUCCION_OTRA_CASA =
  "Es para otra casa: no le digas que toque «Mi ubicación» (sería la del teléfono). Dile, corto, que abra el enlace y busque la barriada o mueva el mapa hasta esa casa, y que escriba ahí su número de casa.";

/** ¿Odoo ya declara ese parámetro en la herramienta? */
function declara(def: DefHerramienta, parametro: string): boolean {
  return esObjeto(def.parametros) && esObjeto(def.parametros.properties) && parametro in def.parametros.properties;
}

/** El esquema de la herramienta con un parámetro del Worker (si Odoo no lo trae ya: entonces vale el de Odoo). */
function esquemaCon(def: DefHerramienta, parametro: string, definicion: Record<string, unknown>): unknown {
  if (declara(def, parametro)) return def.parametros;
  const base = esObjeto(def.parametros) ? def.parametros : {};
  const propiedades = esObjeto(base.properties) ? base.properties : {};
  return { ...base, type: "object", properties: { ...propiedades, [parametro]: definicion } };
}

/** El esquema de `enlace_de_ubicacion` con `para_otra_casa` (si Odoo no lo trae). */
function esquemaConOtraCasa(def: DefHerramienta): unknown {
  return esquemaCon(def, PARAMETRO_OTRA_CASA, {
    type: "boolean",
    description: "true si el pedido va a otra persona u otro lugar (un regalo, la abuela, el trabajo), no a donde está ella ahora.",
  });
}

/**
 * `confirmada` de `cotizar_envio` (2026-12-02): sin lugar, true solo después de que la clienta dijo que el envío va a la ubicación que
 * teníamos guardada (la herramienta devolvió `confirmar_ubicacion`). Odoo lo declara; con un Odoo de antes, el Worker lo pone en el esquema y
 * lo quita antes de llamar (como `para_otra_casa`).
 */
export const PARAMETRO_CONFIRMADA = "confirmada";
function esquemaConConfirmada(def: DefHerramienta): unknown {
  return esquemaCon(def, PARAMETRO_CONFIRMADA, {
    type: "boolean",
    description: "Sin lugar: true solo después de que el cliente confirmó que el envío va a la ubicación que ya teníamos (estado «confirmar_ubicacion»). Nunca si dijo que se mudó o que está en otro sitio.",
  });
}

/** El esquema que ve el modelo: el de Odoo, más los parámetros del Worker. */
function esquemaDe(def: DefHerramienta): unknown {
  if (def.nombre === "enlace_de_ubicacion") return esquemaConOtraCasa(def);
  if (def.nombre === "cotizar_envio") return esquemaConConfirmada(def);
  return def.parametros;
}

const INSTRUCCION_NO_ESTA_AHI =
  "El cliente dijo que ya no está en la ubicación que teníamos guardada (se mudó, está en otro sitio o pide el envío a su ubicación actual): no se la ofrezcas ni des un precio con ella. Pregúntale por texto su barriada o sector de ahora y cotiza con cotizar_envio con lo que escriba; la ubicación exacta (como dice el contexto del chat para este canal), cuando ya diga que sí compra.";

/**
 * El cliente dijo en este turno que no está en la ubicación guardada: si Odoo pidió confirmarla (`confirmar_ubicacion`), no se le pregunta
 * «¿como la vez pasada?»: se le pide la de ahora. Cualquier otra respuesta (un punto que compartió hoy, un lugar escrito) pasa igual.
 */
export function sinLaUbicacionDeAntes(resultado: unknown): unknown {
  if (!esObjeto(resultado) || resultado.estado !== "confirmar_ubicacion") return resultado;
  return { estado: "sin_ubicacion", motivo: "no_esta_ahi", instruccion: INSTRUCCION_NO_ESTA_AHI };
}

/**
 * El cliente cambió el pedido después de la última cotización y en este turno no se volvió a cotizar: el total que daría `enlace_de_pago`
 * sería el de antes. No se llama a Odoo; el modelo recibe que vuelva a cotizar (y a sumar el envío) y después llame otra vez. `ok:false`
 * dentro del resultado: no se recuerda como hecho, así la llamada de después de cotizar sí llega.
 */
export const VOLVER_A_COTIZAR = {
  ok: false,
  estado: "volver_a_cotizar",
  instruccion:
    "El cliente cambió el pedido después de la última cotización: ese total ya no sirve. No des ningún total ni enlace todavía. Confírmale lo que lleva ahora, vuelve a armar la cotización con cotizar (el envío ya elegido se suma solo) y después llama otra vez a enlace_de_pago.",
} as const;

/** Lo mismo para `datos_de_transferencia`: con el pedido cambiado, ni total ni datos hasta volver a cotizar. */
export const VOLVER_A_COTIZAR_TRANSFERENCIA = {
  ...VOLVER_A_COTIZAR,
  instruccion:
    "El cliente cambió el pedido después de la última cotización: ese total ya no sirve. No des ningún total ni datos de cuenta todavía. Confírmale lo que lleva ahora, vuelve a armar la cotización con cotizar (el envío ya elegido se suma solo) y después llama otra vez a datos_de_transferencia.",
} as const;

/** Lo mismo para `pagar_con_tarjeta` (2026-12-08): el enlace de una cotización vieja cobraría el pedido de antes. */
export const VOLVER_A_COTIZAR_TARJETA = {
  ...VOLVER_A_COTIZAR,
  instruccion:
    "El cliente cambió el pedido después de la última cotización: esa cotización ya no sirve. No des ningún total ni enlace todavía. Confírmale lo que lleva ahora, vuelve a armar la cotización con cotizar (el envío ya elegido se suma solo) y después llama otra vez a pagar_con_tarjeta.",
} as const;

/** Lo mismo para `anotar_fecha_de_pago` (3.6): ese día se le escribe con el total de la cotización, que tiene que ser la de ahora. */
export const VOLVER_A_COTIZAR_FECHA = {
  ...VOLVER_A_COTIZAR,
  instruccion:
    "El cliente cambió el pedido después de la última cotización: esa cotización ya no sirve. No anotes la fecha ni des un total todavía. Confírmale lo que lleva ahora, vuelve a armar la cotización con cotizar (el envío ya elegido se suma solo) y después llama otra vez a anotar_fecha_de_pago.",
} as const;

/** Las herramientas que dan el total a pagar: con el pedido cambiado después de cotizar, no van hasta volver a cotizar en el turno. */
type VolverACotizar = { readonly ok: false; readonly estado: "volver_a_cotizar"; readonly instruccion: string };
const DAN_EL_TOTAL: ReadonlyMap<string, VolverACotizar> = new Map<string, VolverACotizar>([
  ["enlace_de_pago", VOLVER_A_COTIZAR],
  ["datos_de_transferencia", VOLVER_A_COTIZAR_TRANSFERENCIA],
  ["pagar_con_tarjeta", VOLVER_A_COTIZAR_TARJETA],
  ["anotar_fecha_de_pago", VOLVER_A_COTIZAR_FECHA],
]);

/** Las herramientas que arman (o vuelven a armar) la cotización con el pedido de ahora: después de una, el total ya es el nuevo. */
export const ARMAN_LA_COTIZACION: ReadonlySet<string> = new Set(["cotizar", "agregar_envio", "envio_por_agencia"]);

/** Las que traen el resumen de la cotización con el enlace de pago en `pago` (el de Yappy de la configuración, o nada). */
export const TRAEN_EL_PAGO_DEL_RESUMEN: ReadonlySet<string> = new Set(["cotizar", "agregar_envio", "envio_por_agencia"]);

/**
 * La página de UN pedido en el portal de Odoo, o la del enlace único donde la clienta completa sus datos, confirma su dirección y paga
 * (`/mi-compra/<id>/<firma>`, 2026-12-30, addons/dcasa_compra).
 */
const RUTA_DE_UN_PEDIDO = /^https:\/\/[^/]+\/my\/orders\/\d+\?/;
const RUTA_DE_LA_COMPRA = /^\/mi-compra\/\d+\/[0-9a-f]{32}$/;

const SIN_ENLACE_DE_PAGO = {
  estado: "sin_enlace",
  instruccion:
    "No hay un enlace de pago que se pueda dar ahora: no des ningún enlace de pago. Si pide pagar por transferencia, llama a datos_de_transferencia; si no, el cobro lo hace una vendedora: llama a pasar_a_vendedora y dile al cliente exactamente el texto que devuelva.",
};

const SIN_DATOS_DE_TRANSFERENCIA = {
  estado: "sin_datos",
  instruccion:
    "No hay datos para transferencia que se puedan dar ahora: no des ningún número de cuenta ni dato bancario. La transferencia la coordina una vendedora: llama a pasar_a_vendedora y dile al cliente exactamente el texto que devuelva.",
};

/** ¿Es un enlace de la tienda como los arma Odoo: https, con la llave de acceso de esa cotización o la firma de su compra? */
function esEnlaceDelPortal(enlace: string): boolean {
  try {
    const u = new URL(enlace);
    if (u.protocol !== "https:" || /\s/.test(enlace)) return false;
    return !!u.searchParams.get("access_token") || esEnlaceDeLaCompra(u);
  } catch {
    return false;
  }
}

/** El enlace único, tal cual lo da Odoo: sin usuario, sin nada pegado detrás de la firma. */
function esEnlaceDeLaCompra(u: URL): boolean {
  return RUTA_DE_LA_COMPRA.test(u.pathname) && !u.search && !u.hash && !u.username && !u.password;
}

/** El enlace con que paga y su frase, si la frase lo trae: el Worker la pone si el modelo se olvida (`conElEnlaceReal` en conversacion.ts). */
function anotarElCobro(resultado: Record<string, unknown>, enlace: string, reg: RegistroDelTurno): void {
  const frase = typeof resultado.frase_para_el_cliente === "string" ? resultado.frase_para_el_cliente.trim() : "";
  if (resultado.estado === "listo" && frase.includes(enlace)) reg.cobro = { enlace, frase };
}

/**
 * `enlace_de_pago`: o el enlace propio de SU cotización (el portal de la tienda con su llave, 2026-12-24: cobra el total exacto; se anota en
 * el registro del turno, como el de tarjeta), o el fijo de Yappy, que tiene que ser exactamente el de la configuración (Ajustes de Juan, ya
 * validado: `config.enlaceDeYappy`). Si no es ninguno de los dos, al modelo no le llega ni el enlace ni la frase: cobra una vendedora. Así
 * un enlace cambiado en un solo lado nunca sale.
 */
export function conElEnlaceDePago(resultado: unknown, configurado: string | undefined, reg?: RegistroDelTurno): unknown {
  if (!esObjeto(resultado) || !("enlace" in resultado)) return resultado;
  if (configurado && resultado.enlace === configurado) {
    if (reg) anotarElCobro(resultado, configurado, reg);
    return resultado;
  }
  const enlace = typeof resultado.enlace === "string" ? resultado.enlace.trim() : "";
  if (reg && resultado.modo === "en_linea" && (RUTA_DE_UN_PEDIDO.test(enlace) || enlace.includes("/mi-compra/")) && esEnlaceDelPortal(enlace)) {
    reg.enlacesPortal.push(enlace);
    anotarElCobro(resultado, enlace, reg);
    return resultado;
  }
  // Yappy no se aprobó a tiempo: Odoo da el mismo enlace de su compra, sin `modo` (`dcasa_compra._j_ya_pago`). Vale, pero no se anota como
  // cobro: si ella dice que ya le descontaron, el Worker no puede ponerle el enlace encima de lo que contestó el modelo.
  if (reg && resultado.estado === "pago_en_proceso" && enlace.includes("/mi-compra/") && esEnlaceDelPortal(enlace)) {
    reg.enlacesPortal.push(enlace);
    return resultado;
  }
  return { ...SIN_ENLACE_DE_PAGO };
}

/**
 * `cotizar`, `agregar_envio` y `envio_por_agencia` (punto 1.1, 2026-12-04): con el envío sumado, el resumen trae el enlace de pago en `pago`. Vale lo mismo que
 * en `enlace_de_pago`: si no es exactamente el de la configuración, `pago` se cambia por `sin_enlace` (el resumen y el total se quedan).
 */
export function conElPagoDelResumen(resultado: unknown, configurado: string | undefined): unknown {
  if (!esObjeto(resultado) || !("pago" in resultado)) return resultado;
  const pago = resultado.pago;
  return esObjeto(pago) && configurado && pago.enlace === configurado ? resultado : { ...resultado, pago: { ...SIN_ENLACE_DE_PAGO } };
}

/**
 * `datos_de_transferencia`: los datos que devuelve Odoo tienen que ser exactamente los de la configuración (Ajustes de Juan, ya validados:
 * `config.datosDeTransferencia`). Si no coinciden (o el Worker no tiene ninguno), al modelo no le llegan ni los datos ni la frase: la
 * transferencia la coordina una vendedora. Así una cuenta cambiada en un solo lado nunca sale.
 */
export function conLosDatosDeTransferencia(resultado: unknown, configurados: string | undefined): unknown {
  if (!esObjeto(resultado) || !("datos" in resultado)) return resultado;
  return configurados && resultado.datos === configurados ? resultado : { ...SIN_DATOS_DE_TRANSFERENCIA };
}

const SIN_ENLACE_DE_TARJETA = {
  estado: "sin_enlace",
  instruccion:
    "No hay un enlace para pagar con tarjeta que se pueda dar ahora: no des ningún enlace ni escribas uno. Ofrécele pagar con Yappy (enlace_de_pago) o por transferencia (datos_de_transferencia).",
};

/**
 * `pagar_con_tarjeta` (2026-12-08): el enlace del portal de SU cotización, que arma Odoo. Tiene que ser https y traer su llave de acceso; si
 * no, al modelo no le llega ni el enlace ni la frase. El bueno se anota en el registro del turno: es el único enlace del portal que la
 * guardia de salida deja salir (`ContextoRevision.enlacesPortal`).
 */
export function conElEnlaceDelPortal(resultado: unknown, reg: RegistroDelTurno): unknown {
  if (!esObjeto(resultado) || !("enlace" in resultado)) return resultado;
  const enlace = typeof resultado.enlace === "string" ? resultado.enlace.trim() : "";
  if (!esEnlaceDelPortal(enlace)) return { ...SIN_ENLACE_DE_TARJETA };
  reg.enlacesPortal.push(enlace);
  anotarElCobro(resultado, enlace, reg);
  return resultado;
}

/** Lo que el Worker sabe del turno cuando una persona acaba de devolverle la conversación al asistente (ver `recienDevuelta`). */
export interface TurnoTrasDevolucion {
  /** Lo que escribió el cliente en este turno. */
  textoDelCliente: string;
  /** El último mensaje del asistente antes de este turno. */
  ultimoDelBot: string;
  /** El cliente mandó un archivo en este turno (puede ser un comprobante). */
  trajoArchivo: boolean;
}

/**
 * ¿Hay motivo para volver a pasar la conversación aunque una persona acabe de devolverla? Sí si el cliente pide una persona (o nombra a
 * alguien del equipo), se queja, habla de un pago o mandó un archivo, quiere cambiar el día o la hora de la entrega, o contesta a la
 * oferta de pasarle con una vendedora; si una herramienta de este turno dijo que se pase (se cotiza aparte, un producto sin publicar…);
 * o si el modelo la marca urgente (solo con un reclamo o un pago).
 */
export function motivoParaVolverAPasar(t: TurnoTrasDevolucion, argumentos: Record<string, unknown>, reg: RegistroDelTurno): boolean {
  if (argumentos.urgencia === "alta" || t.trajoArchivo || reg.haySinPublicar || reg.herramientaPideVendedora) return true;
  // El traspaso de un comprobante (decisión del dueño, 2026-12-02): el pago lo valida una persona y despacha el equipo. Nunca se frena.
  if (typeof argumentos.motivo === "string" && MOTIVO_COMPROBANTE.test(argumentos.motivo)) return true;
  const dicho = t.textoDelCliente;
  if ([pideUnaPersona, mencionaUnaPersona, hayFrustracion, hablaDeUnPago, pideCambiarLaEntrega].some((f) => f(dicho))) return true;
  return /vendedora|persona del equipo/i.test(t.ultimoDelBot) && t.ultimoDelBot.includes("?");
}

/** El motivo con que se pasa un comprobante de pago («Comprobante recibido: validar pago y despachar»). */
export const MOTIVO_DEL_COMPROBANTE = "Comprobante recibido: validar pago y despachar";
const MOTIVO_COMPROBANTE = /^\s*comprobante recibido\b/i;

/** Lo que recibe el modelo si quiere pasar la conversación justo después de que se la devolvieron, sin un motivo. */
export const TRASPASO_FRENADO = {
  pasada: false,
  motivo: "recien_devuelta",
  instruccion:
    "No se pasó: una persona del equipo te acaba de devolver esta conversación para que la atiendas tú. Contesta tú con lo que digan tus herramientas (si pregunta por su ubicación o el envío, con cotizar_envio). Si algo lo tiene que confirmar una vendedora, díselo sin pasar la conversación y sin decir que avisaste a nadie.",
} as const;

/** Lo que recibe el modelo si quiere pasar la conversación porque la clienta preguntó si habla con una persona o con un robot. */
export const TRASPASO_POR_LA_PREGUNTA = {
  pasada: false,
  motivo: "solo_pregunto_si_es_un_robot",
  instruccion:
    "No se pasó: la clienta solo preguntó si habla con una persona o con un robot; no pidió que la atienda otra persona. Contéstale la verdad en una línea (eres el asistente virtual de la tienda), dile que si prefiere le pasas con una persona del equipo, y sigue ayudándole con lo que estaban (retoma la pregunta que quedó pendiente). No digas que avisaste a nadie.",
} as const;

/**
 * `boton_whatsapp` de `enlace_de_ubicacion`: se anota en el registro del turno y se quita de lo que ve el modelo (el botón lo pone el
 * Worker; el modelo solo manda el enlace con su frase). Para otra casa no hay botón, y el modelo recibe cómo decírselo.
 */
export function tomarBotonDeUbicacion(resultado: unknown, reg: RegistroDelTurno, otraCasa = false): unknown {
  if (!esObjeto(resultado)) return resultado;
  const { boton_whatsapp: boton, ...resto } = resultado;
  if (boton === true && !otraCasa) reg.pedirUbicacion = true;
  if (!otraCasa) return resto;
  return { ...resto, instruccion: [typeof resto.instruccion === "string" ? resto.instruccion : "", INSTRUCCION_OTRA_CASA].filter(Boolean).join(" ") };
}

/** Las herramientas de envíos de Odoo: lo que devuelven respalda el costo del envío en la guardia de salida. */
export const HERRAMIENTAS_DE_ENVIO: ReadonlySet<string> = new Set(["cotizar_envio", "agregar_envio", "envio_por_agencia"]);

/** Herramientas de LECTURA: dan lo mismo para los mismos argumentos durante un rato, así que se guardan 60 s. Nunca saldo_puntos ni las de escritura. */
export const HERRAMIENTAS_DE_LECTURA: ReadonlySet<string> = new Set([
  "buscar_productos",
  "ver_producto",
  "listar_categorias",
  "reglas_socios",
  "horario_y_tienda",
  "buscar_conocimiento",
  "tallas_de_hoy",
  // Solo lee (nivel «lectura» en Odoo). Faltaba aquí: un turno que miraba los kits no se rehacía si la clienta seguía escribiendo
  // (dos respuestas seguidas, 2026-12-19).
  "kits_vigentes",
]);

export interface CacheDeHerramientas {
  obtener(clave: string): unknown | undefined;
  guardar(clave: string, valor: unknown): void;
}

/** Argumentos con las llaves ordenadas: {a,b} y {b,a} son la misma consulta. */
export function argumentosEstables(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(argumentosEstables).join(",")}]`;
  if (v && typeof v === "object") {
    return `{${Object.keys(v as object)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${argumentosEstables((v as Record<string, unknown>)[k])}`)
      .join(",")}}`;
  }
  return JSON.stringify(v) ?? "null";
}

/**
 * ¿La búsqueda en la base de conocimiento salió floja? Sin resultados, `encontrado: false` o una puntuación baja.
 * (El CRM de Baby Caleb subía al modelo inteligente cuando `lastSearchKbScore < 0.5`.) Tolera la forma exacta que mande Odoo.
 */
export function busquedaFlojaDe(resultado: unknown): boolean {
  if (resultado === null || resultado === undefined) return true;
  if (Array.isArray(resultado)) return resultado.length === 0;
  if (typeof resultado === "string") return resultado.trim().length === 0;
  if (!esObjeto(resultado)) return false;
  if (resultado.encontrado === false || resultado.sin_resultados === true) return true;
  for (const k of ["resultados", "fragmentos", "documentos", "items", "resultado", "articulos"]) {
    const lista = resultado[k];
    if (Array.isArray(lista)) {
      if (lista.length === 0) return true;
      const puntos = lista.map((x) => (esObjeto(x) ? [x.score, x.puntaje, x.similitud, x.relevancia].find((n) => typeof n === "number") : undefined)).filter((n): n is number => typeof n === "number");
      return puntos.length > 0 && Math.max(...puntos) < 0.5;
    }
  }
  return false;
}

const CLAVES_DE_EXISTENCIAS = /^(existencias?|stock|qty_available|free_qty|virtual_available|incoming_qty|outgoing_qty|cantidad(_disponible)?|unidades(_disponibles)?|inventario|disponible_cantidad|en_bodega|saldo_stock)$/i;
const CLAVES_DE_PRECIO = /precio|price|importe/i;
const CLAVES_DE_FOTO = ["foto", "foto_url", "imagen", "imagen_url", "image", "image_url", "url_foto", "url_imagen"];
const CLAVES_DE_URL = /^(url|foto|imagen|image|galeria|enlace|link)|(_url|_foto|_imagen)$/i;
const CLAVES_SIN_CIFRAS = /(^|_)(id|ids|conversacion_id|partner_id|product_id|template_id)$/i;

const esObjeto = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const aTexto = (v: unknown) => (typeof v === "string" ? v : "");

export function formatearPrecio(n: number): string {
  return `$${n.toFixed(2)}`;
}

export function resolverUrl(url: string, sitio: string | undefined): string | null {
  const u = url.trim();
  if (/^https:\/\//i.test(u)) return u;
  if (u.startsWith("/") && !u.startsWith("//") && sitio) return `${sitio.replace(/\/$/, "")}${u}`;
  return null;
}

/** Recorre el resultado: quita existencias, agrega `precio_texto`, recoge cifras y fotos. Devuelve una copia. */
export function procesarResultado(
  valor: unknown,
  reg: RegistroDelTurno,
  sitio: string | undefined,
  clave = "",
  enPrecio = false,
  sinItbmsHeredado = false,
): unknown {
  if (Array.isArray(valor)) return valor.map((v) => procesarResultado(v, reg, sitio, clave, enPrecio, sinItbmsHeredado));

  if (typeof valor === "number") {
    if (Number.isFinite(valor) && !CLAVES_SIN_CIFRAS.test(clave)) {
      reg.cifras.add(valor);
      if (enPrecio) reg.preciosProducto.add(valor);
    }
    return valor;
  }

  if (typeof valor === "string") {
    const ruta = CLAVES_DE_URL.test(clave) ? resolverUrl(valor, sitio) : null;
    for (const u of [...enlacesEn(valor), ...(ruta ? [ruta] : [])]) {
      const c = claveDeEnlace(u);
      if (c) reg.enlaces.add(c);
    }
    for (const m of extraerMontos(valor)) {
      reg.cifras.add(m.valor);
      if (enPrecio) reg.preciosProducto.add(m.valor);
    }
    // Direcciones de fotos y rutas llevan números que no son datos (ids): no cuentan.
    if (!CLAVES_DE_URL.test(clave) && !/^(?:https?:)?\/|^data:/i.test(valor.trim())) {
      for (const n of cifrasDeTexto(valor)) reg.numerosEnTexto.add(n);
      for (const n of porcentajesDeTexto(valor)) reg.porcentajes.add(n);
    }
    return valor;
  }

  if (!esObjeto(valor)) return valor;

  const salida: Record<string, unknown> = {};
  // Un producto sin ITBMS (`mas_itbms: false`): sus precios (también los de sus tallas) son cifras conocidas, pero no se
  // marcan para «+ ITBMS».
  const sinItbms = sinItbmsHeredado || valor.mas_itbms === false;
  const codigo = aTexto(valor.codigo).trim();
  for (const [k, v] of Object.entries(valor)) {
    // El modelo nunca ve un número de existencias, aunque Odoo lo mande por error.
    if (CLAVES_DE_EXISTENCIAS.test(k) && (typeof v === "number" || (typeof v === "string" && /^\s*\d+([.,]\d+)?\s*$/.test(v)))) continue;
    // El enlace del video de un producto no le llega al modelo (abajo queda `tiene_video`).
    if (k === "video" && codigo && typeof v === "string") continue;
    salida[k] = procesarResultado(v, reg, sitio, k, (enPrecio || CLAVES_DE_PRECIO.test(k)) && !sinItbms, sinItbms);
  }

  // Un producto: código + foto. Es lo único que `enviar_foto_producto` puede mandar.
  if (codigo) {
    let url: string | null = null;
    for (const c of CLAVES_DE_FOTO) {
      if (typeof valor[c] === "string") {
        url = resolverUrl(valor[c] as string, sitio);
        if (url) break;
      }
    }
    if (!url && Array.isArray(valor.galeria)) {
      for (const g of valor.galeria) {
        const cand = typeof g === "string" ? g : esObjeto(g) ? aTexto(g.url) : "";
        url = cand ? resolverUrl(cand, sitio) : null;
        if (url) break;
      }
    }
    if (url) reg.fotos.set(codigo.toUpperCase(), { url, nombre: aTexto(valor.nombre) || undefined });
    if (Array.isArray(valor.galeria)) {
      const nombre = aTexto(valor.nombre) || undefined;
      const otras: { url: string; nombre?: string }[] = [];
      for (const g of valor.galeria) {
        const cand = typeof g === "string" ? g : esObjeto(g) ? aTexto(g.url) : "";
        const u = cand ? resolverUrl(cand, sitio) : null;
        if (u && !otras.some((o) => o.url === u)) otras.push({ url: u, nombre });
      }
      if (otras.length > 0) reg.galerias.set(codigo.toUpperCase(), otras);
    }
    // Su video (2026-12-17): Odoo lo da solo si el producto lo tiene y está publicado. El enlace, al registro; al modelo, que hay.
    const video = typeof valor.video === "string" ? resolverUrl(valor.video, sitio) : null;
    if (video) {
      reg.videos.set(codigo.toUpperCase(), { url: video, nombre: aTexto(valor.nombre) || undefined });
      salida.tiene_video = true;
    }
  }

  // «$499.00 + ITBMS» ya armado, para que el modelo lo copie en vez de escribirlo.
  const precio = valor.precio;
  if (typeof precio === "number" && Number.isFinite(precio) && !sinItbms && salida.precio_texto === undefined) {
    salida.precio_texto = `${formatearPrecio(precio)} + ITBMS`;
    reg.preciosProducto.add(precio);
  }
  return salida;
}

const LIMITE_JSON = 20_000;

/** Un resultado enorme no cabe en el contexto: se recortan las listas más largas. */
export function acotar(valor: unknown): unknown {
  let actual = valor;
  for (let i = 0; i < 8 && JSON.stringify(actual).length > LIMITE_JSON; i++) {
    actual = recortarLaMasLarga(actual);
  }
  return actual;
}

function recortarLaMasLarga(v: unknown): unknown {
  if (Array.isArray(v)) return v.length > 1 ? v.slice(0, Math.ceil(v.length / 2)) : v;
  if (!esObjeto(v)) return v;
  let mayor: string | null = null;
  let largo = -1;
  for (const [k, x] of Object.entries(v)) {
    const l = Array.isArray(x) || esObjeto(x) ? JSON.stringify(x).length : 0;
    if (l > largo) {
      largo = l;
      mayor = k;
    }
  }
  if (mayor === null) return v;
  return { ...v, [mayor]: recortarLaMasLarga(v[mayor]) };
}

export interface OpcionesHerramientas {
  odoo: OdooApi;
  defs: DefHerramienta[];
  conversacionId: () => number | null;
  /** La clienta ya dijo que sí, pidió pagar o dijo que compra (`permisoDeCobro`): se le avisa a Odoo en cada llamada del turno. */
  quiereComprar?: () => boolean;
  registro: RegistroDelTurno;
  sitio?: string;
  /** Celular de la conversación (WhatsApp): `saldo_puntos` solo se consulta con ese. */
  celularDeLaConversacion?: string;
  /** Fotos de turnos anteriores (código → url). */
  fotoPrevia: (codigo: string) => { url: string; nombre?: string } | undefined;
  /** Direcciones de las fotos que ya se le mandaron a este cliente: «más fotos» no repite ninguna. */
  fotosYaEnviadas?: () => ReadonlySet<string>;
  /** true = Odoo no contesta en esta pasada: las herramientas fallan al instante en vez de esperar. */
  omitir?: () => boolean;
  /** Caché de 60 s de las herramientas de LECTURA (solo de esta conversación). */
  cache?: CacheDeHerramientas;
  /** Quién es esta conversación (`canal:id`): va en la clave de la caché, para que jamás se mezclen datos de dos personas. */
  identidad?: string;
  /** Se llama justo antes de preguntarle a Odoo (para mostrar «escribiendo…» mientras tanto). */
  alEmpezar?: () => void;
  /** Lo último que escribió el cliente (texto plano): `crear_oportunidad` solo anota la zona y el «para cuándo» que están ahí. */
  textoDelCliente?: () => string;
  /** Lo que escribió el cliente en ESTE turno: si dice que se mudó o pide «mi ubicación actual», la guardada no se usa. */
  textoDeEsteTurno?: () => string;
  /**
   * Una persona devolvió la conversación al asistente hace poco (`RECIEN_DEVUELTA_MS` en motor/conversacion.ts): lo que hace falta para
   * decidir si `pasar_a_vendedora` va o no (`motivoParaVolverAPasar`). `null` = no hay devolución reciente: va como siempre.
   */
  recienDevuelta?: () => TurnoTrasDevolucion | null;
  /** El enlace de cobro de Yappy de la configuración (`Config.enlace_pago_yappy`): el único que `enlace_de_pago` puede dar. */
  enlacePago?: string;
  /** Los datos para transferencia de la configuración (`Config.datos_transferencia`): los únicos que `datos_de_transferencia` puede dar. */
  datosTransferencia?: string;
  /**
   * Lo que escribió el cliente después de la última cotización de esta conversación (vacío si no hubo una en la memoria del Worker): si
   * ahí cambió el pedido, `enlace_de_pago` (y `datos_de_transferencia`) no va hasta volver a cotizar en este turno (`VOLVER_A_COTIZAR`).
   */
  textoDespuesDeCotizar?: () => string;
  /**
   * La respuesta no puede llevar archivos (la respuesta privada a un comentario: Meta deja UN mensaje de texto): no se ofrecen las
   * herramientas que mandan una foto, un video o un PDF (`enviar_foto_producto`, `enviar_video_producto`, `cotizar`, `agregar_envio`).
   */
  sinArchivos?: boolean;
  /**
   * Las escrituras repetibles que ya hizo el turno que se botó (`RegistroDelTurno.escrituras`), si este lo rehace: la misma llamada (mismo
   * nombre y argumentos) no vuelve a Odoo, se contesta con lo que Odoo dijo la primera vez. Así una nota o una oportunidad no se duplica.
   */
  escriturasPrevias?: ReadonlyMap<string, unknown>;
}

/**
 * Las escrituras que se pueden rehacer sin daño cuando la clienta escribe mientras el bot pensaba (2026-12-17): solo anotan en la
 * conversación (`anotar_conversacion`) o abren el interés en el CRM (`crear_oportunidad`, que en Odoo reusa la oportunidad abierta y no
 * repite una nota igual). Con el turno rehecho, la llamada idéntica se contesta con la respuesta guardada (`escriturasPrevias`).
 */
// `registrar_pregunta_sin_respuesta`: Odoo junta la misma pregunta en un solo registro (suma `veces`); faltaba y un turno que la anotaba
// siempre salía (dos respuestas seguidas, 2026-12-23).
export const SE_PUEDEN_REPETIR: ReadonlySet<string> = new Set(["anotar_conversacion", "crear_oportunidad", "registrar_pregunta_sin_respuesta"]);

/** Las herramientas cuya respuesta sale con un archivo (foto, video o PDF): no se ofrecen cuando la respuesta solo puede ser texto. */
export const HERRAMIENTAS_CON_ARCHIVO: ReadonlySet<string> = new Set(["enviar_foto_producto", "enviar_video_producto", "cotizar", "agregar_envio"]);

/**
 * Un turno puede correr el modelo dos veces (`sinTexto`, pasada de corrección): dentro de UN turno, la misma escritura con los mismos
 * argumentos va a Odoo una sola vez (la segunda recibe la misma respuesta), `pasar_a_vendedora` una sola vez sea cual sea el motivo,
 * y a lo más estas escrituras en total (issue #24). Un fallo pasajero (Odoo no contestó) no se recuerda: se puede intentar otra vez.
 */
export const MAX_ESCRITURAS_POR_TURNO = 8;

/** Las respuestas de «no pude consultar el sistema ahora» (Odoo no contestó): no se recuerdan como una escritura hecha. */
const FALLOS_PASAJEROS = new WeakSet<object>();

const MAX_FOTOS_POR_RESPUESTA = 3;
/** Cuántas fotos nuevas salen cada vez que el cliente pide «más fotos». */
const FOTOS_ADICIONALES_POR_PEDIDO = 3;

/** Extrae el texto que `pasar_a_vendedora` pide decirle al cliente. */
export function textoDeLaHerramienta(resultado: unknown): string | null {
  if (typeof resultado === "string") return resultado.trim() || null;
  if (!esObjeto(resultado)) return null;
  // `texto_para_el_cliente` es la clave que publica Odoo (addons/dcasa_conversaciones, `_pasar_a_vendedora`); las demás, por tolerancia.
  for (const k of ["texto_para_el_cliente", "texto", "mensaje", "texto_para_cliente", "texto_cliente", "decir", "respuesta", "texto_sugerido"]) {
    const v = resultado[k];
    if (typeof v === "string" && v.trim()) return v.trim();
  }
  return null;
}

const cifraOnula = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null);

/** Un lugar de `respaldo_envio` como lo usa la guardia, o null si no trae nombres ni cifras que sirvan. */
function lugarDeEnvio(v: unknown): LugarDeEnvio | null {
  if (!esObjeto(v)) return null;
  const nombres = Array.isArray(v.nombres) ? v.nombres.filter((n): n is string => typeof n === "string").map((n) => sinAcentos(n).replace(/\s+/g, " ").trim()).filter(Boolean) : [];
  const cargos = Array.isArray(v.cargos)
    ? v.cargos.flatMap((c) => (esObjeto(c) && typeof c.nombre === "string" && cifraOnula(c.monto) !== null ? [{ nombre: sinAcentos(c.nombre).trim(), monto: c.monto as number }] : []))
    : [];
  return {
    nombres,
    normal: cifraOnula(v.normal),
    final: cifraOnula(v.final),
    ahorro: cifraOnula(v.ahorro),
    gratis: v.gratis === true,
    condicional: v.condicional === true,
    minimo: cifraOnula(v.minimo),
    compra: cifraOnula(v.compra),
    cargos,
    llevaItbms: v.lleva_itbms === true,
  };
}

/**
 * `respaldo_envio` (de `cotizar_envio`, `agregar_envio`, `envio_por_agencia` y de las que suman solas el envío): `{lugares: [{nombres, normal, final, ahorro, gratis, condicional, minimo, compra,
 * cargos, lleva_itbms}], total}`, armado por Odoo con el motor de la tarifa y de la promoción. Se anota en el registro del turno y se quita
 * de lo que ve el modelo (es para la guardia, no para él).
 */
export function tomarRespaldoDeEnvio(resultado: unknown, reg: RegistroDelTurno): unknown {
  if (!esObjeto(resultado) || !("respaldo_envio" in resultado)) return resultado;
  const { respaldo_envio: respaldo, ...resto } = resultado;
  if (esObjeto(respaldo)) {
    if (Array.isArray(respaldo.lugares)) {
      for (const l of respaldo.lugares) {
        const lugar = lugarDeEnvio(l);
        if (lugar) reg.envio.lugares.push(lugar);
      }
    }
    const total = cifraOnula(respaldo.total);
    if (total !== null) reg.envio.total = total;
  }
  return resto;
}

/**
 * ¿Odoo dijo que lo que pide el cliente SÍ se trabaja aunque no esté publicado en la tienda en línea? (`hay_sin_publicar` o el aviso
 * `sin_publicar` de buscar_productos y ver_producto; el «no» `sin_publicar` de cotizar). Incidente del 2026-11-13: Juan negó los
 * colchones, que se venden pero no están publicados, y el cliente se fue. Con esto la guardia de salida no deja pasar un «no lo manejamos».
 */
export function haySinPublicarEn(nombre: string, resultado: unknown): boolean {
  if (!esObjeto(resultado)) return false;
  if (nombre === "cotizar") return resultado.motivo === "sin_publicar";
  if (nombre === "buscar_productos" || nombre === "ver_producto") return resultado.estado === "hay_sin_publicar" || esObjeto(resultado.sin_publicar);
  return false;
}

/** Procesa el resultado para el modelo y anota si la consulta sirvió o salió floja. */
function anotarConsulta(nombre: string, resultado: unknown, reg: RegistroDelTurno, sitio: string | undefined): unknown {
  reg.catalogo.anotar(nombre, resultado);
  if (haySinPublicarEn(nombre, resultado)) reg.haySinPublicar = true;
  if (esObjeto(resultado) && typeof resultado.frase_para_el_cliente === "string" && resultado.frase_para_el_cliente.trim()) reg.frases.push(resultado.frase_para_el_cliente);
  // Odoo dijo que se pase a una vendedora (se cotiza aparte, las cotizaciones las hace una vendedora, envíos apagados…): eso vale aunque
  // una persona acabe de devolver la conversación.
  if (nombre !== "pasar_a_vendedora" && (JSON.stringify(resultado) ?? "").includes("pasar_a_vendedora")) reg.herramientaPideVendedora = true;
  if (nombre === "buscar_conocimiento") for (const m of extraerMontos(JSON.stringify(resultado) ?? "")) reg.montosDelConocimiento.add(m.valor);
  if (nombre === "buscar_conocimiento" && /mismo d[ií]a/i.test(JSON.stringify(resultado) ?? "")) reg.mismoDia = true;
  if (nombre === "buscar_productos" && esObjeto(resultado) && (resultado.estado === "parecidos" || (Array.isArray(resultado.sinonimos) && resultado.sinonimos.length > 0))) reg.hayParecidos = true;
  if (nombre === "buscar_conocimiento" && busquedaFlojaDe(resultado)) {
    reg.busquedasFlojas++;
    // Sin respuesta en la base de conocimiento: el modelo recibe la orden de NO improvisar, junto con lo poco que haya salido.
    return {
      sin_respuesta: true,
      instruccion:
        "La base de conocimiento no tiene respuesta para esto. NO la inventes ni la deduzcas por parecido. Dile al cliente que el equipo se lo confirma por aquí, " +
        "llama a registrar_pregunta_sin_respuesta con su pregunta y, si hay interés de compra, también a crear_oportunidad. No pases la conversación por esto: " +
        "sigue atendiendo lo demás.",
      detalle: procesarResultado(resultado, reg, sitio),
    };
  }
  if (HERRAMIENTAS_DE_LECTURA.has(nombre) && !(nombre === "buscar_productos" && busquedaFlojaDe(resultado))) reg.consultasUtiles++;
  // El costo de un envío que sí se encontró es una respuesta útil (no hace falta anotar la pregunta como «sin respuesta»).
  // También el lugar encontrado que falta confirmar («¿El envío es para …?», 2026-12-14): sin precio todavía, pero encontrado.
  if (nombre === "cotizar_envio" && esObjeto(resultado) && ["precio", "varios", "confirmar_lugar", "agencia", "elegir_via", "no_enviamos", "pedir_barriada"].includes(String(resultado.estado))) reg.consultasUtiles++;
  return procesarResultado(resultado, reg, sitio);
}

/**
 * Una consulta que hizo el SISTEMA antes de llamar al modelo (el envío que Odoo cotizó con la ubicación que compartió la clienta:
 * motor/ubicacion.ts). Pasa por el mismo camino que si la hubiera hecho el modelo: el `respaldo_envio` queda en el registro del turno
 * para la guardia de salida (y se quita de lo que ve el modelo) y las cifras quedan anotadas. Devuelve lo que el modelo puede ver.
 */
export function consultaPrevia(nombre: string, resultado: unknown, reg: RegistroDelTurno, sitio: string | undefined): unknown {
  const sinRespaldo = HERRAMIENTAS_DE_ENVIO.has(nombre) ? tomarRespaldoDeEnvio(resultado, reg) : resultado;
  return acotar(anotarConsulta(nombre, sinRespaldo, reg, sitio));
}

/**
 * `cotizar` devuelve el PDF como `documento` (URL firmada de Odoo, de vida corta). Ese enlace NO le llega al modelo —no lo debe
 * pegar en el chat—: pasa a los medios de la respuesta y sale como archivo junto con ella. Solo se acepta una dirección https
 * de un PDF; cualquier otra cosa se ignora y el modelo lo sabe (no dirá que va adjunto algo que no va).
 */
function tomarDocumentoDeLaCotizacion(resultado: unknown, reg: RegistroDelTurno, reemplaza = false): unknown {
  if (!esObjeto(resultado)) return resultado;
  const { documento, ...resto } = resultado;
  if (!esObjeto(documento)) return resultado;
  const url = aTexto(documento.url).trim();
  if (!/^https:\/\//i.test(url) || reg.medios.some((m) => m.url === url)) {
    return { ...resto, pdf_adjunto: false, nota: "No pude preparar el PDF: dile al cliente el total y que una vendedora le manda el documento." };
  }
  // `agregar_envio` vuelve a armar la MISMA cotización con el envío: si en esta respuesta ya iba su PDF sin el envío, sale solo el nuevo.
  if (reemplaza) for (let i = reg.medios.length - 1; i >= 0; i--) if (reg.medios[i].tipo === "documento") reg.medios.splice(i, 1);
  reg.medios.push({ tipo: "documento", url, nombre: aTexto(documento.nombre) || "Cotizacion.pdf", mime: aTexto(documento.mime) || "application/pdf", sinCopia: true });
  reg.cotizacionPreparada = true;
  return { ...resto, pdf_adjunto: true };
}

const PALABRAS_SIN_PESO = new Set(["para", "por", "con", "del", "los", "las", "una", "uno", "que", "esta", "este", "estos", "entre", "sobre", "hacia"]);

function palabrasDe(texto: string): string[] {
  return texto
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .split(/[^a-z0-9ñ]+/)
    .filter((p) => p.length >= 3 || /\d/.test(p));
}

/** ¿Lo que el modelo anota (zona, «para cuándo») está en lo que el cliente escribió? Todas sus palabras con peso deben aparecer. */
export function loDijoElCliente(valor: string, dicho: string): boolean {
  const pedidas = palabrasDe(valor).filter((p) => !PALABRAS_SIN_PESO.has(p));
  if (pedidas.length === 0) return false;
  const reales = new Set(palabrasDe(dicho));
  return pedidas.every((p) => reales.has(p));
}

export function construirHerramientas(op: OpcionesHerramientas): ToolSet {
  const { odoo, registro } = op;
  const tools: ToolSet = {};

  // El modelo puede pedir varias herramientas en un mismo paso y el SDK las corre a la vez. Las que ESCRIBEN en Odoo se turnan: todas tocan
  // la MISMA conversación (oportunidad, etiqueta, nota...) y dos transacciones sobre la misma fila chocan en Postgres («could not serialize
  // access due to concurrent update»): Odoo contestaba error y la herramienta fallaba al azar. Hallado con Odoo real (test/integracion).
  let turno: Promise<unknown> = Promise.resolve();
  const enTurno = <T>(trabajo: () => Promise<T>): Promise<T> => {
    const mia = turno.then(trabajo, trabajo);
    turno = mia.catch(() => undefined);
    return mia;
  };

  // Las escrituras de este turno por su clave (ver MAX_ESCRITURAS_POR_TURNO), con lo que se le contestó al modelo la primera vez.
  const escrituras = new Map<string, Promise<unknown>>();
  const unaVezPorTurno = (nombre: string, ejecutar: (args: unknown) => Promise<unknown>) => (args: unknown): Promise<unknown> => {
    if (HERRAMIENTAS_DE_LECTURA.has(nombre)) return ejecutar(args);
    const clave = nombre === "pasar_a_vendedora" ? nombre : `${nombre}|${argumentosEstables(args)}`;
    const anterior = escrituras.get(clave);
    if (anterior && nombre === "pasar_a_vendedora") {
      // Otra del mismo paso, todavía en camino: si sale bien, vale para las dos; si Odoo la rechaza, esta va con sus argumentos.
      const otraVez = () => unaVezPorTurno(nombre, ejecutar)(args);
      return anterior.then((v) => (esObjeto(v) && v.ok === true ? v : otraVez()), otraVez);
    }
    if (anterior) return anterior;
    // Ya la hizo el turno que se botó (con los mismos argumentos): no se escribe otra vez, vale lo que contestó Odoo entonces.
    const previa = SE_PUEDEN_REPETIR.has(nombre) ? op.escriturasPrevias?.get(clave) : undefined;
    if (previa !== undefined) {
      registro.llamadas.push({ nombre, ok: true });
      registro.escrituras.set(clave, previa);
      const yaHecha = Promise.resolve(previa);
      escrituras.set(clave, yaHecha);
      return yaHecha;
    }
    if (escrituras.size >= MAX_ESCRITURAS_POR_TURNO) {
      return Promise.resolve({ ok: false, error: "Ya hiciste suficientes cambios en esta respuesta.", instruccion: "No llames más herramientas que escriban: responde al cliente con lo que tienes." });
    }
    const resultado = ejecutar(args);
    escrituras.set(clave, resultado);
    resultado.then(
      (v) => {
        // Un fallo pasajero no se recuerda. Y de `pasar_a_vendedora` (una sola por turno, con el motivo que sea) solo se recuerda
        // la que salió bien: si Odoo la rechazó («Faltan datos: motivo»), la corregida tiene que llegar. Tampoco una respuesta que
        // NO hizo el cambio (`sumado: false`, `ok: false`): después de arreglar lo que faltaba (p. ej. `agregar_envio` sin
        // `cotizar_envio` antes), la misma llamada tiene que llegar a Odoo (revisión adversarial, segunda vuelta, M-4).
        const salioBien = esObjeto(v) && v.ok === true;
        const noLoHizo = esObjeto(v) && (!salioBien || (esObjeto(v.resultado) && (v.resultado.sumado === false || v.resultado.ok === false)));
        if ((v && typeof v === "object" && FALLOS_PASAJEROS.has(v)) || (nombre === "pasar_a_vendedora" && !salioBien) || noLoHizo) escrituras.delete(clave);
        else if (salioBien && SE_PUEDEN_REPETIR.has(nombre)) registro.escrituras.set(clave, v);
      },
      () => escrituras.delete(clave),
    );
    return resultado;
  };

  for (const def of op.defs) {
    if (def.nombre === "enviar_foto_producto" || def.nombre === "enviar_video_producto") continue; // la local manda
    if (op.sinArchivos && HERRAMIENTAS_CON_ARCHIVO.has(def.nombre)) continue;
    tools[def.nombre] = tool({
      description: def.descripcion,
      inputSchema: jsonSchema(esquemaDe(def) as never),
      execute: unaVezPorTurno(def.nombre, async (args: unknown) => {
        const argumentos = esObjeto(args) ? { ...args } : {};
        // El pedido va a otra casa: sin botón «Enviar ubicación». El parámetro es del Worker: a Odoo no le llega si no lo declara.
        const otraCasa = def.nombre === "enlace_de_ubicacion" && (argumentos[PARAMETRO_OTRA_CASA] === true || argumentos[PARAMETRO_OTRA_CASA] === "true");
        if (def.nombre === "enlace_de_ubicacion" && !declara(def, PARAMETRO_OTRA_CASA)) delete argumentos[PARAMETRO_OTRA_CASA];
        // Sin lugar, la ubicación guardada: si en este turno dijo que se mudó o pide la de ahora, nunca la de antes (ni confirmada).
        const sinLugar = def.nombre === "cotizar_envio" && !(typeof argumentos.lugar === "string" && argumentos.lugar.trim()) && (argumentos.lugar_id === undefined || argumentos.lugar_id === null);
        const noEstaAhi = sinLugar && !!op.textoDeEsteTurno && diceQueNoEstaAhi(op.textoDeEsteTurno());
        if (def.nombre === "cotizar_envio" && (noEstaAhi || !declara(def, PARAMETRO_CONFIRMADA))) delete argumentos[PARAMETRO_CONFIRMADA];
        // Un total viejo nunca sale: si cambió el pedido después de la última cotización, primero se vuelve a cotizar en este turno.
        const volverACotizar = DAN_EL_TOTAL.get(def.nombre);
        if (volverACotizar && !registro.llamadas.some((l) => l.ok && ARMAN_LA_COTIZACION.has(l.nombre))) {
          const despues = op.textoDespuesDeCotizar?.() ?? "";
          if (despues && cambiaElPedido(despues)) {
            registro.llamadas.push({ nombre: def.nombre, ok: true });
            return { ok: true, resultado: { ...volverACotizar } };
          }
        }
        // Recién devuelta por una persona: sin un motivo, no se vuelve a pasar (el camino de «persona» no pasa por aquí: va directo).
        if (def.nombre === "pasar_a_vendedora") {
          const trasDevolucion = op.recienDevuelta?.();
          if (trasDevolucion && !motivoParaVolverAPasar(trasDevolucion, argumentos, registro)) {
            registro.llamadas.push({ nombre: def.nombre, ok: true });
            registro.traspasoFrenado = true;
            return { ok: true, resultado: { ...TRASPASO_FRENADO } };
          }
          // «¿Persona o robot?» se contesta con la verdad; no es motivo para pasarla (un pago sí lo es, siempre).
          const motivo = typeof argumentos.motivo === "string" ? argumentos.motivo : "";
          if (op.textoDeEsteTurno && preguntaSiEsUnRobot(op.textoDeEsteTurno()) && !MOTIVO_COMPROBANTE.test(motivo) && !registro.herramientaPideVendedora) {
            registro.llamadas.push({ nombre: def.nombre, ok: true });
            registro.traspasoFrenado = true;
            return { ok: true, resultado: { ...TRASPASO_POR_LA_PREGUNTA } };
          }
        }
        // Un cliente (o un mensaje manipulado) no puede pedir el saldo de otro número.
        if (def.nombre === "saldo_puntos" && op.celularDeLaConversacion) argumentos.celular = op.celularDeLaConversacion;
        if (def.nombre === "saldo_puntos" && typeof argumentos.pin === "string") registro.pines.push(argumentos.pin);
        // La zona y el «para cuándo» van a la ficha y puntúan la temperatura de la oportunidad: solo valen si el cliente lo dijo.
        if (def.nombre === "crear_oportunidad" && op.textoDelCliente) {
          const dicho = op.textoDelCliente();
          for (const campo of ["zona", "cuando"]) {
            const valor = argumentos[campo];
            if (valor !== undefined && !(typeof valor === "string" && loDijoElCliente(valor, dicho))) delete argumentos[campo];
          }
        }

        // Lectura repetida (mismos argumentos, misma conversación, menos de 60 s): sin viaje a Odoo.
        const clave =
          op.cache && HERRAMIENTAS_DE_LECTURA.has(def.nombre) ? `${op.identidad ?? ""}|${def.nombre}|${argumentosEstables(argumentos)}` : null;
        const guardado = clave ? op.cache!.obtener(clave) : undefined;
        if (guardado !== undefined) {
          registro.llamadas.push({ nombre: def.nombre, ok: true });
          return { ok: true, resultado: acotar(anotarConsulta(def.nombre, guardado, registro, op.sitio)) };
        }

        // Solo va una cotización por respuesta: lo que el cliente cambie después se arma en su siguiente mensaje.
        if (def.nombre === "cotizar" && registro.cotizacionPreparada) {
          registro.llamadas.push({ nombre: def.nombre, ok: true });
          return {
            ok: true,
            resultado: { creada: false, motivo: "ya_va_una", mensaje: "Ya va una cotización en esta respuesta. Si el cliente quiere cambiar algo, la armas en su siguiente mensaje." },
          };
        }

        op.alEmpezar?.();
        const llamar = async () => (op.omitir?.() ? ({ ok: false, resultado: undefined } as ResultadoHerramienta) : odoo.herramienta(def.nombre, argumentos, op.conversacionId(), op.quiereComprar?.() === true));
        // Las consultas corren juntas (no escriben nada); las que escriben sobre la conversación, una tras otra.
        const r = await (HERRAMIENTAS_DE_LECTURA.has(def.nombre) ? llamar() : enTurno(llamar));
        registro.llamadas.push({ nombre: def.nombre, ok: r.ok });
        if (!r.ok && r.rechazo) {
          // Odoo contestó y explicó por qué no (código que no existe, falta elegir tamaño…): el modelo corrige o se lo dice al cliente.
          return { ok: false, error: r.rechazo, instruccion: "Corrige la llamada con eso. Si no se puede, dile al cliente con honestidad lo que pasó y ofrécele una vendedora. No inventes el dato." };
        }
        if (!r.ok) {
          const fallo = {
            ok: false,
            error: "No pude consultar el sistema ahora.",
            instruccion:
              def.nombre === "cotizar"
                ? "Su pedido NO se perdió: dile que ya tiene anotado lo que quiere (nómbralo) y que una vendedora le escribe por aquí con el total para pagar. No le des un total ni le vuelvas a preguntar qué producto quiere."
                : "Dile al cliente, con honestidad, que ahorita no pudiste consultarlo y ofrécele una vendedora. No inventes el dato.",
          };
          if (def.nombre === "cotizar") registro.cotizacionFallida = true;
          FALLOS_PASAJEROS.add(fallo);
          return fallo;
        }
        if (def.nombre === "pasar_a_vendedora") {
          registro.pasoAVendedora = true;
          registro.textoDeVendedora = textoDeLaHerramienta(r.resultado);
        }
        if (def.nombre === "registrar_pregunta_sin_respuesta") registro.preguntaRegistrada = true;
        if (clave) op.cache!.guardar(clave, r.resultado);
        if (def.nombre === "cotizar") registro.cotizacionFallida = false;
        let resultado = def.nombre === "cotizar" ? tomarDocumentoDeLaCotizacion(r.resultado, registro) : r.resultado;
        // El respaldo del envío viene de la herramienta que lo puso en la cotización, sea cual sea (2026-12-08: se suma solo).
        resultado = tomarRespaldoDeEnvio(resultado, registro);
        if (def.nombre === "agregar_envio") resultado = tomarDocumentoDeLaCotizacion(resultado, registro, true);
        if (def.nombre === "enlace_de_ubicacion") resultado = tomarBotonDeUbicacion(resultado, registro, otraCasa);
        if (noEstaAhi) resultado = sinLaUbicacionDeAntes(resultado);
        if (def.nombre === "enlace_de_pago") resultado = conElEnlaceDePago(resultado, op.enlacePago, registro);
        if (TRAEN_EL_PAGO_DEL_RESUMEN.has(def.nombre)) resultado = conElPagoDelResumen(resultado, op.enlacePago);
        if (def.nombre === "pagar_con_tarjeta") resultado = conElEnlaceDelPortal(resultado, registro);
        if (def.nombre === "datos_de_transferencia") resultado = conLosDatosDeTransferencia(resultado, op.datosTransferencia);
        return { ok: true, resultado: acotar(anotarConsulta(def.nombre, resultado, registro, op.sitio)) };
      }),
    });
  }

  if (op.sinArchivos) return tools;

  tools.enviar_foto_producto = tool({
    description:
      "Envía al cliente la foto de un producto por este mismo chat. Úsala SOLO cuando el cliente pida ver el producto, y con un código que ya consultaste con ver_producto o buscar_productos. " +
      "Si pide MÁS fotos de un producto cuya foto ya recibió, llámala con adicionales=true (después de ver_producto): manda otras de su galería, sin repetir. " +
      "La foto sale junto con tu respuesta; no digas que ya la mandaste, di que se la envías.",
    inputSchema: jsonSchema({
      type: "object",
      properties: {
        codigo: { type: "string", description: "Código del producto, tal cual lo devolvió la herramienta." },
        adicionales: { type: "boolean", description: "true = otras fotos de su galería (el cliente pidió más). Por defecto false: la foto principal." },
      },
      required: ["codigo"],
      additionalProperties: false,
    } as never),
    execute: async (args: unknown) => {
      const codigo = esObjeto(args) ? aTexto(args.codigo).trim().toUpperCase() : "";
      const adicionales = esObjeto(args) && (args.adicionales === true || args.adicionales === "true");
      if (adicionales) return enviarFotosAdicionales(codigo, op, registro);
      const foto = registro.fotos.get(codigo) ?? op.fotoPrevia(codigo);
      registro.llamadas.push({ nombre: "enviar_foto_producto", ok: !!foto });
      if (!codigo || !foto) {
        return { ok: false, error: "No tengo la foto de ese código. Consulta primero el producto con ver_producto." };
      }
      if (registro.medios.some((m) => m.url === foto.url)) return { ok: true, resultado: "Esa foto ya va en tu respuesta." };
      if (registro.medios.length >= MAX_FOTOS_POR_RESPUESTA) {
        return { ok: false, error: `Ya van ${MAX_FOTOS_POR_RESPUESTA} fotos en esta respuesta; ofrece mandar las demás después.` };
      }
      registro.medios.push({ tipo: "imagen", url: foto.url, nombre: foto.nombre, pie: foto.nombre });
      return { ok: true, resultado: "La foto sale junto con tu respuesta." };
    },
  });

  tools.enviar_video_producto = tool({
    description:
      "Envía al cliente el video de un producto por este mismo chat. Úsala SOLO cuando el cliente pida verlo en video (o cómo se ve de verdad) " +
      "y ver_producto o buscar_productos dijo tiene_video, con ese código. El video sale junto con tu respuesta; no digas que ya lo mandaste, di que se lo envías.",
    inputSchema: jsonSchema({
      type: "object",
      properties: { codigo: { type: "string", description: "Código del producto, tal cual lo devolvió la herramienta." } },
      required: ["codigo"],
      additionalProperties: false,
    } as never),
    execute: async (args: unknown) => enviarVideo(esObjeto(args) ? aTexto(args.codigo).trim().toUpperCase() : "", op, registro),
  });

  return tools;
}

/** Cuántos videos salen en una respuesta (pesan: hasta 16 MB cada uno). */
const MAX_VIDEOS_POR_RESPUESTA = 1;

/**
 * `enviar_video_producto` (2026-12-17): solo sale un video que Odoo devolvió para ese código. Si el producto se consultó en un turno
 * anterior, se le pregunta a Odoo otra vez (`ver_producto`): el enlace cambia con el video y deja de valer si se despublica.
 */
async function enviarVideo(codigo: string, op: OpcionesHerramientas, registro: RegistroDelTurno) {
  if (codigo && !registro.videos.has(codigo) && !op.omitir?.()) {
    const r = await op.odoo.herramienta("ver_producto", { codigo }, op.conversacionId()).catch(() => null);
    if (r?.ok) anotarConsulta("ver_producto", r.resultado, registro, op.sitio);
  }
  const video = registro.videos.get(codigo);
  registro.llamadas.push({ nombre: "enviar_video_producto", ok: !!video });
  if (!codigo || !video) {
    return { ok: false, error: "Ese producto no tiene video. No lo prometas ni lo inventes: si quiere verlo, mándale su foto con enviar_foto_producto." };
  }
  if (registro.medios.some((m) => m.url === video.url)) return { ok: true, resultado: "Ese video ya va en tu respuesta." };
  if (registro.medios.filter((m) => m.tipo === "video").length >= MAX_VIDEOS_POR_RESPUESTA) {
    return { ok: false, error: "Ya va un video en esta respuesta; ofrece mandar el otro después." };
  }
  // El video ya vive en Odoo (en la ficha del producto): al registrar el mensaje solo va la línea «[Video enviado: …]».
  registro.medios.push({ tipo: "video", url: video.url, nombre: video.nombre, pie: video.nombre, mime: "video/mp4", sinCopia: true });
  return { ok: true, resultado: "El video sale junto con tu respuesta." };
}

/** «Más fotos»: hasta 3 de la galería que `ver_producto` devolvió en este turno, sin repetir ninguna que ya se le mandó al cliente. */
function enviarFotosAdicionales(codigo: string, op: OpcionesHerramientas, registro: RegistroDelTurno) {
  const galeria = registro.galerias.get(codigo);
  registro.llamadas.push({ nombre: "enviar_foto_producto", ok: !!galeria });
  if (!codigo || !galeria) {
    return { ok: false, error: "Para mandar más fotos consulta primero el producto con ver_producto: ahí vienen las de su galería." };
  }
  const yaEnviadas = op.fotosYaEnviadas?.() ?? new Set<string>();
  const principal = registro.fotos.get(codigo)?.url;
  const nuevas = galeria.filter((f) => f.url !== principal && !yaEnviadas.has(f.url) && !registro.medios.some((m) => m.url === f.url));
  if (nuevas.length === 0) return { ok: true, resultado: "Ya le mandaste todas las fotos que hay de ese producto: díselo con honestidad, no inventes otras." };
  const cupo = Math.min(FOTOS_ADICIONALES_POR_PEDIDO, MAX_FOTOS_POR_RESPUESTA - registro.medios.length);
  if (cupo <= 0) return { ok: false, error: `Ya van ${MAX_FOTOS_POR_RESPUESTA} fotos en esta respuesta; ofrece mandar las demás después.` };
  const salen = nuevas.slice(0, cupo);
  for (const f of salen) registro.medios.push({ tipo: "imagen", url: f.url, nombre: f.nombre });
  const quedan = nuevas.length - salen.length;
  return { ok: true, resultado: `Salen ${salen.length} foto(s) más junto con tu respuesta.${quedan > 0 ? ` Todavía quedan ${quedan}: si quiere más, vuelve a llamarla.` : " Con esas ya vio todas las que hay."}` };
}

/** Para las pruebas y el registro de cifras: números de un texto cualquiera (mensajes del cliente, respuestas previas). */
export function cifrasDeTexto(texto: string): number[] {
  const n: number[] = [];
  for (const m of texto.matchAll(/\d+(?:[.,]\d+)*/g)) {
    const v = parseMonto(m[0]);
    if (Number.isFinite(v)) n.push(v);
  }
  return n;
}
