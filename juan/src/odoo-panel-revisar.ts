// `POST /odoo/revisar`: la guardia de salida de Juan sobre un texto que escribió un AGENTE de IA (Grok Bot, Claude… por el MCP de Brian) o una
// persona, antes de que Odoo se lo mande a un cliente (docs/AGENTES_IA.md, `responder_conversacion` y los envíos de los agentes).
//
// La guardia (`dcasa/salvaguardas.ts`: `analizar` + `quitarGraves`) vive solo en TypeScript, así que Odoo le pregunta al Worker. Aquí NO se
// llama a ninguna IA (no cuesta ni cuenta para el tope del mes) y NO se envía nada: se devuelve el texto limpio y lo que se quitó.
//
//   Entrada: { texto, canal?, precios_ok?: ["$1,234.00"], autor?: "persona" | "agente" }
//     · `precios_ok`: los montos que SÍ pueden aparecer (los de la cotización o la factura de Odoo). Ninguna otra cifra de dinero pasa.
//     · `autor`: «persona» puede decir que es del equipo; «agente» (o sin dato) nunca dice que es una persona.
//   Salida:  { ok: true, texto, quitado: [oraciones que se quitaron], avisos: [en palabras de quien escribe] }
//            { ok: false, causa: "no_se_pudo_revisar", error }   ← Odoo NO envía (falla cerrado).
//   Si todo se quitó, contesta `ok: true` con `texto: ""`: Odoo no manda un mensaje vacío.
//
// Rigen las mismas reglas que el bot: el enlace de pago y los datos para transferencia de Ajustes de Juan son los únicos que pueden salir; las
// palabras que la dueña pidió no usar; ninguna frase del prompt ni nombre de herramienta. Nunca se registra el texto ni lo quitado.

import { TODOS_LOS_CANALES, type CanalId } from "./canales/tipos";
import type { Config } from "./config";
import { HERRAMIENTAS_DEL_CONTRATO, NOMBRES_DE_HERRAMIENTAS_LOCALES, marcaDe, promptParaFugas } from "./dcasa/prompt";
import { claveDeEnlace, enlacesEn, esDeCobro, inventaElEnlaceDePago } from "./dcasa/enlaces";
import { analizar, detectarFuga, limpiarForma, parseMonto, quitarGraves, type ContextoRevision, type TipoProblema } from "./dcasa/salvaguardas";
import { oraciones } from "./dcasa/texto";
import { esObjeto, respuesta } from "./odoo-panel-comun";
import { QUE_SE_QUITO } from "./odoo-panel-sugerir";
import type { DepsRutas } from "./rutas";

/** Lo máximo que se revisa: el largo de un mensaje (Odoo corta en 4000). Más es un pedido torcido, no un mensaje. */
export const MAX_TEXTO_A_REVISAR = 4096;
/** El cuerpo entero del pedido: uno más grande ni se lee. */
const MAX_CUERPO = 32 * 1024;
/** Los montos que Odoo declara por pedido. */
const MAX_MONTOS = 200;
const MAX_QUITADO = 20;
const MAX_LETRAS_DE_LO_QUITADO = 300;

export const CAUSA_NO_SE_PUDO_REVISAR = "no_se_pudo_revisar";

export interface PeticionRevisar {
  texto: string;
  canal: CanalId | null;
  preciosOk: number[];
  autor: "persona" | "agente";
}

export interface ResultadoRevisar {
  texto: string;
  quitado: string[];
  avisos: string[];
}

/** Un monto como lo manda Odoo («$1,234.00», «1234.5», 1234.5), o null si no es un monto. */
function aMonto(v: unknown): number | null {
  if (typeof v === "number") return Number.isFinite(v) && v >= 0 ? v : null;
  if (typeof v !== "string" || v.length > 40) return null;
  const limpio = v.replace(/\+\s*ITBMS|US\$|B\/\.?|USD|d[oó]lares|balboas|\$|\s/gi, "");
  if (!/^\d[\d.,]*$/.test(limpio)) return null;
  const n = parseMonto(limpio);
  return Number.isFinite(n) ? n : null;
}

/** La petición validada, o el motivo (en español) por el que no sirve. Un monto que no se entiende no respalda nada (más estricto). */
export function validarRevisar(c: Record<string, unknown>): PeticionRevisar | string {
  if (typeof c.texto !== "string" || !c.texto.trim()) return "falta el texto que revisar";
  if (c.texto.length > MAX_TEXTO_A_REVISAR) return `el texto tiene como máximo ${MAX_TEXTO_A_REVISAR} letras`;
  if (c.canal !== undefined && c.canal !== null && (typeof c.canal !== "string" || !(TODOS_LOS_CANALES as readonly string[]).includes(c.canal))) return "canal inválido";
  let preciosOk: number[] = [];
  if (c.precios_ok !== undefined && c.precios_ok !== null) {
    if (!Array.isArray(c.precios_ok)) return "precios_ok debe ser una lista de montos, como «$1,234.00»";
    if (c.precios_ok.length > MAX_MONTOS) return `precios_ok: como máximo ${MAX_MONTOS} montos`;
    preciosOk = c.precios_ok.map(aMonto).filter((n): n is number => n !== null);
  }
  if (c.autor !== undefined && c.autor !== null && c.autor !== "persona" && c.autor !== "agente") return "autor debe ser «persona» o «agente»";
  return { texto: c.texto, canal: typeof c.canal === "string" ? (c.canal as CanalId) : null, preciosOk, autor: c.autor === "persona" ? "persona" : "agente" };
}

