// Notas de voz → texto con Whisper de Workers AI. Se enciende con TRANSCRIBIR_AUDIO=1 Y el binding `ai` de wrangler.jsonc
// (docs/JUAN.md §12). Si falta cualquiera de los dos, o la transcripción sale vacía o no se entiende (`transcripcionLegible`), el bot
// le pide al cliente con amabilidad que lo escriba, sin pasar la conversación a una vendedora (lote del jefe, 2026-12-04; caso real, la
// conversación 22). La vendedora igual la puede oír en Odoo. El audio no sale de la cuenta de Cloudflare del negocio.
//
// Lo usan las notas de voz de WhatsApp (`transcriptorDe`) y las de Andrés y Brian del panel (motor/voz.ts, con `whisperDe`, que
// además dice cuánto duró el audio para cobrarlo y para no devolver el texto de un audio más largo que el tope).

import type { Env } from "../env";
import { costoDeLaVoz, duracionDecodificada, tipoDeAudio } from "./duracion";

/** Una nota de voz normal pesa unas decenas de KB; más de esto no es una nota de voz y no vale la pena procesarlo. */
const MAX_BYTES_AUDIO = 8 * 1024 * 1024;
/** El único modelo que se llama con el audio: transcribe (audio → texto). No hay ningún modelo que genere voz en este Worker. */
export const MODELO_WHISPER = "@cf/openai/whisper-large-v3-turbo";
/**
 * Lo más largo que se transcribe de WhatsApp (revisión adversarial, 2026-11-16): 10 minutos de lo que de verdad se decodifica. Más,
 * o un audio que no se puede medir con certeza, no se transcribe: Juan hace lo de siempre cuando no puede escuchar una nota (le pide
 * con amabilidad que lo escriba) y la vendedora la oye en Odoo.
 */
export const MAX_SEGUNDOS_WHATSAPP = 600;
/** El renglón de «Costos de IA» para lo que cobra Cloudflare por transcribir las notas de WhatsApp (aparte del gasto de Juan). */
export const CONCEPTO_VOZ_WHATSAPP = "cloudflare:notas-de-voz-whatsapp";

/**
 * Lo que Whisper «oye» en un audio sin voz (ruido, silencio, música): frases de los subtítulos con que se entrenó, no lo que dijo la
 * clienta. Si la transcripción es solo eso, no se entendió.
 */
const ALUCINACIONES_DE_WHISPER = [
  /subtitulos? (?:realizados|hechos|creados) por/,
  /amara\.org/,
  /^(?:gracias(?: por (?:ver|mirar|su atencion))?(?: el video)?|thank you(?: for watching)?|thanks for watching|musica|music|aplausos|risas|silencio|sonido|ruido|\.+)$/,
  /^\[[^\]]*\]$|^\([^)]*\)$/,
  /suscribete|suscribanse|subscribe to/,
];

/**
 * La transcripción si se entiende; null si vino vacía o no se entiende (caso real, la conversación 22): sin letras, de menos de dos
 * letras, con letras de otros alfabetos (cirílico, chino, árabe…) o letras raras que Whisper pone con ruido («þ», «ð», «æ»), o solo una
 * de sus frases de relleno («Subtítulos realizados por la comunidad de Amara.org», «[Música]»). Con null, el bot le pide que lo escriba.
 */