/** El contexto de la guardia para un texto escrito a mano: sin herramientas del turno, solo lo que Odoo declaró y la configuración. */
export function contextoDeRevision(p: PeticionRevisar, cfg: Config): ContextoRevision {
  return {
    preciosProducto: new Set<number>(),
    // Un monto declarado respalda esa cifra; nada más (lo que escribe el cliente o lo que «suena razonable» no la respalda).
    cifrasConocidas: new Set(p.preciosOk),
    palabrasProhibidas: cfg.palabras_prohibidas,
    nombresHerramientas: [...HERRAMIENTAS_DEL_CONTRATO, ...NOMBRES_DE_HERRAMIENTAS_LOCALES],
    textoDelPrompt: promptParaFugas(cfg),
    escribePersona: p.autor === "persona",
    escritoAMano: p.autor === "persona",
    // Un agente manda el cobro con su herramienta, no escrito: aquí ningún enlace con pinta de cobrar, ni uno en una oración que hable de pagar. Los demás (un producto, el rastreo de una
    // agencia de envíos) no se pueden comprobar sin el turno, y pasan.
    enlaces: new Set(enlacesEn(p.texto).filter((u) => !esDeCobro(u) && !oraciones(p.texto).some((o) => o.includes(u) && inventaElEnlaceDePago(o, SIN_LISTA))).map(claveDeEnlace).filter((c): c is string => c !== null)),
    marca: marcaDe(cfg.nombre_publico),
    enlacePago: cfg.enlace_pago_yappy,
    datosTransferencia: cfg.datos_transferencia,
  };
}

const SIN_LISTA: ReadonlySet<string> = new Set();
const soloEspacios = (t: string) => t.replace(/\s+/g, " ").trim();

/** Las oraciones de `antes` que ya no están en `despues` (lo que se quitó). */
function quitadas(antes: string, despues: string): string[] {
  const quedan = new Set(oraciones(despues));
  return oraciones(antes).filter((o) => !quedan.has(o));
}

/**
 * Quita lo que la marca no permite, por oración. Una fuga (una frase del prompt, el nombre de una herramienta) corta el análisis: se quitan las
 * oraciones que la llevan y lo que queda se revisa entero. Falla cerrado: lo que sale tiene que pasar la guardia otra vez; si no, no sale nada.
 */
function revisarEscrito(crudo: string, ctx: ContextoRevision): { texto: string; quitado: string[]; graves: TipoProblema[] } {
  const a = analizar(crudo, ctx);
  if (a.graves.some((g) => g.tipo === "fuga")) {
    const frases = oraciones(a.limpio);
    const resto = frases.filter((o) => !detectarFuga(o, ctx)).join(" ").trim();
    if (!resto || detectarFuga(resto, ctx)) return { texto: "", quitado: frases, graves: ["fuga"] };
    const r = revisarEscrito(resto, ctx);
    return { texto: r.texto, quitado: [...frases.filter((o) => detectarFuga(o, ctx)), ...r.quitado], graves: ["fuga", ...r.graves] };
  }
  const graves = [...new Set(a.graves.map((g) => g.tipo))];
  if (graves.length === 0) return { texto: a.limpio.trim(), quitado: [], graves };
  const texto = quitarGraves(a.limpio, ctx);
  const quitado = quitadas(a.limpio, texto);
  if (texto && analizar(texto, ctx).graves.length > 0) return { texto: "", quitado: [...quitado, texto], graves };
  return { texto, quitado, graves };
}

/** La revisión completa. Pura: sin IA, sin red, sin registro. */
export function revisarTextoEscrito(p: PeticionRevisar, cfg: Config): ResultadoRevisar {
  const ctx = contextoDeRevision(p, cfg);
  const r = revisarEscrito(p.texto, ctx);
  const avisos: string[] = [];
  for (const tipo of r.graves) avisos.push(`Quité ${QUE_SE_QUITO[tipo]}.`);
  if (soloEspacios(limpiarForma(p.texto)) !== soloEspacios(p.texto)) avisos.push("Arreglé la forma: la marca no usa tantos emojis, signos dobles ni formato de documento.");
  if (!r.texto) avisos.push("No quedó nada que enviar: escríbelo de nuevo sin eso.");
  return { texto: r.texto, quitado: r.quitado.slice(0, MAX_QUITADO).map((o) => o.slice(0, MAX_LETRAS_DE_LO_QUITADO)), avisos: [...new Set(avisos)] };
}

const noSePudo = (status: number, error: string) => respuesta({ ok: false, causa: CAUSA_NO_SE_PUDO_REVISAR, error }, status);

/** `POST /odoo/revisar`. Cualquier cosa que impida revisar contesta `ok: false` y Odoo no envía. */
export async function manejarRevisar(req: Request, d: Pick<DepsRutas, "config">): Promise<Response> {
  if (req.method !== "POST") return noSePudo(405, "método no permitido");
  let cuerpo: unknown;
  try {
    const crudo = await req.text();
    if (crudo.length > MAX_CUERPO) return noSePudo(413, "el pedido es demasiado grande");
    cuerpo = JSON.parse(crudo);
  } catch {
    return noSePudo(400, "el cuerpo debe ser JSON");
  }
  if (!esObjeto(cuerpo)) return noSePudo(400, "el cuerpo debe ser un objeto JSON");
  const peticion = validarRevisar(cuerpo);
  if (typeof peticion === "string") return noSePudo(400, peticion);
  try {
    const r = revisarTextoEscrito(peticion, await d.config());
    return respuesta({ ok: true, texto: r.texto, quitado: r.quitado, avisos: r.avisos });
  } catch (e) {
    // Solo el tipo de error: nunca el texto, ni lo quitado, ni teléfonos.
    console.error("[juan] /odoo/revisar: no se pudo revisar:", e instanceof Error ? e.name : "error");
    return noSePudo(500, "No se pudo revisar el mensaje: no se envía.");
  }
}