export function transcripcionLegible(t: string | null | undefined): string | null {
  const texto = (t ?? "").replace(/\s+/g, " ").trim();
  if (!texto) return null;
  const letras = texto.match(/\p{L}/gu) ?? [];
  if (letras.length < 2) return null;
  // Solo el alfabeto latino del español y del inglés (con sus acentos): lo demás es ruido mal transcrito o otro idioma que no se atiende.
  const ajenas = letras.filter((l) => !/[a-zA-ZáéíóúüñÁÉÍÓÚÜÑàèìòùÀÈÌÒÙçÇ]/.test(l));
  if (ajenas.length > 0) return null;
  const bajo = texto
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[¡!¿?.,;:…"'«»]+$/g, "")
    .trim();
  const sinPuntos = bajo.replace(/^[¡!¿?.,;:…"'«»\s]+|[¡!¿?.,;:…"'«»\s]+$/g, "");
  if (ALUCINACIONES_DE_WHISPER.some((re) => re.test(bajo) || re.test(sinPuntos))) return null;
  return texto;
}

export interface Transcripcion {
  /** El texto, sin espacios sobrantes; null si Whisper no entendió nada. */
  texto: string | null;
  /** Lo que duró el audio según Whisper (`transcription_info.duration` o el final del último segmento); null si no lo dice. */
  segundos: number | null;
}

const numeroPositivo = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null);

/** La duración que dice la respuesta de Whisper, si la dice (la mayor de las dos pistas). */
function duracionDeLaRespuesta(r: unknown): number | null {
  if (!r || typeof r !== "object") return null;
  const o = r as { transcription_info?: { duration?: unknown }; segments?: unknown };
  const pistas: number[] = [];
  const info = numeroPositivo(o.transcription_info?.duration);
  if (info !== null) pistas.push(info);
  if (Array.isArray(o.segments)) {
    for (const s of o.segments) {
      const fin = numeroPositivo((s as { end?: unknown } | null)?.end);
      if (fin !== null) pistas.push(fin);
    }
  }
  return pistas.length ? Math.max(...pistas) : null;
}

/**
 * Whisper con el binding de esta cuenta, o undefined si está apagado (sin TRANSCRIBIR_AUDIO=1 o sin el binding). Solo devuelve el
 * texto y la duración: ni los segmentos, ni las palabras con sus tiempos, ni el VTT salen de aquí.
 */
export function whisperDe(env: Env): ((bytes: Uint8Array) => Promise<Transcripcion>) | undefined {
  if (env.TRANSCRIBIR_AUDIO !== "1" || !env.AI) return undefined;
  const ai = env.AI;
  return async (bytes) => {
    if (bytes.byteLength === 0 || bytes.byteLength > MAX_BYTES_AUDIO) return { texto: null, segundos: null };
    let bin = "";
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    const r = (await ai.run(MODELO_WHISPER, { audio: btoa(bin) })) as { text?: unknown } | null;
    bin = "";
    const texto = typeof r?.text === "string" ? r.text.trim() : "";
    return { texto: texto || null, segundos: duracionDeLaRespuesta(r) };
  };
}

/**
 * Las notas de voz de WhatsApp (y los demás canales). Antes de llamar a Whisper se mide lo que de verdad dura (motor/duracion.ts:
 * paquete por paquete, sin decodificar): si no se puede medir o pasa de MAX_SEGUNDOS_WHATSAPP, no se transcribe (null). Lo que cobra
 * Cloudflare se anota con `anotarGasto` (en producción, el renglón CONCEPTO_VOZ_WHATSAPP de `Global`: nunca en el gasto del modelo de
 * Juan ni en «Por pagar a Meta»), con la duración medida o la de Whisper, la mayor; si Whisper falla, la medida, «estimado».
 */
export function transcriptorDe(
  env: Env,
  anotarGasto?: (usd: number, estimado: boolean) => Promise<void>,
): ((bytes: Uint8Array, mime: string) => Promise<string | null>) | undefined {
  const whisper = whisperDe(env);
  if (!whisper) return undefined;
  return async (bytes, mime) => {
    if (bytes.byteLength === 0 || bytes.byteLength > MAX_BYTES_AUDIO) return null;
    const tipo = tipoDeAudio(mime);
    const segundos = tipo ? duracionDecodificada(bytes, tipo) : null;
    if (segundos === null || segundos > MAX_SEGUNDOS_WHATSAPP) {
      // Solo el tipo y los segundos (nada del audio ni de quién lo mandó).
      console.warn(`[juan] nota de voz sin transcribir: ${segundos === null ? `no se pudo medir (${tipo ?? "tipo no medible"})` : `dura ${Math.round(segundos)} s`}`);
      return null;
    }
    let r: Transcripcion | null = null;
    try {
      r = await whisper(bytes);
      return r.texto;
    } finally {
      if (anotarGasto) {
        const usd = costoDeLaVoz(Math.max(segundos, r?.segundos ?? 0));
        await anotarGasto(usd, r === null).catch(() => console.warn("[juan] nota de voz: no se pudo anotar el gasto"));
      }
    }
  };
}
